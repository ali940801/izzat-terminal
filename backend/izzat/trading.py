"""Paper order management. There is no code path to a live broker anywhere in this project."""
from __future__ import annotations

import threading
from datetime import datetime, timezone

from .core import BadInput, Unavailable, audit, db, kv_get, kv_set, now_iso, one, rows
from .providers import market

LIMITS = {"max_order_value": 25_000.0, "max_position_value": 50_000.0, "daily_loss": 1_000.0, "start_cash": 100_000.0, "commission": 0.005, "slip_bps": 2.0, "max_quote_age_min": 20.0}
_lock = threading.RLock()


def limits(u):
    return {**LIMITS, **kv_get(u, "limits", {})}


def killed(u):
    return kv_get(u, "kill", False)


def account(u) -> dict:
    L = limits(u)
    cash, pos, today, realized_today = L["start_cash"], {}, now_iso()[:10], 0.0
    for f in rows("SELECT f.*,o.sec,o.side FROM fills f JOIN orders o ON o.id=f.ord WHERE o.user=? ORDER BY f.id", u):
        q = f["qty"] * (1 if f["side"] == "BUY" else -1)
        cash -= q * f["px"] + f["fee"]
        p = pos.setdefault(f["sec"], {"qty": 0.0, "avg": 0.0, "real": 0.0})
        r = -f["fee"]
        if p["qty"] * q >= 0:
            p["avg"] = (p["avg"] * p["qty"] + q * f["px"]) / (p["qty"] + q)
        else:
            c = min(abs(q), abs(p["qty"])) * (1 if p["qty"] > 0 else -1)
            r += c * (f["px"] - p["avg"])
            if abs(q) > abs(p["qty"]):
                p["avg"] = f["px"]
        p["qty"] += q
        if abs(p["qty"]) < 1e-10:
            p["qty"] = 0.0
        p["real"] += r
        if f["ts"][:10] == today:
            realized_today += r
    return {"cash": cash, "pos": pos, "today": realized_today}


def quote_of(sec_id):
    q = market.quote(market.resolve(sec_id))
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(q["prov"]["asof"] if "T" in q["prov"]["asof"] else q["prov"]["asof"] + "T00:00:00+00:00")).total_seconds() / 60
    q["age"] = 0 if q["prov"]["status"] == "LIVE" else max(age, 0)
    return q


def check(u, o, px) -> None:
    L, a = limits(u), account(u)
    if killed(u):
        raise BadInput("Kill switch is on. Release it in TRD before sending orders.")
    v = o["qty"] * px
    if v > L["max_order_value"]:
        raise BadInput(f"Order value {v:,.0f} is above the {L['max_order_value']:,.0f} limit")
    cur = a["pos"].get(o["sec"], {"qty": 0})["qty"]
    new = cur + o["qty"] * (1 if o["side"] == "BUY" else -1)
    if abs(new) * px > L["max_position_value"] and abs(new) > abs(cur):
        raise BadInput(f"Position would be {abs(new) * px:,.0f}, above the {L['max_position_value']:,.0f} limit")
    if a["today"] <= -L["daily_loss"] and abs(new) > abs(cur):
        raise BadInput("Daily loss limit reached: only orders that reduce a position are accepted")
    if o["side"] == "BUY" and v > a["cash"] and new > 0:
        raise BadInput(f"Order needs {v:,.0f} but cash is {a['cash']:,.0f}")


def submit(u, d: dict) -> dict:
    s = market.resolve(d.get("sec", ""))
    f = lambda k: float(d[k]) if d.get(k) not in (None, "") else None
    try:
        o = {"sec": s.id, "side": str(d.get("side", "")).upper(), "typ": str(d.get("typ", "MARKET")).upper(), "qty": f("qty") or 0, "lim": f("lim"), "stp": f("stp"), "tp": f("tp"), "sl": f("sl")}
    except ValueError:
        raise BadInput("Quantities and prices must be numbers")
    stale = str(d.get("allow_stale", "")).lower() in ("true", "1")
    if o["side"] not in ("BUY", "SELL") or o["typ"] not in ("MARKET", "LIMIT", "STOP", "STOP LIMIT"):
        raise BadInput("Side must be BUY or SELL; type MARKET, LIMIT, STOP or STOP LIMIT")
    if not o["qty"] > 0 or o["qty"] == float("inf") or any(o[k] is not None and not 0 < o[k] < 1e12 for k in ("lim", "stp", "tp", "sl")):
        raise BadInput("Quantity and prices must be positive")
    if "LIMIT" in o["typ"] and o["lim"] is None or "STOP" in o["typ"] and o["stp"] is None:
        raise BadInput(f"{o['typ']} needs its price")
    q = quote_of(s.id)
    ref = o["lim"] or o["stp"] or q["px"]
    sg = 1 if o["side"] == "BUY" else -1
    if o["tp"] and (o["tp"] - ref) * sg <= 0 or o["sl"] and (o["sl"] - ref) * sg >= 0:
        raise BadInput("Bracket prices are on the wrong side of the entry")
    with _lock:
        check(u, o, max(ref, q["px"]) if o["typ"] == "MARKET" else ref)
        c = db().execute("INSERT INTO orders(user,created,sec,side,qty,typ,lim,stp,tp,sl,status,allow_stale) VALUES(?,?,?,?,?,?,?,?,?,?,'WORKING',?)", (u, now_iso(), o["sec"], o["side"], o["qty"], o["typ"], o["lim"], o["stp"], o["tp"], o["sl"], int(stale)))
        audit(u, "ORDER_SUBMIT", {"id": c.lastrowid, **o, "paper": True})
        match(u)
    return one("SELECT * FROM orders WHERE id=?", c.lastrowid)


