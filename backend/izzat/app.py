"""HTTP and WebSocket surface. Binds to localhost; every request is host- and origin-checked."""
from __future__ import annotations

import asyncio
import csv as csvm
import hashlib
import hmac
import io
import logging
import os
import re
import secrets as pysecrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone

import httpx
from fastapi import Body, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response

from . import __version__, commands, core, trading
from .analytics import series as S
from .core import BadInput, Unavailable, audit, db, kv_get, kv_set, now_iso, one, rows
from .providers import http, macro, market, news
from .registry import FNS
from .screens import book, desk, equity, markets, rates, screener  # noqa: F401  (registers screens)
from .screens.ui import SCREENS, J, Params

log = logging.getLogger("izzat")
logging.basicConfig(level=logging.INFO, format='{"t":"%(asctime)s","lvl":"%(levelname)s","src":"%(name)s","msg":"%(message)s"}')
logging.getLogger("httpx").setLevel(logging.WARNING)       # httpx logs full URLs, which can contain keys
PORT = int(os.environ.get("IZZAT_PORT", 8400))
HOSTS = {"127.0.0.1", "localhost", "[::1]", "testserver"} | set(filter(None, os.environ.get("IZZAT_ALLOWED_HOSTS", "").split(",")))
clients: dict[WebSocket, str] = {}


async def push(user: str, m: dict):
    for w, u in list(clients.items()):
        if u == user:
            try:
                await w.send_json(m)
            except Exception:
                clients.pop(w, None)


def check_alerts(new_items: list[dict]) -> list[tuple[str, dict]]:
    out = []
    for a in rows("SELECT * FROM alerts WHERE active=1"):
        hit = None
        if a["kind"] == "NEWS":
            sym = a["sec"].split()[0] if a["sec"] else ""
            for n in new_items:
                if (not sym or sym in n["tickers"].split()) and (not a["text"] or a["text"].lower() in n["title"].lower()):
                    d = {"+": "UP", "-": "DOWN"}.get(n["direction"], "UNCLEAR")
                    hit = f"{n['tickers'] or '-'} | {n['title']} | {d} | {n['confidence']:.0%} | {n['source']} | {n['published']}"
                    break
        else:
            try:
                q = market.quote(market.resolve(a["sec"]))
            except (Unavailable, BadInput):
                continue
            v = q["px"] if a["kind"] == "PRICE" else q["pct"] * 100
            if v > a["level"] if a["op"] == "ABOVE" else v < a["level"]:
                hit = f"{a['sec']} {a['kind']} {v:,.4g} is {a['op'].lower()} {a['level']:g} ({q['prov']['status']}, {q['prov']['asof'][:16]})"
        if hit:
            db().execute("UPDATE alerts SET active=0,fired=?,detail=? WHERE id=?", (now_iso(), hit, a["id"]))
            out.append((a["user"], {"type": "alert", "text": hit}))
    return out


def tick() -> list:
    new = []
    if one("SELECT 1 FROM alerts WHERE active=1 AND kind='NEWS'"):
        new = news.poll(60)["new"]
    ev = check_alerts(new)
    for r in rows("SELECT DISTINCT user FROM orders WHERE status='WORKING'"):
        if trading.match(r["user"]):
            ev.append((r["user"], {"type": "alert", "text": "Paper order filled: see TRD"}))
    hook = core.secret("ALERT_WEBHOOK_URL")
    if hook.startswith("https://"):
        for u, m in ev:
            try:
                httpx.post(hook, json={"text": m["text"]}, timeout=8)
            except httpx.HTTPError as e:
                log.warning("webhook failed: %s", type(e).__name__)
    return ev


async def worker():
    every, saved = max(5, int(os.environ.get("IZZAT_ALERT_SECONDS") or 30)), time.time()
    while True:
        await asyncio.sleep(every)
        try:
            for u, m in await asyncio.to_thread(tick):
                await push(u, m)
            if time.time() - saved > 43200:
                saved = time.time()
                await asyncio.to_thread(core.backup)
        except Exception:
            log.exception("background cycle failed")


