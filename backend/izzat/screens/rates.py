from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np

from ..analytics import fixed as fx, options as op, series as S
from ..core import BadInput, Unavailable
from ..providers import keyed, market
from .equity import soft, today
from .markets import get_curve
from .ui import *


@screen("YAS")
def yas(s, p, u):
    w = []
    settle, mat = p.d("settle", today() + timedelta(days=1)), p.d("mat", date(today().year + 10, 5, 15))
    cpn, freq, dc = p.n("cpn", 4.5, 0, 50) / 100, p.i("freq", 2), p.s("dc", "ACT/ACT")
    b = fx.Bond(settle, mat, cpn, freq, dc)
    mode = p.s("mode", "PRICE")
    if mode == "YIELD":
        y = p.n("yld", 4.5, -20, 200) / 100
        px = b.clean(y)
    else:
        px = p.n("px", 98.5, .01, 1000)
        y = b.ytm(px)
    calls = []
    for c in filter(None, (x.strip() for x in p.s("calls").split(","))):
        try:
            d, k = c.rsplit(":", 1)
            calls.append((date.fromisoformat(d), float(k)))
        except ValueError:
            raise BadInput("Calls: YYYY-MM-DD:price, separated by commas")
    face = p.n("face", 1e6, 0)
    r, wo = b.risk(y), fx.workout(b, px, calls)
    cv, raw, cp = get_curve(p, w)
    T = (mat - settle).days / 365.25
    z, by = fx.z_spread(b, px, cv), cv.par_rate(max(round(T * 2) / 2, .5))
    kr = fx.key_rates(b, cv, z)
    sc = [{"bp": h, "y": y + h / 1e4, "px": b.clean(y + h / 1e4), "ch": b.dirty(y + h / 1e4) / r["dirty"] - 1, "est": -r["modified"] * h / 1e4 + r["convexity"] * (h / 1e4) ** 2 / 2, "pl": (b.dirty(y + h / 1e4) - r["dirty"]) * face / 100} for h in (-200, -100, -50, -25, 0, 25, 50, 100, 200)]
    F = [field("mode", "Solve from", mode, "tabs", ["PRICE", "YIELD"]), field("px", "Clean price", round(px, 6), w=10), field("yld", "Yield %", round(y * 100, 6), w=10), field("cpn", "Coupon %", cpn * 100, w=7), field("mat", "Maturity", mat, w=11), field("settle", "Settlement", settle, w=11), field("freq", "Coupons a year", freq, "select", [1, 2, 4, 12]), field("dc", "Day count", dc, "select", ["ACT/ACT", "30/360"]), field("face", "Face amount", face, w=12), field("calls", "Calls date:price", p.s("calls"), w=24), field("curve", "Curve yrs:yield", raw, w=40)]
    fl = [{"d": str(d), "t": t / freq, "cf": c * face / 100, "pv": c * face / 100 / (1 + y / freq) ** t} for d, t, c in b.flows()]
    return doc('"f o k" auto "s s c" 1fr "l l c" 1fr / 1.1fr 1fr 1fr', [form("f", "Bond", F, cols=1),
        kv("o", "Price and yield", [("Clean price", px, "n6"), ("Accrued", b.accrued, "n6"), ("Dirty price", r["dirty"], "n6"), ("Accrued days", b.accrued_days, "n0"), ("Settlement amount", r["dirty"] * face / 100, "n2"), ("Yield to maturity", y, "pct4"), ("Yield to worst", wo["ytw"], "pct4"), ("Worst case", f"{wo['worst'][0]} {wo['worst'][1]}", "s"), ("Current yield", cpn * 100 / px, "pct4"), ("Annual-equivalent yield", (1 + y / freq) ** freq - 1, "pct4")]),
        kv("k", "Risk and spread", [("Macaulay duration", r["macaulay"], "n4"), ("Modified duration", r["modified"], "n4"), ("Convexity", r["convexity"], "n4"), ("DV01 per 100", r["dv01"], "n6"), ("DV01 on face", r["dv01"] * face / 100, "n2"), ("Interpolated benchmark", by, "pct4"), ("Spread to benchmark, bp", (y - by) * 1e4, "n2", "t"), ("Z-spread, bp", z * 1e4, "n2", "t")] + [(f"Key rate {k:g}y", v, "n4") for k, v in kr]),
        table("s", "Parallel yield shifts", [col("bp", "Shift, bp", "n0", tone=True), col("y", "Yield", "pct4"), col("px", "Clean", "n4"), col("ch", "Return", "pct", tone=True), col("est", "Duration + convexity", "pct", tone=True), col("pl", "P&L", "n0", tone=True)], sc),
        table("l", "Cash flows", [col("d", "Date", "s", 11), col("t", "Years", "n4"), col("cf", "Cash", "n2"), col("pv", "Present value", "n2")], fl), chart("c", "Clean price against yield", [ser("Price", [[float(x), b.clean(x)] for x in np.linspace(max(y - .04, -.01), y + .04, 60)])], x="num", xf="pct1", vline=y)], [USERP, cp, MODEL], w)


