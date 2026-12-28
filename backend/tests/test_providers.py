"""Provider contracts. Payloads are small hand-written fixtures in each source's published format: they are not market data."""
import json
from types import SimpleNamespace

import pytest

from izzat.core import Unavailable
from izzat.providers import http, keyed, macro, news, sec


@pytest.fixture
def net(monkeypatch):
    routes, calls = {}, []
    def hook(url, headers=None):
        calls.append(url)
        for k, v in routes.items():
            if k in url:
                r = v.pop(0) if isinstance(v, list) and len(v) > 1 else v[0] if isinstance(v, list) else v
                if isinstance(r, Exception):
                    raise r
                code, body = r if isinstance(r, tuple) else (200, r)
                return SimpleNamespace(status_code=code, headers={}, content=body if isinstance(body, bytes) else json.dumps(body).encode())
        return SimpleNamespace(status_code=404, headers={}, content=b"")
    monkeypatch.setattr(http, "transport_hook", hook)
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    for p in http.P.values():
        p.consecutive, p.open_until, p._next = 0, 0, 0
    http._mem.clear()
    return routes, calls


from tests_fixture import FACTS, x


def test_xbrl_normalisation():
    n = sec.normalise(FACTS)
    assert n["Q"]["2024-12-31"]["Revenue"] == 460 - 330                       # Q4 = restated year less nine months
    assert sec.normalise(FACTS, original=True)["A"]["2024-12-31"]["Revenue"] == 470
    pit = sec.normalise(FACTS, asof="2025-03-01")
    assert pit["A"]["2024-12-31"]["Revenue"] == 470 and "2025-03-31" not in pit["Q"]        # no look-ahead
    assert n["Q"]["2024-06-30"]["Operating cash flow"] == 15 and n["Q"]["2024-09-30"]["Operating cash flow"] == 20
    assert n["A"]["2024-12-31"]["Free cash flow"] == 50 and n["A"]["2024-12-31"]["Total assets"] == 1000
    assert "Diluted EPS" not in n["Q"]["2024-12-31"]                          # per-share figures are never derived by subtraction
    assert n["T"]["2025-03-31"]["Revenue"] == 110 + 120 + 130 + 150


def test_filer_quirks():
    U = lambda *xs: {"units": {"USD": list(xs)}}
    f = lambda **t: sec.normalise({"facts": {"us-gaap": t}})
    y = ("2024-01-01", "2024-12-31")
    n = f(Revenues=U(x("2024-10-01", y[1], 400, "2025-02-01"), x(*y, 400, "2025-02-01")), SalesRevenueNet=U(x("2024-01-01", "2024-09-30", 290, "2024-11-01")))
    assert n["Q"][y[1]]["Revenue"] == 110                                    # annual figure mislabelled as a quarter
    n = f(RevenueFromContractWithCustomerExcludingAssessedTax=U(x(*y, 70, "2025-02-01")), Revenues=U(x(*y, 100, "2025-02-01")))
    assert n["A"][y[1]]["Revenue"] == 100                                    # part of revenue never replaces the total
    n = f(Revenues=U(x(*y, 100, "2025-02-01")), LongTermDebt=U(x("", y[1], 50, "2025-02-01")), LongTermDebtCurrent=U(x("", y[1], 8, "2025-02-01")))
    assert n["A"][y[1]]["Total debt"] == 50                                  # current portion counted once
    assert f(Revenues=U(x("", y[1], 5, "2025-02-01")))["A"] == {}            # flow without a start date is ignored


def test_form4_and_13f():
    f4 = b"""<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerName>TEST PERSON</rptOwnerName></reportingOwnerId><reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship></reportingOwner>
    <nonDerivativeTable><nonDerivativeTransaction><transactionDate><value>2025-01-02</value></transactionDate><transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>100</value></transactionShares>
    <transactionPricePerShare><value>12.5</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts><postTransactionAmounts><sharesOwnedFollowingTransaction><value>900</value></sharesOwnedFollowingTransaction></postTransactionAmounts></nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""
    t = sec.parse_form4(f4)[0]
    assert (t["code"], t["sh"], t["px"], t["held"], t["title"]) == ("P", 100, 12.5, 900, "Director")
    row = lambda v, s: f"<n1:infoTable><n1:nameOfIssuer>TESTCO</n1:nameOfIssuer><n1:titleOfClass>COM</n1:titleOfClass><n1:cusip>000000000</n1:cusip><n1:value>{v}</n1:value><n1:shrsOrPrnAmt><n1:sshPrnamt>{s}</n1:sshPrnamt></n1:shrsOrPrnAmt></n1:infoTable>"
    r = sec.parse_13f(f'<?xml version="1.0"?><n1:informationTable xmlns:n1="http://www.sec.gov/x" xmlns:xsi="http://www.w3.org/x" xsi:schemaLocation="a b">{row(10, 1)}{row(5, 2)}</n1:informationTable>'.encode())
    assert len(r) == 1 and r[0]["val"] == 15 and r[0]["sh"] == 3


def test_treasury_and_fred(net):
    T = b"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata" xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices"><entry><content><m:properties><d:NEW_DATE>2025-01-02T00:00:00</d:NEW_DATE><d:BC_2YEAR>4.1</d:BC_2YEAR><d:BC_10YEAR>4.5</d:BC_10YEAR></m:properties></content></entry></feed>"""
    assert macro.parse_treasury(T) == [("2025-01-02", {2: 4.1, 10: 4.5})]
    net[0]["fredgraph"] = b"observation_date,TESTID\n2025-01-01,1.5\n2025-02-01,.\n2025-03-01,2\n"
    s, p = macro.fred("TESTID")
    assert s == [("2025-01-01", 1.5), ("2025-03-01", 2.0)] and p.asof == "2025-03-01"
    from izzat.core import one
    assert one("SELECT COUNT(*) c FROM http_cache WHERE provider='fred'")["c"] == 0      # its terms forbid storing