@asynccontextmanager
async def life(app):
    try:
        await asyncio.to_thread(market.ensure_master)
    except Unavailable as e:
        log.warning("security master not built: %s", e)
    t = asyncio.create_task(worker())
    yield
    t.cancel()


app = FastAPI(title="IZZAT TERMINAL", version=__version__, lifespan=life)
app.add_middleware(GZipMiddleware, minimum_size=2000)
_hits: dict[str, list[float]] = {}


def signed_in(token: str) -> str | None:
    if not one("SELECT 1 FROM users LIMIT 1"):
        return "local"
    r = one("SELECT user,expires FROM sessions WHERE token=?", hashlib.sha256(token.encode()).hexdigest()) if token else None
    return r["user"] if r and r["expires"] > time.time() else None


def host_ok(h: str) -> bool:
    return re.sub(r":\d+$", "", h or "") in HOSTS


@app.middleware("http")
async def guard(req: Request, nxt):
    if not host_ok(req.headers.get("host", "")):
        return JSONResponse({"error": "Host not allowed"}, 421)
    o = req.headers.get("origin")
    if req.method != "GET" and o and not host_ok(re.sub(r"^https?://", "", o)):
        return JSONResponse({"error": "Cross-site request refused"}, 403)
    if req.method == "POST" and not req.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"error": "JSON only"}, 415)
    if int(req.headers.get("content-length") or 0) > 20_000_000:
        return JSONResponse({"error": "Too large"}, 413)
    p = req.url.path
    k, t = req.client.host if req.client else "?", time.time()
    lim, bk = (10, "login") if p == "/api/login" else (1200, "all")
    h = _hits.setdefault(k + bk, [])
    h[:] = [x for x in h if x > t - 60]
    if len(h) >= lim:
        return JSONResponse({"error": "Too many requests: wait a minute"}, 429)
    h.append(t)
    req.state.user = signed_in(req.cookies.get("izs", ""))
    if p.startswith("/sheet/") and not req.state.user:
        key = req.query_params.get("key", "")
        r = one("SELECT user FROM kv WHERE k='sheetkey' AND v=?", '"' + hashlib.sha256(key.encode()).hexdigest() + '"') if key else None
        req.state.user = r["user"] if r else None
    if (p.startswith("/api/") and p not in ("/api/login", "/api/health") or p.startswith("/sheet/")) and not req.state.user:
        return JSONResponse({"error": "Sign in", "login": True}, 401)
    t0 = time.perf_counter()
    r = await nxt(req)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Server-Timing": f"app;dur={(time.perf_counter() - t0) * 1000:.0f}",
                      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:" if p.startswith("/api/report") else "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ws: wss:; frame-src https://www.tradingview-widget.com; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    if p.startswith("/api"):
        r.headers["Cache-Control"] = "no-store"
    return r


@app.exception_handler(Unavailable)
async def _u(req, e):
    return JSONResponse({"unavailable": {"reason": e.reason, "remedy": e.remedy, "kind": e.kind}}, 200 if req.url.path.startswith("/api/") else 503)


@app.exception_handler(BadInput)
async def _b(req, e):
    return JSONResponse({"error": str(e)}, 400)


@app.exception_handler(Exception)
async def _e(req, e):
    log.exception("unhandled on %s", req.url.path)
    return JSONResponse({"error": f"Internal error ({type(e).__name__}). It has been logged."}, 500)


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


@app.get("/api/me")
def me(req: Request):
    u = req.state.user
    return {"user": u, "auth": bool(one("SELECT 1 FROM users LIMIT 1")), "unread": one("SELECT COUNT(*) c FROM messages WHERE too=? AND read=0", u)["c"], "workspace": kv_get(u, "workspace"), "macros": kv_get(u, "macros", {}), "functions": {k: {"name": f.name, "sec": f.needs_sec} for k, f in FNS.items()}}


def _pw(pw: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=2 ** 26)


def _session(user: str) -> str:
    t = pysecrets.token_urlsafe(32)
    db().execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
    db().execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(t.encode()).hexdigest(), user, time.time() + 7 * 86400))
    return t