@screen("CALL")
def call(s, p, u):
    w = []
    T, c, fc, k, px, v = p.n("T", 10, 1, 30), p.n("cpn", 5.5, 0, 30) / 100, p.n("fc", 3, 0, 30), p.n("k", 100, 1, 200), p.n("px", 101, 1, 300), p.n("vol", 100, 1, 500) / 1e4
    cv, raw, cp = get_curve(p, w)
    r = fx.callable_oas(cv, T, c, fc, k, px, v)
    vs = [.0025, .005, .0075, .01, .0125, .015, .02]
    return doc('"f o" auto "t c" 1fr / 1fr 1fr', [form("f", "Callable bond", [field(a, b, x, w=w_) for a, b, x, w_ in (("T", "Years to maturity", T, 6), ("cpn", "Coupon %", c * 100, 7), ("fc", "First call, years", fc, 6), ("k", "Call price", k, 7), ("px", "Dirty price", px, 8), ("vol", "Rate volatility, bp", v * 1e4, 6), ("curve", "Curve yrs:yield", raw, 40))]),
        kv("o", "Result", [("Option-adjusted spread, bp", r["oas"] * 1e4, "n2", "t"), ("Effective duration", r["eff_dur"], "n4"), ("Effective convexity", r["eff_cvx"], "n4", "t"), ("Value without the call", r["straight"], "n4"), ("Call option value", r["option"], "n4")]),
        table("t", "Volatility sensitivity", [col("v", "Volatility, bp", "n0"), col("oas", "OAS, bp", "n2"), col("eff_dur", "Eff duration", "n4"), col("option", "Option", "n4")], [{"v": x * 1e4, **(q := fx.callable_oas(cv, T, c, fc, k, px, x)), "oas": q["oas"] * 1e4} for x in vs]),
        chart("c", "Zero curve used", [ser("Zero", [[t / 2, cv.zero(t / 2)] for t in range(1, int(T * 2) + 1)])], x="num", f="pct", xf="n0")], [USERP, cp, MODEL], w + ["Monthly Ho-Lee lattice, normal rate volatility, continuously compounded OAS, callable monthly after the first date."])


