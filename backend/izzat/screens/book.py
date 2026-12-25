"""Portfolio, risk, optimisation, laboratory and paper trading screens."""
from __future__ import annotations

import bisect
import csv
import io
import json
import math
from datetime import date, datetime, timedelta, timezone

import numpy as np

from .. import trading as TR
from ..analytics import backtest as bt, risk as RK, series as S
from ..core import BadInput, Unavailable, audit, audit_verify, db, now_iso, one, rows
from ..providers import market
from .equity import soft, today
from .markets import basket
from .ui import *


def pfs(u):
    return rows("SELECT * FROM portfolios WHERE user=? ORDER BY id", u)


def pick(p, u):
    L = pfs(u)
    if not L:
        raise Unavailable("No portfolio yet", "Open PRTU to create one and enter trades.", "empty")
    return next((x for x in L if x["name"] == p.s("pf")), L[0]), [x["name"] for x in L]


def add_trade(u, d):
    pf = one("SELECT * FROM portfolios WHERE user=? AND name=?", u, d.get("pf"))
    if not pf:
        raise BadInput("Choose a portfolio first")
    k = str(d.get("kind", "")).upper()
    if k not in ("BUY", "SELL", "DIVIDEND", "DEPOSIT", "WITHDRAW"):
        raise BadInput("Type must be BUY, SELL, DIVIDEND, DEPOSIT or WITHDRAW")
    x = Params(d)
    q, fee, dt = x.n("qty", 0, 0, 1e15), x.n("fee", 0, 0, 1e12), x.d("d", today())
    if q <= 0:
        raise BadInput("Quantity or amount must be positive")
    if dt > today():
        raise BadInput("Trade date is in the future")
    sec, px, ccy = "", 1.0, "USD"
    if k not in ("DEPOSIT", "WITHDRAW"):
        s = market.resolve(d.get("sec", ""))
        sec, px, ccy = s.id, x.n("px", 0, 0, 1e12), s.ccy if s.ccy != "USDT" else "USD"
        if px <= 0:
            raise BadInput("Price must be positive")
    db().execute("INSERT INTO trades(pf,d,kind,sec,qty,px,fee,ccy,note) VALUES(?,?,?,?,?,?,?,?,?)", (pf["id"], str(dt), k, sec, q, px, fee, ccy, str(d.get("note", ""))[:200]))


def import_trades(u, pf, text_):
    n, con = 0, db()
    rd = csv.DictReader(io.StringIO(text_.strip()))
    need = {"date", "type", "quantity"}
    if not rd.fieldnames or not need <= {f.strip().lower() for f in rd.fieldnames}:
        raise BadInput("Header must include date,type,security,quantity,price,fee")
    con.execute("BEGIN")
    try:
        for i, r in enumerate(rd, 2):
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if not isinstance(v, list)}
            try:
                add_trade(u, {"pf": pf, "d": r.get("date"), "kind": r.get("type"), "sec": r.get("security", ""), "qty": r.get("quantity"), "px": r.get("price"), "fee": r.get("fee")})
            except BadInput as e:
                raise BadInput(f"Line {i}: {e}. Nothing was imported.")
            n += 1
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return n


@screen("PRTU")
def prtu(s, p, u):
    L = pfs(u)
    b = [form("n", "New portfolio", [field("name", "Name", "", w=20)], "portfolio.create", "Create")]
    if L:
        pf, names = pick(p, u)
        t = rows("SELECT * FROM trades WHERE pf=? ORDER BY d DESC,id DESC", pf["id"])
        for r in t:
            r["_act"] = {"post": "trade.delete", "body": {"id": r["id"]}, "label": "Delete"}
        b += [form("p", "Portfolio", [field("pf", "Show", pf["name"], "select", names, 20)]), form("t", "Add transaction", [field("pf", "", pf["name"], "hidden"), field("kind", "Type", "BUY", "select", ["BUY", "SELL", "DIVIDEND", "DEPOSIT", "WITHDRAW"]), field("sec", "Security", s.id if s else "", w=18), field("qty", "Quantity / amount", w=10), field("px", "Price", w=10), field("fee", "Fee", "0", w=6), field("d", "Date", today(), w=11)], "trade.add", "Add"),
              form("i", "Import CSV: date,type,security,quantity,price,fee", [field("pf", "", pf["name"], "hidden"), field("csv", "", "", "area")], "trade.import", "Import"),
              table("l", f"{pf['name']}: {len(t)} transactions", [col("d", "Date", "s", 11), col("kind", "Type", "s", 10), col("sec", "Security", "s"), col("qty", "Quantity", "n4"), col("px", "Price", "n4"), col("fee", "Fee"), col("ccy", "Ccy", "s", 5), col("note", "Note", "s")], t)]
    return doc('"n p" auto "t t" auto "l i" 1fr / 1.6fr 1fr', b, [USERP], [] if L else ["Create a portfolio to begin."])