@app.post("/api/login")
def login(d: dict = Body(...)):
    r = one("SELECT * FROM users WHERE name=?", str(d.get("name", "")).lower())
    h = _pw(str(d.get("pw", ""))[:200], r["salt"] if r else b"0" * 16)
    if not r or not hmac.compare_digest(h, r["hash"]):
        return JSONResponse({"error": "Wrong user or password"}, 403)
    x = JSONResponse({"ok": True})
    x.set_cookie("izs", _session(r["name"]), httponly=True, samesite="strict", max_age=7 * 86400)
    return x


@app.post("/api/logout")
def logout(req: Request):
    db().execute("DELETE FROM sessions WHERE token=?", (hashlib.sha256(req.cookies.get("izs", "").encode()).hexdigest(),))
    x = JSONResponse({"ok": True})
    x.delete_cookie("izs")
    return x


@app.post("/api/command")
def command(req: Request, d: dict = Body(...)):
    t = str(d.get("text", ""))[:500]
    m = kv_get(req.state.user, "macros", {}).get(t.strip().upper())
    r = commands.parse(m or t, str(d.get("sec", "")))
    if FNS[r["fn"]].needs_sec and not r["sec"]:
        raise BadInput(f"{r['fn']} needs a security first, for example: BTC {r['fn']}")
    return r


@app.get("/api/suggest")
def suggest(q: str = ""):
    return commands.suggest(q[:80])


CALC = {"YAS", "CALL", "SWPM", "CDSW", "DDM", "LBO", "MA", "DCF", "FXFM"}


def run(fn, sec, params, user):
    if fn not in SCREENS:
        raise BadInput(f"Unknown function {fn}")
    s = market.resolve(sec) if sec else None
    if FNS[fn].needs_sec and not s:
        raise BadInput(f"{fn} needs a security")
    r = J(SCREENS[fn](s, Params(params), user))
    if fn in CALC and not params:       # nothing typed yet: do not present built-in defaults as the user's own figures
        for x in r["sources"]:
            if x["source"] == "Your inputs":
                x.update(source="Default inputs", status="SIMULATED", note="Placeholders until you enter your own")
    return r


@app.post("/api/screen")
def screen_(req: Request, d: dict = Body(...)):
    t = time.perf_counter()
    r = run(str(d.get("fn", "")).upper(), d.get("sec") or "", d.get("params") or {}, req.state.user)
    r["ms"] = round((time.perf_counter() - t) * 1000)
    return JSONResponse(r)