@screen("FIW")
def fiw(s, p, u):
    y0 = today().year
    raw = p.s("bonds", "; ".join(f"{y0 + n}-05-15,{c},{x},{f}" for n, c, x, f in ((2, 4, 100.2, 1e5), (4, 4, 99.8, 1e5), (6, 4.125, 99.5, 1e5), (8, 4.25, 98.9, 1e5), (10, 4.5, 99.1, 1e5))))
    st, rows, fl = p.d("settle", today() + timedelta(days=1)), [], {}
    for l in filter(None, (x.strip() for x in raw.split(";"))):
        try:
            m, c, x, f = [q.strip() for q in l.split(",")]
            b = fx.Bond(st, date.fromisoformat(m), float(c) / 100)
            x, f = float(x), float(f)
        except ValueError as e:
            raise BadInput(f"Each bond is maturity,coupon,price,face separated by semicolons. Problem: '{l}'" if not isinstance(e, BadInput) else str(e))
        y = b.ytm(x)
        r = b.risk(y)
        rows.append({"m": m, "c": float(c) / 100, "x": x, "f": f, "y": y, "mv": r["dirty"] * f / 100, "d": r["modified"], "cx": r["convexity"], "dv": r["dv01"] * f / 100, "_o": (b, y)})
        for d, _, cf in b.flows():
            fl[d.year] = fl.get(d.year, 0) + cf * f / 100
    mv = sum(r["mv"] for r in rows)
    wa = lambda k: sum(r[k] * r["mv"] for r in rows) / mv
    sc = []
    for n, g in (("Parallel +100", lambda t: .01), ("Parallel -100", lambda t: -.01), ("Bear steepener", lambda t: .01 * min(t / 10, 1)), ("Bull flattener", lambda t: -.01 * min(t / 10, 1)), ("Bear flattener", lambda t: .01 * max(1 - t / 10, 0))):
        nv = sum(b.dirty(y + g((b.mat - st).days / 365.25)) * r["f"] / 100 for r in rows for b, y in [r["_o"]])
        sc.append({"n": n, "pl": nv - mv, "r": nv / mv - 1})
    for r in rows:
        del r["_o"]
    return doc('"f f" auto "t t" 1fr "k s" auto "c c" 170px / 1fr 1fr', [form("f", "", [field("bonds", "maturity,coupon,clean price,face; ...", raw, w=110), field("settle", "Settlement", st, w=11)]), table("t", "Holdings", [col("m", "Maturity", "s", 11), col("c", "Coupon", "pct"), col("x", "Clean", "n4"), col("y", "Yield", "pct4"), col("f", "Face", "n0"), col("mv", "Market value", "n0"), col("d", "Mod duration", "n4"), col("cx", "Convexity", "n2"), col("dv", "DV01", "n2")], rows),
        kv("k", "Portfolio", [("Market value", mv, "n0"), ("Yield, value-weighted", wa("y"), "pct4"), ("Modified duration", wa("d"), "n4"), ("Convexity", wa("cx"), "n2"), ("DV01", sum(r["dv"] for r in rows), "n2")]), table("s", "Curve scenarios, instantaneous", [col("n", "Scenario", "s"), col("pl", "P&L", "n0", tone=True), col("r", "Return", "pct", tone=True)], sc), chart("c", "Cash flow by year", [ser("Cash", [[str(k), v] for k, v in sorted(fl.items())])], kind="bar", x="cat", f="big")], [USERP if p.s("bonds") else Prov("Example bonds", "SIMULATED"), MODEL], ["" if p.s("bonds") else "EXAMPLE HOLDINGS: replace them with your own bonds."])


@screen("SWPM")
def swpm(s, p, u):
    w = []
    cv, raw, cp = get_curve(p, w)
    T, n, f = p.n("T", 5, .5, 30), p.n("n", 1e7, 1), p.i("freq", 2)
    if f not in (1, 2, 4):
        raise BadInput("Payments a year: 1, 2 or 4")
    par = cv.par_rate(T, f)
    k, pay = p.n("k", round(par * 100, 4), -5, 50) / 100, p.s("side", "PAY FIXED") == "PAY FIXED"
    r = fx.swap(cv, T, k, n, f, pay)
    return doc('"f o" auto "t c" 1fr / 1fr 1fr', [form("f", "Fixed for floating", [field("side", "You", "PAY FIXED" if pay else "RECEIVE FIXED", "tabs", ["PAY FIXED", "RECEIVE FIXED"]), field("T", "Years", T, w=5), field("k", "Fixed rate %", k * 100, w=8), field("n", "Notional", n, w=13), field("freq", "Payments a year", f, "select", [1, 2, 4]), field("curve", "Curve yrs:yield", raw, w=40)]),
        kv("o", "Valuation", [("Par swap rate", r["par"], "pct4"), ("Net present value", r["npv"], "n2", "t"), ("DV01", r["dv01"], "n2", "t"), ("Annuity", r["annuity"], "n4")]), table("t", "Legs", [col("t", "Years", "n2"), col("a", "Fixed", "n2"), col("b", "Floating, implied", "n2"), col("d", "Discount", "n6")], [{"t": a, "a": b, "b": c, "d": d} for a, b, c, d in r["legs"]]),
        chart("c", "Par and forward rates", [ser("Par", [[t / 2, cv.par_rate(t / 2)] for t in range(1, 61)]), ser("6m forward", [[t / 2, cv.fwd(t / 2, t / 2 + .5)] for t in range(0, 60)], "b")], x="num", f="pct", xf="n0")], [USERP, cp, MODEL], w + ["One curve is used for projection and discounting. With a Treasury curve this ignores the swap spread."])