def _fill(u, o, px, q, L):
    slip = px * L["slip_bps"] / 1e4 * (1 if o["side"] == "BUY" else -1) if o["typ"] in ("MARKET", "STOP") else 0
    px, fee = px + slip, o["qty"] * L["commission"]
    db().execute("INSERT INTO fills(ord,ts,qty,px,fee,pxstatus,pxasof) VALUES(?,?,?,?,?,?,?)", (o["id"], now_iso(), o["qty"], px, fee, q["prov"]["status"], q["prov"]["asof"]))
    db().execute("UPDATE orders SET status='FILLED',filled=qty,avgpx=? WHERE id=?", (px, o["id"]))
    audit(u, "FILL", {"id": o["id"], "px": px, "qty": o["qty"], "price_status": q["prov"]["status"], "price_asof": q["prov"]["asof"]})
    if o["oco"]:
        for x in rows("SELECT id FROM orders WHERE oco=? AND id!=? AND status='WORKING'", o["oco"], o["id"]):
            db().execute("UPDATE orders SET status='CANCELLED',reason='other leg filled' WHERE id=?", (x["id"],))
    ex = "SELL" if o["side"] == "BUY" else "BUY"
    for t, k, v in (("LIMIT", "lim", o["tp"]), ("STOP", "stp", o["sl"])):
        if v:
            db().execute(f"INSERT INTO orders(user,created,sec,side,qty,typ,{k},status,parent,oco,allow_stale) VALUES(?,?,?,?,?,?,?,'WORKING',?,?,?)", (u, now_iso(), o["sec"], ex, o["qty"], t, v, o["id"], o["id"], o["allow_stale"]))


def match(u) -> int:
    """Try every working order against the latest price. An aged price fills only when the order explicitly allows it."""
    n, L = 0, limits(u)
    with _lock:
        if killed(u):
            return 0
        for o in rows("SELECT * FROM orders WHERE user=? AND status='WORKING' ORDER BY id", u):
            if one("SELECT status FROM orders WHERE id=?", o["id"])["status"] != "WORKING":
                continue
            try:
                q = quote_of(o["sec"])
            except Unavailable as e:
                db().execute("UPDATE orders SET reason=? WHERE id=?", ("no price: " + e.reason[:80], o["id"]))
                continue
            if q["age"] > L["max_quote_age_min"] and not o["allow_stale"]:
                db().execute("UPDATE orders SET reason=? WHERE id=?", (f"waiting: last price is {q['age'] / 60:.1f}h old", o["id"]))
                continue
            px, b = q["px"], o["side"] == "BUY"
            if "STOP" in o["typ"] and not o["triggered"]:
                if not (px >= o["stp"] if b else px <= o["stp"]):
                    continue
                db().execute("UPDATE orders SET triggered=1 WHERE id=?", (o["id"],))
            if "LIMIT" in o["typ"] and not (px <= o["lim"] if b else px >= o["lim"]):
                continue
            if not o["parent"]:
                try:
                    check(u, o, px)
                except BadInput as e:
                    db().execute("UPDATE orders SET status='REJECTED',reason=? WHERE id=?", (str(e), o["id"]))
                    audit(u, "REJECT", {"id": o["id"], "why": str(e)})
                    continue
            _fill(u, o, px, q, L)
            n += 1
    return n


def cancel(u, i):
    c = db().execute("UPDATE orders SET status='CANCELLED',reason='by user' WHERE id=? AND user=? AND status='WORKING'", (i, u))
    if not c.rowcount:
        raise BadInput("That order is not working")
    audit(u, "CANCEL", {"id": i})


def kill(u, on: bool):
    kv_set(u, "kill", on)
    n = 0
    if on:
        n = db().execute("UPDATE orders SET status='CANCELLED',reason='kill switch' WHERE user=? AND status='WORKING'", (u,)).rowcount
    audit(u, "KILL_SWITCH", {"on": on, "cancelled": n})
