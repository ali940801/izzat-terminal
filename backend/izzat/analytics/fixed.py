"""Fixed income: bond maths, curves, spreads, callable lattice, swaps and CDS. Yields/coupons are decimals; prices per 100."""
from __future__ import annotations

import calendar
import math
from datetime import date

import numpy as np
from scipy.optimize import brentq

from ..core import BadInput


def add_months(d: date, m: int, eom: bool = False) -> date:
    y, mm = divmod(d.month - 1 + m, 12)
    y, mm = d.year + y, mm + 1
    last = calendar.monthrange(y, mm)[1]
    return date(y, mm, last if eom else min(d.day, last))


def schedule(settle: date, mat: date, freq: int) -> tuple[date, list[date]]:
    if mat <= settle:
        raise BadInput("Maturity must be after settlement")
    eom = mat.day == calendar.monthrange(mat.year, mat.month)[1]
    out, i = [mat], 1
    while True:
        d = add_months(mat, -12 // freq * i, eom)
        if d <= settle:
            return d, out[::-1]
        out.append(d)
        i += 1


def d30(a: date, b: date) -> int:
    d1 = min(a.day, 30)
    d2 = 30 if b.day == 31 and d1 == 30 else b.day
    return (b.year - a.year) * 360 + (b.month - a.month) * 30 + d2 - d1


class Bond:
    def __init__(self, settle: date, mat: date, cpn: float, freq: int = 2, dc: str = "ACT/ACT", redemption: float = 100):
        if freq not in (1, 2, 4, 12):
            raise BadInput("Frequency must be 1, 2, 4 or 12")
        self.settle, self.mat, self.cpn, self.freq, self.dc, self.red = settle, mat, cpn, freq, dc, redemption
        self.prev, self.dates = schedule(settle, mat, freq)
        nxt = self.dates[0]
        if dc == "30/360":
            acc, per = d30(self.prev, settle), 360 / freq
        else:
            acc, per = (settle - self.prev).days, (nxt - self.prev).days
        self.acc_frac = acc / per
        self.w = 1 - self.acc_frac
        self.accrued = 100 * cpn / freq * self.acc_frac
        self.accrued_days = acc

    def flows(self) -> list[tuple[date, float, float]]:
        """(date, periods from settlement, cash)"""
        c, n = 100 * self.cpn / self.freq, len(self.dates)
        return [(d, self.w + i, c + (self.red if i == n - 1 else 0)) for i, d in enumerate(self.dates)]

    def dirty(self, y: float) -> float:
        fl = self.flows()
        if len(fl) == 1:      # street convention: simple interest in the final coupon period
            return fl[0][2] / (1 + y / self.freq * self.w)
        return sum(cf / (1 + y / self.freq) ** t for _, t, cf in fl)

    def clean(self, y: float) -> float:
        return self.dirty(y) - self.accrued

    def ytm(self, clean: float) -> float:
        if clean <= 0:
            raise BadInput("Price must be positive")
        return brentq(lambda y: self.clean(y) - clean, -0.9 * self.freq if clean > 1000 else -0.5, 20, xtol=1e-13)

    def risk(self, y: float) -> dict:
        p, h = self.dirty(y), 1e-4
        mac = sum(t / self.freq * cf / (1 + y / self.freq) ** t for _, t, cf in self.flows()) / p
        up, dn = self.dirty(y + h), self.dirty(y - h)
        return {"macaulay": mac, "modified": (dn - up) / (2 * h * p), "convexity": (up + dn - 2 * p) / (h * h * p), "dv01": (dn - up) / 2, "dirty": p}


def workout(b: Bond, clean: float, calls: list[tuple[date, float]]) -> dict:
    ytm = b.ytm(clean)
    res = [("Maturity", b.mat, 100.0, ytm)]
    for d, px in calls:
        if b.settle < d < b.mat:
            res.append(("Call", d, px, Bond(b.settle, d, b.cpn, b.freq, b.dc, px).ytm(clean)))
    worst = min(res, key=lambda r: r[3])
    return {"ytm": ytm, "all": res, "ytw": worst[3], "worst": worst}


class Curve:
    """Zero curve bootstrapped from semiannual par yields; log-linear in discount factors between nodes."""

    def __init__(self, par: dict[float, float]):
        pts = sorted((t, y) for t, y in par.items())
        if len(pts) < 2:
            raise BadInput("Need at least two curve points")
        self.par = pts
        ts, ys = zip(*pts)
        T, D = [0.0], [1.0]
        for t, y in pts:                       # bills: simple semiannual-equivalent
            if t < 0.5:
                T.append(t)
                D.append((1 + y / 2) ** (-2 * t))
        ann = 0.0
        for i in range(1, int(round(ts[-1] * 2)) + 1):
            t, y = i / 2, float(np.interp(i / 2, ts, ys))
            d = (1 - y / 2 * ann) / (1 + y / 2)
            ann += d
            T.append(t)
            D.append(d)
        self.T, self.lnD = np.array(T), np.log(np.array(D))

    def df(self, t):
        t = np.asarray(t, float)
        out = np.interp(t, self.T, self.lnD)
        far = t > self.T[-1]
        if np.any(far):
            f = -(self.lnD[-1] - self.lnD[-2]) / (self.T[-1] - self.T[-2])
            out = np.where(far, self.lnD[-1] - f * (t - self.T[-1]), out)
        return np.exp(out)

    def zero(self, t, comp=2):
        d = float(self.df(t))
        return -math.log(d) / t if comp == 0 else comp * (d ** (-1 / (comp * t)) - 1)

    def fwd(self, a, b, comp=2):
        r = float(self.df(a) / self.df(b))
        return comp * (r ** (1 / (comp * (b - a))) - 1)

    def par_rate(self, T, freq=2):
        t = np.arange(1, int(round(T * freq)) + 1) / freq
        d = self.df(t)
        return float(freq * (1 - d[-1]) / d.sum())


def z_spread(b: Bond, clean: float, cv: Curve) -> float:
    fl, target = b.flows(), clean + b.accrued
    t = np.array([(d - b.settle).days / 365.25 for d, _, _ in fl])
    c = np.array([x[2] for x in fl])
    z = np.array([cv.zero(max(x, 1e-3)) for x in t])
    return brentq(lambda s: float((c * (1 + (z + s) / 2) ** (-2 * t)).sum()) - target, -0.5, 5, xtol=1e-12)


def key_rates(b: Bond, cv: Curve, spread: float, keys=(0.5, 2, 5, 10, 20, 30), bump=1e-4) -> list[tuple[float, float]]:
    fl = b.flows()
    t = np.array([(d - b.settle).days / 365.25 for d, _, _ in fl])
    c = np.array([x[2] for x in fl])
    z = np.array([cv.zero(max(x, 1e-3)) for x in t]) + spread
    pv = lambda zz: float((c * (1 + zz / 2) ** (-2 * t)).sum())
    p0, out = pv(z), []
    for i, k in enumerate(keys):
        w = np.interp(t, keys, [1.0 if j == i else 0.0 for j in range(len(keys))])
        out.append((k, (pv(z - bump * w) - pv(z + bump * w)) / (2 * bump * p0)))
    return out


# --------------------------------------------------------------- callable bond, Ho-Lee normal short-rate lattice
def lattice_price(cv: Curve, cf: np.ndarray, call: np.ndarray, dt: float, vol: float, oas: float) -> float:
    """cf[i], call[i] at step i=1..n (call = inf when not callable). Drift is calibrated so zero-coupon bonds reprice exactly."""
    n = len(cf) - 1
    q, rates = np.array([1.0]), []
    for i in range(n):
        x = vol * math.sqrt(dt) * (2 * np.arange(i + 1) - i)
        tgt = float(cv.df((i + 1) * dt))
        theta = math.log(float((q * np.exp(-x * dt)).sum()) / tgt) / dt
        r = theta + x
        rates.append(r)
        e = 0.5 * q * np.exp(-r * dt)
        nq = np.zeros(i + 2)
        nq[:-1] += e
        nq[1:] += e
        q = nq
    v = np.full(n + 1, cf[n])
    for i in range(n - 1, -1, -1):
        v = np.exp(-(rates[i] + oas) * dt) * 0.5 * (v[:-1] + v[1:])
        if i > 0:
            v = np.minimum(v, call[i]) + cf[i]
    return float(v[0])


def callable_oas(cv: Curve, T: float, cpn: float, first_call: float, call_px: float, price: float, vol: float = 0.01, per_year: int = 12) -> dict:
    n, dt = int(round(T * per_year)), 1 / per_year
    if n < 2:
        raise BadInput("Maturity too short for the lattice")
    cf, call = np.zeros(n + 1), np.full(n + 1, np.inf)
    step = per_year // 2
    for i in range(n, 0, -step):
        cf[i] = 50 * cpn
    cf[n] += 100
    for i in range(1, n):
        if i * dt >= first_call - 1e-9:
            accrued = 50 * cpn * (((i - n) % step) / step)
            call[i] = call_px + accrued
    nocall = np.full(n + 1, np.inf)
    f = lambda s, c=call: lattice_price(cv, cf, c, dt, vol, s)
    oas = brentq(lambda s: f(s) - price, -0.3, 2)
    h = 1e-3
    class Sh:
        def __init__(s, d): s.d = d
        def df(s, t): return cv.df(t) * np.exp(-s.d * np.asarray(t))
    up, dn = lattice_price(Sh(h), cf, call, dt, vol, oas), lattice_price(Sh(-h), cf, call, dt, vol, oas)
    straight = f(oas, nocall)
    return {"oas": oas, "eff_dur": (dn - up) / (2 * h * price), "eff_cvx": (up + dn - 2 * price) / (h * h * price), "straight": straight, "option": straight - price}


# --------------------------------------------------------------- swaps
def swap(cv: Curve, T: float, fixed: float, notional: float, freq: int = 2, pay_fixed: bool = True) -> dict:
    """Single-curve par swap: floating leg = 1 - D(T)."""
    t = np.arange(1, int(round(T * freq)) + 1) / freq
    def pv(c):
        d = c.df(t)
        return notional * ((1 - d[-1]) - fixed / freq * d.sum()) * (1 if pay_fixed else -1)
    d = cv.df(t)
    up = Curve({a: b + 1e-4 for a, b in cv.par})
    dn = Curve({a: b - 1e-4 for a, b in cv.par})
    fw = [cv.fwd(max(x - 1 / freq, 0), x, freq) for x in t]
    return {"npv": pv(cv), "par": cv.par_rate(T, freq), "annuity": float(d.sum() / freq), "dv01": (pv(up) - pv(dn)) / 2,
            "legs": [(float(x), fixed / freq * notional, f / freq * notional, float(y)) for x, f, y in zip(t, fw, d)]}


# --------------------------------------------------------------- CDS, constant hazard, quarterly premiums
def cds_legs(cv: Curve, T: float, h: float, rec: float, spread: float) -> tuple[float, float]:
    n = int(round(T * 4))
    prem = prot = 0.0
    for i in range(1, n + 1):
        a, b = (i - 1) / 4, i / 4
        sa, sb, dm = math.exp(-h * a), math.exp(-h * b), float(cv.df((a + b) / 2))
        prem += spread * .25 * (float(cv.df(b)) * sb + 0.5 * dm * (sa - sb))
        prot += (1 - rec) * dm * (sa - sb)
    return prem, prot


def cds(cv: Curve, T: float, mkt_spread: float, coupon: float = 0.01, rec: float = 0.4, notional: float = 1e7) -> dict:
    if not 0 <= rec < 1 or mkt_spread <= 0:
        raise BadInput("Spread must be positive and recovery between 0 and 1")
    f = lambda s: brentq(lambda h: cds_legs(cv, T, h, rec, s)[0] - cds_legs(cv, T, h, rec, s)[1], 1e-9, 20)
    h = f(mkt_spread)
    val = lambda hh: (lambda a: (a[1] - a[0]) * notional)(cds_legs(cv, T, hh, rec, coupon))
    v = val(h)
    return {"hazard": h, "upfront": v, "points": v / notional, "pd": 1 - math.exp(-h * T), "cs01": val(f(mkt_spread + 1e-4)) - v,
            "jtd": (1 - rec) * notional - v, "risky_annuity": cds_legs(cv, T, h, rec, 1.0)[0]}