@screen("CDSW")
def cdsw(s, p, u):
    w = []
    cv, raw, cp = get_curve(p, w)
    T, sp, c, rec, n = p.n("T", 5, .25, 10), p.n("sp", 120, .1, 20000), p.n("cpn", 100, 0, 1000), p.n("rec", 40, 0, 95), p.n("n", 1e7, 1)
    r = fx.cds(cv, T, sp / 1e4, c / 1e4, rec / 100, n)
    xs = [30, 60, 100, 150, 200, 300, 500, 800, 1200]
    return doc('"f o" auto "t c" 1fr / 1fr 1fr', [form("f", "Protection buyer", [field(a, b, x, w=w_) for a, b, x, w_ in (("T", "Years", T, 5), ("sp", "Market spread, bp", sp, 8), ("cpn", "Running coupon, bp", c, 6), ("rec", "Recovery %", rec, 5), ("n", "Notional", n, 13), ("curve", "Curve yrs:yield", raw, 40))]),
        kv("o", "Valuation", [("Upfront paid by buyer", r["upfront"], "n0", "t"), ("Points upfront", r["points"], "pct4", "t"), ("CS01", r["cs01"], "n2"), ("Hazard rate", r["hazard"], "pct4"), ("Default probability to maturity", r["pd"], "pct"), ("Jump to default", r["jtd"], "n0"), ("Risky annuity", r["risky_annuity"], "n4")]),
        table("t", "Spread ladder", [col("s", "Spread, bp", "n0"), col("upfront", "Upfront", "n0", tone=True), col("pd", "Default prob", "pct"), col("cs01", "CS01", "n2")], [{"s": x, **fx.cds(cv, T, x / 1e4, c / 1e4, rec / 100, n)} for x in xs]),
        chart("c", "Survival probability", [ser("Survival", [[t / 4, math.exp(-r["hazard"] * t / 4)] for t in range(int(T * 4) + 1)])], x="num", f="pct1", xf="n0")], [USERP, cp, MODEL], w + ["Flat hazard rate, quarterly premium, accrued on default at mid-period. Not the ISDA standard model, so upfronts differ slightly from dealer screens."])


@screen("FWCV")
def fwcv(s, p, u):
    w = []
    cv, raw, cp = get_curve(p, w)
    ten, st = [1, 2, 3, 5, 10], [0, 1, 2, 3, 5, 10]
    return doc('"f f" auto "h c" 1fr "t c" 1fr / 1fr 1.2fr', [form("f", "", [field("curve", "Par curve, years:yield %", raw, w=90)]), heat("h", "Implied par rate: starts in (down), for (across)", [f"{a}y" if a else "Now" for a in st], [f"{b}y" for b in ten], [[2 * float(cv.df(a) - cv.df(a + b)) / float(sum(cv.df(a + i / 2) for i in range(1, 2 * b + 1))) for b in ten] for a in st], "pct4", plain=True),
        table("t", "Curve", [col("t", "Years", "n2"), col("p", "Par", "pct4"), col("z", "Zero", "pct4"), col("d", "Discount", "n6"), col("f", "6m forward", "pct4")], [{"t": t / 2, "p": cv.par_rate(t / 2), "z": cv.zero(t / 2), "d": float(cv.df(t / 2)), "f": cv.fwd(t / 2, t / 2 + .5)} for t in range(1, 61)]),
        chart("c", "Par, zero and forward", [ser("Par", [[t / 2, cv.par_rate(t / 2)] for t in range(1, 61)]), ser("Zero", [[t / 2, cv.zero(t / 2)] for t in range(1, 61)], "b"), ser("6m forward", [[t / 2, cv.fwd(t / 2, t / 2 + .5)] for t in range(0, 60)], "c")], x="num", f="pct", xf="n0")], [cp, MODEL], w)