IND = {"SMA20": lambda a: [S.sma(a[:, 4], 20)], "SMA50": lambda a: [S.sma(a[:, 4], 50)], "SMA200": lambda a: [S.sma(a[:, 4], 200)], "EMA20": lambda a: [S.ema(a[:, 4], 20)], "BOLL": lambda a: list(S.boll(a[:, 4])), "VWAP": lambda a: [S.vwap(a[:, 2], a[:, 3], a[:, 4], a[:, 5], a[:, 0] // 86_400_000)],
       "RSI": lambda a: [S.rsi(a[:, 4])], "MACD": lambda a: list(S.macd(a[:, 4])), "ATR": lambda a: [S.atr(a[:, 2], a[:, 3], a[:, 4])], "STOCH": lambda a: list(S.stoch(a[:, 2], a[:, 3], a[:, 4])), "HV20": lambda a: [S.hv(a[:, 4], 20, S.ann_factor(a[:, 0]))]}


@app.get("/api/bars")
def bars(sec: str, iv: str = "1d", days: int = 730, ind: str = "", vs: str = "", agg: str = ""):
    s = market.resolve(sec)
    days = max(1, min(days, 30000))
    if iv != "1d":
        days = min(days, {"1m": 14, "5m": 60, "15m": 180, "1h": 730, "4h": 2000}.get(iv, 60))
    e = datetime.now(timezone.utc).date()
    warm = 300 if iv == "1d" and agg == "" else 0
    try:
        a, p = market.bars(s, iv, e - timedelta(days=days + warm))
    except Unavailable as x:
        tv = market.tv_symbol(s)
        if not tv:
            raise
        return {"unavailable": {"reason": x.reason, "remedy": x.remedy, "kind": x.kind}, "tv": tv}
    if agg in ("W", "M"):
        import numpy as np
        k = [(lambda d: (d.isocalendar()[:2] if agg == "W" else (d.year, d.month)))(datetime.fromtimestamp(t / 1000, timezone.utc)) for t in a[:, 0]]
        ix = [i for i in range(len(k)) if i == 0 or k[i] != k[i - 1]] + [len(k)]
        a = np.array([[a[i, 0], a[i, 1], a[i:j, 2].max(), a[i:j, 3].min(), a[j - 1, 4], a[i:j, 5].sum()] for i, j in zip(ix, ix[1:])])
    out = {}
    for n in filter(None, ind.split(",")):
        if n in IND and len(a) > 5:
            out[n] = IND[n](a)
    cut = int((a[:, 0] < (time.time() - (days + 1) * 86400) * 1000).sum()) if warm else 0
    r = {"id": s.id, "name": s.name, "ccy": s.ccy, "bars": a[cut:], "ind": {k: [x[cut:] for x in v] for k, v in out.items()}, "source": p.dict(), "vs": []}
    for v in list(filter(None, vs.split(",")))[:5]:
        x = market.resolve(v)
        b, q = market.bars(x, iv, e - timedelta(days=days))
        r["vs"].append({"id": x.id, "t": b[:, 0], "c": b[:, 4], "source": q.dict()})
    return JSONResponse(J(r))


# ------------------------------------------------------------------ actions
def need(d, k, n=200):
    v = str(d.get(k, "")).strip()
    if not v:
        raise BadInput(f"{k} is required")
    return v[:n]


def import_bars(sec_id, text):
    s = market.resolve(sec_id)
    rd = csvm.DictReader(io.StringIO(text.strip()))
    H = {(h or "").strip().lower(): h for h in rd.fieldnames or []}
    if not {"date", "close"} <= set(H):
        raise BadInput("Header must include at least date and close")
    out = []
    for i, r in enumerate(rd, 2):
        try:
            d = date.fromisoformat(r[H["date"]].strip()[:10])
            c = float(r[H["close"]].replace(",", ""))
            g = lambda k, z: float(r[H[k]].replace(",", "")) if k in H and r[H[k]].strip() else z
            o, h, l, v = g("open", c), g("high", c), g("low", c), g("volume", 0)
        except (ValueError, AttributeError, TypeError):
            raise BadInput(f"Line {i}: expected YYYY-MM-DD and numbers. Nothing was imported.")
        if not (0 < l <= min(o, c) + 1e-9 and h >= max(o, c) - 1e-9 and h < 1e12):
            raise BadInput(f"Line {i}: high and low do not contain open and close, or a price is not positive. Nothing was imported.")
        out.append((s.id, int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000), o, h, l, c, v, "csv"))
    con = db()
    con.execute("BEGIN")
    con.executemany("INSERT OR REPLACE INTO imported_bars VALUES(?,?,?,?,?,?,?,?)", out)
    con.execute("COMMIT")
    return len(out)


def act(name: str, d: dict, u: str):
    c = db()
    if name == "portfolio.create":
        try:
            c.execute("INSERT INTO portfolios(user,name,ccy) VALUES(?,?,'USD')", (u, need(d, "name", 40)))
        except core.sqlite3.IntegrityError:
            raise BadInput("That name is taken")
        return {"msg": "Created", "params": {"pf": d["name"].strip()}}
    if name == "trade.add":
        book.add_trade(u, d)
        return {"msg": "Added"}
    if name == "trade.import":
        return {"msg": f"{book.import_trades(u, need(d, 'pf'), str(d.get('csv', '')))} transactions imported"}
    if name == "trade.delete":
        c.execute("DELETE FROM trades WHERE id=? AND pf IN (SELECT id FROM portfolios WHERE user=?)", (d.get("id"), u))
        return {"msg": "Deleted"}
    if name == "order.submit":
        o = trading.submit(u, d)
        return {"msg": f"Order {o['id']}: {o['status']}" + (f", {o['reason']}" if o["reason"] else "")}
    if name == "order.cancel":
        trading.cancel(u, d.get("id"))
        return {"msg": "Cancelled"}
    if name == "order.kill":
        trading.kill(u, str(d.get("on")) == "1")
        return {"msg": "Kill switch " + ("ON: orders blocked" if str(d.get("on")) == "1" else "released")}
    if name in ("watch.add", "watch.remove"):
        L = kv_get(u, "watch") or [r["id"] for r in desk.watch(None, Params(), u)["blocks"][1]["rows"]]
        i = market.resolve(need(d, "sec")).id
        kv_set(u, "watch", [x for x in L if x != i] + ([i] if name == "watch.add" else []))
        return {"msg": "Updated"}
    if name == "alert.add":
        k = need(d, "kind")
        sec = market.resolve(d["sec"]).id if d.get("sec") else ""
        if k != "NEWS" and (not sec or d.get("level") in (None, "")):
            raise BadInput("Choose a security and a level")
        c.execute("INSERT INTO alerts(user,kind,sec,op,level,text,created) VALUES(?,?,?,?,?,?,?)", (u, k, sec, "BELOW" if d.get("op") == "BELOW" else "ABOVE", Params(d).n("level", 0), str(d.get("text", ""))[:80], now_iso()))
        return {"msg": "Alert created"}
    if name in ("alert.delete", "note.delete", "report.delete"):
        c.execute(f"DELETE FROM {name.split('.')[0]}s WHERE id=? AND user=?", (d.get("id"), u))
        return {"msg": "Deleted"}
    if name == "note.add":
        c.execute("INSERT INTO notes(user,ts,sec,title,body) VALUES(?,?,?,?,?)", (u, now_iso(), market.resolve(d["sec"]).id if d.get("sec") else "", need(d, "title"), str(d.get("body", ""))[:20000]))
        return {"msg": "Saved"}
    if name == "msg.send":
        to = need(d, "to")
        if to != u and not one("SELECT 1 FROM users WHERE name=?", to):
            raise BadInput("No such user")
        c.execute("INSERT INTO messages(ts,frm,too,body) VALUES(?,?,?,?)", (now_iso(), u, to, need(d, "body", 4000)))
        return {"msg": "Sent"}
    if name == "bars.import":
        return {"msg": f"{import_bars(need(d, 'sec'), str(d.get('csv', '')))} bars imported"}
    if name == "bars.delete":
        c.execute("DELETE FROM imported_bars WHERE sec=?", (d.get("sec"),))
        return {"msg": "Deleted"}
    if name == "secret.set":
        role = one("SELECT role FROM users WHERE name=?", u)
        if role and role["role"] != "admin":
            raise BadInput("Only the administrator can change keys")
        core.set_secret(need(d, "k"), str(d.get("v", "")).strip())
        audit(u, "SETTING", {"name": d["k"], "action": "set" if d.get("v") else "removed"})
        return {"msg": "Saved"}
    if name == "user.create":
        n, pw, first = need(d, "name", 24).lower(), str(d.get("pw", "")), not one("SELECT 1 FROM users LIMIT 1")
        if not first and one("SELECT role FROM users WHERE name=?", u)["role"] != "admin":
            raise BadInput("Only the administrator can add users")
        if not re.fullmatch(r"[a-z0-9_.-]{2,24}", n) or n == "local" or not 10 <= len(pw) <= 200:
            raise BadInput("User: 2 to 24 letters or digits. Password: at least 10 characters")
        if one("SELECT 1 FROM users WHERE name=?", n):
            raise BadInput("That user exists")
        salt = os.urandom(16)
        c.execute("INSERT INTO users VALUES(?,?,?,?,?)", (n, salt, _pw(pw, salt), "admin" if first else "user", now_iso()))
        if first:       # hand the single-user data to the new administrator
            for t in ("kv", "portfolios", "orders", "alerts", "notes", "reports", "experiments", "models"):
                c.execute(f"UPDATE {t} SET user=? WHERE user='local'", (n,))
        audit(n, "USER_CREATED", {"by": u})
        return {"msg": f"{n} created" + (". Sign in to continue" if first else ""), "reload": first}
    if name == "macro.set":
        m = kv_get(u, "macros", {})
        k = need(d, "name", 16).upper()
        if k in FNS:
            raise BadInput(f"{k} is a function code")
        if d.get("cmd"):
            m[k] = str(d["cmd"])[:200]
        else:
            m.pop(k, None)
        kv_set(u, "macros", m)
        return {"msg": f"{k} saved"}
    if name == "screen.save":
        m = kv_get(u, "screens", {})
        screener.compile_expr(need(d, "q", 1000))
        m[need(d, "name", 40)] = [d["q"], str(d.get("sort") or "roe")]
        kv_set(u, "screens", m)
        return {"msg": "Screen saved: choose it under Load"}
    if name == "report.create":
        i = desk.write_report(u, need(d, "sec"), need(d, "kind"), str(d.get("thesis", ""))[:20000])
        return {"msg": "Report written", "open": f"/api/report/{i}"}
    if name == "sheet.key":
        k = pysecrets.token_urlsafe(24)
        kv_set(u, "sheetkey", hashlib.sha256(k.encode()).hexdigest())
        return {"msg": f"Key (shown once): {k}", "sticky": True}
    raise BadInput(f"Unknown action {name}")


@app.post("/api/action/{name}")
def action(name: str, req: Request, d: dict = Body(...)):
    return act(name, d, req.state.user)


@app.post("/api/workspace")
def workspace(req: Request, d: dict = Body(...)):
    kv_set(req.state.user, "workspace", d)
    return {"ok": True}


@app.get("/api/report/{i}")
def report(i: int, req: Request):
    r = one("SELECT html FROM reports WHERE id=? AND user=?", i, req.state.user)
    return HTMLResponse(r["html"]) if r else JSONResponse({"error": "Not found"}, 404)


# ------------------------------------------------------------------ export and spreadsheet functions
def safe(v):
    """Neutralise spreadsheet formula injection in text cells."""
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" and not re.fullmatch(r"[+-]?[\d.,]+%?", v) else v


@app.post("/api/export")
def export(req: Request, d: dict = Body(...)):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    r = run(str(d["fn"]).upper(), d.get("sec") or "", d.get("params") or {}, req.state.user)
    wb = Workbook()
    wb.remove(wb.active)
    F = {"n0": "#,##0", "n2": "#,##0.00", "n4": "#,##0.0000", "n6": "0.000000", "pct": "0.00%", "pct1": "0.0%", "pct4": "0.0000%", "big": "#,##0"}
    for b in r["blocks"]:
        if b["type"] not in ("table", "kv", "heat", "chart"):
            continue
        t = re.sub(r"[\[\]:*?/\\]", " ", b["title"] or b["type"])[:26].strip() or b["type"]
        n, k = t, 2
        while n in wb.sheetnames:
            n, k = f"{t} {k}", k + 1
        w = wb.create_sheet(n)
        if b["type"] == "table":
            w.append([c["t"] for c in b["cols"]])
            for x in b["rows"]:
                w.append([safe(x.get(c["k"])) if not isinstance(x.get(c["k"]), (dict, list)) else "" for c in b["cols"]])
                for i, c in enumerate(b["cols"], 1):
                    w.cell(w.max_row, i).number_format = F.get(x.get("_f", "") if c["f"] == "row" else c["f"], "General")
        elif b["type"] == "kv":
            for x in b["rows"]:
                w.append([x[0], safe(x[1])])
                w.cell(w.max_row, 2).number_format = F.get(x[2], "General")
        elif b["type"] == "heat":
            w.append([""] + b["cols"])
            for x, v in zip(b["rows"], b["vals"]):
                w.append([x] + v)
        else:
            w.append(["Series", "X", "Y"])
            for s_ in b["series"]:
                for q in s_["data"]:
                    w.append([s_["name"], datetime.fromtimestamp(q[0] / 1000, timezone.utc).replace(tzinfo=None) if b["x"] == "time" else safe(q[0]), q[1]])
        for c in w[1]:
            c.font = Font(bold=True)
        for i in range(1, min(w.max_column, 30) + 1):
            w.column_dimensions[get_column_letter(i)].width = 18
        w.freeze_panes = "B2"
    w = wb.create_sheet("Sources")
    w.append(["Source", "Status", "As of", "Ingested", "Link", "Note"])
    for x in r["sources"]:
        w.append([safe(x[k]) for k in ("source", "status", "asof", "ingested", "url", "note")])
    for x in r["warnings"]:
        w.append(["NOTE", safe(x)])
    f = io.BytesIO()
    wb.save(f)
    return Response(f.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f'attachment; filename="IZZAT_{d["fn"]}_{date.today()}.xlsx"'})


