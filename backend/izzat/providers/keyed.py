"""Optional keyed vendors and Deribit's public options feed."""
import csv
import io
import json
from datetime import date, datetime, timedelta, timezone

import numpy as np

from ..core import Prov, Unavailable, now_iso, secret
from .http import P, fetch


def _ms(s: str) -> float:
    s = s.replace("Z", "+00:00")
    d = datetime.fromisoformat(s)
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp() * 1000


def alpaca(sym, iv, start: date, end: date):
    tf = {"1m": "1Min", "5m": "5Min", "15m": "15Min", "1h": "1Hour", "1d": "1Day"}[iv]
    h = {"APCA-API-KEY-ID": secret("ALPACA_KEY_ID"), "APCA-API-SECRET-KEY": secret("ALPACA_SECRET_KEY")}
    out, tok = [], ""
    for _ in range(60):
        b, _, st = fetch("alpaca", f"https://data.alpaca.markets/v2/stocks/{sym}/bars?timeframe={tf}&start={start}&end={end}&adjustment=all&feed=iex&limit=10000"
                         + (f"&page_token={tok}" if tok else ""), 60 if iv != "1d" else 1800, h)
        j = json.loads(b)
        out += [[_ms(x["t"]), x["o"], x["h"], x["l"], x["c"], x["v"]] for x in j.get("bars") or []]
        tok = j.get("next_page_token")
        if not tok:
            break
    return np.array(out, float), Prov("Alpaca (IEX feed)", "EOD" if iv == "1d" else "DELAYED", stale=st, note="IEX is a single venue: volume is partial")


def twelvedata(sym, iv, start, end):
    tf = {"1m": "1min", "5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h", "1d": "1day"}[iv]
    b, _, st = fetch("twelvedata", f"https://api.twelvedata.com/time_series?symbol={sym}&interval={tf}&start_date={start}&end_date={end}&outputsize=5000&order=ASC&timezone=UTC&apikey={secret('TWELVEDATA_API_KEY')}",
                     1800 if iv == "1d" else 60)
    j = json.loads(b)
    if j.get("status") == "error":
        raise Unavailable("Twelve Data: " + j.get("message", "")[:160], kind="missing")
    return np.array([[_ms(v["datetime"]), *(float(v[k]) for k in ("open", "high", "low", "close")), float(v.get("volume") or 0)] for v in j["values"]], float), \
        Prov("Twelve Data", "EOD" if iv == "1d" else "DELAYED", stale=st, note="Split-adjusted")


def alphavantage(sym, iv, start, end):
    if iv != "1d":
        raise Unavailable("Alpha Vantage free tier: daily bars only", kind="missing")
    b, _, st = fetch("alphavantage", f"https://www.alphavantage.co/query?function=TIME_SERIES_DAILY&symbol={sym}&datatype=csv&outputsize=compact&apikey={secret('ALPHAVANTAGE_API_KEY')}", 43200)
    t = b.decode()
    if not t.startswith("timestamp"):
        raise Unavailable("Alpha Vantage: " + t[:160], kind="quota")
    a = np.array([[_ms(r["timestamp"]), *(float(r[k]) for k in ("open", "high", "low", "close", "volume"))] for r in csv.DictReader(io.StringIO(t))], float)[::-1]
    return a, Prov("Alpha Vantage", "EOD", stale=st, note="Last 100 sessions, unadjusted")


EQUITY_CHAIN = [("alpaca", alpaca), ("twelvedata", twelvedata), ("alphavantage", alphavantage)]


def equity_bars(sym, iv, start, end):
    errs = []
    for name, fn in EQUITY_CHAIN:
        if not P[name].configured:
            continue
        try:
            a, p = fn(sym, iv, start, end)
            if len(a):
                p.asof = datetime.fromtimestamp(a[-1, 0] / 1000, timezone.utc).isoformat(timespec="minutes")
                p.ingested = now_iso()
                return a, p
            errs.append(f"{name}: empty")
        except Unavailable as e:
            errs.append(f"{name}: {e.reason}")
    if errs:
        raise Unavailable("No equity price source answered: " + "; ".join(errs), "See DATA.", "outage")
    raise Unavailable("US equity prices are exchange-licensed: no official source serves them without a key",
                      "Add a free Alpaca or Twelve Data key in SET, or import your own CSV in IMP.", "key")


def finnhub(path: str, ttl=3600):
    b, at, st = fetch("finnhub", f"https://finnhub.io/api/v1/{path}{'&' if '?' in path else '?'}token={secret('FINNHUB_API_KEY')}", ttl)
    return json.loads(b), Prov("Finnhub", "REPORTED", "", datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"), "https://finnhub.io", stale=st)


def deribit_chain(base: str) -> tuple[list[dict], Prov]:
    b, at, st = fetch("deribit", f"https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency={base}&kind=option", 20)
    out = []
    for r in json.loads(b)["result"]:
        _, exp, k, cp = r["instrument_name"].split("-")
        u = r["underlying_price"]
        m = lambda x: x * u if x is not None else None       # premiums are quoted in coin
        out.append({"expiry": datetime.strptime(exp, "%d%b%y").date().isoformat(), "strike": float(k), "cp": cp, "bid": m(r["bid_price"]), "ask": m(r["ask_price"]),
                    "mark": m(r["mark_price"]), "iv": (r["mark_iv"] or 0) / 100, "oi": r["open_interest"], "vol": r["volume"], "u": u})
    ts = datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")
    return out, Prov("Deribit", "LIVE", ts, ts, "https://www.deribit.com", "Coin premiums converted at the matching future", st)