# ------------------------------------------------------------------ options
def _spot(s, p, w, prov):
    if p.get("S"):
        prov.append(USERP)
        return p.n("S", 0, 1e-9), None
    q = soft(lambda: market.quote(s), w) if s else None
    if q:
        prov.append(q["prov"])
        a = market.bars(s, "1d", today() - timedelta(days=100))[0]
        return q["px"], float(np.diff(np.log(a[-61:, 4])).std(ddof=1) * math.sqrt(S.ann_factor(a[:, 0])))
    w.append("No price for this security: type the spot.")
    prov.append(Prov("Example spot", "SIMULATED"))
    return 100.0, None


@screen("OVME")
def ovme(s, p, u):
    w, prov = [], []
    sp, h = _spot(s, p, w, prov)
    sg = lambda x: float(f"{x:.6g}")
    K, D, r, q = p.n("K", sg(float(f"{sp:.3g}")), 1e-9), p.i("days", 60, 1, 3650), p.n("r", 4.3, -10, 50) / 100, p.n("q", 0, -50, 50) / 100
    v, cp = p.n("v", round((h or .25) * 100, 2), .1, 1000) / 100, p.s("cp", "CALL")[0]
    st = p.s("style", "AMERICAN")
    T, mkt = D / 365, p.n("mkt", 0, 0)
    g = op.bs(sp, K, T, r, q, v, cp)
    am = op.crr(sp, K, T, r, q, v, cp, True, 400)
    mc, se = op.mc(sp, K, T, r, q, v, cp, 100_000)
    iv = op.implied(mkt, sp, K, T, r, q, cp) if mkt else None
    shown = am if st == "AMERICAN" else g["price"]
    mv = [-.2, -.1, -.05, 0, .05, .1, .2]
    vs = [v * x for x in (.6, .8, 1, 1.2, 1.4)]
    xs = np.linspace(sp * .6, sp * 1.4, 80)
    if mkt and iv is None:
        w.append("That market price is outside arbitrage bounds, so no implied volatility exists.")
    return doc('"f o g" auto "h h c" 1fr / 1fr 1fr 1fr', [form("f", s.id if s else "Option", [field("cp", "Type", "CALL" if cp == "C" else "PUT", "tabs", ["CALL", "PUT"]), field("style", "Style", st, "tabs", ["AMERICAN", "EUROPEAN"]), field("S", f"Spot (blank = {sp:,.6g})", p.s("S"), w=11), field("K", "Strike", K, w=11), field("days", "Days", D, w=6), field("v", "Volatility %", v * 100, w=8), field("r", "Rate %", r * 100, w=7), field("q", "Yield %", q * 100, w=7), field("mkt", "Market price, optional", p.s("mkt"), w=9)]),
        kv("o", "Value", [("Model value", shown, "n4"), ("Black-Scholes-Merton", g["price"], "n4"), ("Lattice, American", am, "n4"), ("Early-exercise premium", max(am - op.crr(sp, K, T, r, q, v, cp, False, 400), 0), "n4"), ("Monte Carlo", f"{mc:,.4f} +/- {1.96 * se:,.4f}", "s"), ("Implied volatility", iv, "pct"), ("Break-even at expiry", K + shown * (1 if cp == "C" else -1), "n4"), ("Chance in the money", g["itm"], "pct1"), ("Realised volatility, 60 obs", h, "pct1")]),
        kv("g", "Greeks, European", [("Delta", g["delta"], "n4"), ("Gamma", g["gamma"], "n6"), ("Theta a day", g["theta"], "n4", "t"), ("Vega a point", g["vega"], "n4"), ("Rho a point", g["rho"], "n4"), ("Vanna", g["vanna"], "n6"), ("Volga", g["volga"], "n6"), ("Charm a day", g["charm"], "n6")]),
        heat("h", "Value: volatility down, spot move across", [f"{x:.0%}" for x in vs], [f"{x:+.0%}" for x in mv], [[op.crr(sp * (1 + m), K, T, r, q, x, cp, st == "AMERICAN", 150) for m in mv] for x in vs], "n2", plain=True),
        chart("c", "Value against spot", [ser("Now", [[x, op.bs(x, K, T, r, q, v, cp)["price"]] for x in xs]), ser("Half the time", [[x, op.bs(x, K, T / 2, r, q, v, cp)["price"]] for x in xs], "b"), ser("Expiry", [[x, max((x - K) * (1 if cp == "C" else -1), 0)] for x in xs], "c")], x="num", xf="n2", vline=sp)], prov + [MODEL], w + ["Rate and yield are your inputs. Lognormal model with constant volatility and continuous yield."])


