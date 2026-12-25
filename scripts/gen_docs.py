"""Write docs/FUNCTION_REGISTRY.md and docs/FEATURE_PARITY.md from the code, so they cannot drift. Run: python scripts/gen_docs.py"""
import inspect
import re
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / "backend"))
import izzat.app  # noqa: E402,F401
from izzat import registry as r  # noqa: E402
from izzat.screens.ui import SCREENS  # noqa: E402

CALC = {
    "FA": "Quarter derivation from cumulative filings, trailing sums, ratios", "GF": "Same normalised statements as FA", "ERN": "Year-on-year growth, filing lag", "DCF": "Fade DCF, WACC, reverse DCF, 3,000-draw Monte Carlo, sensitivity grid", "DDM": "Multi-stage dividend discount", "LBO": "Debt schedule, IRR, multiple of money", "MA": "Accretion and dilution", "RV": "Peer medians and percentiles",
    "EQS": "Whitelisted expression language, ranking", "GP": "Moving averages, Bollinger, VWAP, RSI, MACD, ATR", "GIP": "Intraday VWAP and studies", "BETA": "OLS regression, adjusted beta, rolling beta", "HRA": "OLS on returns or levels, residuals, Durbin-Watson", "COMP": "Rebased return, volatility, drawdown, Calmar", "SEAS": "Calendar-month means and t-statistics", "EVTS": "Mean-adjusted abnormal returns",
    "YAS": "Price and yield both ways, duration, convexity, DV01, z-spread, key rates, yield to worst", "CALL": "Ho-Lee normal short-rate lattice, option-adjusted spread", "FIW": "Portfolio duration, curve scenarios", "SWPM": "Par rate, NPV, DV01, forwards", "CDSW": "Hazard-rate CDS pricing", "FWCV": "Bootstrap, zero and forward rates", "WIRP": "Implied probability from rates you enter",
    "OVME": "Black-Scholes, binomial, Monte Carlo, first and higher Greeks, implied volatility", "OSA": "Multi-leg payoff, chance of profit, scenario grid", "OMON": "Implied volatility and Greeks from quotes", "OVDV": "Smile and term structure", "PORT": "Time-weighted return, attribution, exposure, risk contribution", "MARS": "Class shocks and replayed market episodes; VaR and expected shortfall are in PORT", "OPTM": "Minimum variance, maximum Sharpe, risk parity, frontier", "CORR": "Correlation matrix, t-statistics, rolling correlation", "HVT": "Rolling realised volatility and percentile", "LAB": "Next-open fills, costs, train/validate/holdout, shuffled-signal null test, deflated Sharpe", "TRD": "Fill rules, limits, brackets, average cost",
    "WCRS": "Cross rates and horizon returns", "FXST": "Strength against an equal-weight basket", "FXC": "Cross rates", "FXFM": "Covered interest parity", "CCRV": "Basis and annualised carry", "CMDY": "Changes and spreads", "WEC": "Growth and share", "BMAP": "Annual change", "ECST": "Transforms: change, year-on-year, z-score", "CYCL": "Inversion and drawdown indicators", "GC": "Curve change, spreads"}
TIED = {"YAS": "QuantLib, round trip", "CALL": "Analytic limits", "SWPM": "QuantLib", "CDSW": "QuantLib", "FWCV": "Reprices inputs", "FIW": "Via bond tests", "OVME": "Hull, QuantLib, finite differences", "OSA": "Payoff identities", "OMON": "Parser fixture", "PORT": "P&L and return identities", "MARS": "Screen test only", "OPTM": "Closed form", "LAB": "Look-ahead, cost and holdout tests", "EXP": "One record per configuration", "TRD": "Order-rule tests", "AUD": "Tamper test", "EQS": "Expression and injection tests",
        "RV": "Accounting identities", "CORR": "Recomputed", "BETA": "Recomputed", "HRA": "Shares BETA regression", "SEAS": "Recomputed", "HVT": "Recomputed", "WCRS": "Recomputed", "WEC": "Shares and order of magnitude", "FXC": "Triangular identity", "FA": "Fixture company", "GF": "Fixture company", "ERN": "Fixture company", "INS": "Form 4 fixture", "OWN": "13F fixture", "HDS": "13F fixture", "BTMM": "FRED fixture", "ECST": "FRED fixture", "GC": "Treasury fixture", "TOP": "RSS fixture", "N": "RSS fixture", "CN": "RSS fixture", "CATS": "Classifier cases",
        "DCF": "Closed-form cases", "DDM": "Closed-form cases", "LBO": "Closed-form cases", "PRTU": "Import and validation", "IMP": "Import and validation", "ALRT": "Browser and API", "MSG": "Two-user test", "NOTE": "API and export", "RPT": "Escaping and policy test", "SET": "Encryption test", "SHT": "API test", "GP": "Browser", "GIP": "Series tests", "HP": "Shares GP data", "COMP": "Series tests"}
