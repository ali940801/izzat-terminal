"""Time-series statistics, technical indicators and seasonality."""
import math

import numpy as np

nan = float("nan")


def sma(x, n):
    out = np.full(len(x), nan)
    if len(x) >= n:
        c = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def ema(x, n):
    out = np.full(len(x), nan)
    if len(x) >= n:
        k = 2 / (n + 1)
        out[n - 1] = e = float(np.mean(x[:n]))
        for i in range(n, len(x)):
            e += k * (x[i] - e)
            out[i] = e
    return out


def wilder(x, n):
    out = np.full(len(x), nan)
    if len(x) >= n:
        out[n - 1] = e = float(np.mean(x[:n]))
        for i in range(n, len(x)):
            e += (x[i] - e) / n
            out[i] = e
    return out


def rsi(c, n=14):
    d = np.diff(c)
    g, l = wilder(np.maximum(d, 0), n), wilder(np.maximum(-d, 0), n)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(l == 0, np.where(g == 0, 50.0, 100.0), 100 - 100 / (1 + g / l))
    return np.insert(np.where(np.isnan(g), nan, r), 0, nan)


def macd(c, f=12, s=26, sig=9):
    m = ema(c, f) - ema(c, s)
    ok = ~np.isnan(m)
    e = np.full(len(c), nan)
    e[ok] = ema(m[ok], sig)
    return m, e


def boll(c, n=20, k=2):
    m = sma(c, n)
    s = np.sqrt(np.maximum(sma(c * c, n) - m * m, 0))
    return m + k * s, m, m - k * s


def atr(h, l, c, n=14):
    pc = np.insert(c[:-1], 0, c[0])
    return wilder(np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))), n)


def stoch(h, l, c, n=14, d=3):
    k = np.full(len(c), nan)
    for i in range(n - 1, len(c)):
        a, b = h[i - n + 1:i + 1].max(), l[i - n + 1:i + 1].min()
        k[i] = 100 * (c[i] - b) / (a - b) if a > b else 50
    return k, sma(np.nan_to_num(k), d)


def vwap(h, l, c, v, sess):
    tp, out = (h + l + c) / 3, np.full(len(c), nan)
    pv = vv = 0.0
    for i in range(len(c)):
        if i == 0 or sess[i] != sess[i - 1]:
            pv = vv = 0.0
        pv += tp[i] * v[i]
        vv += v[i]
        out[i] = pv / vv if vv else c[i]
    return out


def ann_factor(ts_ms) -> float:
    """Observations per year, inferred from the median gap (handles monthly, business-day and 7-day series)."""
    g = np.median(np.diff(ts_ms)) / 86_400_000
    if 0.9 <= g <= 1.1:
        span = (ts_ms[-1] - ts_ms[0]) / 86_400_000
        return 365.25 if len(ts_ms) > .95 * span else 252
    return 365.25 / g


def hv(c, n, af):
    r = np.diff(np.log(c))
    out = np.full(len(c), nan)
    for i in range(n, len(c)):
        out[i] = r[i - n:i].std(ddof=1) * math.sqrt(af)
    return out


def ols(x, y):
    """y = a + b x with standard errors."""
    X = np.column_stack([np.ones(len(x)), x])
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    dof = len(y) - 2
    s2 = float(e @ e) / dof
    se = np.sqrt(np.diag(s2 * np.linalg.inv(X.T @ X)))
    r2 = 1 - float(e @ e) / float(((y - y.mean()) ** 2).sum())
    return {"a": b[0], "b": b[1], "se_a": se[0], "se_b": se[1], "t": b[1] / se[1], "r2": r2, "s": math.sqrt(s2), "n": len(y)}


def drawdown(eq):
    return eq / np.maximum.accumulate(eq) - 1


def perf(r, af, rf=0.0) -> dict:
    """Return statistics from periodic simple returns; rf is an annual rate."""
    r = np.asarray(r, float)
    if len(r) < 2:
        return {}
    eq = np.cumprod(1 + r)
    ex = r - rf / af
    sd, dd = r.std(ddof=1), math.sqrt(float(np.mean(np.minimum(ex, 0) ** 2)))
    mdd = float(drawdown(np.insert(eq, 0, 1.0)).min())
    cagr = eq[-1] ** (af / len(r)) - 1 if eq[-1] > 0 else -1
    return {"total": eq[-1] - 1, "cagr": cagr, "vol": sd * math.sqrt(af), "sharpe": ex.mean() / sd * math.sqrt(af) if sd > 0 else 0.0,
            "sortino": ex.mean() / dd * math.sqrt(af) if dd > 0 else 0.0, "mdd": mdd, "calmar": cagr / -mdd if mdd < 0 else 0.0, "best": r.max(), "worst": r.min(),
            "skew": float(((r - r.mean()) ** 3).mean() / r.std() ** 3) if sd > 0 else 0, "kurt": float(((r - r.mean()) ** 4).mean() / r.std() ** 4 - 3) if sd > 0 else 0, "hit": float((r > 0).mean())}