@screen("OSA")
def osa(s, p, u):
    w, prov = [], []
    sp, h = _spot(s, p, w, prov)
    v, r, q, D, name = p.n("v", round((h or .25) * 100, 2), .1, 1000) / 100, p.n("r", 4.3) / 100, p.n("q", 0) / 100, p.i("days", 45, 1, 3650), p.s("tpl", "BULL CALL SPREAD")
    raw = p.s("legs")
    if not raw or name != p.s("_was", name) or p.s("days", str(D)) != p.s("_d", str(D)):
        raw = "; ".join(f"{l['q']:+g} {l['t']} {l['k']:g} {round(l['T'] * 365)}" if l["t"] != "S" else f"{l['q']:+g} S" for l in op.template(name, sp, D / 365))
    legs = []
    for x in filter(None, (y.strip() for y in raw.split(";"))):
        t = x.upper().replace("@", " ").split()
        try:
            if t[1] == "S":
                legs.append({"t": "S", "k": 0, "q": float(t[0]), "T": 0})
            else:
                legs.append({"t": {"C": "C", "P": "P"}[t[1]], "k": float(t[2]), "q": float(t[0]), "T": float(t[3]) / 365, **({"px": float(t[4])} if len(t) > 4 else {})})
        except (IndexError, ValueError, KeyError):
            raise BadInput(f"Leg '{x}': write quantity, C or P, strike, days, and optionally @ price. Example: +1 C 105 45 @ 2.10")
    if len(legs) > 6:
        raise BadInput("Up to six legs")
    z = op.strategy(legs, sp, r, q, v)
    g = z["greeks"]
    m = 1 if s and s.cls == "CRYPTO" else p.n("mult", 100, 1)
    mv = [-.15, -.1, -.05, 0, .05, .1, .15]
    H = z["horizon"]
    def val(x, t, vv):
        return sum(l["q"] * (x if l["t"] == "S" else max((1 if l["t"] == "C" else -1) * (x - l["k"]), 0) if l["T"] - t < 1e-6 else op.bs(x, l["k"], l["T"] - t, r, q, vv, l["t"])["price"]) for l in legs) - z["cost"]
    ts = [0, H / 4, H / 2, 3 * H / 4, H]
    big = lambda x: "Unlimited" if math.isinf(x) else f"{x * m:,.2f}"
    return doc('"f o" auto "c c" 1.3fr "l h" 1fr / 1fr 1fr', [form("f", s.id if s else "", [field("tpl", "Template", name, "select", op.STRATS, 18), field("legs", "Legs: qty C|P strike days [@price]; ...", raw, w=56), field("days", "Days", D, w=5), field("v", "Volatility %", v * 100, w=7), field("r", "Rate %", r * 100, w=6), field("mult", "Multiplier", m, w=5), field("S", f"Spot (blank = {sp:,.6g})", p.s("S"), w=10), field("_was", "", name, "hidden"), field("_d", "", D, "hidden")]),
        kv("o", "Position", [("Net premium", z["cost"] * m, "n2"), ("Maximum gain", big(z["max"]), "s"), ("Maximum loss", big(z["min"]), "s"), ("Break-even", ", ".join(f"{x:,.2f}" for x in z["be"]) or "none", "s"), ("Chance of profit", z["pop"], "pct1"), ("Delta", g["delta"] * m, "n4"), ("Gamma", g["gamma"] * m, "n6"), ("Theta a day", g["theta"] * m, "n2", "t"), ("Vega a point", g["vega"] * m, "n2")], 2),
        chart("c", f"Profit and loss at {round(H * 365)} days and now", [ser("First expiry", [[a, b * m] for a, b in zip(z["grid"], z["expiry"])]), ser("Now", [[a, b * m] for a, b in zip(z["grid"], z["now"])], "b")], x="num", xf="n2", zero=True, vline=sp),
        table("l", "Legs", [col("q", "Qty", "n0", tone=True), col("t", "Type", "s", 5), col("k", "Strike"), col("d", "Days", "n0"), col("price", "Price", "n4"), col("delta", "Delta", "n4"), col("theta", "Theta", "n4"), col("vega", "Vega", "n4")], [{**l, "d": l["T"] * 365} for l in z["legs"]]), heat("h", "P&L: days elapsed down, spot move across", [f"{t * 365:.0f}d" for t in ts], [f"{x:+.0%}" for x in mv], [[val(sp * (1 + x), t, v) * m for x in mv] for t in ts], "n0")], prov + [MODEL], w + ["Legs without a price use the model at one volatility. Chance of profit is risk-neutral and lognormal, not a forecast."])


