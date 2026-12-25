"""Security master and the single entry point for price history, whatever the asset class."""
from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import numpy as np

from ..core import BadInput, Prov, Unavailable, db, now_iso, one, rows
from . import binance, ghdata, keyed, macro

CLASSES = ["EQUITY", "GOVT", "CORP", "MTGE", "M-MKT", "MUNI", "PFD", "COMDTY", "INDEX", "CURNCY", "CRYPTO"]
CRYPTO = {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana", "BNB": "BNB", "XRP": "XRP", "ADA": "Cardano", "DOGE": "Dogecoin", "AVAX": "Avalanche", "LINK": "Chainlink",
          "LTC": "Litecoin", "BCH": "Bitcoin Cash", "DOT": "Polkadot", "UNI": "Uniswap", "ATOM": "Cosmos", "TRX": "TRON"}
MAJORS = ["EUR", "GBP", "AUD", "NZD"]
STATIC = {
    "SPX INDEX": ("S&P 500 (monthly average, Shiller)", "shiller", "Date", "SP500"), "VIX INDEX": ("Cboe Volatility Index", "vix", "", ""),
    "CPI INDEX": ("US CPI, all urban", "cpi", "Date", "Index"),
    "WTI COMDTY": ("Crude oil, WTI Cushing spot", "wti", "Date", "Price"), "BRENT COMDTY": ("Crude oil, Brent spot", "brent", "Date", "Price"),
    "NATGAS COMDTY": ("Natural gas, Henry Hub spot", "natgas", "Date", "Price"), "GOLD COMDTY": ("Gold, monthly average", "gold", "Date", "Price"),
    "US10Y GOVT": ("US Treasury 10Y yield, monthly", "ust10", "Date", "Rate"),
}
ALIAS = {"CL1": "WTI COMDTY", "CO1": "BRENT COMDTY", "NG1": "NATGAS COMDTY", "XAU": "GOLD COMDTY", "GC1": "GOLD COMDTY", "BTC": "BTCUSDT CRYPTO", "BTCUSD": "BTCUSDT CRYPTO", "ETH": "ETHUSDT CRYPTO",
         "ETHUSD": "ETHUSDT CRYPTO", "GOOG": "GOOG US EQUITY", "UST10": "US10Y GOVT", "OIL": "WTI COMDTY"}


@dataclass
class Sec:
    id: str
    sym: str
    cls: str
    name: str
    exch: str = ""
    ccy: str = "USD"
    sector: str = ""
    industry: str = ""
    cik: str = ""
    etf: int = 0
    src: str = ""


def build_master() -> int:
    out: dict[str, tuple] = {}
    def add(sym, cls, name, exch="", ccy="USD", sector="", industry="", cik="", etf=0, src=""):
        i = f"{sym} US EQUITY" if cls == "EQUITY" else f"{sym} {cls}"
        out[i] = (i, sym, cls, name, exch, ccy, sector, industry, cik, etf, src)
    for r in ghdata.load("nyse")[0]:
        if r["ACT Symbol"]:
            add(r["ACT Symbol"], "EQUITY", r["Company Name"], "NYSE/OTHER", src="nyse-other-listings")
    for r in ghdata.load("nasdaq")[0]:
        if r["Symbol"] and r["Test Issue"] != "Y":
            add(r["Symbol"], "EQUITY", r["Security Name"], "NASDAQ", etf=int(r["ETF"] == "Y"), src="nasdaq-listings")
    for r in ghdata.load("constituents")[0]:
        add(r["Symbol"], "EQUITY", r["Security"], r["Exchange"] or "US", sector=r["GICS Sector"], industry=r["GICS Sub-Industry"], cik=f"{int(r['CIK']):010d}", src="s-and-p-500-companies")
    for s, n in CRYPTO.items():
        add(s + "USDT", "CRYPTO", f"{n} / Tether", "BINANCE", "USDT", src="binance")
    cc = ["USD"] + list(ghdata.FXMAP)
    for a in cc:
        for b in cc:
            if a != b:
                add(a + b, "CURNCY", f"{a}/{b} spot", "FED H.10", b, src="exchange-rates")
    for i, (n, *_rest) in STATIC.items():
        s, c = i.split()
        add(s, c, n, "REFERENCE", src=_rest[0])
    for sid, (n, _g, _u) in macro.FRED.items():
        add(sid, "INDEX", f"{n} (FRED)", "FRED", src="fred")
    con = db()
    con.execute("BEGIN")
    con.execute("DELETE FROM securities")
    con.executemany("INSERT INTO securities VALUES(?,?,?,?,?,?,?,?,?,?,?)", out.values())
    con.execute("COMMIT")
    return len(out)