def test_feed_parsing_is_safe_and_deduplicated():
    f = b"""<rss><channel><item><title>FDA approves &lt;script&gt;x&lt;/script&gt; therapy from Pfizer</title><link>https://example.test/a</link><pubDate>Thu, 02 Jan 2025 10:00:00 GMT</pubDate></item>
    <item><title>bad link</title><link>javascript:alert(1)</link></item></channel></rss>"""
    r = news.parse_feed(f, "T", "FDA", 1)
    assert len(r) == 1 and "<" not in r[0]["title"] and r[0]["published"] == "2025-01-02T10:00:00+00:00" and r[0]["direction"] == "+"
    assert len(news.store(r)) == 1 and news.store(r) == []
    with pytest.raises(Exception):
        news.parse_feed(b'<!DOCTYPE a [<!ENTITY x "y">]><rss><item><title>&x;</title></item></rss>', "T", "FDA", 1)


def test_sec_stream_titles_and_tickers():
    f = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>8-K - TESTCO, INC. (0001234567) (Filer)</title><link href="https://www.sec.gov/x"/><summary type="html">Item 3.01: Notice of Delisting</summary><updated>2025-01-02T10:00:00-05:00</updated></entry></feed>"""
    r = news.parse_feed(f, "SEC 8-K stream", "FILING", 1, {"0001234567": "TST"})[0]
    assert (r["title"], r["tickers"], r["category"], r["direction"]) == ("TESTCO, INC.: 8-K, Delisting notice", "TST", "DELISTING NOTICE", "-")
    assert news.parse_feed(f.replace(b"TESTCO, INC.", b"BlackRock Private Fund"), "S", "FILING", 1, {})[0]["tickers"] == ""


@pytest.mark.parametrize("t,cat,d", [("Acme files for Chapter 11 bankruptcy", "BANKRUPTCY", "-"), ("Acme announces proposed public offering of common stock", "DILUTION", "-"), ("Acme raises full-year guidance", "GUIDANCE", "+"),
                                     ("Acme lowers outlook for 2025", "GUIDANCE", "-"), ("Acme receives Complete Response Letter from FDA", "FDA", "-"), ("Acme opens new office", "GENERAL", "?")])
def test_classifier(t, cat, d):
    k = news.classify(t)
    assert (k["category"], k["direction"]) == (cat, d)


def test_conflicting_signals_lower_confidence():
    k = news.classify("Acme raises guidance and announces public offering of common stock")
    assert k["direction"] == "?" and k["confidence"] < .5 and k["flags"]


def test_deribit_units(net):
    http.db().execute("DELETE FROM http_cache WHERE key LIKE 'deribit|%'")       # another test may have stored a live answer
    net[0]["deribit"] = {"result": [{"instrument_name": "BTC-28MAR25-100000-C", "underlying_price": 90000, "bid_price": .01, "ask_price": None, "mark_price": .02, "mark_iv": 55, "open_interest": 3, "volume": 1}]}
    c = keyed.deribit_chain("BTC")[0][0]
    assert c["bid"] == 900 and c["ask"] is None and c["iv"] == .55 and c["expiry"] == "2025-03-28"


def test_retry_rate_limit_then_success(net):
    net[0]["sec.gov/r1"] = [(429, b""), (200, b"ok")]
    assert http.fetch("sec", "https://www.sec.gov/r1", 60)[0] == b"ok" and len(net[1]) == 2


def test_outage_serves_stale_then_opens_circuit(net):
    import httpx
    net[0]["sec.gov/r2"] = b"v1"
    http.fetch("sec", "https://www.sec.gov/r2", 60)
    net[0]["sec.gov/r2"] = httpx.ConnectError("down")
    b, _, stale = http.fetch("sec", "https://www.sec.gov/r2", 0)
    assert b == b"v1" and stale
    net[0]["sec.gov/r3"] = httpx.ConnectError("down")
    for _ in range(4):
        with pytest.raises(Unavailable):
            http.fetch("sec", "https://www.sec.gov/r3", 0)
    assert http.P["sec"].state() == "DOWN"
    n = len(net[1])
    with pytest.raises(Unavailable):
        http.fetch("sec", "https://www.sec.gov/r3", 0)
    assert len(net[1]) == n                                                    # paused: no call made


def test_quota_and_keys(net, monkeypatch):
    with pytest.raises(Unavailable) as e:
        http.fetch("alphavantage", "https://x/", 0)
    assert e.value.kind == "key"
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "k")
    p = http.P["alphavantage"]
    monkeypatch.setattr(p, "used", p.daily); monkeypatch.setattr(p, "day", http.time.strftime("%Y%m%d", http.time.gmtime()))
    with pytest.raises(Unavailable) as e:
        http.fetch("alphavantage", "https://x/?apikey=SECRET", 0)
    assert e.value.kind == "quota"
    assert "SECRET" not in http._redact("https://x/?apikey=SECRET&a=1")