def _coin(s):
    b = s.sym.replace("USDT", "") if s.cls == "CRYPTO" else ""
    if b not in ("BTC", "ETH"):
        raise Unavailable(f"No free option chain exists for {s.id}: US listed options are licensed by OPRA", "BTC and ETH chains are live. OVME, OSA and OVDV work for any security with a price.", "licence")
    return b


@screen("OMON")
def omon(s, p, u):
    ch, pr = keyed.deribit_chain(_coin(s))
    ex = sorted({c["expiry"] for c in ch})
    e = p.s("exp") if p.s("exp") in ex else ex[min(2, len(ex) - 1)]
    C = [c for c in ch if c["expiry"] == e]
    U, T, r = C[0]["u"], max((date.fromisoformat(e) - today()).days, .5) / 365, 0.0
    ks = sorted({c["strike"] for c in C})
    n = p.i("n", 12, 3, 60)
    i0 = min(range(len(ks)), key=lambda i: abs(ks[i] - U))
    ks = ks[max(0, i0 - n):i0 + n + 1]
    ix, rows = {(c["strike"], c["cp"]): c for c in C}, []
    for k in ks:
        x = {"k": k, "_b": k == min(ks, key=lambda z: abs(z - U))}
        for cp in "CP":
            c = ix.get((k, cp))
            if c:
                g = op.bs(U, k, T, r, r, c["iv"], cp) if c["iv"] > 0 else {}
                x.update({cp + "b": c["bid"], cp + "a": c["ask"], cp + "m": c["mark"], cp + "iv": c["iv"] or None, cp + "o": c["oi"], cp + "v": c["vol"], cp + "d": g.get("delta"), cp + "g": g.get("gamma"), cp + "t": g.get("theta")})
        rows.append(x)
    side = lambda cp, t: [col(cp + a, b, f) for a, b, f in (("o", "OI", "n2"), ("v", "Vol", "n2"), ("d", "Delta", "n2"), ("g", "Gamma", "n6"), ("t", "Theta", "n2"), ("iv", "IV", "pct1"), ("b", "Bid", "n2"), ("a", "Ask", "n2"))]
    tc, tp = sum(c["oi"] for c in C if c["cp"] == "C"), sum(c["oi"] for c in C if c["cp"] == "P")
    pain = min(ks, key=lambda x: sum(c["oi"] * max((x - c["strike"]) * (1 if c["cp"] == "C" else -1), 0) for c in C))
    return doc('"f f" auto "k k" auto "t t" 1fr "a b" 170px / 1fr 1fr', [form("f", "", [field("exp", "Expiry", e, "select", ex, 12), field("n", "Strikes each side", n, w=4)]), kv("k", s.id, [("Underlying future", U, "n2"), ("Days", T * 365, "n0"), ("Call OI", tc, "n2"), ("Put OI", tp, "n2"), ("Put/call OI", tp / tc if tc else None, "n2"), ("Max-pain strike", pain, "n0")], 6),
        table("t", "Calls | strike | puts", side("C", 1) + [col("k", "Strike", "n0", tone=False)] + side("P", 0)[::-1], rows, mid="k"), chart("a", "Implied volatility by strike", [ser("Calls", [[r["k"], r["Civ"]] for r in rows if r.get("Civ")]), ser("Puts", [[r["k"], r["Piv"]] for r in rows if r.get("Piv")], "b")], x="num", f="pct1", xf="n0", vline=U), chart("b", "Open interest by strike", [ser("Calls", [[f"{r['k']:g}", r.get("Co")] for r in rows], "up"), ser("Puts", [[f"{r['k']:g}", r.get("Po")] for r in rows], "dn")], kind="bar", x="cat", f="n0")], [pr, MODEL], ["Greeks are calculated here from each option's mark volatility."])


