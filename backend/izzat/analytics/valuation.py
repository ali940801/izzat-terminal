"""Corporate valuation: DCF, reverse DCF, DDM, residual income, LBO, Monte Carlo."""
import numpy as np
from scipy.optimize import brentq

from ..core import BadInput


def wacc(rf, beta, erp, kd, tax, e, d):
    ke = rf + beta * erp
    w = e / (e + d) if e + d > 0 else 1
    return {"ke": ke, "kd_at": kd * (1 - tax), "we": w, "wacc": w * ke + (1 - w) * kd * (1 - tax)}


def dcf(rev, g, gT, margin, marginT, tax, reinv, w, tg, net_debt, shares, years=10, mid=True) -> dict:
    """Growth and EBIT margin fade linearly to terminal values. reinv = net reinvestment as a share of NOPAT."""
    if w <= tg:
        raise BadInput("WACC must exceed terminal growth")
    if shares <= 0:
        raise BadInput("Share count must be positive")
    rows, pv, r = [], 0.0, rev
    for i in range(1, years + 1):
        f = (i - 1) / max(years - 1, 1)
        gi, m = g + (gT - g) * f, margin + (marginT - margin) * f
        r *= 1 + gi
        nopat = r * m * (1 - tax)
        fcf = nopat * (1 - reinv)
        t = i - .5 if mid else i
        d = (1 + w) ** -t
        pv += fcf * d
        rows.append({"y": i, "g": gi, "rev": r, "m": m, "ebit": r * m, "nopat": nopat, "fcf": fcf, "df": d, "pv": fcf * d})
    tfcf = rows[-1]["fcf"] * (1 + tg)
    tv = tfcf / (w - tg)
    pvtv = tv * (1 + w) ** -(years - .5 if mid else years)
    ev = pv + pvtv
    return {"rows": rows, "pv": pv, "tv": tv, "pvtv": pvtv, "ev": ev, "equity": ev - net_debt, "ps": (ev - net_debt) / shares, "tvshare": pvtv / ev if ev else 0}


def reverse_dcf(price, **kw):
    f = lambda g: dcf(g=g, **kw)["ps"] - price
    try:
        return brentq(f, -.5, 1.5)
    except ValueError:
        return None


def ddm(d0, g1, n, g2, ke):
    if ke <= g2:
        raise BadInput("Cost of equity must exceed terminal growth")
    pv, d = 0.0, d0
    for i in range(1, n + 1):
        d *= 1 + g1
        pv += d / (1 + ke) ** i
    return pv + d * (1 + g2) / (ke - g2) / (1 + ke) ** n


def residual_income(b0, roe, payout, ke, n, fade=.6):
    v, b, ri = b0, b0, 0.0
    for i in range(1, n + 1):
        ri = b * (roe - ke)
        v += ri / (1 + ke) ** i
        b *= 1 + roe * (1 - payout)
    return v + ri * fade / (1 + ke - fade) / (1 + ke) ** n


def lbo(ebitda, entry, exit_, lev, rate, g, tax, capex, da, years=5, sweep=1.0, fees=.02):
    ev = ebitda * entry
    debt0 = debt = ebitda * lev
    eq = ev * (1 + fees) - debt
    if eq <= 0:
        raise BadInput("Leverage exceeds the purchase price")
    rows, e, cash = [], ebitda, 0.0
    for y in range(1, years + 1):
        e *= 1 + g
        i = debt * rate
        fcf = e - i - max(e - e * da - i, 0) * tax - e * capex
        pay = min(max(fcf, 0) * sweep, debt)
        debt -= pay
        cash += fcf - pay
        rows.append({"y": y, "ebitda": e, "interest": i, "fcf": fcf, "paydown": pay, "debt": debt, "lev": debt / e, "cov": e / i if i else None})
    x = e * exit_ - debt + cash
    moic = x / eq
    return {"rows": rows, "ev": ev, "equity": eq, "debt": debt0, "exit": x, "moic": moic, "irr": moic ** (1 / years) - 1 if moic > 0 else -1}


def monte_carlo(base: dict, sd_g=.03, sd_m=.03, sd_w=.01, n=5000, seed=11):
    z = np.random.default_rng(seed).standard_normal((n, 3))
    out = []
    for a, b, c in z:
        k = dict(base)
        k["g"] += a * sd_g
        k["marginT"] += b * sd_m
        k["w"] = max(k["w"] + c * sd_w, k["tg"] + .01)
        out.append(dcf(**k)["ps"])
    return np.array(out)