def ensure_master():
    if not one("SELECT 1 x FROM securities LIMIT 1"):
        build_master()


def tv_symbol(s: Sec) -> str:
    """Name of a US share on TradingView's free widgets; empty for anything else."""
    if s.cls not in ("EQUITY", "ETF") or s.ccy != "USD":
        return ""
    v = {"NASDAQ": "NASDAQ:", "NYSE": "NYSE:"}.get(s.exch.upper(), "")      # other venues: the widget finds the bare ticker itself
    return v + s.sym.replace("-", ".")


def resolve(text: str) -> Sec:
    t = " ".join(text.upper().replace("/", "").split())
    t = {"AAPL US": "AAPL US EQUITY"}.get(t, t)
    if t in ALIAS:
        t = ALIAS[t]
    w = t.split()
    ids = [t]
    if len(w) == 2 and w[1] == "EQUITY" or len(w) == 2 and w[1] == "US":
        ids.append(f"{w[0]} US EQUITY")
    if len(w) == 2 and w[1] in ("CURNCY", "CRYPTO") and w[0] in ALIAS:
        ids.append(ALIAS[w[0]])
    if len(w) == 1:
        ids += [f"{t} US EQUITY"] + [f"{t} {c}" for c in ("CURNCY", "CRYPTO", "INDEX", "COMDTY", "GOVT")]
        if len(t) == 3 and t in ghdata.FXMAP:
            ids += [f"{t}USD CURNCY"]
    for i in ids:
        r = one("SELECT * FROM securities WHERE id=?", i)
        if r:
            return Sec(**r)
    raise BadInput(f"Unknown security: {text}")


def search(q: str, n: int = 12, cls: str = "") -> list[dict]:
    q = q.upper().strip()
    if not q:
        return []
    return rows("""SELECT id,sym,name,cls,exch FROM securities WHERE (sym LIKE ? OR upper(name) LIKE ? OR id LIKE ?) AND (?='' OR cls=?)
        ORDER BY (sym=?) DESC,(sector!='') DESC,(sym LIKE ?) DESC,(cls='CRYPTO') DESC,length(sym),sym LIMIT ?""", q + "%", "%" + q + "%", q + "%", cls, cls, q, q + "%", n)


def _ts(d: str) -> float:
    return datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp() * 1000


def _line(pts) -> np.ndarray:
    return np.array([[_ts(d), v, v, v, v, 0] for d, v in pts], float)


def fx_series(a: str, b: str):
    d, p = ghdata.usd_per()
    if a == "USD":
        return d[b], p
    if b == "USD":
        return [(x, 1 / v) for x, v in d[a]], p
    da = dict(d[a])
    return [(x, v / da[x]) for x, v in d[b] if x in da], p