@screen("OVDV")
def ovdv(s, p, u):
    w = []
    a, pr = market.bars(s, "1d", today() - timedelta(days=p.i("days", 1095, 200, 9000)))
    af = S.ann_factor(a[:, 0])
    c, prov = a[:, 4], [pr]
    if af < 100:
        raise Unavailable("This series is monthly, too coarse for volatility analysis", kind="missing")
    cone, ls = [], []
    for n, k in ((10, "a"), (20, "b"), (60, "c"), (120, "d")):
        h = S.hv(c, n, af)
        x = h[~np.isnan(h)]
        if len(x) > 20:
            cone.append({"n": n, "now": x[-1], "min": x.min(), "p25": np.quantile(x, .25), "med": np.median(x), "p75": np.quantile(x, .75), "max": x.max(), "rk": (x[-1] - x.min()) / (x.max() - x.min()), "pc": (x < x[-1]).mean()})
            if n in (20, 120):
                ls.append(ser(f"{n} obs", pts(a[~np.isnan(h), 0], x), k))
    b = [table("t", "Realised volatility cone", [col("n", "Window", "n0"), col("now", "Now", "pct1"), col("min", "Low", "pct1"), col("p25", "25th", "pct1"), col("med", "Median", "pct1"), col("p75", "75th", "pct1"), col("max", "High", "pct1"), col("rk", "Rank", "pct1"), col("pc", "Percentile", "pct1")], cone), chart("c", "Realised volatility, annualised", ls, f="pct1"),
         chart("d", "Cone by window", [ser(k, [[r["n"], r[q]] for r in cone], z) for k, q, z in (("High", "max", "m"), ("Median", "med", "c"), ("Low", "min", "m"), ("Now", "now", "a"))], x="num", f="pct1", xf="n0")]
    ch = soft(lambda: keyed.deribit_chain(_coin(s)), w)
    if ch:
        prov.append(ch[1])
        ex = sorted({x["expiry"] for x in ch[0]})[:10]
        M = [.7, .8, .9, .95, 1, 1.05, 1.1, 1.2, 1.3]
        V = []
        for e in ex:
            q = sorted((x["strike"] / x["u"], x["iv"]) for x in ch[0] if x["expiry"] == e and x["iv"] > 0 and (x["cp"] == "C") == (x["strike"] >= x["u"]))
            V.append([float(np.interp(m, [z[0] for z in q], [z[1] for z in q])) if q and q[0][0] <= m <= q[-1][0] else None for m in M])
        b.append(heat("h", "Implied volatility surface: expiry down, strike / forward across", ex, [f"{m:.0%}" for m in M], V))
    return doc('"t t" auto "c d" 1fr "h h" auto / 1.5fr 1fr', b, prov, w)