ALT = {"prices": "Binance archive (free), datahub FX and commodities (free), Alpaca/Twelve Data/Alpha Vantage key for equities, or your own CSV", "sec": "SEC EDGAR (public domain)", "ghdata": "datahub open datasets", "fred": "FRED", "rss": "Official agency feeds", "treasury": "US Treasury", "user": "Your inputs", "deribit": "Deribit public API", "bnarch": "Binance archive", "finnhub": "Finnhub free key", "fredapi": "FRED free key", "local": "Stored on this machine"}
SRC = {"B": "Public university and library guides, see RESEARCH_LOG.md", "I": "Original IZZAT function"}


def ui(code):
    s = inspect.getsource(SCREENS[code])
    n = {k: len(re.findall(rf"\b{k}\(\"", s)) for k in ("form", "table", "chart", "kv", "heat", "text")}
    lab = {"form": "input strip", "kv": "figure list", "heat": "heat grid"}
    return ", ".join(f"{v} {lab.get(k, k)}{'s' if v > 1 else ''}" for k, v in n.items() if v) or "Interactive canvas chart", len(s)


def main():
    p = r.parity()
    o = ["# Function registry", "", "Generated by `python scripts/gen_docs.py` from `backend/izzat/registry.py`. Do not edit by hand.", "",
         "Every implemented function is also run by `test_every_screen_answers_honestly`, which checks that it returns placed, sourced blocks or states why it cannot. The Testing row adds anything beyond that. Complexity is the size of the screen code: S under 1.5 kB, M under 4 kB, L above.", ""]
    for g in dict.fromkeys(f.group for f in r.FNS.values()):
        o += [f"## {g.title()}", ""]
        for f in (x for x in r.FNS.values() if x.group == g):
            u, n = ui(f.code)
            alt = "; ".join(ALT.get(d.strip(), d.strip()) for d in f.data.split(",") if d.strip()) or "None needed"
            o += [f"### {f.code}: {f.name}", "", "| Field | |", "|---|---|", f"| Mnemonic | `{f.code}` |", f"| Purpose | {f.help} |", f"| Asset classes | {f.classes.title()}{' (needs a security)' if f.needs_sec else ''} |", f"| Data required | {f.data or 'none'} |",
                  f"| Calculations | {CALC.get(f.code, 'Presentation and sorting only')} |", f"| Interface | {u} |", f"| Legitimate sources | {alt} |", f"| Complexity | {'S' if n < 1500 else 'M' if n < 4000 else 'L'} |", f"| Status | {r.STATUS[f.status]} |",
                  f"| Testing | {TIED.get(f.code, 'Screen test only')} |", f"| Limitations | {f.limits or 'None recorded'} |", f"| Licensed data required | {'Yes' if f.status == 'L' else 'No'} |", f"| Source | {SRC[f.origin]} |", ""]
    o += ["## Known functions not built", "", "| Mnemonic | Purpose | Status |", "|---|---|---|"] + [f"| `{a}` | {b} | {r.STATUS[c]} |" for a, b, c in r.BACKLOG]
    (R / "docs/FUNCTION_REGISTRY.md").write_text("\n".join(o) + "\n")

    known = [f for f in r.FNS.values() if f.origin == "B"]
    q = ["# Feature parity", "", "Generated by `python scripts/gen_docs.py`.", "", "## Functional score", "",
         f"**{p['score']:.1%}** of the {p['known']} industry functions on record." if isinstance(p, dict) and "score" in p else f"`{p}`", "",
         "Method: each known industry function scores 1 if implemented and verified, 0.75 if implemented but not verified against its live source, 0.5 if partial, 0 otherwise. The score is the mean. Original IZZAT functions are excluded. "
         "The real terminal has thousands of functions, many undocumented in public. The denominator is only those found in public guides, so this is **not** a percentage of the whole Bloomberg product.", "",
         "| Status | Industry functions | Original functions |", "|---|---:|---:|"]
    for k, n in r.STATUS.items():
        q.append(f"| {n} | {sum(f.status == k for f in known) + sum(b[2] == k for b in r.BACKLOG)} | {sum(f.status == k and f.origin == 'I' for f in r.FNS.values())} |")
    q += ["", "## Matrix", "", "| Function | Name | Area | Status | Main gap |", "|---|---|---|---|---|"] + [f"| `{f.code}` | {f.name} | {f.group.title()} | {r.STATUS[f.status]} | {f.limits} |" for f in r.FNS.values()] + [f"| `{a}` | {b} |  | {r.STATUS[c]} |  |" for a, b, c in r.BACKLOG]
    (R / "docs/FEATURE_PARITY.md").write_text("\n".join(q) + "\n")
    print(p)


main()
