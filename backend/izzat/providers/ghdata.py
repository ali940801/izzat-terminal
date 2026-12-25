"""Public-domain datasets maintained on GitHub (github.com/datasets). No key required."""
import csv
import io
from datetime import datetime, timezone
from functools import lru_cache

from ..core import Prov
from .http import fetch

BASE = "https://raw.githubusercontent.com/datasets/"
FILES = {
    "constituents": ("s-and-p-500-companies/main/data/constituents.csv", 86400),
    "financials": ("s-and-p-500-companies-financials/main/data/constituents-financials.csv", 86400),
    "nasdaq": ("nasdaq-listings/main/data/nasdaq-listed-symbols.csv", 86400),
    "nyse": ("nyse-other-listings/main/data/nyse-listed.csv", 86400),
    "shiller": ("s-and-p-500/main/data/data.csv", 86400),
    "vix": ("finance-vix/main/data/vix-daily.csv", 14400),
    "ust10": ("bond-yields-us-10y/main/data/monthly.csv", 86400),
    "fx": ("exchange-rates/main/data/daily.csv", 43200),
    "gold": ("gold-prices/main/data/monthly.csv", 86400),
    "brent": ("oil-prices/main/data/brent-daily.csv", 43200),
    "wti": ("oil-prices/main/data/wti-daily.csv", 43200),
    "natgas": ("natural-gas/main/data/daily.csv", 43200),
    "cpi": ("cpi-us/main/data/cpiai.csv", 86400),
    "gdp": ("gdp/main/data/gdp.csv", 604800),
    "inflation": ("inflation/main/data/inflation-gdp.csv", 604800),
}


@lru_cache(maxsize=24)
def _parse(name: str, fetched: float, body: bytes):
    return list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))


def load(name: str) -> tuple[list[dict], Prov]:
    path, ttl = FILES[name]
    body, at, stale = fetch("ghdata", BASE + path, ttl)
    r = _parse(name, at, body)
    return r, Prov(f"datahub/{path.split('/')[0]}", "HISTORICAL", ingested=datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"),
                   url="https://github.com/datasets/" + path.split("/")[0], stale=stale)


def series(name: str, date="Date", value="Price") -> tuple[list[tuple[str, float]], Prov]:
    rows, p = load(name)
    out = []
    for r in rows:
        d, v = r.get(date, ""), r.get(value, "")
        if d and v:
            try:
                out.append((d if len(d) == 10 else d + "-01", float(v)))
            except ValueError:
                pass
    out.sort()
    p.asof = out[-1][0]
    return out, p


FXMAP = {"EUR": "Euro", "GBP": "United Kingdom", "AUD": "Australia", "NZD": "New Zealand", "JPY": "Japan", "CAD": "Canada", "CHF": "Switzerland",
         "CNY": "China", "HKD": "Hong Kong", "INR": "India", "MXN": "Mexico", "BRL": "Brazil", "ZAR": "South Africa", "KRW": "South Korea",
         "SGD": "Singapore", "SEK": "Sweden", "NOK": "Norway", "DKK": "Denmark", "TWD": "Taiwan", "THB": "Thailand", "MYR": "Malaysia"}


@lru_cache(maxsize=2)
def _fxidx(at: float, n: int):
    rows, _ = load("fx")
    inv = {v: k for k, v in FXMAP.items()}
    out: dict[str, list] = {}
    for r in rows:
        c = inv.get(r["Country"])
        if c and r["Exchange rate"]:
            v = float(r["Exchange rate"])
            if v > 0:
                out.setdefault(c, []).append((r["Date"], v))
    for v in out.values():
        v.sort()
    return out


def usd_per() -> tuple[dict[str, list[tuple[str, float]]], Prov]:
    """Currency units per 1 USD for every currency (dataset convention, verified by test)."""
    rows, p = load("fx")
    d = _fxidx(hash(p.ingested), len(rows))
    p.asof = max(v[-1][0] for v in d.values())
    p.status, p.note = "EOD", "Fed H.10 noon rates, units per USD"
    return d, p
