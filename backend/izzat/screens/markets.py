from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import numpy as np

from ..analytics import fixed as fx, series as S
from ..core import BadInput, Unavailable
from ..providers import binance, ghdata, macro, market
from .equity import soft, today
from .ui import *


def basket(p, s, default, key="secs", cap=12):
    raw = p.s(key) or (s.id + (", " + default if default else "") if s else default)
    ids = []
    for x in raw.split(","):
        if x.strip():
            i = market.resolve(x.strip()).id
            if i not in ids:
                ids.append(i)
    if len(ids) > cap:
        raise BadInput(f"At most {cap} securities")
    return ids


@screen("GP")
def gp(s, p, u):
    return {"native": "chart", "iv": p.s("iv", "1d"), "sources": [], "warnings": [], "blocks": []}


@screen("GIP")
def gip(s, p, u):
    return {"native": "chart", "iv": p.s("iv", "5m"), "sources": [], "warnings": [], "blocks": []}


@screen("HP")
def hp(s, p, u):
    a_, b_ = p.d("from", today() - timedelta(days=365)), p.d("to", today())
    iv = p.s("iv", "1d")
    a, pr = market.bars(s, iv, a_, b_)
    c = a[:, 4]
    ch = np.insert(np.diff(c) / c[:-1], 0, np.nan)
    fmt = "n4" if c[-1] < 20 else "n2"
    lab = day if iv == "1d" else lambda t: datetime.fromtimestamp(t / 1000, timezone.utc).isoformat(sep=" ", timespec="minutes")[:16]
    rows = [{"d": lab(x[0]), "o": x[1], "h": x[2], "l": x[3], "c": x[4], "v": x[5] or None, "ch": k} for x, k in zip(a, ch)][::-1][:5000]
    af = S.ann_factor(a[:, 0]) if len(a) > 3 else 252
    m = S.perf(ch[1:], af) if len(a) > 3 else {}
    hi, lo = int(a[:, 2].argmax()), int(a[:, 3].argmin())
    return doc('"f f" auto "t k" 1fr "t x" 1fr / 1.6fr 1fr', [form("f", "", [field("from", "From", a_, w=11), field("to", "To", b_, w=11), field("iv", "Bars", iv, "select", list(binance.MS))]),
        table("t", f"{s.name}, {s.ccy}", [col("d", "Date (UTC)", "s", 16), col("o", "Open", fmt), col("h", "High", fmt), col("l", "Low", fmt), col("c", "Close", fmt), col("ch", "Change", "pct", tone=True), col("v", "Volume", "big")], rows),
        kv("k", "Period statistics", [("Observations", len(a), "n0"), ("High", f"{a[hi, 2]:,.4g} on {lab(a[hi, 0])}", "s"), ("Low", f"{a[lo, 3]:,.4g} on {lab(a[lo, 0])}", "s"), ("Average close", c.mean(), fmt), ("Return", m.get("total"), "pct", "t"), ("Annualised volatility", m.get("vol"), "pct1"), ("Maximum drawdown", m.get("mdd"), "pct1", "t"), ("Best / worst bar", f"{m.get('best', 0):+.2%} / {m.get('worst', 0):+.2%}", "s")]),
        chart("x", "Close", [ser(s.sym, pts(a[:, 0], c))])], [pr])


@screen("COMP")
def comp(s, p, u):
    ids = basket(p, s, "ETHUSDT CRYPTO, GOLD COMDTY" if s.cls == "CRYPTO" else "VIX INDEX" if s.id != "VIX INDEX" else "WTI COMDTY", cap=8)
    n = p.i("days", 365, 5, 9000)
    d, X, pr = market.aligned(ids, n)
    t = [ms(x) for x in d]
    af = S.ann_factor(np.array(t))
    R = X / X[0] - 1
    rows = []
    for i, k in enumerate(ids):
        r = np.diff(X[:, i]) / X[:-1, i]
        rows.append({"id": k, "px": X[-1, i], **S.perf(r, af)})
    return doc('"f" auto "c" 1fr "t" auto / 1fr', [form("f", "", [field("secs", "Securities", ", ".join(ids), w=70), field("days", "Days", n, w=6)]), chart("c", f"Return since {d[0]}", [ser(k.split()[0], pts(t, R[:, i]), "abcdefgh"[i]) for i, k in enumerate(ids)], f="pct1", zero=True),
        table("t", f"{len(d)} common dates", [col("id", "Security", "s", 20, cmd="{id} GP"), col("px", "At last common date", "n4"), col("total", "Return", "pct1", tone=True), col("cagr", "Annualised", "pct1", tone=True), col("vol", "Volatility", "pct1"), col("sharpe", "Sharpe, rf 0"), col("mdd", "Max drawdown", "pct1", tone=True), col("calmar", "Calmar")], rows)], pr, ["Price returns only: dividends, yield and carry are excluded."])


def _reg(p, s, bench, n, mode="RETURNS"):
    b = market.resolve(bench)
    d, X, pr = market.aligned([s.id, b.id], n)
    if b.id == s.id:
        raise BadInput("Choose a different benchmark")
    step = p.i("step", 1, 1, 30)
    d, X = d[::step], X[::step]
    if mode == "RETURNS":
        y, x, dd = np.diff(np.log(X[:, 0])), np.diff(np.log(X[:, 1])), d[1:]
    else:
        y, x, dd = X[:, 0], X[:, 1], d
    if len(y) < 10:
        raise Unavailable("Fewer than 10 overlapping observations", "Lengthen the window.", "missing")
    return b, dd, x, y, S.ols(x, y), pr