def _csv(head, data):
    f = io.StringIO()
    w = csvm.writer(f)
    w.writerow(head)
    w.writerows([[safe(x) for x in r] for r in data])
    return PlainTextResponse(f.getvalue(), media_type="text/csv")


@app.get("/sheet/{fn}")
def sheet(fn: str, req: Request, sec: str = "", field: str = "", series: str = "", pf: str = "", meta: int = 0):
    M = lambda p: _csv(["source", "status", "asof", "note"], [[p[k] for k in ("source", "status", "asof", "note")]])
    frm = req.query_params.get("from")
    if fn == "IZZAT_PRICE":
        q = market.quote(market.resolve(sec))
        return M(q["prov"]) if meta else PlainTextResponse(repr(float(q["px"])))
    if fn == "IZZAT_HISTORY":
        a, p = market.bars(market.resolve(sec), "1d", Params({"d": frm or ""}).d("d", date.today() - timedelta(days=365)))
        return M(p.dict()) if meta else _csv(["date", "open", "high", "low", "close", "volume"], [[datetime.fromtimestamp(r[0] / 1000, timezone.utc).date(), *map(float, r[1:])] for r in a])
    if fn == "IZZAT_FUNDAMENTAL":
        r = screener.lookup(market.resolve(sec).sym)
        if not r:
            raise Unavailable("Not in the fundamentals set")
        if field and field not in r[0]:
            raise BadInput(f"Unknown field. Use one of: {', '.join(screener.FIELDS)}")
        return M(r[1].dict()) if meta else PlainTextResponse(str(r[0][field] if r[0][field] is not None else "")) if field else _csv(["field", "value"], r[0].items())
    if fn == "IZZAT_ECONOMIC":
        if not re.fullmatch(r"[A-Z0-9_]{1,40}", series):
            raise BadInput("series must be a FRED identifier")
        x, p = macro.fred(series)
        return M(p.dict()) if meta else _csv(["date", "value"], x)
    if fn == "IZZAT_PORTFOLIO":
        b = J(book.port(None, Params(pf=pf), req.state.user))["blocks"][2]
        return _csv([c["t"] for c in b["cols"]], [[r.get(c["k"]) for c in b["cols"]] for r in b["rows"]])
    raise BadInput("Functions: IZZAT_PRICE, IZZAT_HISTORY, IZZAT_FUNDAMENTAL, IZZAT_ECONOMIC, IZZAT_PORTFOLIO")


