"""Option pricing. Black-Scholes-Merton with continuous yield, CRR lattice, Monte Carlo, multi-leg analysis."""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

from ..core import BadInput

N, n_ = norm.cdf, norm.pdf


def _chk(S, K, T, v):
    if S <= 0 or K <= 0 or T <= 0 or v <= 0:
        raise BadInput("Spot, strike, time and volatility must be positive")


def bs(S, K, T, r, q, v, cp="C") -> dict:
    """Greeks per unit; theta per calendar day, vega/rho per 1 point (0.01)."""
    _chk(S, K, T, v)
    sg, st = (1 if cp == "C" else -1), math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + v * v / 2) * T) / (v * st)
    d2 = d1 - v * st
    dq, dr = math.exp(-q * T), math.exp(-r * T)
    price = sg * (S * dq * N(sg * d1) - K * dr * N(sg * d2))
    gamma = dq * n_(d1) / (S * v * st)
    vega = S * dq * n_(d1) * st
    theta = -S * dq * n_(d1) * v / (2 * st) - sg * r * K * dr * N(sg * d2) + sg * q * S * dq * N(sg * d1)
    return {"price": price, "delta": sg * dq * N(sg * d1), "gamma": gamma, "vega": vega / 100, "theta": theta / 365, "rho": sg * K * T * dr * N(sg * d2) / 100,
            "vanna": -dq * n_(d1) * d2 / v / 100, "volga": vega * d1 * d2 / v / 1e4,
            "charm": (sg * q * dq * N(sg * d1) - dq * n_(d1) * (2 * (r - q) * T - d2 * v * st) / (2 * T * v * st)) / 365, "itm": N(sg * d2), "d1": d1, "d2": d2}


def implied(price, S, K, T, r, q, cp="C") -> float | None:
    _chk(S, K, T, 1)
    sg = 1 if cp == "C" else -1
    lo = max(0.0, sg * (S * math.exp(-q * T) - K * math.exp(-r * T)))
    hi = S * math.exp(-q * T) if cp == "C" else K * math.exp(-r * T)
    if not lo < price < hi:
        return None
    f = lambda v: bs(S, K, T, r, q, v, cp)["price"] - price
    try:
        return brentq(f, 1e-4, 10, xtol=1e-10)
    except ValueError:
        return None


def crr(S, K, T, r, q, v, cp="C", american=True, steps=500) -> float:
    _chk(S, K, T, v)
    dt = T / steps
    u = math.exp(v * math.sqrt(dt))
    p = (math.exp((r - q) * dt) - 1 / u) / (u - 1 / u)
    if not 0 < p < 1:
        raise BadInput("Lattice is unstable for these inputs; raise volatility or steps")
    sg, disc = (1 if cp == "C" else -1), math.exp(-r * dt)
    s = S * u ** (2 * np.arange(steps + 1) - steps)
    x = np.maximum(sg * (s - K), 0)
    for i in range(steps - 1, -1, -1):
        x = disc * (p * x[1:] + (1 - p) * x[:-1])
        if american:
            x = np.maximum(x, sg * (S * u ** (2 * np.arange(i + 1) - i) - K))
    return float(x[0])