def history(pf):
    """Daily equity in USD from transactions and stored prices. Securities without a price are held at cost and reported."""
    T = rows("SELECT * FROM trades WHERE pf=? ORDER BY d,id", pf["id"])
    if not T:
        raise Unavailable("This portfolio has no transactions", "Add some in PRTU.", "empty")
    d0 = date.fromisoformat(T[0]["d"])
    fxr = {}
    for t in T:
        fxr.setdefault(t["ccy"], None)
        t["px"], t["fee"] = t["px"] * market.fx_to_usd(t["ccy"], t["d"]), t["fee"] * market.fx_to_usd(t["ccy"], t["d"])
    secs = sorted({t["sec"] for t in T if t["sec"]})
    P, prov, bad = {}, {}, {}
    for i in secs:
        x = market.resolve(i)
        try:
            a, pr = market.bars(x, "1d", min(d0, today() - timedelta(days=760)) - timedelta(days=10))
            P[i] = ([day(z) for z in a[:, 0]], a[:, 4], x)
            prov[i] = pr
        except Unavailable as e:
            bad[i] = e.reason
    end = max([v[0][-1] for v in P.values()], default=str(today()))
    end = max(end, T[-1]["d"])
    ds = [str(d0 + timedelta(days=k)) for k in range((date.fromisoformat(end) - d0).days + 1)]
    crypto = any(market.resolve(i).cls == "CRYPTO" for i in secs)
    ds = [d for d in ds if crypto or date.fromisoformat(d).weekday() < 5 or d in {t["d"] for t in T}]
    pxs = {}
    for i, (dd, c, x) in P.items():
        ccy = x.ccy
        f = [market.fx_to_usd(ccy, d) for d in ds] if ccy not in ("USD", "USDT") else None
        ix = [bisect.bisect_right(dd, d) - 1 for d in ds]
        pxs[i] = np.array([c[k] if k >= 0 else np.nan for k in ix]) * (np.array(f) if f else 1)
    V, F, q, cash, j, cost = [], [], {}, 0.0, 0, {}
    for k, d in enumerate(ds):
        fl = 0.0
        while j < len(T) and T[j]["d"] <= d:
            t = T[j]
            if t["kind"] in ("DEPOSIT", "WITHDRAW"):
                a = t["qty"] * (1 if t["kind"] == "DEPOSIT" else -1)
                cash += a
                fl += a
            elif t["kind"] == "DIVIDEND":
                cash += t["qty"] * t["px"]
            else:
                sg = 1 if t["kind"] == "BUY" else -1
                q[t["sec"]] = q.get(t["sec"], 0) + sg * t["qty"]
                cost[t["sec"]] = t["px"]
                cash -= sg * t["qty"] * t["px"] + t["fee"]
            j += 1
        V.append(cash + sum(n * (pxs[i][k] if i in pxs and not np.isnan(pxs[i][k]) else cost[i]) for i, n in q.items() if n))
        F.append(fl)
    V, F = np.array(V), np.array(F)
    base = V[:-1] + F[1:]           # external flows are treated as arriving at the start of the day
    r = np.where(np.abs(base) > 1e-9, V[1:] / np.where(np.abs(base) > 1e-9, base, 1) - 1, 0)
    if abs(F[0]) > 1e-9:
        r = np.insert(r, 0, V[0] / F[0] - 1)
    else:
        r = np.insert(r, 0, 0.0)
    return T, ds, V, F, r, pxs, prov, bad, crypto


def state(p, u):
    pf, names = pick(p, u)
    T, ds, V, F, r, pxs, prov, bad, crypto = history(pf)
    pos, cash, ext = RK.positions(T)
    H = []
    for i, x in pos.items():
        s = market.resolve(i)
        px = float(pxs[i][-1]) if i in pxs else None
        prev = float(pxs[i][-2]) if i in pxs and len(pxs[i]) > 1 else px
        avg = x["cost"] / x["qty"] if x["qty"] else None
        mv = x["qty"] * (px if px is not None else avg or 0)
        H.append({"id": i, "n": s.name, "cls": s.cls, "sector": s.sector or s.cls.title(), "ccy": s.ccy, "qty": x["qty"], "avg": avg, "px": px, "mv": mv, "un": mv - x["cost"] if x["qty"] else 0, "unp": (mv - x["cost"]) / abs(x["cost"]) if x["cost"] else None, "re": x["realized"], "inc": x["income"], "day": x["qty"] * (px - prev) if px is not None and prev else 0})
    nav = cash + sum(h["mv"] for h in H)
    for h in H:
        h["w"] = h["mv"] / nav if nav else None
    H.sort(key=lambda h: -abs(h["mv"]))
    return pf, names, T, ds, V, F, r, pxs, prov, bad, crypto, H, cash, ext, nav


def live_matrix(H, pxs, n=504):
    """Historical daily returns of current open holdings, on days when all of them have prices."""
    ids = [h["id"] for h in H if abs(h["qty"]) > 0 and h["id"] in pxs]
    cols, prov = [], []
    for i in ids:
        a, _ = market.bars(market.resolve(i), "1d", today() - timedelta(days=int(n * 1.6)))
        x = market.resolve(i)
        cols.append({day(t): c * market.fx_to_usd(x.ccy, day(t)) for t, c in zip(a[:, 0], a[:, 4])})
    if not cols:
        return ids, None, []
    d = sorted(set.intersection(*(set(c) for c in cols)))[-n:]
    if len(d) < 30:
        return ids, None, d
    X = np.array([[c[k] for c in cols] for k in d])
    return ids, X[1:] / X[:-1] - 1, d[1:]


