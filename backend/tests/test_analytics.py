"""Numerical validation: independent library (QuantLib), published textbook values and mathematical identities."""
import math
from datetime import date

import numpy as np
import pytest
import QuantLib as ql

from izzat.analytics import backtest as bt, fixed as fx, options as op, risk, series as S, valuation as va


def qd(d): return ql.Date(d.day, d.month, d.year)


@pytest.mark.parametrize("settle,mat,cpn,y,freq", [
    (date(2026, 3, 17), date(2036, 2, 15), .045, .0472, 2), (date(2026, 8, 31), date(2031, 8, 31), .0375, .041, 2), (date(2026, 1, 20), date(2056, 11, 15), .0525, .03, 2), (date(2025, 6, 2), date(2030, 10, 1), .02, .055, 1)])
def test_bond_vs_quantlib(settle, mat, cpn, y, freq):
    b = fx.Bond(settle, mat, cpn, freq)
    per = ql.Period(12 // freq, ql.Months)
    eom = (mat + (date(2, 1, 2) - date(2, 1, 1))).day == 1
    sch = ql.Schedule(qd(fx.add_months(mat, -12 * 32, eom)), qd(mat), per, ql.NullCalendar(), ql.Unadjusted, ql.Unadjusted, ql.DateGeneration.Backward, eom)
    dc = ql.ActualActual(ql.ActualActual.ISMA, sch)
    ql.Settings.instance().evaluationDate = qd(settle)
    q = ql.FixedRateBond(0, 100, sch, [cpn], dc)
    f = ql.Annual if freq == 1 else ql.Semiannual
    assert b.accrued == pytest.approx(q.accruedAmount(qd(settle)), abs=1e-9)
    assert b.clean(y) == pytest.approx(q.cleanPrice(y, dc, ql.Compounded, f, qd(settle)), abs=1e-7)
    ir, r = ql.InterestRate(y, dc, ql.Compounded, f), b.risk(y)
    assert r["modified"] == pytest.approx(ql.BondFunctions.duration(q, ir, ql.Duration.Modified, qd(settle)), rel=1e-5)
    assert r["macaulay"] == pytest.approx(ql.BondFunctions.duration(q, ir, ql.Duration.Macaulay, qd(settle)), rel=1e-6)
    assert r["convexity"] == pytest.approx(ql.BondFunctions.convexity(q, ir, qd(settle)), rel=1e-4)
    assert b.ytm(b.clean(y)) == pytest.approx(y, abs=1e-10)


def test_30_360_against_quantlib():
    dc = ql.Thirty360(ql.Thirty360.BondBasis)
    for a, b in [((2026, 1, 31), (2026, 3, 31)), ((2026, 2, 28), (2026, 8, 31)), ((2025, 5, 15), (2025, 11, 30))]:
        assert fx.d30(date(*a), date(*b)) == dc.dayCount(qd(date(*a)), qd(date(*b)))


CV = fx.Curve({.25: .043, .5: .0425, 1: .041, 2: .039, 5: .04, 10: .044, 30: .049})


def test_curve_reprices_par():
    for T, y in [(1, .041), (2, .039), (5, .04), (10, .044), (30, .049)]:
        assert CV.par_rate(T) == pytest.approx(y, abs=1e-12)
    flat = fx.Curve({.5: .05, 30: .05})
    assert flat.zero(10) == pytest.approx(.05, abs=1e-12) and flat.fwd(5, 10) == pytest.approx(.05, abs=1e-12)


def test_zspread_roundtrip_and_krd_sum():
    b = fx.Bond(date(2026, 6, 15), date(2036, 6, 15), .05)
    t = np.array([(d - b.settle).days / 365.25 for d, _, _ in b.flows()]); c = np.array([f[2] for f in b.flows()])
    px = sum(ci * (1 + (CV.zero(ti) + .0123) / 2) ** (-2 * ti) for ci, ti in zip(c, t))
    s = fx.z_spread(b, px, CV)
    assert s == pytest.approx(.0123, abs=1e-9)
    assert sum(k for _, k in fx.key_rates(b, CV, s)) == pytest.approx(b.risk(b.ytm(px))["modified"], rel=.01)


def test_lattice():
    straight = sum(2.5 * float(CV.df(i / 2)) for i in range(1, 21)) + 100 * float(CV.df(10))
    r = fx.callable_oas(CV, 10, .05, 99, 100, straight, vol=.012)
    assert r["oas"] == pytest.approx(0, abs=1e-8) and abs(r["option"]) < 1e-8
    c = fx.callable_oas(CV, 10, .05, 3, 100, straight - 2, vol=.012)
    assert c["option"] > 0 and c["eff_dur"] < r["eff_dur"] and c["eff_cvx"] < r["eff_cvx"]


def test_swap_and_cds():
    s = fx.swap(CV, 5, CV.par_rate(5), 1e6)
    assert s["npv"] == pytest.approx(0, abs=1e-6) and 400 < s["dv01"] < 500
    c = fx.cds(CV, 5, .01, .01)
    assert c["upfront"] == pytest.approx(0, abs=1e-3)
    assert c["hazard"] == pytest.approx(.01 / .6, rel=.01)          # credit triangle
    ts = ql.FlatForward(0, ql.NullCalendar(), .04, ql.Actual365Fixed())
    flat = fx.Curve({.5: 2 * (math.exp(.02) - 1), 30: 2 * (math.exp(.02) - 1)})
    today = ql.Settings.instance().evaluationDate
    haz = ql.FlatHazardRate(0, ql.NullCalendar(), ql.QuoteHandle(ql.SimpleQuote(.03)), ql.Actual365Fixed())
    sch = ql.MakeSchedule(today, today + ql.Period(5, ql.Years), ql.Period(3, ql.Months))
    q = ql.CreditDefaultSwap(ql.Protection.Buyer, 1e6, .01, sch, ql.Unadjusted, ql.Actual365Fixed())
    q.setPricingEngine(ql.MidPointCdsEngine(ql.DefaultProbabilityTermStructureHandle(haz), .4, ql.YieldTermStructureHandle(ts)))
    prem, prot = fx.cds_legs(flat, 5, .03, .4, .01)
    assert (prot - prem) * 1e6 == pytest.approx(q.NPV(), rel=.005)


def test_bs_published_and_quantlib():
    # Hull, Options Futures and Other Derivatives: S=42 K=40 r=10% v=20% T=0.5 -> call 4.76, put 0.81
    assert op.bs(42, 40, .5, .1, 0, .2, "C")["price"] == pytest.approx(4.76, abs=.005)
    assert op.bs(42, 40, .5, .1, 0, .2, "P")["price"] == pytest.approx(.81, abs=.005)
    for cp, t in (("C", ql.Option.Call), ("P", ql.Option.Put)):
        T = .75
        g = op.bs(100, 105, T, .04, .015, .27, cp)
        d0 = ql.Date(1, 1, 2026); ql.Settings.instance().evaluationDate = d0
        dc, cal = ql.Actual360(), ql.NullCalendar()                       # 270/360 = 0.75 exactly
        h = lambda x: ql.YieldTermStructureHandle(ql.FlatForward(d0, x, dc))
        pr = ql.BlackScholesMertonProcess(ql.QuoteHandle(ql.SimpleQuote(100)), h(.015), h(.04), ql.BlackVolTermStructureHandle(ql.BlackConstantVol(d0, cal, .27, dc)))
        q = ql.VanillaOption(ql.PlainVanillaPayoff(t, 105), ql.EuropeanExercise(d0 + 270)); q.setPricingEngine(ql.AnalyticEuropeanEngine(pr))
        assert g["price"] == pytest.approx(q.NPV(), rel=1e-9) and g["delta"] == pytest.approx(q.delta(), rel=1e-9) and g["gamma"] == pytest.approx(q.gamma(), rel=1e-9)
        assert g["vega"] * 100 == pytest.approx(q.vega(), rel=1e-9) and g["rho"] * 100 == pytest.approx(q.rho(), rel=1e-9) and g["theta"] * 365 == pytest.approx(q.theta(), rel=1e-8)
        assert op.implied(g["price"], 100, 105, T, .04, .015, cp) == pytest.approx(.27, abs=1e-8)


@pytest.mark.parametrize("cp", "CP")
def test_higher_greeks_fd(cp):
    a = (100, 95, .6, .03, .01, .3, cp); h = 1e-4
    f = lambda i, d: op.bs(*[x + (d if j == i else 0) if not isinstance(x, str) else x for j, x in enumerate(a)])
    g = op.bs(*a)
    assert g["vanna"] == pytest.approx((f(5, h)["delta"] - f(5, -h)["delta"]) / (2 * h) / 100, rel=1e-5)
    assert g["volga"] == pytest.approx((f(5, h)["vega"] - f(5, -h)["vega"]) / (2 * h) / 100, rel=1e-5)
    assert g["charm"] == pytest.approx(-(f(2, h)["delta"] - f(2, -h)["delta"]) / (2 * h) / 365, rel=1e-5)


def test_american_and_mc():
    # Hull 5-step example family: American put S=50 K=50 r=10% v=40% T=5/12 converges to about 4.283
    assert op.crr(50, 50, 5 / 12, .1, 0, .4, "P", True, 2000) == pytest.approx(4.283, abs=.003)
    e = op.bs(100, 100, 1, .05, 0, .2, "C")["price"]
    assert op.crr(100, 100, 1, .05, 0, .2, "C", True, 1000) == pytest.approx(e, abs=.01)
    p, se = op.mc(100, 100, 1, .05, 0, .2)
    assert abs(p - e) < 4 * se


def test_strategies():
    s = op.strategy([{"t": "C", "k": 100, "q": 1, "T": .25, "px": 5}, {"t": "C", "k": 110, "q": -1, "T": .25, "px": 2}], 100, .04, 0, .2)
    assert s["cost"] == 3 and s["be"] == [pytest.approx(103)] and s["max"] == pytest.approx(7) and s["min"] == pytest.approx(-3)
    assert op.strategy([{"t": "C", "k": 100, "q": -1, "T": .25}], 100, .04, 0, .2)["min"] == -math.inf
    for n in op.STRATS:
        x = op.strategy(op.template(n, 49212, .2), 49212, .04, 0, .5)
        assert 0 <= x["pop"] <= 1
    lc = op.strategy([{"t": "C", "k": 100, "q": 1, "T": .5}], 100, .03, 0, .25)
    b = op.bs(100, lc["be"][0], .5, .03, 0, .25, "C")
    assert lc["pop"] == pytest.approx(b["itm"], abs=1e-6)


def test_indicators():
    c = np.array([44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28])
    assert S.rsi(c)[14] == pytest.approx(70.46, abs=.15)            # widely published Wilder example
    x = np.arange(1.0, 11)
    assert S.sma(x, 3)[2] == 2 and S.ema(x, 3)[2] == 2 and S.ema(x, 3)[3] == 3
    r = S.ols(x, 2 + 3 * x + np.array([.1, -.1] * 5))
    assert r["b"] == pytest.approx(3, abs=.02)
    assert S.perf([.1, -.5, .2], 1)["mdd"] == pytest.approx(-.5)


def test_portfolio_accounting():
    T = lambda i, k, q, p, s="X", f=0: {"id": i, "d": f"2026-01-{i:02d}", "kind": k, "sec": s, "qty": q, "px": p, "fee": f}
    pos, cash, ext = risk.positions([T(1, "DEPOSIT", 10000, 1), T(2, "BUY", 100, 10), T(3, "BUY", 100, 20), T(4, "SELL", 150, 30), T(5, "SELL", 100, 25), T(6, "DIVIDEND", 10, 1)])
    p = pos["X"]
    assert p["qty"] == -50 and p["realized"] == pytest.approx(150 * 15 + 50 * 10) and p["cost"] == -50 * 25 and p["income"] == 10
    assert cash == 10000 - 1000 - 2000 + 4500 + 2500 + 10 and ext == 10000
    # accounting identity: equity change = realised + unrealised + income
    assert cash + p["qty"] * 22 - ext == pytest.approx(p["realized"] + p["qty"] * 22 - p["cost"] + p["income"])
    assert risk.xirr([(date(2025, 1, 1), -100), (date(2026, 1, 1), 110)]) == pytest.approx(.1)


def test_risk_and_opt():
    cov = np.array([[.04, .006], [.006, .09]]); mu = np.array([.08, .12])
    w = risk.optimise(mu, cov)
    assert w[0] == pytest.approx((.09 - .006) / (.04 + .09 - .012), abs=1e-4)     # closed form
    ms = np.linalg.solve(cov, mu); ms /= ms.sum()
    assert risk.optimise(mu, cov, "MAX SHARPE") == pytest.approx(ms, abs=1e-3)
    rp = risk.optimise(mu, cov, "RISK PARITY"); assert rp[0] / rp[1] == pytest.approx(.3 / .2, abs=.01)
    s, rc = risk.risk_contrib(w, cov); assert rc.sum() == pytest.approx(s)
    r = np.random.default_rng(1).normal(0, .01, 200000); v = risk.var_table(r, 1e6)
    assert v["hist"] == pytest.approx(16449, rel=.02) and v["param"] == pytest.approx(16449, rel=.02) and v["cvar"] == pytest.approx(20627, rel=.02)


def test_valuation():
    k = dict(rev=100, gT=.03, margin=.2, marginT=.2, tax=.25, reinv=.3, w=.1, tg=.03, net_debt=0, shares=1, mid=False)
    # constant growth collapses to Gordon: FCF1/(w-g)
    assert va.dcf(g=.03, **k)["ev"] == pytest.approx(100 * 1.03 * .2 * .75 * .7 / .07)
    assert va.reverse_dcf(va.dcf(g=.123, **k)["ps"], **k) == pytest.approx(.123)
    assert va.ddm(2, .04, 5, .04, .09) == pytest.approx(2 * 1.04 / .05)
    assert va.residual_income(50, .1, .4, .1, 10) == pytest.approx(50)           # ROE = cost of equity -> book value
    l = va.lbo(100, 10, 10, 5, .08, .05, .25, .3, .2)
    assert l["moic"] == pytest.approx((1 + l["irr"]) ** 5) and l["rows"][-1]["debt"] < l["debt"]


def _bars(n=3000, seed=3):
    r = np.random.default_rng(seed); c = 100 * np.exp(np.cumsum(r.normal(0, .01, n))); o = np.insert(c[:-1], 0, 100)
    return np.column_stack([np.arange(n) * 86_400_000.0, o, np.maximum(o, c) * 1.003, np.minimum(o, c) * .997, c, np.full(n, 1e6)])


@pytest.mark.parametrize("name", list(bt.STRATS))
def test_no_lookahead(name):
    b = _bars(600); sess = np.arange(600) // (1 if name not in bt.INTRADAY else 50); p = bt.STRATS[name]
    full = bt.signals(name, b, sess, p)
    for cut in (200, 377, 500):
        assert np.array_equal(full[:cut], bt.signals(name, b[:cut], sess[:cut], p))


def test_backtest_costs_and_noise():
    b = _bars(); sess = np.arange(len(b))
    free = bt.run("SMA CROSS", b, sess, bt.Cfg(commission=0, slip_bps=0, spread_bps=0, borrow=0, p=bt.STRATS["SMA CROSS"]))
    paid = bt.run("SMA CROSS", b, sess, bt.Cfg(p=bt.STRATS["SMA CROSS"]))
    assert paid["m"]["net"] < free["m"]["net"] and free["costs"] == 0
    assert sum(t["pnl"] for t in paid["trades"]) == pytest.approx(paid["m"]["net"], abs=1e-6)     # ledger ties to equity
    pv, _ = bt.null_test("SMA CROSS", b, sess, bt.Cfg(p=bt.STRATS["SMA CROSS"]), 252, 40)
    assert pv > .02                                                                                # random walk: no edge