def bars(sec: Sec, iv: str = "1d", start: date | None = None, end: date | None = None) -> tuple[np.ndarray, Prov]:
    """Array columns: ts_ms, open, high, low, close, volume."""
    end = end or datetime.now(timezone.utc).date()
    start = start or end - timedelta(days=730)
    if iv not in binance.MS:
        raise BadInput(f"Unsupported interval {iv}")
    lo, hi = _ts(str(start)), _ts(str(end)) + 86_400_000
    if iv == "1d":
        imp = db().execute("SELECT ts,o,h,l,c,v FROM imported_bars WHERE sec=? AND ts BETWEEN ? AND ? ORDER BY ts", (sec.id, lo, hi)).fetchall()
        if imp:
            a = np.array([tuple(r) for r in imp], float)
            return a, Prov("User CSV import", "USER", datetime.fromtimestamp(a[-1, 0] / 1000, timezone.utc).date().isoformat(), now_iso(), note="Your own file; not verified by the terminal")
    if sec.cls == "CRYPTO":
        return binance.bars(sec.sym, iv, start, end)
    if sec.cls == "EQUITY":
        return keyed.equity_bars(sec.sym, iv, start, end)
    if iv != "1d":
        raise Unavailable(f"No free intraday source for {sec.id}", "Intraday is available for crypto (no key) and US equities (free Alpaca key).", "missing")
    if sec.cls == "CURNCY":
        pts, p = fx_series(sec.sym[:3], sec.sym[3:])
        a = _line(pts)
    elif sec.id == "VIX INDEX":
        r, p = ghdata.load("vix")
        a = np.array([[_ts(x["DATE"]), *(float(x[k]) for k in ("OPEN", "HIGH", "LOW", "CLOSE")), 0] for x in r if x["CLOSE"]], float)
        p.asof, p.status, p.source = r[-1]["DATE"], "EOD", "Cboe VIX via datahub"
    elif sec.id in STATIC:
        _, f, dc, vc = STATIC[sec.id]
        pts, p = ghdata.series(f, dc, vc)
        a = _line(pts)
        p.status = "EOD" if f in ("wti", "brent", "natgas") else "HISTORICAL"
        if f in ("shiller", "gold", "ust10", "cpi"):
            p.note = "Monthly observations"
    elif sec.sym in macro.FRED:
        pts, p = macro.fred(sec.sym)
        a = _line(pts)
    else:
        raise Unavailable(f"No price source for {sec.id}", kind="missing")
    a = a[(a[:, 0] >= lo) & (a[:, 0] <= hi)]
    if not len(a):
        raise Unavailable(f"No observations for {sec.id} in that window", kind="missing")
    return a, p


def quote(sec: Sec) -> dict:
    a, p = bars(sec, "1d", datetime.now(timezone.utc).date() - timedelta(days=75))
    last, prev = a[-1, 4], a[-2, 4] if len(a) > 1 else a[-1, 4]
    return {"id": sec.id, "px": last, "prev": prev, "chg": last - prev, "pct": last / prev - 1 if prev else 0, "o": a[-1, 1], "h": a[-1, 2], "l": a[-1, 3], "v": a[-1, 5],
            "ts": a[-1, 0], "prov": p.dict()}


def fx_to_usd(ccy: str, d: str | None = None) -> float:
    if ccy in ("USD", "USDT"):
        return 1.0
    s = ghdata.usd_per()[0].get(ccy)
    if not s:
        raise Unavailable(f"No FX rate for {ccy}", kind="missing")
    if not d:
        return 1 / s[-1][1]
    i = bisect.bisect_right([x[0] for x in s], d) - 1
    return 1 / s[max(i, 0)][1]


def aligned(ids: list[str], days: int = 730) -> tuple[list[str], np.ndarray, list[Prov]]:
    """Close prices on common dates (inner join): rows are dates, columns are securities."""
    cols, provs = [], []
    for i in ids:
        a, p = bars(resolve(i), "1d", datetime.now(timezone.utc).date() - timedelta(days=days))
        cols.append({datetime.fromtimestamp(t / 1000, timezone.utc).date().isoformat(): c for t, c in zip(a[:, 0], a[:, 4])})
        provs.append(p)
    common = sorted(set.intersection(*(set(c) for c in cols)))
    if len(common) < 3:
        raise Unavailable("These securities have no overlapping dates", kind="missing")
    return common, np.array([[c[d] for c in cols] for d in common]), provs