@app.websocket("/ws")
async def ws(w: WebSocket):
    o = w.headers.get("origin", "")
    u = signed_in(w.cookies.get("izs", ""))
    if not host_ok(w.headers.get("host", "")) or (o and not host_ok(re.sub(r"^https?://", "", o))) or not u:
        await w.close(4403)
        return
    await w.accept()
    clients[w] = u
    subs: list[str] = []
    async def rx():
        nonlocal subs
        while True:
            m = await w.receive_json()
            subs = [str(x) for x in m.get("sub", [])][:40]
    r = asyncio.create_task(rx())
    try:
        while not r.done():
            for i in list(subs):
                try:
                    q = await asyncio.to_thread(lambda: market.quote(market.resolve(i)))
                    await w.send_json(J({"type": "quote", **q}))
                except (Unavailable, BadInput):
                    pass
            await asyncio.wait([r], timeout=10)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        r.cancel()
        clients.pop(w, None)


DIST = core.ROOT / "frontend" / "dist"


@app.get("/{path:path}")
def static(path: str):
    f = (DIST / path).resolve()
    if path and f.is_file() and f.is_relative_to(DIST.resolve()):
        return FileResponse(f)
    if (DIST / "index.html").exists():
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
    return PlainTextResponse("Interface not built. Run: cd frontend && npm install && npm run build", 503)