@screen("PORT")
def port(s, p, u):
    pf, names, T, ds, V, F, r, pxs, prov, bad, crypto, H, cash, ext, nav = state(p, u)
    tab, af = p.s("tab", "HOLDINGS"), 365.25 if crypto else 252
    rf = p.n("rf", 4, -5, 50) / 100
    m = S.perf(r, af, rf)
    fl = [(date.fromisoformat(d), -f) for d, f in zip(ds, F) if f] + [(date.fromisoformat(ds[-1]), nav)]
    irr = RK.xirr(fl)
    w = [f"{i} has no price source and is carried at cost" for i in bad]
    if ext <= 0:
        w.append("No deposit is recorded, so returns on capital cannot be measured. Add a DEPOSIT in PRTU.")
    b = [form("f", "", [field("tab", "View", tab, "tabs", ["HOLDINGS", "PERFORMANCE", "RISK", "EXPOSURE"]), field("pf", "Portfolio", pf["name"], "select", names, 16), field("bench", "Benchmark", p.s("bench", "BTCUSDT CRYPTO" if crypto else "SP500 INDEX"), w=16), field("rf", "Risk-free %", rf * 100, w=5)])]
    pv = list(prov.values()) + [USERP, MODEL]
    warn_rf = "Risk-free rate is your input."
    if tab == "HOLDINGS":
        k = [("Net asset value", nav, "n2"), ("Cash", cash, "n2"), ("Day P&L", sum(h["day"] for h in H), "n2", "t"), ("Unrealised", sum(h["un"] for h in H), "n2", "t"), ("Realised, net of fees", sum(h["re"] for h in H), "n2", "t"), ("Income", sum(h["inc"] for h in H), "n2", "t"), ("Net deposits", ext, "n2"), ("Total P&L", nav - ext, "n2", "t"), ("Gross exposure", sum(abs(h["mv"]) for h in H) / nav if nav else None, "pct1")]
        b += [kv("k", pf["name"] + ", USD", k, 3), table("t", "Positions", [col("id", "Security", "s", 20, cmd="{id} GP"), col("qty", "Quantity", "n4"), col("avg", "Average cost"), col("px", "Last"), col("mv", "Market value"), col("w", "Weight", "pct1"), col("day", "Day P&L", "n2", tone=True), col("un", "Unrealised", "n2", tone=True), col("unp", "%", "pct1", tone=True), col("re", "Realised", "n2", tone=True), col("inc", "Income")], H),
              chart("c", "Net asset value", [ser("NAV", pts([ms(d) for d in ds], V)), ser("Net deposits", pts([ms(d) for d in ds], np.cumsum(F)), "c")])]
        return doc('"f" auto "k" auto "t" 1fr "c" 1fr / 1fr', b, pv, w)
    if tab == "PERFORMANCE":
        eq = np.cumprod(1 + r)
        sr, extra = [ser("Portfolio", pts([ms(d) for d in ds], eq - 1))], []
        q = soft(lambda: market.bars(market.resolve(p.s("bench", "BTCUSDT CRYPTO" if crypto else "SP500 INDEX")), "1d", date.fromisoformat(ds[0]) - timedelta(days=10)), w)
        if q:
            bd = [day(t) for t in q[0][:, 0]]
            ix = [bisect.bisect_right(bd, d) - 1 for d in ds]
            if min(ix) >= 0:
                bc = q[0][ix, 4]
                br = np.insert(bc[1:] / bc[:-1] - 1, 0, 0)
                sr.append(ser("Benchmark", pts([ms(d) for d in ds], np.cumprod(1 + br) - 1), "b"))
                if len(r) > 20 and br.std() > 0:
                    o, act = S.ols(br - rf / af, r - rf / af), r - br
                    te = act.std(ddof=1) * math.sqrt(af)
                    extra = [("Beta", o["b"], "n4"), ("Alpha, annual", o["a"] * af, "pct", "t"), ("Tracking error", te, "pct1"), ("Information ratio", act.mean() * af / te if te else None, "n2", "t"), ("Correlation", float(np.corrcoef(r, br)[0, 1]), "n2")]
                pv.append(q[1])
        mo = {}
        for d, x in zip(ds, r):
            mo[d[:7]] = mo.get(d[:7], 1) * (1 + x)
        attr = [{"id": h["id"], "pl": h["un"] + h["re"] + h["inc"], "c": (h["un"] + h["re"] + h["inc"]) / ext if ext > 0 else None} for h in H]
        b += [chart("c", "Time-weighted return", sr, f="pct1", zero=True), kv("k", "Statistics", [("Time-weighted return", m.get("total"), "pct", "t"), ("Annualised", m.get("cagr") if len(r) > af / 2 else None, "pct", "t"), ("Money-weighted, annual", irr, "pct", "t"), ("Volatility", m.get("vol"), "pct1"), ("Sharpe", m.get("sharpe"), "n2"), ("Sortino", m.get("sortino"), "n2"), ("Calmar", m.get("calmar"), "n2"), ("Maximum drawdown", m.get("mdd"), "pct1", "t"), ("Best day", m.get("best"), "pct", "t"), ("Worst day", m.get("worst"), "pct", "t"), ("Winning days", m.get("hit"), "pct1")] + extra),
              table("a", "Contribution to P&L", [col("id", "Security", "s"), col("pl", "P&L", "n2", tone=True), col("c", "Of deposits", "pct", tone=True)], sorted(attr, key=lambda x: -x["pl"])), chart("d", "Monthly return", [ser("Month", [[k, v - 1] for k, v in list(mo.items())[-36:]])], kind="bar", x="cat", f="pct1", zero=True), chart("e", "Drawdown", [ser("Drawdown", pts([ms(d) for d in ds], S.drawdown(eq)), "dn")], f="pct1")]
        return doc('"f f" auto "c k" 1.4fr "d a" 1fr "e a" .8fr / 1.8fr 1fr', b, pv, w + [warn_rf, "Annualised return is left blank under six months of history." if len(r) <= af / 2 else ""])
    if tab == "RISK":
        ids, R, d = live_matrix(H, pxs)
        if R is None:
            raise Unavailable("Fewer than 30 common price dates for current holdings", kind="missing")
        wt = np.array([next(h["mv"] for h in H if h["id"] == i) for i in ids]) / nav
        pr_, lv = R @ wt, p.n("lvl", 95, 80, 99.9) / 100
        v = RK.var_table(pr_, nav, lv)
        cov = np.cov(R.T).reshape(len(ids), len(ids)) * af
        sg, rc = RK.risk_contrib(wt, cov)
        rng = np.random.default_rng(3)
        sim = np.exp(np.log1p(np.maximum(pr_, -.99))[rng.integers(0, len(pr_), (4000, 21))].sum(axis=1)) - 1
        h, e = np.histogram(pr_, 50)
        rcx = [{"id": i, "w": a, "vol": math.sqrt(cov[k, k]), "rc": c, "pc": c / sg} for k, (i, a, c) in enumerate(zip(ids, wt, rc))]
        b += [kv("k", f"One-day loss at {lv:.1%}, {len(pr_)} days", [("Historical VaR", v["hist"], "n0"), ("Normal VaR", v["param"], "n0"), ("Cornish-Fisher VaR", v["cf"], "n0"), ("Expected shortfall", v["cvar"], "n0"), ("As share of NAV", v["hist"] / nav, "pct"), ("Volatility, annual", sg, "pct1"), ("21-day simulated loss", -np.quantile(sim, 1 - lv) * nav, "n0")]),
              table("t", "Risk contribution", [col("id", "Security", "s"), col("w", "Weight", "pct1"), col("vol", "Volatility", "pct1"), col("rc", "Contribution", "pct1"), col("pc", "Share of risk", "pct1")], sorted(rcx, key=lambda x: -x["pc"])), chart("c", "Daily returns of today's holdings", [ser("Days", [[(x + y) / 2, int(n)] for x, y, n in zip(e, e[1:], h)])], kind="bar", x="num", f="n0", xf="pct1", vline=-v["hist"] / nav),
              heat("h", "Correlation", [i.split()[0] for i in ids], [i.split()[0] for i in ids], np.corrcoef(R.T).reshape(len(ids), len(ids)), "n2", 1)]
        return doc('"f f" auto "k t" auto "c h" 1fr / 1fr 1.3fr', b, pv, w + ["Uses today's weights on past returns; past co-movement may not hold."])
    gr = lambda k: sorted(({"k": a, "v": sum(h["mv"] for h in H if h[k] == a), "w": sum(h["mv"] for h in H if h[k] == a) / nav} for a in {h[k] for h in H}), key=lambda x: -abs(x["v"]))
    hh = sum((h["w"] or 0) ** 2 for h in H)
    cs = lambda t: [col("k", t, "s"), col("v", "Value"), col("w", "Weight", "pct1")]
    b += [table("a", "Asset class", cs("Class"), gr("cls") + [{"k": "CASH", "v": cash, "w": cash / nav}]), table("b", "Sector", cs("Sector"), gr("sector")), table("c", "Currency", cs("Currency"), gr("ccy")), kv("d", "Concentration", [("Largest position", max((abs(h["w"]) for h in H), default=0), "pct1"), ("Top five", sum(sorted((abs(h["w"]) for h in H), reverse=True)[:5]), "pct1"), ("Effective number of positions", 1 / hh if hh else None, "n2")])]
    return doc('"f f" auto "a b" 1fr "c d" 1fr / 1fr 1fr', b, pv, w)


