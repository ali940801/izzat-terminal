"""Crypto bars: live REST first, then the official daily/monthly archive on S3 (published next day)."""
from __future__ import annotations

import io
import json
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import numpy as np

from ..core import Prov, Unavailable, now_iso
from .http import fetch

S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}
INF = float("inf")


def _csv(body: bytes) -> np.ndarray:
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        txt = z.read(z.namelist()[0]).decode()
    if txt[:1].isalpha():
        txt = txt.split("\n", 1)[1]
    a = np.loadtxt(io.StringIO(txt), delimiter=",", usecols=(0, 1, 2, 3, 4, 5), ndmin=2)
    if len(a) and a[0, 0] > 1e14:      # archive switched to microseconds in 2025
        a[:, 0] = a[:, 0] // 1000
    return a


def _try(url: str, ttl: float) -> np.ndarray | None:
    try:
        return _csv(fetch("bnarch", url, ttl)[0])
    except Unavailable as e:
        if e.kind == "missing":
            return None
        raise


def listing(prefix: str, ttl=21600) -> list[str]:
    body, _, _ = fetch("bnarch", f"{S3}?prefix={prefix}&delimiter=/&max-keys=1000", ttl)
    return re.findall(r"<(?:Prefix|Key)>([^<]+)</(?:Prefix|Key)>", body.decode())


_arch: dict = {}


def archive(sym: str, iv: str, start: date, end: date, market: str = "spot") -> np.ndarray:
    """Archive files are published once a day, so an assembled window is reused for five minutes."""
    k = (sym, iv, start, end, market)
    t, a = _arch.get(k, (0, None))
    if a is None or time.monotonic() - t > 300:
        a = _assemble(*k)
        if len(_arch) > 40:
            _arch.clear()
        _arch[k] = (time.monotonic(), a)
    return a.copy()


def _assemble(sym: str, iv: str, start: date, end: date, market: str) -> np.ndarray:
    pre = f"data/{market}/monthly/klines/{sym}/{iv}/"
    have = sorted(set(re.findall(r"-(\d{4}-\d{2})\.zip$", "\n".join(k for k in listing(pre) if k.endswith(".zip")), re.M)))
    if not have and market == "spot":
        raise Unavailable(f"{sym} is not in the Binance archive", "Try BTCUSDT, ETHUSDT, SOLUSDT ...", "missing")
    months = [m for m in have if start.strftime("%Y-%m") <= m <= end.strftime("%Y-%m")]
    urls = [(f"{S3}/{pre}{sym}-{iv}-{m}.zip", INF) for m in months]
    last = have[-1] if have else None
    d = start if not last else max(start, (datetime.strptime(last, "%Y-%m").date().replace(day=28) + timedelta(days=4)).replace(day=1))
    dpre = f"data/{market}/daily/klines/{sym}/{iv}/"
    while d <= end:
        urls.append((f"{S3}/{dpre}{sym}-{iv}-{d}.zip", INF))
        d += timedelta(days=1)
    with ThreadPoolExecutor(16) as ex:
        parts = [p for p in ex.map(lambda u: _try(*u), urls) if p is not None and len(p)]
    if not parts:
        raise Unavailable(f"No archived bars for {sym} in that window", kind="missing")
    a = np.vstack(parts)
    _, i = np.unique(a[:, 0], return_index=True)
    a = a[i]
    lo = datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp() * 1000
    return a[a[:, 0] >= lo]


def bars(sym: str, iv: str, start: date, end: date) -> tuple[np.ndarray, Prov]:
    try:
        n = min(1000, int((datetime.now(timezone.utc) - datetime(start.year, start.month, start.day, tzinfo=timezone.utc)).total_seconds() * 1000 / MS[iv]) + 1)
        body, _, stale = fetch("bnlive", f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval={iv}&limit={n}", 15)
        if stale:
            raise Unavailable("stale", kind="outage")
        live = np.array([[float(x) for x in r[:6]] for r in json.loads(body)])
        first = datetime.fromtimestamp(live[0, 0] / 1000, timezone.utc).date()
        if first > start:
            old = archive(sym, iv, start, first)
            live = np.vstack([old[old[:, 0] < live[0, 0]], live])
        return live, Prov("Binance spot API", "LIVE", datetime.fromtimestamp(live[-1, 0] / 1000, timezone.utc).isoformat(), now_iso(), "https://www.binance.com")
    except Unavailable as e:
        if e.kind not in ("outage", "quota"):
            raise
    a = archive(sym, iv, start, end)
    asof = datetime.fromtimestamp((a[-1, 0] + MS[iv]) / 1000, timezone.utc).isoformat()
    return a, Prov("Binance public archive", "EOD", asof, now_iso(), "https://github.com/binance/binance-public-data",
                   "Live endpoint unreachable; archive is published the next day")


def futures_curve(base: str = "BTC") -> tuple[list[dict], Prov]:
    """Coin-margined dated futures versus the perpetual, from daily archive files."""
    pre = f"data/futures/cm/daily/klines/{base}USD_"
    syms = sorted({p.rstrip("/").split("/")[-1] for p in listing(pre) if p.endswith("/") and p != pre})
    today = datetime.now(timezone.utc).date()
    out = []
    for s in syms:
        tag = s.split("_")[1]
        exp = None if tag == "PERP" else datetime.strptime(tag, "%y%m%d").date()
        if exp and exp < today:
            continue
        for back in range(1, 5):
            d = today - timedelta(days=back)
            a = _try(f"{S3}/data/futures/cm/daily/klines/{s}/1d/{s}-1d-{d}.zip", INF)
            if a is not None and len(a):
                out.append({"sym": s, "expiry": str(exp) if exp else "PERP", "px": a[-1, 4], "vol": a[-1, 5], "date": str(d), "days": (exp - d).days if exp else 0})
                break
    if not out:
        raise Unavailable(f"No dated futures found for {base}", "BTC and ETH are covered.", "missing")
    out.sort(key=lambda r: r["days"])
    return out, Prov("Binance COIN-M futures archive", "EOD", max(r["date"] for r in out), now_iso(), "https://github.com/binance/binance-public-data")
