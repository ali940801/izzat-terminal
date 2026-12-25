"""Function registry: the single source for the command parser, menus, HELP, FUNCTION_REGISTRY.md and parity scoring."""
from __future__ import annotations

from dataclasses import dataclass

# Status codes: V verified, U implemented but not verified against its live source, P partial, L needs licensed data, N not implemented, X not reproducible
STATUS = {"V": "Implemented and verified", "U": "Implemented but awaiting verification", "P": "Partially implemented", "L": "Requires licensed data", "I": "Requires additional infrastructure",
          "N": "Not yet implemented", "X": "Not legally or technically reproducible"}


@dataclass(frozen=True)
class Fn:
    code: str
    name: str
    group: str
    needs_sec: bool
    classes: str            # asset classes, or ALL
    status: str
    data: str
    help: str
    limits: str = ""
    origin: str = "B"       # B: industry mnemonic documented in public university guides, I: original to IZZAT


E_, C_, G_ = "EQUITY", "CRYPTO", "ALL"
_R = [
    # equity research
    ("DES", "Security description", "EQUITY", 1, G_, "P", "sec, ghdata", "Who the issuer is, classification, latest reported figures and recent filings.", "Executive and board lists are not extracted."),
    ("FA", "Financial analysis", "EQUITY", 1, E_, "V", "sec", "Statements and ratios, annual, quarterly or trailing twelve months, latest or as first reported, with a point-in-time date.", "US XBRL filers since about 2009; company-specific tags can be missed."),
    ("GP", "Price graph", "CHARTS", 1, G_, "V", "prices", "Interactive history: candles, OHLC, line, area, log scale, studies, comparison and drawings."),
    ("GIP", "Intraday graph", "CHARTS", 1, G_, "V", "prices", "Same chart engine at 1 to 60 minutes.", "Crypto without a key; equities need Alpaca or Twelve Data."),
    ("HP", "Historical prices", "CHARTS", 1, G_, "V", "prices", "Date-ranged price table with period statistics and export."),
    ("RV", "Relative valuation", "EQUITY", 1, E_, "P", "ghdata, prices", "Peers in the same sub-industry on size, margins and returns; multiples where a price source exists.", "S&P 500 universe."),
    ("EE", "Earnings estimates", "EQUITY", 1, E_, "L", "finnhub", "Reported against consensus EPS by quarter.", "Consensus is proprietary. Finnhub's free tier gives the last four quarters."),
    ("ANR", "Analyst recommendations", "EQUITY", 1, E_, "L", "finnhub", "Distribution of buy, hold and sell ratings by month.", "Needs a Finnhub key; no broker-level history."),
    ("GF", "Fundamental graph", "EQUITY", 1, E_, "V", "sec", "Any reported line or ratio through time, for one company or against others."),
    ("ERN", "Earnings history", "EQUITY", 1, E_, "V", "sec", "Quarterly EPS, revenue, growth and filing lag."),
    ("DVD", "Dividend analysis", "EQUITY", 1, E_, "V", "sec", "Dividends per share, growth, payout and cover.", "Per-period totals from filings, not ex-dates."),
    ("OWN", "Ownership", "EQUITY", 1, E_, "V", "sec", "Insider holdings plus 13D and 13G filers.", "A complete holder list needs the bulk 13F file; use HDS by manager."),
    ("HDS", "13F manager holdings", "EQUITY", 0, G_, "V", "sec", "A manager's disclosed US long positions and change on the prior quarter.", "Filed up to 45 days after quarter end; excludes shorts and most non-US holdings."),
    ("INS", "Insider transactions", "EQUITY", 1, E_, "V", "sec", "Form 4 purchases and sales.", "", "I"),
    ("SPLC", "Supply chain", "EQUITY", 1, E_, "U", "sec", "Map of customers and suppliers, each line backed by a sentence in an annual report.", "Only relationships that a US annual report names. Private and most foreign companies are absent."),
    ("FIL", "Filings browser", "EQUITY", 1, E_, "V", "sec", "All EDGAR filings, filterable by form.", "", "I"),
    ("FDIF", "Filing change detector", "EQUITY", 1, E_, "U", "sec", "Sentences added to and removed from risk factors or MD&A between the two latest 10-Ks.", "", "I"),
    ("EQS", "Equity screener", "EQUITY", 0, G_, "V", "ghdata", "Boolean and formula screening with ranking, presets and saved screens.", "S&P 500, last fiscal year. Price-based fields need a price source."),
    ("BI", "Industry analysis", "EQUITY", 0, G_, "P", "ghdata", "Sector and sub-industry aggregates, margins and concentration.", "Data only; no proprietary analyst research."),
    ("COMP", "Comparative returns", "CHARTS", 1, G_, "V", "prices", "Rebased performance of up to eight securities."),
    ("BETA", "Beta", "EQUITY", 1, G_, "V", "prices", "Regression beta against any benchmark, raw and Blume-adjusted, with error bands and rolling window."),
    ("HRA", "Historical regression", "QUANT", 1, G_, "V", "prices", "Regress one security on another, on returns or levels."),
    ("DCF", "Discounted cash flow", "VALUATION", 1, G_, "V", "sec, ghdata, user", "Editable DCF with scenarios, WACC, sensitivity, reverse DCF and Monte Carlo.", "", "I"),
    ("DDM", "Dividend and residual income", "VALUATION", 0, G_, "V", "user", "Two-stage dividend discount and residual income models.", "User inputs."),
    ("LBO", "Leveraged buyout", "VALUATION", 0, G_, "V", "user", "Sources, debt paydown, IRR and MOIC with a sensitivity grid.", "User inputs.", "I"),
    # news
    ("TOP", "Top news", "NEWS", 0, G_, "U", "rss, sec", "Latest items from official feeds."),
    ("N", "News search", "NEWS", 0, G_, "U", "rss, sec", "Search the local archive."),
    ("CN", "Company news", "NEWS", 1, E_, "U", "sec, tradingview", "Filings and current headlines for one issuer."),
    ("CATS", "Catalyst scanner", "NEWS", 0, G_, "U", "rss, sec", "New items scored by category, direction, confidence and conflicting signals.", "Rule-based classification; accuracy is not yet measured on a labelled set.", "I"),
    ("EVTS", "Event study", "NEWS", 1, G_, "V", "prices", "Abnormal return around dates you supply, with significance.", "", "I"),
    # macro
    ("WEI", "World indices", "MACRO", 0, G_, "P", "fred, ghdata", "Index levels by region.", "Index data is licensed; covers what FRED republishes."),
    ("WEC", "World economy comparison", "MACRO", 0, G_, "V", "ghdata", "GDP and inflation across countries.", "World Bank annual data."),
    ("ECO", "Economic calendar", "MACRO", 0, G_, "P", "fredapi", "Upcoming US statistical releases.", "Consensus forecasts are proprietary; actual and prior are in ECST."),
    ("ECST", "Economic statistics", "MACRO", 0, G_, "V", "fred", "US indicators by theme with changes."),
    ("ECFC", "Economic forecasts", "MACRO", 0, G_, "L", "-", "Consensus forecasts.", "Proprietary survey data."),
    ("WIRP", "Rate probabilities", "MACRO", 0, G_, "P", "fred, user", "Implied meeting move and probability from fed funds futures prices you enter.", "CME settlement prices are licensed, so prices are typed in."),
    ("BTMM", "Money markets", "MACRO", 0, G_, "V", "fred, treasury", "Policy rates, bills, Treasury curve and credit spreads."),
    ("GC", "Yield curve", "MACRO", 0, G_, "V", "treasury", "Treasury par, zero and forward curves against earlier dates."),
    ("CYCL", "Business cycle", "MACRO", 0, G_, "V", "fred", "Recession signals and a growth and inflation regime map.", "", "I"),
    ("BMAP", "Economic map", "MACRO", 0, G_, "V", "ghdata", "Country heatmap of growth or inflation.", "Grid, not geography."),
    # fx and commodities
    ("FXC", "Currency matrix", "FX", 0, G_, "V", "ghdata", "Cross rates and changes for 22 currencies.", "Fed H.10 daily noon rates."),
    ("FXFM", "FX forwards", "FX", 0, G_, "P", "ghdata, user", "Covered-parity forwards and carry from spot and your rates.", "Model values. Forecast surveys are proprietary."),
    ("WCRS", "World currency ranker", "FX", 0, G_, "V", "ghdata", "Spot return of every currency against your base over five horizons."),
    ("FXST", "Currency strength", "FX", 0, G_, "V", "ghdata", "Strength ranking, volatility and distance from range.", "", "I"),
    ("CMDY", "Commodity monitor", "COMMODITY", 0, G_, "V", "ghdata", "Spot energy and gold with changes.", "Exchange futures are licensed.", "I"),
    ("CCRV", "Futures curve", "COMMODITY", 0, G_, "P", "bnarch", "Dated futures, basis, annualised carry and curve shape.", "BTC and ETH; exchange commodity futures are licensed."),
    ("SEAS", "Seasonality", "CHARTS", 1, G_, "V", "prices", "Average return by calendar month and year grid.", "", "I"),
    # fixed income
    ("YAS", "Yield and spread", "FIXED INCOME", 0, G_, "V", "user, treasury", "Price to yield and back, accrued, duration, convexity, DV01, Z-spread, key rates, yield to worst."),
    ("CALL", "Callable bond OAS", "FIXED INCOME", 0, G_, "V", "user, treasury", "Option-adjusted spread on a calibrated Ho-Lee lattice.", "", "I"),
    ("FIW", "Bond worksheet", "FIXED INCOME", 0, G_, "V", "user", "Several bonds or a ladder: yields, risk and scenarios."),
    ("SRCH", "Bond search", "FIXED INCOME", 0, G_, "L", "-", "Bond universe search.", "Corporate and municipal reference data is licensed."),
    ("CRPR", "Credit ratings", "FIXED INCOME", 1, E_, "L", "-", "Agency ratings.", "Ratings are licensed by the agencies."),
    ("CDSW", "Credit default swap", "FIXED INCOME", 0, G_, "V", "user, treasury", "Upfront, CS01, hazard rate and default probability.", "Flat hazard; spreads typed in."),
    ("SWPM", "Swap pricer", "FIXED INCOME", 0, G_, "V", "user, treasury", "Par rate, value, DV01 and cash flows.", "Single curve."),
    ("FWCV", "Forward curve", "FIXED INCOME", 0, G_, "V", "user, treasury", "Bootstrapped zeros, discount factors and forward matrix."),
    # derivatives
    ("OMON", "Option monitor", "OPTIONS", 1, G_, "P", "deribit", "Calls and puts around the strike with implied volatility and Greeks.", "BTC and ETH from Deribit. US equity chains need OPRA-licensed data."),
    ("OVME", "Option pricer", "OPTIONS", 1, G_, "V", "user, prices", "European, American and Monte Carlo values, Greeks and implied volatility."),
    ("OVDV", "Volatility analysis", "OPTIONS", 1, G_, "P", "prices, deribit", "Realised volatility cone; implied surface where a chain exists."),
    ("OSA", "Strategy builder", "OPTIONS", 1, G_, "V", "user, prices", "Up to six legs: payoff, break-evens, probability and scenario grid."),
    # portfolio
    ("PRTU", "Portfolio administration", "PORTFOLIO", 0, G_, "V", "user", "Portfolios, trades, cash and CSV import."),
    ("PORT", "Portfolio analysis", "PORTFOLIO", 0, G_, "V", "user, prices", "Holdings, P&L, returns, benchmark, VaR, risk contribution and stress."),
    ("MARS", "Multi-asset risk", "PORTFOLIO", 0, G_, "V", "user, prices", "Shock and historical-window scenarios for a portfolio."),
    ("OPTM", "Portfolio optimiser", "PORTFOLIO", 0, G_, "V", "prices", "Efficient frontier, minimum variance, maximum Sharpe and risk parity.", "", "I"),
    ("HVT", "Volatility table", "PORTFOLIO", 0, G_, "V", "prices", "Realised volatility over seven windows, with the place of today's reading in its own history."),
    ("CORR", "Correlation matrix", "PORTFOLIO", 0, G_, "V", "prices", "Return correlation for a basket."),
    # quant and execution
    ("LAB", "Strategy laboratory", "QUANT", 1, G_, "V", "prices", "Backtests with costs, chronological splits, a locked holdout, null tests and an experiment ledger.", "", "I"),
    ("EXP", "Experiment ledger", "QUANT", 0, G_, "V", "user", "Every backtest that was run, including failures.", "", "I"),
    ("TRD", "Paper trading", "EXECUTION", 0, G_, "V", "prices", "Market, limit, stop, stop-limit and bracket orders with risk checks and a kill switch.", "Simulated fills. No live-broker connection exists.", "I"),
    ("AUD", "Audit log", "EXECUTION", 0, G_, "V", "user", "Hash-chained record of orders and settings.", "", "I"),
    # corporate
    ("MA", "Mergers and acquisitions", "CORPORATE", 0, G_, "U", "sec", "Deal filings and a merger-arbitrage calculator.", "Public filings only, no deal database."),
    ("IPO", "New issues", "CORPORATE", 0, G_, "V", "sec", "Recent S-1, F-1 and 424B4 filings."),
    # utilities
    ("W", "Watchlist", "UTILITY", 0, G_, "V", "prices", "Quote monitor for your list."),
    ("ALRT", "Alerts", "UTILITY", 0, G_, "V", "prices, news", "Price, change and keyword alerts with desktop and webhook delivery."),
    ("MSG", "Messages", "UTILITY", 0, G_, "V", "user", "Mail between users of this installation.", "Not connected to any outside network."),
    ("NOTE", "Research notes", "UTILITY", 0, G_, "V", "user", "Notes, tagged to a security.", "", "I"),
    ("RPT", "Report writer", "UTILITY", 1, G_, "V", "all", "Versioned research report with sources, printable to PDF.", "", "I"),
    ("ASK", "Research assistant", "UTILITY", 0, G_, "P", "all, ollama", "Plain-language questions answered from terminal data; optional local model.", "Deterministic routing by default; model output is labelled.", "I"),
    ("IMP", "Import prices", "UTILITY", 0, G_, "V", "user", "Load your own OHLCV CSV for any security.", "", "I"),
    ("DATA", "Data sources", "UTILITY", 0, G_, "V", "-", "Provider health, quotas, licences and cache.", "", "I"),
    ("SET", "Settings", "UTILITY", 0, G_, "V", "-", "API keys, encrypted at rest, and preferences.", "", "I"),
    ("SHT", "Spreadsheet link", "UTILITY", 0, G_, "V", "-", "IZZAT_ functions for Excel, Google Sheets and Python.", "", "I"),
    ("KEYS", "Keyboard", "UTILITY", 0, G_, "V", "-", "Shortcut reference.", "", "I"),
    ("CLK", "World clocks", "UTILITY", 0, G_, "V", "-", "Market sessions by exchange.", "Regular hours only; holidays are not applied.", "I"),
    ("MENU", "Function menu", "UTILITY", 0, G_, "V", "-", "All functions by group."),
    ("HELP", "Help", "UTILITY", 0, G_, "V", "-", "Documentation for any function."),
]
FNS: dict[str, Fn] = {r[0]: Fn(r[0], r[1], r[2], bool(r[3]), *r[4:8], *(r[8:])) for r in _R}
ALIASES = {"CF": "FIL", "HELPDESK": "HELP", "BLOTTER": "TRD", "SCREEN": "EQS", "WACC": "DCF", "QUIT": "MENU", "NEWS": "TOP", "CALENDAR": "ECO", "WATCH": "W", "IB": "MSG", "GPO": "GP", "SETTINGS": "SET", "MAP": "SPLC", "SUPPLY": "SPLC"}
# Documented industry functions known about but not built: kept so parity is measured against a real denominator.
BACKLOG = [("MOST", "Most active securities", "L"), ("IMAP", "Intraday sector heatmap", "L"), ("TSOX", "Fixed income order entry", "X"), ("EMSX", "Equity execution management", "X"), ("ALLQ", "Dealer bond quotes", "X"),
           ("DDIS", "Debt maturity distribution", "N"), ("CAST", "Capital structure", "N"), ("MGMT", "Management profiles", "N"), ("ESG", "Sustainability scores", "L"), ("NI", "News by topic", "N"), ("EVT", "Corporate events calendar", "N"),
           ("CACS", "Corporate actions", "N"), ("TRA", "Total return analysis", "N"), ("PC", "Peer correlation", "N"), ("CTM", "Contract table", "L"), ("GLCO", "Global commodity prices", "L"),
           ("COT", "Commitments of traders", "N"), ("NIM", "New bond issues", "L"), ("LEAG", "League tables", "L"), ("FSRC", "Fund search", "L"), ("SKEW", "Volatility skew", "N"),
           ("VCA", "Volatility comparison", "N"), ("PEOP", "People search", "X"), ("POSH", "Classifieds", "X"), ("AV", "Media broadcasts", "X"), ("CRVF", "Curve finder", "N"),
           ("MARB", "Merger arbitrage list", "N"), ("BQNT", "Hosted notebooks", "I"), ("XLTP", "Spreadsheet template library", "N"), ("LITI", "Litigation", "N"), ("CG", "Governance", "N"), ("SI", "Short interest", "N")]


def parity() -> dict:
    """Reproducible score: V=1, U=.75, P=.5, everything else 0; denominator is every industry function we know of."""
    w = {"V": 1, "U": .75, "P": .5}
    known = [f.status for f in FNS.values() if f.origin == "B"] + [s for *_, s in BACKLOG]
    cnt = {k: known.count(k) for k in STATUS}
    return {"known": len(known), "score": sum(w.get(s, 0) for s in known) / len(known), "counts": cnt, "own": sum(f.origin == "I" for f in FNS.values())}
