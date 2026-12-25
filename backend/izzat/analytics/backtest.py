"""Bar-by-bar backtester. A signal computed on bar i can only trade at the open of bar i+1.

Costs: commission per share, slippage and half-spread in basis points per side, borrow for shorts.
If one bar touches both stop and target the stop is assumed to fill first.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from ..core import BadInput
from . import series as S


@dataclass
class Cfg:
    capital: float = 25_000
    risk: float = .005              # equity fraction lost if the stop is hit
    commission: float = .005        # per share/unit
    commission_bps: float = 0       # alternative venue-style fee
    slip_bps: float = 2
    spread_bps: float = 1           # full quoted spread; half is paid per side
    borrow: float = .02             # annual, shorts only
    max_lev: float = 1.0
    stop_atr: float = 2.0
    target_r: float = 0             # take profit in multiples of risk, 0 = off
    flat_eod: bool = False
    allow_short: bool = True
    p: dict = field(default_factory=dict)


STRATS = {
    "SMA CROSS": {"fast": 20, "slow": 100}, "MOMENTUM": {"look": 90}, "MEAN REVERSION": {"n": 20, "z": 2.0}, "RSI REVERSION": {"n": 14, "lo": 30, "hi": 70},
    "BREAKOUT": {"n": 55, "exit": 20}, "ORB": {"minutes": 30}, "ORB FADE": {"minutes": 30}, "VWAP REVERSION": {"z": 2.0},
}
INTRADAY = {"ORB", "ORB FADE", "VWAP REVERSION"}


def signals(name: str, b: np.ndarray, sess: np.ndarray, p: dict) -> np.ndarray:
    """Target position -1/0/+1 decided at the CLOSE of each bar using only bars up to and including it."""
    ts, o, h, l, c, v = b.T
    n, out = len(c), np.zeros(len(b))
    if name == "SMA CROSS":
        if p["fast"] >= p["slow"]:
            raise BadInput("Fast window must be shorter than slow")
        a, z = S.sma(c, int(p["fast"])), S.sma(c, int(p["slow"]))
        return np.where(np.isnan(z), 0, np.sign(a - z))
    if name == "MOMENTUM":
        k = int(p["look"])
        out[k:] = np.sign(c[k:] / c[:-k] - 1)
        return out
    if name in ("MEAN REVERSION", "RSI REVERSION", "VWAP REVERSION"):
        if name == "MEAN REVERSION":
            u, m, d = S.boll(c, int(p["n"]), p["z"])
        elif name == "RSI REVERSION":
            r = S.rsi(c, int(p["n"]))
        else:
            m = S.vwap(h, l, c, v, sess)
        pos, dev = 0, []
        for i in range(n):
            if name == "RSI REVERSION":
                if np.isnan(r[i]):
                    continue
                pos = 1 if r[i] < p["lo"] else -1 if r[i] > p["hi"] else (0 if (pos == 1 and r[i] > 50) or (pos == -1 and r[i] < 50) else pos)
            elif name == "MEAN REVERSION":
                if np.isnan(m[i]):
                    continue
                pos = 1 if c[i] < d[i] else -1 if c[i] > u[i] else (0 if (pos == 1 and c[i] >= m[i]) or (pos == -1 and c[i] <= m[i]) else pos)
            else:
                if i and sess[i] != sess[i - 1]:
                    dev, pos = [], 0
                x = c[i] - m[i]
                dev.append(x)
                sd = np.std(dev) if len(dev) >= 12 else 0
                if sd > 0:
                    pos = 1 if x < -p["z"] * sd else -1 if x > p["z"] * sd else (0 if pos * x >= 0 else pos)
            out[i] = pos
        return out
    if name == "BREAKOUT":
        N, X, pos = int(p["n"]), int(p["exit"]), 0
        for i in range(N, n):
            if c[i] > h[i - N:i].max():
                pos = 1
            elif c[i] < l[i - N:i].min():
                pos = -1
            elif (pos == 1 and c[i] < l[i - X:i].min()) or (pos == -1 and c[i] > h[i - X:i].max()):
                pos = 0
            out[i] = pos
        return out
    if name in ("ORB", "ORB FADE"):
        sg, w = (1 if name == "ORB" else -1), p["minutes"] * 60_000
        hi = lo = t0 = 0.0
        pos = 0
        for i in range(n):
            if i == 0 or sess[i] != sess[i - 1]:
                t0, hi, lo, pos = ts[i], h[i], l[i], 0
            if ts[i] - t0 < w:
                hi, lo = max(hi, h[i]), min(lo, l[i])
            elif pos == 0:
                pos = sg if c[i] > hi else -sg if c[i] < lo else 0
            out[i] = pos
        return out
    raise BadInput(f"Unknown strategy {name}")


def simulate(b: np.ndarray, sig: np.ndarray, sess: np.ndarray, cfg: Cfg) -> dict:
    ts, o, h, l, c, _ = b.T
    at = S.atr(h, l, c, 14)
    n = len(c)
    cash, q, stop, tgt, block = cfg.capital, 0.0, 0.0, 0.0, 0
    eq, trades, cur, costs = np.empty(n), [], None, 0.0
    side_bps = (cfg.slip_bps + cfg.spread_bps / 2 + cfg.commission_bps) / 1e4
    last = np.append(sess[1:] != sess[:-1], True)

    def fill(px, dq):
        nonlocal cash, q, costs
        k = abs(dq) * px * side_bps + abs(dq) * cfg.commission
        cash -= dq * px + k
        q += dq
        costs += k
        return k

    def close(px, i, why):
        nonlocal cur
        k = fill(px, -q)
        cur["cost"] += k
        cur.update(xt=ts[i], xp=px, why=why, pnl=cur["q"] * (px - cur["ep"]) - cur["cost"], bars=i - cur["i"])
        trades.append(cur)
        cur = None

    for i in range(n):
        if i:
            if q < 0 and cfg.borrow:
                b_ = -q * c[i - 1] * cfg.borrow * (ts[i] - ts[i - 1]) / (365 * 86_400_000)
                cash -= b_
                cur["cost"] += b_
                costs += b_
            want = sig[i - 1] if cfg.allow_short else max(sig[i - 1], 0)
            if block and want != block:
                block = 0
            if cfg.flat_eod and (sess[i] != sess[i - 1] or last[i]):
                want = 0
            have = math.copysign(1, q) if q else 0
            if have and want != have:
                close(o[i], i, "SIGNAL")
                have = 0
            if want and not have and want != block and not np.isnan(at[i - 1]) and at[i - 1] > 0:
                eqn, d = cash, cfg.stop_atr * at[i - 1]
                size = min(eqn * cfg.risk / d, eqn * cfg.max_lev / o[i])
                if size > 0 and eqn > 0:
                    stop, tgt = o[i] - want * d, (o[i] + want * d * cfg.target_r) if cfg.target_r else 0
                    k = fill(o[i], want * size)
                    cur = {"i": i, "et": ts[i], "ep": o[i], "q": want * size, "cost": k, "risk": size * d}
        if q:
            s = math.copysign(1, q)
            if (s > 0 and l[i] <= stop) or (s < 0 and h[i] >= stop):
                close(min(o[i], stop) if s > 0 else max(o[i], stop), i, "STOP")     # gaps fill at the worse open
                block = s
            elif tgt and ((s > 0 and h[i] >= tgt) or (s < 0 and l[i] <= tgt)):
                close(tgt, i, "TARGET")
                block = s
            elif cfg.flat_eod and last[i]:
                close(c[i], i, "EOD")
        eq[i] = cash + q * c[i]
    if q:
        close(c[-1], n - 1, "END")
        eq[-1] = cash
    return {"eq": eq, "trades": trades, "costs": costs}


def daily(eq, sess, capital):
    """Collapse to one equity point per session so Sharpe is comparable across bar sizes."""
    last = np.append(sess[1:] != sess[:-1], True)
    e = np.insert(eq[last], 0, capital)
    return e[1:] / e[:-1] - 1


def run(name, b, sess, cfg: Cfg, af=252, sig=None) -> dict:
    sig = signals(name, b, sess, cfg.p) if sig is None else sig
    r = simulate(b, sig, sess, cfg)
    d = daily(r["eq"], sess, cfg.capital)
    m = S.perf(d, af)
    pn = np.array([t["pnl"] for t in r["trades"]])
    w, x = pn[pn > 0], pn[pn <= 0]
    m.update(trades=len(pn), win=float(len(w) / len(pn)) if len(pn) else 0, pf=float(w.sum() / -x.sum()) if len(x) and x.sum() else 0,
             expR=float(np.mean([t["pnl"] / t["risk"] for t in r["trades"]])) if len(pn) else 0, costs=r["costs"], net=float(r["eq"][-1] - cfg.capital))
    return {**r, "m": m, "daily": d, "sig": sig}


def null_test(name, b, sess, cfg, af, n=100, seed=5) -> tuple[float, np.ndarray]:
    """Circularly shift the signal by a random offset: keeps holding periods and exposure, destroys timing."""
    sig = signals(name, b, sess, cfg.p)
    real = run(name, b, sess, cfg, af, sig)["m"].get("sharpe", 0)
    rng, N = np.random.default_rng(seed), len(b)
    z = np.array([run(name, b, sess, cfg, af, np.roll(sig, int(rng.integers(N // 20, N - N // 20))))["m"].get("sharpe", 0) for _ in range(n)])
    return float((1 + (z >= real).sum()) / (n + 1)), z


def deflated_sharpe(sr, n_obs, trials, skew, kurt, af):
    """Probability the true Sharpe exceeds the best expected from `trials` zero-skill attempts (Bailey and Lopez de Prado 2014)."""
    from scipy.stats import norm
    s = sr / math.sqrt(af)
    v = 1 / max(n_obs - 1, 1)
    e = .5772156649
    s0 = math.sqrt(v) * ((1 - e) * norm.ppf(1 - 1 / trials) + e * norm.ppf(1 - 1 / (trials * math.e))) if trials > 1 else 0
    den = math.sqrt(max(1 - skew * s + (kurt + 2) / 4 * s * s, 1e-9))
    return float(norm.cdf((s - s0) * math.sqrt(n_obs - 1) / den))