def mc(S, K, T, r, q, v, cp="C", paths=200_000, seed=7) -> tuple[float, float]:
    """Antithetic Monte Carlo: (price, standard error)."""
    _chk(S, K, T, v)
    z = np.random.default_rng(seed).standard_normal(paths // 2)
    f = lambda z: np.maximum((1 if cp == "C" else -1) * (S * np.exp((r - q - v * v / 2) * T + v * math.sqrt(T) * z) - K), 0)
    x = math.exp(-r * T) * (f(z) + f(-z)) / 2
    return float(x.mean()), float(x.std(ddof=1) / math.sqrt(len(x)))


STRATS = ["LONG CALL", "LONG PUT", "COVERED CALL", "PROTECTIVE PUT", "BULL CALL SPREAD", "BEAR PUT SPREAD", "STRADDLE", "STRANGLE", "IRON CONDOR", "BUTTERFLY", "CALENDAR", "DIAGONAL"]


def template(name: str, S: float, T: float) -> list[dict]:
    mag = 10 ** math.floor(math.log10(S)) / 20
    k = lambda m: round(S * m / mag) * mag
    L = lambda t, m, q, tt=T: {"t": t, "k": k(m) if t != "S" else 0, "q": q, "T": tt}
    return {"LONG CALL": [L("C", 1, 1)], "LONG PUT": [L("P", 1, 1)], "COVERED CALL": [L("S", 1, 1), L("C", 1.05, -1)], "PROTECTIVE PUT": [L("S", 1, 1), L("P", .95, 1)],
            "BULL CALL SPREAD": [L("C", 1, 1), L("C", 1.1, -1)], "BEAR PUT SPREAD": [L("P", 1, 1), L("P", .9, -1)], "STRADDLE": [L("C", 1, 1), L("P", 1, 1)],
            "STRANGLE": [L("C", 1.1, 1), L("P", .9, 1)], "IRON CONDOR": [L("P", .85, 1), L("P", .9, -1), L("C", 1.1, -1), L("C", 1.15, 1)],
            "BUTTERFLY": [L("C", .9, 1), L("C", 1, -2), L("C", 1.1, 1)], "CALENDAR": [L("C", 1, -1), L("C", 1, 1, 2 * T)], "DIAGONAL": [L("C", 1.05, -1), L("C", 1, 1, 2 * T)]}[name]


def strategy(legs: list[dict], S: float, r: float, q: float, v: float) -> dict:
    """legs: {t: C|P|S, k, q, T, v?, px?}. P&L at the nearest expiry; later legs are repriced with their own vol."""
    if not legs:
        raise BadInput("Add at least one leg")
    opt = [l for l in legs if l["t"] != "S"]
    H = min([l["T"] for l in opt], default=.25)
    cost, g = 0.0, dict.fromkeys(("delta", "gamma", "theta", "vega", "rho"), 0.0)
    det = []
    for l in legs:
        if l["t"] == "S":
            px, gr = S, {"delta": 1}
        else:
            gr = bs(S, l["k"], l["T"], r, q, l.get("v") or v, l["t"])
            px = l.get("px") or gr["price"]
        cost += l["q"] * px
        for k in g:
            g[k] += l["q"] * gr.get(k, 0)
        det.append({**l, "price": px, **{k: gr.get(k, 0) for k in g}})
    def value(x, t):
        tot = 0.0
        for l in legs:
            if l["t"] == "S":
                tot += l["q"] * x
            elif l["T"] - t < 1e-9:
                tot += l["q"] * max((1 if l["t"] == "C" else -1) * (x - l["k"]), 0)
            else:
                tot += l["q"] * bs(max(x, 1e-6), l["k"], l["T"] - t, r, q, l.get("v") or v, l["t"])["price"]
        return tot
    ks = [l["k"] for l in opt] or [S]
    grid = np.unique(np.concatenate([np.linspace(min(S * .5, min(ks) * .8), max(S * 1.5, max(ks) * 1.2), 241), ks]))
    pnl, now = np.array([value(x, H) - cost for x in grid]), np.array([value(x, 0) - cost for x in grid])
    be = [float(a - fa * (b - a) / (fb - fa)) for a, b, fa, fb in zip(grid, grid[1:], pnl, pnl[1:]) if fa * fb < 0]
    up = sum(l["q"] for l in legs if l["t"] in "CS")
    tail = [value(1e-6, H) - cost]
    mx, mn = max(pnl.max(), *tail), min(pnl.min(), *tail)
    sd = v * math.sqrt(H)
    cdf = lambda x: N((math.log(x / S) - (r - q - v * v / 2) * H) / sd)
    edge = [1e-9] + be + [float("inf")]
    pop = 0.0
    for a, b in zip(edge, edge[1:]):
        mid = (a + b) / 2 if b != float("inf") else (a if a > 1e-6 else S) * 2
        if value(max(mid, 1e-6), H) - cost > 0:
            pop += (1 if b == float("inf") else cdf(b)) - (cdf(a) if a > 1e-8 else 0)
    return {"cost": cost, "greeks": g, "legs": det, "grid": grid, "expiry": pnl, "now": now, "be": be, "max": math.inf if up > 0 else mx, "min": -math.inf if up < 0 else mn, "pop": pop, "horizon": H}