WINDOWS = {"Covid crash": ("2020-02-19", "2020-03-23"), "2022 rate shock": ("2022-01-03", "2022-10-12"), "FTX collapse": ("2022-11-05", "2022-11-21"), "May 2021 crypto fall": ("2021-05-08", "2021-05-23"), "Aug 2024 carry unwind": ("2024-07-31", "2024-08-05")}


@screen("MARS")
def mars(s, p, u):
    pf, names, *_, prov, bad, crypto, H, cash, ext, nav = state(p, u)
    H = [h for h in H if h["qty"]]
    sh = {c: p.n("s_" + c, d, -100, 500) for c, d in (("EQUITY", -20), ("CRYPTO", -40), ("CURNCY", -5), ("COMDTY", -15), ("INDEX", -20), ("GOVT", -3)) if any(h["cls"] == c for h in H)}
    rs = [{"id": h["id"], "mv": h["mv"], "sh": sh.get(h["cls"], 0) / 100, "pl": h["mv"] * sh.get(h["cls"], 0) / 100} for h in H]
    hist = []
    for n, (a, b) in WINDOWS.items():
        pl, miss = 0.0, []
        for h in H:
            try:
                x, _ = market.bars(market.resolve(h["id"]), "1d", date.fromisoformat(a) - timedelta(days=7), date.fromisoformat(b))
                dd = [day(t) for t in x[:, 0]]
                i = bisect.bisect_right(dd, a) - 1
                if i < 0:
                    raise Unavailable("starts later")
                pl += h["mv"] * (x[-1, 4] / x[i, 4] - 1)
            except Unavailable:
                miss.append(h["id"].split()[0])
        cov = 1 - sum(abs(h["mv"]) for h in H if h["id"].split()[0] in miss) / max(sum(abs(h["mv"]) for h in H), 1e-9)
        hist.append({"n": n, "a": a, "b": b, "pl": pl if cov else None, "r": pl / nav if cov else None, "cov": cov, "m": ", ".join(miss)})
    tot = sum(r["pl"] for r in rs)
    return doc('"f f" auto "t h" 1fr "c c" 200px / 1fr 1.4fr', [form("f", "Shock by asset class, %", [field("pf", "Portfolio", pf["name"], "select", names, 16)] + [field("s_" + c, c.title(), v, w=6) for c, v in sh.items()]), table("t", f"Your shock: {tot:+,.0f} ({tot / nav:+.1%} of NAV)", [col("id", "Security", "s"), col("mv", "Value", "n0"), col("sh", "Shock", "pct1", tone=True), col("pl", "P&L", "n0", tone=True)], rs),
        table("h", "Replay of past windows on today's holdings", [col("n", "Window", "s"), col("a", "From", "s", 11), col("b", "To", "s", 11), col("pl", "P&L", "n0", tone=True), col("r", "Of NAV", "pct1", tone=True), col("cov", "Covered", "pct1"), col("m", "No data then", "s")], hist), chart("c", "Loss by scenario, share of NAV", [ser("P&L", [["Your shock", tot / nav]] + [[x["n"], x["r"]] for x in hist if x["r"] is not None])], kind="bar", x="cat", f="pct1", zero=True)], list(prov.values()) + [USERP, MODEL], ["Holdings without prices in a window are left out, and coverage shows how much was included."])