@screen("BETA")
def beta(s, p, u):
    bench, n = p.s("bench", "BTCUSDT CRYPTO" if s.cls == "CRYPTO" and s.sym != "BTCUSDT" else "SP500 INDEX" if s.cls == "EQUITY" else "WTI COMDTY"), p.i("days", 730, 30, 9000)
    b, d, x, y, r, pr = _reg(p, s, bench, n)
    k = min(60, len(x) // 2)
    roll = [[ms(d[i]), float(np.cov(x[i - k:i], y[i - k:i])[0, 1] / x[i - k:i].var(ddof=1))] for i in range(k, len(x))] if k > 5 else []
    ln = np.array([x.min(), x.max()])
    return doc('"f f" auto "c k" 1.4fr "r r" 1fr / 1.6fr 1fr', [form("f", "", [field("bench", "Against", b.id, w=20), field("days", "Days", n, w=6), field("step", "Every n-th obs", p.i("step", 1), w=4)]),
        chart("c", f"{s.sym} against {b.sym}, log returns", [ser("Observations", [[float(a), float(c)] for a, c in zip(x, y)][-1500:], "c"), ser("Fit", [[float(v), float(r["a"] + r["b"] * v)] for v in ln], "a", line=True)], kind="scatter", x="num", f="pct1", xf="pct1"),
        kv("k", "Regression", [("Raw beta", r["b"], "n4"), ("Adjusted beta (2/3 raw + 1/3)", r["b"] * 2 / 3 + 1 / 3, "n4"), ("95% interval", f"{r['b'] - 1.96 * r['se_b']:.3f} to {r['b'] + 1.96 * r['se_b']:.3f}", "s"), ("t-statistic", r["t"], "n2"), ("Alpha per obs", r["a"], "pct"), ("R squared", r["r2"], "n4"), ("Correlation", math.copysign(math.sqrt(max(r["r2"], 0)), r["b"]), "n4"), ("Residual sd", r["s"], "pct"), ("Observations", r["n"], "n0")]),
        chart("r", f"Rolling {k}-observation beta", [ser("Beta", roll)], zero=True)], pr)


@screen("HRA")
def hra(s, p, u):
    mode, n = p.s("mode", "RETURNS"), p.i("days", 1095, 30, 20000)
    b, d, x, y, r, pr = _reg(p, s, p.s("bench", "WTI COMDTY" if s.sym != "WTI" else "BRENT COMDTY"), n, mode)
    f = "pct1" if mode == "RETURNS" else "n2"
    res = y - r["a"] - r["b"] * x
    dw = float((np.diff(res) ** 2).sum() / (res ** 2).sum())
    ln = np.array([x.min(), x.max()])
    return doc('"f f" auto "c k" 1.4fr "r r" 1fr / 1.6fr 1fr', [form("f", "", [field("mode", "Use", mode, "tabs", ["RETURNS", "LEVELS"]), field("bench", "Independent (x)", b.id, w=20), field("days", "Days", n, w=6), field("step", "Every n-th obs", p.i("step", 1), w=4)]),
        chart("c", f"y = {r['a']:.5g} + {r['b']:.5g} x", [ser("Observations", [[float(a), float(c), dd] for a, c, dd in zip(x, y, d)][-1500:], "c"), ser("Fit", [[float(v), float(r["a"] + r["b"] * v)] for v in ln], "a", line=True)], kind="scatter", x="num", f=f, xf=f),
        kv("k", f"{s.sym} on {b.sym}", [("Slope", r["b"], "n6"), ("Std error", r["se_b"], "n6"), ("t-statistic", r["t"], "n2"), ("Intercept", r["a"], "n6"), ("R squared", r["r2"], "n4"), ("Residual sd", r["s"], "n6"), ("Latest residual, sd", res[-1] / r["s"], "n2", "t"), ("Durbin-Watson", dw, "n2"), ("Observations", r["n"], "n0")]),
        chart("r", "Residual, in standard deviations", [ser("Residual", [[ms(a), float(v / r["s"])] for a, v in zip(d, res)][-1500:], "b")], zero=True)], pr,
        ["Durbin-Watson is far below 2: a regression on levels of trending series can look significant when it is not." if mode == "LEVELS" and dw < 1 else ""])


@screen("HVT")
def hvt(s, p, u):
    ids = basket(p, None, "BTCUSDT CRYPTO, ETHUSDT CRYPTO, WTI COMDTY, NATGAS COMDTY, EURUSD CURNCY, USDJPY CURNCY")
    W, rows, pr, w, ch = (10, 20, 30, 60, 90, 180, 360), [], [], [], []
    for i in ids:
        x = market.resolve(i)
        try:
            a, q = market.bars(x, "1d", today() - timedelta(days=1500))
        except Unavailable as e:
            w.append(f"{x.sym}: {e.reason}")
            continue
        if len(a) < 40 or np.median(np.diff(a[:, 0])) > 4 * 86400000:
            w.append(f"{x.sym}: daily history is needed")
            continue
        ann, r = math.sqrt(365 if x.cls == "CRYPTO" else 252), np.diff(np.log(a[:, 4]))
        v30 = np.array([r[j - 30:j].std(ddof=1) for j in range(30, len(r) + 1)]) * ann
        rows.append({"id": x.id, "n": x.sym, "pc": float((v30[-252:] <= v30[-1]).mean()), **{f"v{k}": r[-k:].std(ddof=1) * ann if len(r) >= k else None for k in W}})
        ch.append(ser(x.sym, [[float(t), float(v)] for t, v in zip(a[30:, 0], v30)][-365:], "abcdefgh"[len(ch) % 8]))
        pr.append(q)
    if not rows:
        raise Unavailable("No daily history for this basket", "; ".join(w), "missing")
    return doc('"f" auto "t" 1fr "c" 1.2fr / 1fr', [form("f", "", [field("secs", "Securities", ", ".join(ids), w=80)]), table("t", "Annualised volatility of daily log returns", [col("n", "Security", "s", cmd="{id} GP")] + [col(f"v{k}", f"{k}d", "pct1") for k in W] + [col("pc", "30d percentile, 1y", "pct1")], rows),
        chart("c", "30-day volatility, last year", ch[:6], f="pct1")], pr, w + ["Annualised with 365 days for crypto and 252 for the rest."])


@screen("CORR")
def corr(s, p, u):
    ids, n = basket(p, None, "BTCUSDT CRYPTO, ETHUSDT CRYPTO, VIX INDEX, WTI COMDTY, NATGAS COMDTY, EURUSD CURNCY, USDJPY CURNCY"), p.i("days", 365, 10, 9000)
    d, X, pr = market.aligned(ids, n)
    R = np.diff(np.log(X), axis=0)
    C = np.corrcoef(R.T)
    lab = [i.split()[0] for i in ids]
    pr_ = sorted(({"a": lab[i], "b": lab[j], "c": C[i, j], "t": C[i, j] * math.sqrt((len(R) - 2) / max(1 - C[i, j] ** 2, 1e-9))} for i in range(len(ids)) for j in range(i)), key=lambda r: -abs(r["c"]))
    k = min(60, len(R) // 2)
    top = [(lab.index(r["a"]), lab.index(r["b"])) for r in pr_[:3]]
    roll = [ser(f"{lab[i]}/{lab[j]}", [[ms(d[t + 1]), float(np.corrcoef(R[t - k:t, i], R[t - k:t, j])[0, 1])] for t in range(k, len(R))], c) for (i, j), c in zip(top, "abc")] if k > 5 else []
    return doc('"f f" auto "h t" 1.3fr "c c" 1fr / 1.7fr 1fr', [form("f", "", [field("secs", "Securities", ", ".join(ids), w=80), field("days", "Days", n, w=6)]), heat("h", f"Log-return correlation, {len(R)} common observations", lab, lab, C, "n2", 1), table("t", "Pairs by strength", [col("a", "", "s"), col("b", "", "s"), col("c", "Corr", "n4", tone=True), col("t", "t-stat")], pr_), chart("c", f"Rolling {k}-observation correlation, strongest pairs", roll, zero=True)], pr)


@screen("SEAS")
def seas(s, p, u):
    a, pr = market.bars(s, "1d", today() - timedelta(days=365 * p.i("yrs", 12, 2, 60)))
    m = {}
    for t, c in zip(a[:, 0], a[:, 4]):
        m[day(t)[:7]] = c
    k = sorted(m)
    r = {k[i]: m[k[i]] / m[k[i - 1]] - 1 for i in range(1, len(k))}
    yrs = sorted({x[:4] for x in r}, reverse=True)
    mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    st = []
    for i, n in enumerate(mon):
        v = np.array([x for q, x in r.items() if q[5:] == f"{i + 1:02d}" and q != k[-1]])
        if len(v):
            st.append({"m": n, "avg": v.mean(), "med": float(np.median(v)), "up": (v > 0).mean(), "n": len(v), "t": v.mean() / v.std(ddof=1) * math.sqrt(len(v)) if len(v) > 2 and v.std() else None})
    return doc('"f f" auto "h h" 1.4fr "t c" 1fr / 1fr 1.2fr', [form("f", "", [field("yrs", "Years", p.i("yrs", 12), w=5)]), heat("h", "Monthly return", yrs, mon, [[r.get(f"{y}-{i + 1:02d}") for i in range(12)] for y in yrs]), table("t", "By month, completed months only", [col("m", "Month", "s"), col("avg", "Mean", "pct1", tone=True), col("med", "Median", "pct1", tone=True), col("up", "Up", "pct1"), col("t", "t-stat"), col("n", "Years", "n0")], st),
        chart("c", "Mean monthly return", [ser("Mean", [[x["m"], x["avg"]] for x in st])], kind="bar", x="cat", f="pct1", zero=True)], [pr], ["With 12 months tested, one |t| above 2 is expected by chance about 45% of the time."])


@screen("EVTS")
def evts(s, p, u):
    raw = p.s("dates")
    a, pr = market.bars(s, "1d", today() - timedelta(days=p.i("days", 2500, 100, 9000)))
    d = [day(t) for t in a[:, 0]]
    r = np.insert(np.diff(np.log(a[:, 4])), 0, 0)
    if raw:
        ev, lab = [x.strip() for x in raw.split(",") if x.strip()], "your dates"
    else:
        big = np.argsort(-np.abs(r))[:20]
        ev, lab = sorted(d[i] for i in big), "the 20 largest moves (example: selected on outcome, so day 0 is biased)"
    pre, post, W = p.i("pre", 5, 0, 60), p.i("post", 10, 1, 120), 60
    path, rows, used = [], [], 0
    for e in ev:
        i = next((j for j, x in enumerate(d) if x >= e), None)
        if i is None or i - pre - W < 0 or i + post >= len(d):
            rows.append({"d": e, "note": "outside data window"})
            continue
        est = r[i - pre - W:i - pre]
        ab = r[i - pre:i + post + 1] - est.mean()
        path.append(np.cumsum(ab))
        used += 1
        v0 = a[i - pre - W:i - pre, 5]
        rows.append({"d": d[i], "d0": ab[pre], "z": ab[pre] / est.std(ddof=1), "aft": ab[pre + 1:].sum(), "vol": a[i, 5] / v0.mean() if v0.mean() else None, "note": ""})
    if not used:
        raise Unavailable("None of these dates fall inside the price window", kind="missing")
    P = np.array(path)
    x = np.arange(-pre, post + 1)
    se = P.std(axis=0, ddof=1) / math.sqrt(used) if used > 1 else np.zeros(len(x))
    aft = np.array([q["aft"] for q in rows if q.get("aft") is not None])
    t = aft.mean() / aft.std(ddof=1) * math.sqrt(len(aft)) if len(aft) > 2 else None
    return doc('"f f" auto "c t" 1fr / 1.3fr 1fr', [form("f", "", [field("dates", "Event dates, comma separated", raw, w=60), field("pre", "Before", pre, w=4), field("post", "After", post, w=4)]),
        chart("c", f"Average cumulative abnormal return, {used} events: {lab}", [ser("Mean", [[int(i), v] for i, v in zip(x, P.mean(axis=0))]), ser("+2 se", [[int(i), v] for i, v in zip(x, P.mean(axis=0) + 2 * se)], "m"), ser("-2 se", [[int(i), v] for i, v in zip(x, P.mean(axis=0) - 2 * se)], "m")], x="num", f="pct1", xf="n0", zero=True, vline=0),
        table("t", f"Events (mean drift after day 0: {aft.mean():+.2%}, t = {t:.2f})" if t is not None else "Events", [col("d", "Date", "s", 11), col("d0", "Day 0", "pct", tone=True), col("z", "Sigma", "n2", tone=True), col("aft", f"Next {post}", "pct", tone=True), col("vol", "Vol ratio"), col("note", "", "s")], rows)], [pr], ["Abnormal return is measured against the security's own mean over the prior 60 observations."])


# ------------------------------------------------------------------ macro
def _fredtable(groups, w, prov):
    rows = []
    from concurrent.futures import ThreadPoolExecutor
    ids = [k for k, v in macro.FRED.items() if v[1] in groups]
    macro_first = soft(lambda: macro.fred(ids[0]), w)
    if macro_first is None:
        return []
    with ThreadPoolExecutor(4) as ex:
        for k, r in zip(ids, ex.map(lambda i: soft(lambda: macro.fred(i), w), ids)):
            if not r:
                continue
            s, pr = r
            n, g, unit = macro.FRED[k]
            lv, pv = s[-1], s[-2] if len(s) > 1 else s[-1]
            tgt = str(int(lv[0][:4]) - 1) + lv[0][4:]
            yr = next((v for d, v in reversed(s) if d <= tgt), None)
            rate = unit in ("%", "0/1") or k == "NFCI"
            rows.append({"id": k, "n": n, "g": g, "u": unit, "d": lv[0], "v": lv[1], "p": pv[1], "ch": lv[1] - pv[1], "yy": None if rate or not yr or yr <= 0 else lv[1] / yr - 1, "yd": lv[1] - yr if rate and yr is not None else None})
            prov.append(pr)
    return rows


@screen("ECST")
def ecst(s, p, u):
    gs = ["GROWTH", "PRICES", "LABOR", "RATES", "MONEY", "FISCAL", "CREDIT", "SURVEY"]
    g, w, prov = p.s("g", "PRICES"), [], []
    rows = _fredtable([g], w, prov)
    b = [form("f", "", [field("g", "Theme", g, "tabs", gs)])]
    if rows:
        k = p.s("sid") if p.s("sid") in [r["id"] for r in rows] else rows[0]["id"]
        x, _ = macro.fred(k)
        b += [table("t", "US indicators", [col("n", "Series", "s", cmd="{id} INDEX GP"), col("u", "Unit", "s", 9), col("d", "Period", "s", 11), col("v", "Actual", "n2"), col("p", "Prior", "n2"), col("ch", "Change", "n2", tone=True), col("yy", "Year %", "pct1", tone=True), col("yd", "Year chg", "n2", tone=True)], rows),
              chart("c", macro.FRED[k][0], [ser(k, pts([ms(d) for d, _ in x], [v for _, v in x]))])]
    elif g == "PRICES":
        x, pr = ghdata.series("cpi", value="Index")
        yy = [(d, v / x[i - 12][1] - 1) for i, (d, v) in enumerate(x) if i >= 12]
        prov.append(pr)
        b += [table("t", "CPI, all urban consumers (fallback source)", [col("d", "Month", "s"), col("v", "Index", "n2"), col("m", "Month %", "pct", tone=True), col("y", "Year %", "pct", tone=True)], [{"d": d, "v": v, "m": v / x[i - 1][1] - 1, "y": v / x[i - 12][1] - 1} for i, (d, v) in enumerate(x) if i >= 12][::-1][:240]),
              chart("c", "CPI inflation, year on year", [ser("CPI YoY", [[ms(d), v] for d, v in yy[-480:]])], f="pct1", zero=True)]
    elif not rows:
        raise Unavailable(w[0] if w else "FRED unavailable", "Allow fred.stlouisfed.org, or try the PRICES theme.", "outage")
    return doc('"f" auto "t" 1fr "c" 1fr / 1fr', b, prov, list(dict.fromkeys(w)))


@screen("ECO")
def eco(s, p, u):
    r, pr = macro.release_calendar(p.i("days", 14, 1, 60))
    key = ("Consumer Price", "Employment Situation", "Gross Domestic", "Personal Income", "Producer Price", "FOMC", "Retail", "Unemployment Insurance", "Job Openings", "Industrial Production", "Housing", "Durable")
    rows = [{"d": x["date"], "n": x["release_name"], "k": "HIGH" if any(k in x["release_name"] for k in key) else "", "_b": any(k in x["release_name"] for k in key), "url": f"https://fred.stlouisfed.org/release?rid={x['release_id']}"} for x in r]
    if p.b("main", True):
        rows = [x for x in rows if x["k"]]
    return doc('"f" auto "t" 1fr / 1fr', [form("f", "", [field("days", "Days ahead", p.i("days", 14), w=4), field("main", "Major only", p.b("main", True), "check")]), table("t", "Scheduled US releases", [col("d", "Date", "s", 11), col("k", "Weight", "s", 7), col("n", "Release", "s"), col("url", "Detail", "link", 7)], rows)], [pr], ["Consensus forecasts are licensed and not shown. Actual and prior values are in ECST."])


@screen("WEI")
def wei(s, p, u):
    w, prov, rows = [], [], []
    for k, reg in (("SP500", "Americas"), ("NASDAQCOM", "Americas"), ("DJIA", "Americas"), ("NIKKEI225", "Asia Pacific")):
        r = soft(lambda: macro.fred(k), w)
        if not r:
            continue
        x = r[0]
        prov.append(r[1])
        rows.append({"reg": reg, "id": k + " INDEX", "n": macro.FRED[k][0], "d": x[-1][0], "v": x[-1][1], "ch": x[-1][1] - x[-2][1], "p": x[-1][1] / x[-2][1] - 1, "ytd": x[-1][1] / next((v for d, v in reversed(x) if d < x[-1][0][:4]), x[0][1]) - 1})
    for i, reg in (("SPX INDEX", "Americas (monthly)"), ("VIX INDEX", "Volatility")):
        a, pr = market.bars(market.resolve(i), "1d", today() - timedelta(days=500))
        prov.append(pr)
        c = a[:, 4]
        y0 = next((c[j] for j in range(len(a) - 1, -1, -1) if day(a[j, 0]) < day(a[-1, 0])[:4]), c[0])
        rows.append({"reg": reg, "id": i, "n": market.resolve(i).name, "d": day(a[-1, 0]), "v": c[-1], "ch": c[-1] - c[-2], "p": c[-1] / c[-2] - 1, "ytd": c[-1] / y0 - 1})
    a, _ = market.bars(market.resolve("VIX INDEX"), "1d", today() - timedelta(days=730))
    b, _ = market.bars(market.resolve("SPX INDEX"), "1d", today() - timedelta(days=3650))
    return doc('"t t" auto "a b" 1fr / 1fr 1fr', [table("t", "Index levels", [col("reg", "Region", "s"), col("n", "Index", "s", cmd="{id} GP"), col("d", "As of", "s", 11), col("v", "Level"), col("ch", "Change", "n2", tone=True), col("p", "Change %", "pct", tone=True), col("ytd", "YTD", "pct1", tone=True)], rows), chart("a", "S&P 500, monthly average, ten years", [ser("S&P 500", pts(b[:, 0], b[:, 4]))]), chart("b", "VIX, two years", [ser("VIX", pts(a[:, 0], a[:, 4]), "b")])], prov, list(dict.fromkeys(w)) + ["European and most Asian index levels are licensed by their exchanges and are not shown."])


AGG = {"WLD", "HIC", "OED", "PST", "ECS", "EUU", "EMU", "NAC", "EAS", "LCN", "SAS", "SSF", "MEA", "ARB", "IBT", "LMY", "MIC", "IBD", "EAR", "LTE", "UMC", "TEA", "EAP", "TEC", "ECA", "LMC", "LCR", "LAC", "TLA", "TSA", "TSS", "SSA", "CEB", "IDA", "IDX", "IDB", "FCS", "HPC", "LDC", "LIC", "PRE", "SST", "CSS", "OSS", "PSS", "INX", "AFE", "AFW", "MNA", "TMN"}


def _world():
    g, pr = ghdata.load("gdp")
    D: dict = {}
    for r in g:
        if r["Country Code"] not in AGG and r["Value"]:
            D.setdefault((r["Country Code"], r["Country Name"]), {})[int(r["Year"])] = float(r["Value"])
    return D, pr


def _cpi():
    f, pr = ghdata.load("inflation")
    I: dict = {}
    for r in f:
        v = r.get("Inflation") or r.get("Value")
        if v:
            I.setdefault(r["Country Code"], {})[int(r["Year"])] = float(v) / 100
    return I, pr


@screen("WEC")
def wec(s, p, u):
    D, pr = _world()
    I, p2 = _cpi()
    y = p.i("y", max(max(v) for v in D.values()), 1965, 2100)
    rows = sorted(({"c": c, "n": n, "g": v[y], "s": 0, "g1": v[y] / v[y - 1] - 1 if v.get(y - 1) else None, "g5": (v[y] / v[y - 5]) ** .2 - 1 if v.get(y - 5) else None, "i": I.get(c, {}).get(y)} for (c, n), v in D.items() if y in v), key=lambda r: -r["g"])
    if not rows:
        raise Unavailable(f"No GDP figures for {y}", kind="missing")
    tot = sum(r["g"] for r in rows)
    for r in rows:
        r["s"] = r["g"] / tot
    pr.asof = str(y)
    return doc('"f f" auto "t c" 1fr / 1.2fr 1fr', [form("f", "", [field("y", "Year", y, w=5)]), table("t", f"{len(rows)} economies, current US dollars", [col("n", "Country", "s"), col("g", "GDP", "big"), col("s", "World share", "pct"), col("g1", "USD growth", "pct1", tone=True), col("g5", "5y a year", "pct1", tone=True), col("i", "Inflation", "pct1")], rows),
        chart("c", "GDP, six largest", [ser(r["n"], [[ms(f"{k}-12-31"), v] for k, v in sorted(next(v for (c, _), v in D.items() if c == r["c"]).items()) if k >= y - 30], "abcdef"[i]) for i, r in enumerate(rows[:6])], f="big")], [pr, p2], ["Growth is in US dollars, so it includes currency moves. It is not real GDP growth."])


@screen("BMAP")
def bmap(s, p, u):
    met = p.s("m", "INFLATION")
    D, pr = _world()
    I, p2 = _cpi()
    top = sorted(D, key=lambda k: -D[k][max(D[k])])[:p.i("n", 40, 5, 80)]
    src = I if met == "INFLATION" else {c: {y: v[y] / v[y - 1] - 1 for y in v if y - 1 in v} for (c, _), v in D.items()}
    y1 = max(max(v) for v in src.values() if v)
    ys = list(range(y1 - 14, y1 + 1))
    use = pr if met != "INFLATION" else p2
    use.asof = str(y1)
    return doc('"f" auto "h" 1fr / 1fr', [form("f", "", [field("m", "Show", met, "tabs", ["INFLATION", "GDP GROWTH USD"]), field("n", "Countries", p.i("n", 40), w=4)]), heat("h", f"{met.title()}: largest economies", [n for _, n in top], [str(y) for y in ys], [[src.get(c, {}).get(y) for y in ys] for c, _ in top], "pct1", .12, invert=met == "INFLATION")], [use])


@screen("BTMM")
def btmm(s, p, u):
    w, prov = [], []
    a = _fredtable(["RATES"], w, prov)
    c = _fredtable(["CREDIT"], w, prov) if a else []
    b = []
    cols = [col("n", "Rate", "s", cmd="{id} INDEX GP"), col("d", "Date", "s", 11), col("v", "Level", "n2"), col("ch", "Change", "n2", tone=True), col("yd", "Year chg", "n2", tone=True)]
    if a:
        b += [table("a", "Policy, money market and Treasury", cols, a), table("b", "Credit conditions", cols, c)]
    t = soft(lambda: macro.treasury_curve(), w)
    if t:
        prov.append(t[1])
        d, cv = t[0][-1]
        d0, c0 = t[0][-2] if len(t[0]) > 1 else t[0][-1]
        b.append(table("c", f"Treasury par curve, {d}", [col("t", "Tenor", "s"), col("y", "Yield %", "n2"), col("ch", "Day, bp", "n2", tone=True)], [{"t": f"{round(k * 12)}M" if k < 1 else f"{k:g}Y", "y": v, "ch": (v - c0.get(k, v)) * 100} for k, v in cv.items()]))
    if not b:
        x, pr = ghdata.series("ust10", value="Rate")
        prov.append(pr)
        b = [chart("a", "US 10-year yield, monthly (fallback source)", [ser("10Y", pts([ms(d) for d, _ in x], [v for _, v in x]))]), table("b", "Recent", [col("d", "Month", "s"), col("v", "Yield %", "n2")], [{"d": d, "v": v} for d, v in x[::-1][:120]])]
    return doc('"a c" 1.6fr "b c" 1fr / 1.4fr 1fr', b, prov, list(dict.fromkeys(w)))


SAMPLE = "0.25:4.3,0.5:4.25,1:4.1,2:3.95,3:3.95,5:4.05,7:4.25,10:4.45,20:4.95,30:4.95"


def get_curve(p, w):
    """User-typed curve wins, then Treasury; otherwise a clearly labelled example so calculators stay usable."""
    raw = p.s("curve")
    if raw:
        try:
            c = {float(a): float(b) / 100 for a, b in (x.split(":") for x in raw.split(","))}
        except ValueError:
            raise BadInput("Curve format is years:yield pairs, for example 2:3.95,10:4.45")
        if not all(0 < k <= 50 for k in c):
            raise BadInput("Curve tenors must be between 0 and 50 years")
        ex = raw == SAMPLE
        return fx.Curve(c), raw, Prov("Example curve" if ex else "Your curve", "SIMULATED" if ex else "USER")
    t = soft(lambda: macro.treasury_curve(), w)
    if t:
        c = {k: v / 100 for k, v in t[0][-1][1].items()}
        return fx.Curve(c), ",".join(f"{k:.4g}:{v * 100:g}" for k, v in c.items()), t[1]
    w.append("EXAMPLE CURVE IN USE: it is not market data. Type your own curve to get a real result.")
    return fx.Curve({float(a): float(b) / 100 for a, b in (x.split(":") for x in SAMPLE.split(","))}), SAMPLE, Prov("Example curve", "SIMULATED")


@screen("GC")
def gc(s, p, u):
    T, pr = macro.treasury_curve()
    d, c = T[-1]
    pick = [(d, "a")] + [(max((x[0] for x in T if x[0] <= str(datetime.fromisoformat(d).date() - timedelta(days=n))), default=None), k) for n, k in ((30, "b"), (90, "c"))]
    M = dict(T)
    cv = fx.Curve({k: v / 100 for k, v in c.items()})
    sr = [ser(dd, [[k, v / 100] for k, v in M[dd].items()], k_) for dd, k_ in pick if dd]
    rows = [{"t": f"{round(k * 12)}M" if k < 1 else f"{k:g}Y", "y": v / 100, "z": cv.zero(k), "f": cv.fwd(k, k + 1), "m": (v - M[pick[1][0]].get(k, v)) * 100 if pick[1][0] else None} for k, v in c.items()]
    sl = lambda a, b: [[ms(x), (y[b] - y[a]) * 100] for x, y in T if a in y and b in y]
    return doc('"c t" 1.3fr "s t" 1fr / 1.6fr 1fr', [chart("c", "Treasury par curve by maturity in years", sr, x="num", f="pct", xf="n0"), table("t", d, [col("t", "Tenor", "s"), col("y", "Par", "pct"), col("z", "Zero", "pct"), col("f", "1y forward", "pct"), col("m", "Month, bp", "n0", tone=True)], rows), chart("s", "Slope this year, basis points", [ser("2s10s", sl(2, 10)), ser("3m10y", sl(.25, 10), "b"), ser("5s30s", sl(5, 30), "c")], zero=True)], [pr])


@screen("CYCL")
def cycl(s, p, u):
    w, prov, g = [], [], {}
    for k in ("T10Y3M", "SAHMREALTIME", "INDPRO", "CPIAUCSL", "NFCI", "ICSA", "USREC"):
        r = soft(lambda: macro.fred(k), w)
        if r:
            g[k] = r[0]
            prov.append(r[1])
    if len(g) < 5:
        raise Unavailable("FRED is needed for this screen", "Allow fred.stlouisfed.org.", "outage")
    yoy = lambda x: [(d, v / x[i - 12][1] - 1) for i, (d, v) in enumerate(x) if i >= 12]
    ip, cp = yoy(g["INDPRO"]), yoy(g["CPIAUCSL"])
    up = lambda x: x[-1][1] > x[-7][1]
    reg = {(1, 0): "Expansion, easing prices", (1, 1): "Reflation", (0, 1): "Stagflation pressure", (0, 0): "Slowdown"}[(int(up(ip)), int(up(cp)))]
    ic = np.array([v for _, v in g["ICSA"][-60:]])
    sig = [("Curve: 10Y less 3M", g["T10Y3M"][-1][1], "below 0", g["T10Y3M"][-1][1] < 0), ("Sahm rule", g["SAHMREALTIME"][-1][1], "0.50 or above", g["SAHMREALTIME"][-1][1] >= .5), ("Industrial production YoY %", ip[-1][1] * 100, "below 0", ip[-1][1] < 0), ("Financial conditions (NFCI)", g["NFCI"][-1][1], "above 0", g["NFCI"][-1][1] > 0), ("Claims, 4w avg against 52w low", ic[-4:].mean() / ic[-52:].min() - 1, "above 0.20", ic[-4:].mean() / ic[-52:].min() > 1.2)]
    return doc('"k k" auto "a b" 1fr / 1fr 1fr', [table("k", f"Regime from six-month direction of growth and inflation: {reg}", [col("n", "Signal", "s"), col("v", "Now", "n2"), col("r", "Warns when", "s"), col("x", "State", "s")], [{"n": a, "v": b, "r": c, "x": "WARNING" if d else "clear", "_b": bool(d)} for a, b, c, d in sig]),
        chart("a", "10Y less 3M, percentage points", [ser("Spread", pts([ms(d) for d, _ in g["T10Y3M"]], [v for _, v in g["T10Y3M"]]))], zero=True), chart("b", "Production and CPI, year on year", [ser("Industrial production", [[ms(d), v] for d, v in ip[-300:]]), ser("CPI", [[ms(d), v] for d, v in cp[-300:]], "b")], f="pct1", zero=True)], prov, w + ["Signals describe history; none is a forecast."])


@screen("WIRP")
def wirp(s, p, u):
    w, prov = [], [USERP, MODEL]
    r = soft(lambda: macro.fred("DFF"), w)
    eff = p.n("eff", r[0][-1][1] if r else 3.63, -2, 25)
    if r:
        prov.append(r[1])
    raw = p.s("m", "2027-01-27:96.40, 2027-03-17:96.45, 2027-04-28:96.52, 2027-06-16:96.60")
    if not p.s("m"):
        w.append("EXAMPLE PRICES IN USE: type each meeting date and its month's fed funds futures price.")
        prov[0] = Prov("Example inputs", "SIMULATED")
    if not r and not p.s("eff"):
        w.append("Effective rate is an example; enter the current one.")
    import calendar
    rows, cur = [], eff
    for x in raw.split(","):
        try:
            d, px = x.strip().rsplit(":", 1)
            d, px = date.fromisoformat(d), float(px)
        except ValueError:
            raise BadInput("Format is YYYY-MM-DD:price, separated by commas")
        N = calendar.monthrange(d.year, d.month)[1]
        a, av = N - d.day, 100 - px
        late = a < 5
        post = av if late else (av * N - cur * d.day) / a
        mv = (post - cur) * 100
        k = math.floor(abs(mv) / 25)
        pr2 = abs(mv) / 25 - k
        sg = "cut" if mv < 0 else "hike"
        rows.append({"d": str(d), "px": px, "avg": av, "post": post, "mv": mv, "a": f"{k * 25}bp {sg}" if k else "no change", "pa": 1 - pr2, "b": f"{(k + 1) * 25}bp {sg}", "pb": pr2, "cum": (post - eff) * 100, "n": "late in month: approximate" if late else ""})
        cur = post
    return doc('"f f" auto "t t" auto "c c" 1fr / 1fr 1fr', [form("f", "", [field("eff", "Effective rate %", eff, w=7), field("m", "Meeting:price of that month's contract", raw, w=80)]), table("t", "Implied path", [col("d", "Meeting", "s", 11), col("px", "Price", "n4"), col("avg", "Month avg", "n4"), col("post", "Rate after", "n4"), col("mv", "Move, bp", "n2", tone=True), col("a", "Outcome A", "s"), col("pa", "Prob", "pct1"), col("b", "Outcome B", "s"), col("pb", "Prob", "pct1"), col("cum", "Cumulative, bp", "n2", tone=True), col("n", "", "s")], rows),
        chart("c", "Implied effective rate after each meeting", [ser("Rate %", [[ms(r["d"]), r["post"]] for r in rows])])], prov, w + ["Assumes moves come in 25bp steps, at most two outcomes per meeting, and no term premium."])


# ------------------------------------------------------------------ FX, commodities
@screen("FXC")
def fxc(s, p, u):
    d, pr = ghdata.usd_per()
    cc = [x.strip().upper() for x in p.s("ccy", "USD,EUR,JPY,GBP,CHF,CAD,AUD,NZD,CNY,INR").split(",")]
    bad = [c for c in cc if c != "USD" and c not in d]
    if bad:
        raise BadInput(f"Not covered: {', '.join(bad)}. Available: {', '.join(d)}")
    n = p.i("chg", 1, 1, 260)
    per = lambda c, i: 1.0 if c == "USD" else d[c][i][1]
    m = p.s("mode", "RATES")
    V = [[None if a == b else per(b, -1) / per(a, -1) if m == "RATES" else (per(b, -1) / per(a, -1)) / (per(b, -1 - n) / per(a, -1 - n)) - 1 for b in cc] for a in cc]
    rows = [{"id": f"USD{c} CURNCY", "c": c, "v": x[-1][1], "d1": x[-1][1] / x[-2][1] - 1, "m1": x[-1][1] / x[-22][1] - 1, "y1": x[-1][1] / x[-250][1] - 1} for c, x in d.items()]
    return doc('"f f" auto "h t" 1fr / 1.9fr 1fr', [form("f", "", [field("mode", "Show", m, "tabs", ["RATES", "CHANGE"]), field("chg", "Change over, obs", n, w=4), field("ccy", "Currencies", ",".join(cc), w=50)]), heat("h", "One unit of the row currency buys" if m == "RATES" else f"Row currency against column, {n}-observation change", cc, cc, V, "n4" if m == "RATES" else "pct", None if m == "RATES" else .02, plain=m == "RATES"),
        table("t", "Units per US dollar", [col("c", "Ccy", "s", 5, cmd="{id} GP"), col("v", "Rate", "n4"), col("d1", "Day", "pct", tone=True), col("m1", "Month", "pct1", tone=True), col("y1", "Year", "pct1", tone=True)], rows)], [pr])


@screen("WCRS")
def wcrs(s, p, u):
    d, pr = ghdata.usd_per()
    base = p.s("base", "USD").upper()
    if base != "USD" and base not in d:
        raise BadInput(f"No rates for {base}. Available: USD, {', '.join(sorted(d))}")
    H = {"d": 1, "w": 5, "m": 21, "q": 63, "y": 252}
    usd = lambda c, k: 1.0 if c == "USD" else d[c][-1 - k][1] if len(d[c]) > k else None          # dollars per unit
    rows = []
    for c in ["USD"] + list(d):
        if c == base:
            continue
        x = {k: (usd(c, 0) / usd(base, 0)) / (usd(c, n) / usd(base, n)) - 1 if usd(c, n) and usd(base, n) else None for k, n in H.items()}
        rows.append({"c": c, "id": f"{c}{base} CURNCY", "px": usd(c, 0) / usd(base, 0), **x})
    by = p.s("by", "MONTH")
    key = {"DAY": "d", "WEEK": "w", "MONTH": "m", "QUARTER": "q", "YEAR": "y"}.get(by, "m")
    rows.sort(key=lambda r: -(r[key] if r[key] is not None else -9))
    return doc('"f f" auto "t c" 1fr / 1.4fr 1fr', [form("f", "", [field("by", "Rank by", by, "tabs", ["DAY", "WEEK", "MONTH", "QUARTER", "YEAR"]), field("base", "Base", base, w=5)]),
        table("t", f"Spot return against {base}", [col("c", "Ccy", "s", cmd="{id} GP"), col("px", f"{base} per unit", "n6")] + [col(k, n, "pct", tone=True) for k, n in zip(H, ("1 day", "1 week", "1 month", "3 months", "1 year"))], rows, numbered=True),
        chart("c", f"{by.title()} return against {base}", [ser("Return", [[r["c"], r[key]] for r in rows if r[key] is not None])], kind="bar", x="cat", f="pct1", zero=True)], [pr], ["Horizons are 1, 5, 21, 63 and 252 published fixings. Interest is excluded."])


@screen("FXST")
def fxst(s, p, u):
    d, pr = ghdata.usd_per()
    n = p.i("n", 63, 5, 1000)
    cc = ["USD"] + list(d)
    lr = {c: 0.0 if c == "USD" else -math.log(d[c][-1][1] / d[c][-1 - n][1]) for c in cc}
    mu = sum(lr.values()) / len(lr)
    rows = []
    for c in cc:
        x = None if c == "USD" else np.array([1 / v for _, v in d[c][-260:]])
        rows.append({"c": c, "s": lr[c] - mu, "u": lr[c] if c != "USD" else None, "v": np.diff(np.log(x[-64:])).std(ddof=1) * math.sqrt(252) if x is not None else None, "r": (x[-1] - x.min()) / (x.max() - x.min()) if x is not None else None})
    rows.sort(key=lambda r: -r["s"])
    return doc('"f f" auto "t c" 1fr / 1fr 1.2fr', [form("f", "", [field("n", "Observations", n, w=5)]), table("t", "Strength against the equal-weight basket", [col("c", "Ccy", "s"), col("s", "Strength", "pct", tone=True), col("u", "Against USD", "pct", tone=True), col("v", "Volatility 3m", "pct1"), col("r", "Place in 1y range", "pct1")], rows), chart("c", "Strength", [ser("Log change", [[r["c"], r["s"]] for r in rows])], kind="bar", x="cat", f="pct1", zero=True)], [pr])


@screen("FXFM")
def fxfm(s, p, u):
    pair = p.s("pair", s.sym if s and s.cls == "CURNCY" else "EURUSD").upper()
    x = market.resolve(pair + " CURNCY")
    a, pr = market.bars(x, "1d", today() - timedelta(days=400))
    sp = p.n("spot", a[-1, 4], 1e-9)
    b_, q_ = p.n("rb", 2.5, -5, 100) / 100, p.n("rq", 4.3, -5, 100) / 100
    v = np.diff(np.log(a[:, 4])).std(ddof=1) * math.sqrt(252)
    T = [(1 / 52, "1W"), (1 / 12, "1M"), (.25, "3M"), (.5, "6M"), (1, "1Y"), (2, "2Y")]
    rows = []
    for t, n in T:
        f = sp * (1 + q_ * t) / (1 + b_ * t) if t <= 1 else sp * ((1 + q_) / (1 + b_)) ** t
        rows.append({"t": n, "f": f, "pt": (f - sp) * (100 if sp > 20 else 1e4), "lo": f * math.exp(-v * math.sqrt(t)), "hi": f * math.exp(v * math.sqrt(t))})
    pip = "Points are forward less spot, times 100 for rates above 20, otherwise times 10,000."
    return doc('"f o" auto "t c" 1fr / 1fr 1fr', [form("f", "Inputs", [field("pair", "Pair", pair, w=8), field("spot", "Spot", round(sp, 6), w=10), field("rb", f"{pair[:3]} rate %", b_ * 100, w=6), field("rq", f"{pair[3:]} rate %", q_ * 100, w=6)], cols=2), kv("o", "Carry", [(f"Long {pair[:3]} carry, a year", b_ - q_, "pct", "t"), ("Realised volatility, 1y", v, "pct1"), ("Carry / volatility", (b_ - q_) / v, "n2", "t"), ("Break-even spot in 1Y", rows[4]["f"], "n4")]),
        table("t", "Forwards", [col("t", "Tenor", "s"), col("f", "Outright", "n4"), col("pt", "Points", "n2", tone=True), col("lo", "-1 sd", "n4"), col("hi", "+1 sd", "n4")], rows), chart("c", f"{pair} spot", [ser(pair, pts(a[:, 0], a[:, 4]))])], [pr, USERP, MODEL], ["Interest rates are your inputs." if p.get("rb") else "The interest rates shown are examples: replace them with current rates.", pip, "A forward is an arbitrage value, not a forecast."])


@screen("CMDY")
def cmdy(s, p, u):
    rows, prov, sr = [], [], []
    for i, c in (("WTI COMDTY", "a"), ("BRENT COMDTY", "b"), ("NATGAS COMDTY", "c"), ("GOLD COMDTY", "d")):
        x = market.resolve(i)
        a, pr = market.bars(x, "1d", today() - timedelta(days=1830))
        prov.append(pr)
        v, mo = a[:, 4], i.startswith("GOLD")
        back = lambda n: v[-1 - n] if len(v) > n else None
        rows.append({"id": i, "n": x.name, "d": day(a[-1, 0]), "v": v[-1], "d1": None if mo else v[-1] / v[-2] - 1, "m1": v[-1] / back(1 if mo else 21) - 1, "y1": v[-1] / back(12 if mo else 250) - 1, "hi": v[-(13 if mo else 250):].max(), "lo": v[-(13 if mo else 250):].min()})
        k = a[-(13 if mo else 250):]
        sr.append(ser(x.sym, [[t, y / k[0, 4] - 1] for t, y in zip(k[:, 0], k[:, 4])], c))
    w, b = market.bars(market.resolve("WTI COMDTY"), "1d", today() - timedelta(days=730))[0], market.bars(market.resolve("BRENT COMDTY"), "1d", today() - timedelta(days=730))[0]
    B = dict(zip(b[:, 0], b[:, 4]))
    return doc('"t t" auto "a b" 1fr / 1fr 1fr', [table("t", "Spot markets, US dollars", [col("n", "Commodity", "s", cmd="{id} GP"), col("d", "As of", "s", 11), col("v", "Price"), col("d1", "Day", "pct", tone=True), col("m1", "Month", "pct1", tone=True), col("y1", "Year", "pct1", tone=True), col("hi", "1y high"), col("lo", "1y low")], rows), chart("a", "One-year change", sr, f="pct1", zero=True), chart("b", "Brent less WTI, $ a barrel", [ser("Spread", [[t, B[t] - y] for t, y in zip(w[:, 0], w[:, 4]) if t in B], "b")], zero=True)], prov, ["Spot assessments published by the EIA; gold is a monthly average."])


@screen("CCRV")
def ccrv(s, p, u):
    base = p.s("base", "ETH" if s and s.sym.startswith("ETH") else "BTC")
    f, pr = binance.futures_curve(base)
    q = market.quote(market.resolve(base + "USDT CRYPTO"))
    for r in f:
        r["basis"] = r["px"] - q["px"]
        r["ann"] = (r["px"] / q["px"]) ** (365 / r["days"]) - 1 if r["days"] > 3 else None
    dated = [r for r in f if r["days"] > 3]
    shape = "no dated contract beyond 3 days" if not dated else "contango" if dated[-1]["basis"] > 0 else "backwardation"
    return doc('"f f" auto "t c" 1fr / 1.3fr 1fr', [form("f", "", [field("base", "Underlying", base, "tabs", ["BTC", "ETH"])]), table("t", f"Coin-margined futures, spot {q['px']:,.2f}: {shape}", [col("sym", "Contract", "s"), col("expiry", "Expiry", "s", 11), col("days", "Days", "n0"), col("px", "Close"), col("basis", "Basis", "n2", tone=True), col("ann", "Annualised", "pct", tone=True), col("vol", "Contracts", "n0"), col("date", "Bar", "s", 11)], f), chart("c", "Price by days to expiry", [ser("Futures", [[r["days"], r["px"]] for r in f])], x="num", xf="n0")], [pr, q["prov"]], ["Basis compares daily closes at 00:00 UTC."])
