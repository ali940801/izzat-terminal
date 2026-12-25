"""Shared provider transport: throttling, caching, retries, circuit breaking, health and stale fallback."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import httpx

from .. import __version__
from ..core import Unavailable, db, one, secret


@dataclass
class Provider:
    name: str
    title: str
    rps: float                       # self-imposed ceiling, at or below the published limit
    persist: bool = True             # False when the provider's terms forbid storing its content
    key: str = ""                    # secret name needed, if any
    signup: str = ""
    terms: str = ""
    license: str = ""
    coverage: str = ""
    daily: int = 0                   # daily request quota, 0 = none published
    ok: int = 0
    fail: int = 0
    hits: int = 0
    last_ok: float = 0
    last_err: str = ""
    latency: float = 0
    open_until: float = 0
    consecutive: int = 0
    day: str = ""
    used: int = 0
    _next: float = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def throttle(self):
        with self._lock:
            today = time.strftime("%Y%m%d", time.gmtime())
            if self.day != today:
                self.day, self.used = today, 0
            if self.daily and self.used >= self.daily:
                raise Unavailable(f"{self.title}: daily quota of {self.daily} requests used", "Resets at 00:00 UTC.", "quota")
            self.used += 1
            wait = max(0.0, self._next - time.time())
            self._next = max(self._next, time.time()) + 1 / self.rps
        if wait:
            time.sleep(wait)

    @property
    def configured(self) -> bool:
        return not self.key or all(secret(k) for k in self.key.split("+"))

    def state(self) -> str:
        if not self.configured:
            return "NO KEY"
        if time.time() < self.open_until:
            return "DOWN"
        if self.ok == 0 and self.fail == 0:
            return "IDLE"
        return "OK" if self.consecutive == 0 else "DEGRADED"


P: dict[str, Provider] = {p.name: p for p in [
    Provider("ghdata", "datahub open datasets (GitHub)", 20, license="PDDL / public domain compilations", terms="https://github.com/datasets",
             coverage="US listings, S&P 500 members and annual SEC figures, FX, VIX, crude, gas, gold, CPI, GDP, 10Y"),
    Provider("bnarch", "Binance public data archive", 40, license="Binance public data terms", terms="https://github.com/binance/binance-public-data",
             coverage="Spot, perpetual and dated-futures bars, 1m to 1mo, published next day"),
    Provider("bnlive", "Binance market-data API", 10, license="Binance API terms", terms="https://developers.binance.com/docs/binance-spot-api-docs",
             coverage="Live crypto bars and quotes"),
    Provider("deribit", "Deribit public API", 5, license="Deribit API terms", terms="https://docs.deribit.com", coverage="Live BTC/ETH option chains"),
    Provider("sec", "SEC EDGAR", 8, license="US public domain", terms="https://www.sec.gov/os/accessing-edgar-data",
             coverage="Filings, XBRL company facts, 13F, Forms 3/4/5"),
    Provider("fred", "FRED (St. Louis Fed)", 1.5, persist=False, license="FRED terms: content may not be stored; some series third-party copyright",
             terms="https://fred.stlouisfed.org/docs/api/terms_of_use.html", coverage="US and world macro series, rates, spreads"),
    Provider("fredapi", "FRED API (calendar, vintages)", 1.5, persist=False, key="FRED_API_KEY", signup="https://fred.stlouisfed.org/docs/api/api_key.html",
             license="FRED API terms: no caching", terms="https://fred.stlouisfed.org/docs/api/terms_of_use.html", coverage="Release calendar, ALFRED vintages"),
    Provider("treasury", "US Treasury", 2, license="US public domain", terms="https://home.treasury.gov", coverage="Daily par yield curve"),
    Provider("rss", "Official RSS feeds", 2, license="Agency feeds; headline and link only", coverage="Fed, SEC, ECB, BoE, FDA, BLS, BEA press releases"),
    Provider("tradingview", "TradingView widgets (in your browser)", 1, license="Free embed; attribution must stay visible", terms="https://www.tradingview.com/widget-docs/", coverage="US share charts, 15 min delayed, and headlines. Display only"),
    Provider("alpaca", "Alpaca market data", 3, key="ALPACA_KEY_ID+ALPACA_SECRET_KEY", signup="https://alpaca.markets", license="Personal use; free tier is the IEX feed",
             terms="https://alpaca.markets/disclosures", coverage="US equity/ETF bars, 1m to 1d"),
    Provider("twelvedata", "Twelve Data", 0.13, key="TWELVEDATA_API_KEY", signup="https://twelvedata.com", daily=800, license="Personal use on free tier",
             terms="https://twelvedata.com/terms", coverage="Equity, ETF, FX bars"),
    Provider("alphavantage", "Alpha Vantage", 0.2, key="ALPHAVANTAGE_API_KEY", signup="https://www.alphavantage.co/support/#api-key", daily=25,
             license="Personal use on free tier", terms="https://www.alphavantage.co/terms_of_service/", coverage="Equity daily bars"),
    Provider("finnhub", "Finnhub", 1, key="FINNHUB_API_KEY", signup="https://finnhub.io", license="Personal use on free tier", terms="https://finnhub.io/terms-of-service",
             coverage="Analyst recommendation trends, earnings surprises, company news"),
]}

_client = httpx.Client(timeout=httpx.Timeout(20, connect=6), follow_redirects=True, limits=httpx.Limits(max_connections=32),
                       headers={"User-Agent": f"IzzatTerminal/{__version__}"})
_mem: dict[str, tuple[float, bytes]] = {}
transport_hook = None   # tests replace the network here


def _redact(url: str) -> str:
    import re
    return re.sub(r"(?i)((?:api_?key|token|apikey)=)[^&]+", r"\1***", url)


def fetch(prov: str, url: str, ttl: float, headers: dict | None = None, cache_key: str | None = None, store: bool = True) -> tuple[bytes, float, bool]:
    """Return (body, fetched_at, stale). ttl=inf marks immutable content. Falls back to an aged copy if the source is down."""
    p = P[prov]
    key = prov + "|" + _redact(cache_key or url)
    t = time.time()
    cached = _mem.get(key)
    if p.persist and not cached:
        r = one("SELECT body,fetched FROM http_cache WHERE key=?", key)
        cached = (r["fetched"], r["body"]) if r else None
    if cached and t - cached[0] < ttl:
        p.hits += 1
        return cached[1], cached[0], False
    if not p.configured:
        raise Unavailable(f"{p.title} needs an API key", f"Free key: {p.signup} - then enter it in SET.", "key")
    err = None
    if t >= p.open_until:
        for attempt in range(3):
            try:
                p.throttle()
                t0 = time.time()
                r = transport_hook(url, headers) if transport_hook else _client.get(url, headers=headers)
                if r.status_code == 404:
                    p.ok += 1
                    p.consecutive = 0
                    raise Unavailable(f"{p.title}: not found", _redact(url), "missing")
                if r.status_code in (429, 500, 502, 503, 504):
                    err = f"HTTP {r.status_code}"
                    ra = r.headers.get("retry-after", "")
                    time.sleep(min(float(ra) if ra.isdigit() else 0.5 * 2 ** attempt, 5))
                    continue
                if r.status_code >= 400:
                    err = f"HTTP {r.status_code}"
                    break
                p.latency = time.time() - t0
                p.ok += 1
                p.consecutive, p.last_ok = 0, time.time()
                body = r.content
                if not store:       # large documents that are read once and reduced to a few sentences
                    return body, time.time(), False
                if p.persist:
                    db().execute("INSERT OR REPLACE INTO http_cache VALUES(?,?,?,?,?)", (key, prov, _redact(url), body, time.time()))
                if not p.persist or (len(body) < 2_000_000 and ttl != float("inf")):
                    if len(_mem) > 400:
                        _mem.pop(next(iter(_mem)))
                    _mem[key] = (time.time(), body)
                return body, time.time(), False
            except httpx.HTTPError as e:
                err = type(e).__name__ + (": blocked or refused by network" if isinstance(e, (httpx.ProxyError, httpx.ConnectError)) else "")
                if isinstance(e, (httpx.ProxyError, httpx.ConnectError)):
                    break
        p.fail += 1
        p.consecutive += 1
        p.last_err = f"{time.strftime('%H:%M:%SZ', time.gmtime())} {err}"
        if p.consecutive >= 3:
            p.open_until = time.time() + 60
    else:
        err = p.last_err or "circuit open"
    if cached:
        return cached[1], cached[0], True
    raise Unavailable(f"{p.title} is unreachable ({err})", "Check DATA for provider health; it retries automatically.", "outage")