@screen("OPTM")
def optm(s, p, u):
    ids = basket(p, None, "BTCUSDT CRYPTO, ETHUSDT CRYPTO, BRENT COMDTY, EURUSD CURNCY, JPYUSD CURNCY, CHFUSD CURNCY")
    n, hi, rf = p.i("days", 1095, 90, 9000), p.n("hi", 60, 1, 100) / 100, p.n("rf", 4) / 100
    d, X, pr = market.aligned(ids, n)
    R = X[1:] / X[:-1] - 1
    af = S.ann_factor(np.array([ms(x) for x in d]))
    mu, cov = R.mean(axis=0) * af, np.cov(R.T) * af
    sh = p.n("shrink", 50, 0, 100) / 100
    mu2 = (1 - sh) * mu + sh * mu.mean()
    W = {k: RK.optimise(mu2, cov, k, 0, hi, rf) for k in ("MIN VARIANCE", "MAX SHARPE", "RISK PARITY")}
    W["EQUAL WEIGHT"] = np.full(len(ids), 1 / len(ids))
    fr = RK.frontier(mu2, cov, 0, hi)
    st = [{"k": k, "r": w @ mu2, "v": math.sqrt(w @ cov @ w), "s": (w @ mu2 - rf) / math.sqrt(w @ cov @ w), "h": S.perf(R @ w, af)["mdd"]} for k, w in W.items()]
    return doc('"f f" auto "c s" 1fr "c w" 1fr / 1.2fr 1fr', [form("f", "", [field("secs", "Securities", ", ".join(ids), w=70), field("days", "Days", n, w=6), field("hi", "Max weight %", hi * 100, w=5), field("rf", "Risk-free %", rf * 100, w=5), field("shrink", "Shrink returns to mean %", sh * 100, w=5)]),
        chart("c", "Efficient frontier", [ser("Frontier", fr, "c", line=True), ser("Portfolios", [[x["v"], x["r"], x["k"]] for x in st], "a"), ser("Assets", [[math.sqrt(cov[i, i]), mu2[i], k.split()[0]] for i, k in enumerate(ids)], "b")], kind="scatter", x="num", f="pct1", xf="pct1"), table("s", "Portfolios", [col("k", "Method", "s"), col("r", "Return", "pct1"), col("v", "Volatility", "pct1"), col("s", "Sharpe"), col("h", "Max drawdown", "pct1", tone=True)], st),
        table("w", "Weights", [col("id", "Security", "s")] + [col(k, k.title(), "pct1") for k in W], [{"id": i, **{k: float(w[j]) for k, w in W.items()}} for j, i in enumerate(ids)])], pr + [MODEL], ["Expected returns are historical averages, which are poor forecasts. Shrinkage pulls them toward the group mean; drawdowns are in-sample."])


