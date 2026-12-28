"""Recompute what screens show from the raw source series, by a separate route. Real public data."""
import csv
import io
import math
import time

import numpy as np
import pytest

from izzat.providers import ghdata, market
from izzat.providers.market import resolve


def scr(c, fn, sec="", **p):
    for pause in (5, 15, 0):        # these tests read real public files: wait out a short outage, then fail as usual
        j = c.post("/api/screen", json={"fn": fn, "sec": sec, "params": p}).json()
        if j.get("unavailable", {}).get("kind") != "outage":
            break
        time.sleep(pause)
    assert "blocks" in j, j
    return {b["area"]: b for b in j["blocks"]}


BTC = "BTCUSDT CRYPTO"


def closes(sec, days):
    from datetime import timedelta
    from izzat.screens.equity import today
    return market.bars(resolve(sec), "1d", today() - timedelta(days=days))[0]


def test_beta_and_hra(client):
    b = scr(client, "BETA", "ETHUSDT CRYPTO", days=400)
    pts = b["c"]["series"][0]["data"]
    x, y = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
    k = {r[0]: r[1] for r in b["k"]["rows"]}
    slope = np.polyfit(x, y, 1)[0]
    assert k["Raw beta"] == pytest.approx(slope, rel=1e-6) and k["R squared"] == pytest.approx(np.corrcoef(x, y)[0, 1] ** 2, rel=1e-6)


def test_corr(client):
    b = scr(client, "CORR", secs="BTC, ETH", days=300)
    B, E = ({r[0]: r[4] for r in closes(s, 300)} for s in (BTC, "ETHUSDT CRYPTO"))
    k = sorted(set(B) & set(E))
    r = [np.diff(np.log([D[i] for i in k])) for D in (B, E)]
    assert b["t"]["rows"][0]["c"] == pytest.approx(np.corrcoef(*r)[0, 1], abs=1e-9)


def test_seas(client):
    b = scr(client, "SEAS", BTC, yrs=4)
    from datetime import datetime, timezone
    last = {}
    for r in closes(BTC, 365 * 4):
        last[datetime.fromtimestamp(r[0] / 1000, timezone.utc).strftime("%Y-%m")] = r[4]
    row = next(i for i, y in enumerate(b["h"]["rows"]) if y == "2025")
    v = b["h"]["vals"][row][2]
    assert v == pytest.approx(last["2025-03"] / last["2025-02"] - 1)


def test_currency_ranker(client):
    b = scr(client, "WCRS", base="EUR", by="DAY")
    usd, _ = ghdata.usd_per()
    r = next(x for x in b["t"]["rows"] if x["c"] == "JPY")
    e, j = usd["EUR"], usd["JPY"]
    assert r["d"] == pytest.approx((j[-1][1] / j[-2][1]) / (e[-1][1] / e[-2][1]) - 1)
    got = [x["d"] for x in b["t"]["rows"]]
    assert got == sorted(got, reverse=True)


def test_vol_table(client):
    b = scr(client, "HVT", secs="BTC, EURUSD CURNCY")
    c = closes(BTC, 1500)[:, 4]
    r = [math.log(q / p) for p, q in zip(c[-31:-1], c[-30:])]
    m = sum(r) / 30
    assert b["t"]["rows"][0]["v30"] == pytest.approx(math.sqrt(sum((x - m) ** 2 for x in r) / 29 * 365))


def test_world_gdp(client):
    b = scr(client, "WEC", y=2020)
    t = b["t"]["rows"]
    assert t[0]["n"] == "United States" and sum(r["s"] for r in t) == pytest.approx(1)
    assert 19e12 < t[0]["g"] < 23e12


def test_optm_weights_and_mars(client):
    b = scr(client, "OPTM")
    for blk in b.values():
        for r in blk.get("rows", []):
            if isinstance(r, dict) and "sum" in r:
                assert r["sum"] == pytest.approx(1)


def test_fund_graph_from_fixture(client, monkeypatch):
    from izzat.providers import sec
    from tests_fixture import FACTS
    n = sec.normalise(FACTS)
    from izzat.core import Prov
    monkeypatch.setattr(sec, "company", lambda *a, **k: (n, Prov("fixture", "SIMULATED", "")))
    from izzat.screens import equity
    monkeypatch.setattr(equity, "cik_of", lambda s: 1)
    b = scr(client, "GF", "AAPL US EQUITY", per="ANNUAL")
    assert b["t"]["rows"][0]["c0"] == 460
    f = scr(client, "FA", "AAPL US EQUITY")
    assert next(r for r in f["t"]["rows"] if r["line"] == "Revenue")["2024-12-31"] == 460
