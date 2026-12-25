"""Portfolio accounting, VaR, contribution, optimisation and stress."""
from __future__ import annotations

import math
from datetime import date

import numpy as np
from scipy.optimize import brentq, minimize
from scipy.stats import norm

from ..core import BadInput


def positions(trades: list[dict]) -> tuple[dict, float, float]:
    """Average-cost accounting with shorts. Returns ({sec: {qty,cost,realized,income}}, cash, net external flow)."""
    pos, cash, ext = {}, 0.0, 0.0
    for t in sorted(trades, key=lambda t: (t["d"], t["id"])):
        k, q, px, fee = t["kind"], t["qty"], t["px"], t["fee"] or 0
        if k in ("DEPOSIT", "WITHDRAW"):
            a = q if k == "DEPOSIT" else -q
            cash += a
            ext += a
            continue
        p = pos.setdefault(t["sec"], {"qty": 0.0, "cost": 0.0, "realized": 0.0, "income": 0.0})
        if k == "DIVIDEND":
            cash += q * px
            p["income"] += q * px
            continue
        s = q if k == "BUY" else -q
        cash -= s * px + fee
        p["realized"] -= fee
        if p["qty"] * s >= 0:
            p["cost"] += s * px
            p["qty"] += s
        else:
            avg = p["cost"] / p["qty"]
            closed = min(abs(s), abs(p["qty"])) * math.copysign(1, p["qty"])
            p["realized"] += closed * (px - avg)
            p["qty"] += s
            if abs(p["qty"]) < 1e-12:
                p["qty"] = p["cost"] = 0.0
            elif p["qty"] * closed < 0:
                p["cost"] = p["qty"] * px
            else:
                p["cost"] = p["qty"] * avg
    return pos, cash, ext


def xirr(flows: list[tuple[date, float]]) -> float | None:
    if len(flows) < 2 or not (any(f > 0 for _, f in flows) and any(f < 0 for _, f in flows)):
        return None
    t0 = min(d for d, _ in flows)
    f = lambda r: sum(c / (1 + r) ** ((d - t0).days / 365) for d, c in flows)
    try:
        return brentq(f, -0.9999, 100)
    except ValueError:
        return None


def var_table(r: np.ndarray, value: float, level=.95) -> dict:
    q = np.quantile(r, 1 - level)
    mu, sd = r.mean(), r.std(ddof=1)
    z = norm.ppf(1 - level)
    s, k = float(((r - mu) ** 3).mean() / r.std() ** 3), float(((r - mu) ** 4).mean() / r.std() ** 4 - 3)
    zc = z + (z * z - 1) * s / 6 + (z ** 3 - 3 * z) * k / 24 - (2 * z ** 3 - 5 * z) * s * s / 36
    return {"hist": -q * value, "param": -(mu + z * sd) * value, "cf": -(mu + zc * sd) * value, "cvar": -r[r <= q].mean() * value}


def risk_contrib(w: np.ndarray, cov: np.ndarray) -> tuple[float, np.ndarray]:
    s = math.sqrt(float(w @ cov @ w))
    return s, w * (cov @ w) / s


def optimise(mu, cov, kind="MIN VARIANCE", lo=0.0, hi=1.0, rf=0.0, target=None) -> np.ndarray:
    n = len(mu)
    if hi * n < 1 - 1e-9:
        raise BadInput("Maximum weight is too small to be fully invested")
    cons = [{"type": "eq", "fun": lambda w: w.sum() - 1}]
    if target is not None:
        cons.append({"type": "eq", "fun": lambda w: w @ mu - target})
    sc = 1 / np.trace(cov) * n
    if kind == "MAX SHARPE":
        f = lambda w: -(w @ mu - rf) / math.sqrt(w @ cov @ w)
    elif kind == "RISK PARITY":
        def f(w):
            rc = w * (cov @ w)
            return float((((rc / rc.sum()) - 1 / n) ** 2).sum()) * 100
    else:
        f = lambda w: float(w @ cov @ w) * sc
    r = minimize(f, np.full(n, 1 / n), bounds=[(lo, hi)] * n, constraints=cons, method="SLSQP", options={"maxiter": 500, "ftol": 1e-12})
    if not r.success and r.status != 8:
        raise BadInput(f"Optimiser: {r.message}")
    return r.x


def frontier(mu, cov, lo=0.0, hi=1.0, n=25):
    a = float(optimise(mu, cov, lo=lo, hi=hi) @ mu)
    b = float(max(mu)) if hi >= 1 else float(np.sort(mu)[::-1][:math.ceil(1 / hi)].mean())
    out = []
    for t in np.linspace(a, b, n):
        try:
            w = optimise(mu, cov, lo=lo, hi=hi, target=t)
            out.append((math.sqrt(float(w @ cov @ w)), float(t)))
        except BadInput:
            pass
    return out