# ------------------------------------------------------------------ laboratory
def _sess(ts, s, iv):
    if iv == "1d":
        return np.arange(len(ts)), ts
    if s.cls == "EQUITY":
        from zoneinfo import ZoneInfo
        z = ZoneInfo("America/New_York")
        D = [datetime.fromtimestamp(t / 1000, z) for t in ts]
        keep = np.array([570 <= x.hour * 60 + x.minute < 955 for x in D])      # 09:30 to 15:55 Eastern
        return np.array([x.toordinal() for x in D])[keep], keep
    return (ts // 86_400_000).astype(int), np.ones(len(ts), bool)


@screen("LAB")
def lab(s, p, u):
    name = p.s("strat", "SMA CROSS")
    if name not in bt.STRATS:
        raise BadInput("Unknown strategy")
    intr = name in bt.INTRADAY
    iv = p.s("iv", "5m" if intr else "1d")
    if intr and iv == "1d":
        iv = "5m"
    if not intr and p.s("_was") in bt.INTRADAY:
        iv = "1d"
    same = p.s("_was", name) == name
    prm = {k: (p.n("p_" + k, v) if same else v) for k, v in bt.STRATS[name].items()}
    if any(v < 0 for v in prm.values()) or any(prm.get(k, 9) < 2 for k in ("fast", "slow", "look", "n", "exit")):
        raise BadInput("Window lengths must be at least 2")
    d0 = p.d("from", date(2018, 1, 1) if iv == "1d" else today() - timedelta(days=180)) if p.s("_iv", iv) == iv else (date(2018, 1, 1) if iv == "1d" else today() - timedelta(days=180))
    if iv != "1d" and (today() - d0).days > 1200:
        raise BadInput("Intraday tests are limited to about three years at a time")
    if iv == "1d":
        t1, t2 = p.d("t1", date(2023, 12, 31)), p.d("t2", date(2025, 12, 31))
    else:
        L = (today() - d0).days
        t1, t2 = d0 + timedelta(days=int(L * .6)), d0 + timedelta(days=int(L * .8))
    a, pr = market.bars(s, iv, d0)
    sess, keep = _sess(a[:, 0], s, iv)
    if iv != "1d":
        a = a[keep]
    af = 365.25 if s.cls == "CRYPTO" else 252
    cr = s.cls == "CRYPTO"
    cfg = bt.Cfg(capital=p.n("cap", 25000, 100), risk=p.n("risk", .5, .01, 10) / 100, commission=0 if cr else p.n("com", .005, 0, 1), commission_bps=p.n("cbps", 10, 0, 200) if cr else 0, slip_bps=p.n("slip", 2, 0, 200), spread_bps=p.n("spr", 1, 0, 500), borrow=p.n("bor", 5 if cr else 2, 0, 200) / 100,
                 max_lev=p.n("lev", 1, .1, 4), stop_atr=p.n("stop", 3 if iv == "1d" else 2, .2, 50), target_r=p.n("tgt", 0, 0, 50), flat_eod=iv != "1d" and intr, allow_short=p.b("short", not cr), p=prm)
    D = [day(t) for t in a[:, 0]]
    i1, i2 = bisect.bisect_right(D, str(t1)), bisect.bisect_right(D, str(t2))
    hold = p.b("holdout", False)
    segs = [("TRAIN", 0, i1), ("VALIDATE", i1, i2)] + ([("HOLDOUT", i2, len(a))] if hold else [])
    segs = [(n, x, y) for n, x, y in segs if y - x > 60]
    if not segs:
        raise Unavailable("Too little history for these split dates", kind="missing")
    end = segs[-1][2]
    full = bt.signals(name, a[:end], sess[:end], prm)
    res = [(n, bt.run(name, a[x:y], sess[x:y], cfg, af, full[x:y])) for n, x, y in segs]
    if segs[0][0] != "TRAIN":
        raise BadInput("The training window has too few bars: move the start or split dates")
    tr = res[0][1]
    nn = p.i("null", 100 if len(a) < 20000 else 20, 0, 500)
    pv, z = bt.null_test(name, a[segs[0][1]:segs[0][2]], sess[segs[0][1]:segs[0][2]], cfg, af, nn) if nn else (None, np.array([]))
    pj = json.dumps({"iv": iv, "from": str(d0), "to": f"{t1}/{t2}", **prm, **{k: getattr(cfg, k) for k in ("risk", "stop_atr", "target_r", "commission", "commission_bps", "slip_bps", "spread_bps", "allow_short")}})
    seen = one("SELECT 1 x FROM experiments WHERE user=? AND sec=? AND strategy=? AND params=? AND holdout=?", u, s.id, name, pj, int(hold))
    trials = max(1, one("SELECT COUNT(DISTINCT strategy||params) c FROM experiments WHERE user=? AND sec=?", u, s.id)["c"] + (0 if seen else 1))
    oos = next((r for n, r in res if n == "VALIDATE"), None)
    dsr = bt.deflated_sharpe(tr["m"]["sharpe"], len(tr["daily"]), trials, tr["m"]["skew"], tr["m"]["kurt"], af) if tr["m"].get("vol") else None
    sens = []
    ks = list(prm)[:1]
    if len(a) < 60000:
        for f in (.5, .75, 1, 1.25, 1.5):
            q = {**prm, ks[0]: prm[ks[0]] * f if name in ("VWAP REVERSION",) else max(2, round(prm[ks[0]] * f))}
            try:
                c2 = bt.Cfg(**{**cfg.__dict__, "p": q})
                x = bt.run(name, a[:i1], sess[:i1], c2, af)["m"]
                sens.append({"v": q[ks[0]], "s": x["sharpe"], "r": x["cagr"], "n": x["trades"]})
            except BadInput:
                pass
    nt = sum(r["m"]["trades"] for _, r in res)
    crit = [("Training Sharpe above 1 after costs", tr["m"]["sharpe"] > 1, f"{tr['m']['sharpe']:.2f}"), ("Validation Sharpe above 1", bool(oos and oos["m"]["sharpe"] > 1), f"{oos['m']['sharpe']:.2f}" if oos else "no data"), ("More than 300 trades", nt > 300, str(nt)), ("Beats shuffled signals, p below 0.05", pv is not None and pv < .05 and nn >= 100, f"p = {pv:.3f}, n = {nn}" if pv is not None else "off"),
            ("Neighbouring parameters stay positive", bool(sens) and all(x["s"] > 0 for x in sens), f"{sum(x['s'] > 0 for x in sens)}/{len(sens)}" if sens else "skipped"), ("Deflated Sharpe above 95%", dsr is not None and dsr > .95, f"{dsr:.1%} after {trials} trials" if dsr is not None else "-")]
    M = [{"n": n, **{k: r["m"].get(k) for k in ("total", "cagr", "vol", "sharpe", "sortino", "mdd", "trades", "win", "pf", "expR", "costs", "net")}} for n, r in res]
    bh = a[segs[0][1]:end, 4]
    M.append({"n": "Buy and hold, same span", **{k: v for k, v in S.perf(bt.daily(bh, sess[segs[0][1]:end], bh[0]), af).items() if k in ("total", "cagr", "vol", "sharpe", "sortino", "mdd")}})
    if p.get("_run") and not seen:
        db().execute("INSERT INTO experiments(user,ts,sec,strategy,params,metrics,holdout) VALUES(?,?,?,?,?,?,?)", (u, now_iso(), s.id, name, pj, json.dumps(J({x["n"]: {k: x.get(k) for k in ("sharpe", "total", "mdd", "trades")} for x in M[:-1]} | {"p": pv, "passed": sum(c[1] for c in crit)})), int(hold)))
        if hold:
            audit(u, "HOLDOUT_OPENED", {"sec": s.id, "strategy": name, "params": prm})
    eq = [ser(n, pts(a[x:y, 0], r["eq"] / cfg.capital - 1, 700), c) for (n, x, y), (_, r), c in zip(segs, res, "abc")]
    h, e = np.histogram(z, 24) if len(z) else ([], [])
    tl = [{"set": n, "et": day(t["et"]) if iv == "1d" else datetime.fromtimestamp(t["et"] / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M"), "side": "LONG" if t["q"] > 0 else "SHORT", "q": abs(t["q"]), "ep": t["ep"], "xp": t["xp"], "why": t["why"], "bars": t["bars"], "R": t["pnl"] / t["risk"], "pnl": t["pnl"]} for n, r in res for t in r["trades"]][::-1][:1000]
    F = [field("strat", "Strategy", name, "select", list(bt.STRATS), 16), field("iv", "Bars", iv, "select", ["1d", "1h", "15m", "5m", "1m"])] + [field("p_" + k, k, v, w=6) for k, v in prm.items()] + [field("from", "From", d0, w=11)] + ([field("t1", "Train to", t1, w=11), field("t2", "Validate to", t2, w=11)] if iv == "1d" else []) + \
        [field("cap", "Capital", cfg.capital, w=8), field("risk", "Risk a trade %", cfg.risk * 100, w=5), field("stop", "Stop, ATR", cfg.stop_atr, w=5), field("tgt", "Target, R", cfg.target_r, w=5)] + ([field("cbps", "Fee, bp", cfg.commission_bps, w=5)] if cr else [field("com", "Fee a share", cfg.commission, w=6)]) + [field("slip", "Slippage, bp", cfg.slip_bps, w=5), field("spr", "Spread, bp", cfg.spread_bps, w=5), field("bor", "Borrow % a yr", cfg.borrow * 100, w=5), field("null", "Null tests", nn, w=5), field("short", "Shorts", cfg.allow_short, "check"), field("holdout", "Open holdout", hold, "check"), field("_was", "", name, "hidden"), field("_iv", "", iv, "hidden"), field("_run", "", "1", "hidden")]
    return doc('"f f f" auto "m m a" auto "c c n" 1.2fr "t t s" 1fr / 1fr 1fr 1fr', [form("f", f"{s.id}: signals use closed bars only, orders fill at the next open", F),
        table("m", "Results after costs", [col("n", "Set", "s"), col("total", "Return", "pct1", tone=True), col("cagr", "Annual", "pct1", tone=True), col("vol", "Vol", "pct1"), col("sharpe", "Sharpe", "n2", tone=True), col("sortino", "Sortino"), col("mdd", "Max DD", "pct1", tone=True), col("trades", "Trades", "n0"), col("win", "Win", "pct1"), col("pf", "Profit factor"), col("expR", "Avg R", "n2", tone=True), col("costs", "Costs", "n0")], M),
        table("a", f"Acceptance: {sum(c[1] for c in crit)} of {len(crit)} met", [col("k", "Test", "s"), col("v", "Value", "s"), col("x", "", "s", 6)], [{"k": k, "v": v, "x": "PASS" if ok else "FAIL", "_b": ok} for k, ok, v in crit]), chart("c", "Return on starting capital, each set started fresh", eq, f="pct1", zero=True),
        chart("n", "Sharpe of shuffled signals; line is the real one", [ser("Shuffled", [[(x + y) / 2, int(q)] for x, y, q in zip(e, e[1:], h)], "c")], kind="bar", x="num", f="n0", xf="n2", vline=tr["m"]["sharpe"]), table("t", "Trades", [col("set", "Set", "s", 9), col("et", "Entry", "s", 16), col("side", "Side", "s", 6), col("q", "Qty", "n4"), col("ep", "In"), col("xp", "Out"), col("why", "Exit", "s", 7), col("bars", "Bars", "n0"), col("R", "R", "n2", tone=True), col("pnl", "P&L", "n2", tone=True)], tl),
        table("s", f"Training sensitivity to {ks[0]}", [col("v", ks[0], "n2"), col("s", "Sharpe", "n2", tone=True), col("r", "Annual", "pct1", tone=True), col("n", "Trades", "n0")], sens)], [pr, MODEL], ["" if hold else "Holdout data after the validation date is locked. Open it once, when research is finished: opening is logged.", "One security chosen today carries selection bias; results are research, not a forecast.", "Shorting spot crypto is not possible on most venues; the borrow rate is an assumption." if cr and cfg.allow_short else ""])


@screen("EXP")
def exp(s, p, u):
    r = rows("SELECT * FROM experiments WHERE user=? ORDER BY id DESC LIMIT 1000", u)
    out = []
    for x in r:
        m = json.loads(x["metrics"])
        out.append({"id": x["id"], "ts": x["ts"][:16], "sec": x["sec"], "st": x["strategy"], "pa": " ".join(f"{k}={v:g}" if isinstance(v, float) else f"{k}={v}" for k, v in json.loads(x["params"]).items()), "a": m.get("TRAIN", {}).get("sharpe"), "b": m.get("VALIDATE", {}).get("sharpe"), "c": m.get("HOLDOUT", {}).get("sharpe"), "n": m.get("TRAIN", {}).get("trades"), "p": m.get("p"), "k": m.get("passed")})
    return doc('"t" 1fr / 1fr', [table("t", f"{len(out)} experiments, failures included", [col("id", "#", "n0", 5), col("ts", "Run (UTC)", "s", 17), col("sec", "Security", "s"), col("st", "Strategy", "s"), col("pa", "Parameters", "s"), col("a", "Train Sharpe", "n2", tone=True), col("b", "Validate", "n2", tone=True), col("c", "Holdout", "n2", tone=True), col("n", "Trades", "n0"), col("p", "Null p", "n4"), col("k", "Tests met", "n0")], out)], [MODEL], ["The more variants tried, the higher the best Sharpe expected by luck. The deflated Sharpe in LAB counts these rows."])


@screen("TRD")
def trd(s, p, u):
    TR.match(u)
    a, L, w, prov = TR.account(u), TR.limits(u), [], []
    P = []
    for i, x in a["pos"].items():
        q = soft(lambda: TR.quote_of(i), w)
        if q:
            prov.append(q["prov"])
        px = q["px"] if q else x["avg"]
        P.append({"id": i, "q": x["qty"], "avg": x["avg"] if x["qty"] else None, "px": px, "mv": x["qty"] * px, "un": x["qty"] * (px - x["avg"]), "re": x["real"]})
    O = rows("SELECT * FROM orders WHERE user=? ORDER BY id DESC LIMIT 300", u)
    for o in O:
        if o["status"] == "WORKING":
            o["_act"] = {"post": "order.cancel", "body": {"id": o["id"]}, "label": "Cancel"}
    F = rows("SELECT f.*,o.sec,o.side FROM fills f JOIN orders o ON o.id=f.ord WHERE o.user=? ORDER BY f.id DESC LIMIT 300", u)
    k = TR.killed(u)
    nav = a["cash"] + sum(x["mv"] for x in P)
    return doc('"o k" auto "p p" 1fr "l l" 1.2fr "x r" 1fr / 1.5fr 1fr', [form("o", "Paper order", [field("sec", "Security", s.id if s else "", w=18), field("side", "Side", "BUY", "tabs", ["BUY", "SELL"]), field("qty", "Quantity", "", w=10), field("typ", "Type", "MARKET", "select", ["MARKET", "LIMIT", "STOP", "STOP LIMIT"]), field("lim", "Limit", "", w=9), field("stp", "Stop", "", w=9), field("tp", "Take profit", "", w=9), field("sl", "Stop loss", "", w=9), field("allow_stale", "Fill on last known price if no live quote", False, "check")], "order.submit", "Send paper order"),
        kv("k", "PAPER ACCOUNT" + (": KILL SWITCH ON" if k else ""), [("Equity", nav, "n2"), ("Cash", a["cash"], "n2"), ("Realised today", a["today"], "n2", "t"), ("Order limit", L["max_order_value"], "n0"), ("Position limit", L["max_position_value"], "n0"), ("Daily loss limit", L["daily_loss"], "n0")], 2),
        table("p", "Positions", [col("id", "Security", "s", cmd="{id} GP"), col("q", "Quantity", "n4", tone=True), col("avg", "Average"), col("px", "Last"), col("mv", "Value"), col("un", "Unrealised", "n2", tone=True), col("re", "Realised", "n2", tone=True)], P), table("l", "Orders", [col("id", "#", "n0", 5), col("created", "Sent (UTC)", "s", 25), col("sec", "Security", "s"), col("side", "Side", "s", 5), col("typ", "Type", "s", 10), col("qty", "Qty", "n4"), col("lim", "Limit"), col("stp", "Stop"), col("status", "Status", "s", 10), col("avgpx", "Fill", "n4"), col("reason", "Note", "s")], O),
        table("x", "Executions", [col("ts", "Time", "s", 25), col("sec", "Security", "s"), col("side", "Side", "s", 5), col("qty", "Qty", "n4"), col("px", "Price", "n4"), col("fee", "Fee", "n4"), col("pxstatus", "Price was", "s", 11), col("pxasof", "Price time", "s")], F),
        form("r", "Risk controls", [field("on", "", "0" if k else "1", "hidden")], "order.kill", "RELEASE KILL SWITCH" if k else "KILL: cancel all and block orders", danger=not k)], prov, w + ["Simulated fills. This application contains no live-broker connection."])


@screen("AUD")
def aud(s, p, u):
    ok = audit_verify()
    return doc('"t" 1fr / 1fr', [table("t", f"Hash chain {'INTACT' if ok else 'BROKEN: a past entry was altered'}", [col("id", "#", "n0", 6), col("ts", "Time (UTC)", "s", 26), col("user", "User", "s", 10), col("event", "Event", "s", 16), col("detail", "Detail", "s"), col("hash", "Hash", "s", 14)], [{**r, "hash": r["hash"][:12]} for r in rows("SELECT * FROM audit WHERE user=? ORDER BY id DESC LIMIT 1000", u)])], [Prov("Local audit log", "USER")])
