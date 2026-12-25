"""Reading customers and suppliers out of annual-report sentences. Sentences are quoted from public 10-K filings."""
import json

import httpx
import pytest

from izzat.providers import http, market, sec, supply

A, W, N, L = (supply.rx(supply.names(*x)) for x in (("AAPL", "Apple Inc."), ("WMT", "Walmart Inc."), ("NVDA", "NVIDIA CORP"), ("LLY", "Eli Lilly")))
M = supply.rx(supply.names("MSFT", "MICROSOFT CORP"))


@pytest.mark.parametrize("rx,s,want", [
    (W, "Walmart accounted for approximately 18.8% of our net sales in fiscal 2026.", ("CUSTOMER", .188)),
    (W, "Our largest customer, Walmart Inc and its affiliates, accounted for approximately 22% of consolidated net sales in 2026, 21% in 2025 and 22% in 2024.", ("CUSTOMER", .22)),
    (W, "Sales to Walmart Inc and subsidiaries, including Sam’s Club, amounted to 34 percent of net sales in 2026.", ("CUSTOMER", .34)),
    (A, "Direct sales to Apple and Qualcomm accounted for 29.8% and 11.1% of our net sales, respectively, for the year ended December 31, 2025.", ("CUSTOMER", None)),
    (A, "Our largest customers include Apple, Inc, Intuit, Inc, and Amazon.com, Inc, among others.", ("CUSTOMER", None)),
    (N, "We also rely on Intel, AMD, and NVIDIA, or other suppliers to provide us with a sufficient supply of processors.", ("SUPPLIER", None)),
    (M, "Products manufactured by Microsoft Corporation represented approximately 16% of our net sales in 2025.", ("SUPPLIER", None)),
    (N, "Our primary competitors include Broadcom, NVIDIA and Qualcomm.", ("COMPETITOR", None)),
    # must say nothing
    (N, "In December 2025, we entered into a securities purchase agreement for a private placement with NVIDIA Corporation, pursuant to which we sold shares of common stock.", None),
    (N, "•suppliers of hardware and software for products used in servers, such as Ambarella, AMD, NVIDIA and Intel;", None),
    (supply.rx(["AbbVie"]), "Our revenues are dependent upon royalty revenues derived from AbbVie’s net sales of its regimen for HCV.", None),
    (W, "Walmart and its affiliates own more than 30% of the voting power of our common stock.", None),
    (L, "Lilly Pulitzer’s direct to consumer distribution channel represented 83% of Lilly Pulitzer’s net sales in fiscal 2025.", None),
    (A, "Our employees enjoy apples and other fruit supplied by local farms to our offices.", None),
])
def test_sentence_reading(rx, s, want):
    import re
    got = supply.classify(s, rx) if re.search(rx, s) else None
    assert got == want


def test_names_drop_legal_form_and_guard_plain_words():
    assert supply.short("Symbotic Inc. - Class A Common Stock") == "Symbotic"
    assert supply.short("NVIDIA CORP") == "NVIDIA" and supply.short("MP Materials Corp. / DE") == "MP Materials"
    assert supply.names("TGT", "Target Corp") == ["Target Corporation", "Target Inc"]


def test_tradingview_symbol():
    s = lambda **k: market.Sec(**{"id": "X", "sym": "BRK.B", "cls": "EQUITY", "name": "", "exch": "NYSE", **k})
    assert market.tv_symbol(s()) == "NYSE:BRK.B" and market.tv_symbol(s(sym="PLTR", exch="Nasdaq")) == "NASDAQ:PLTR"
    assert market.tv_symbol(s(sym="SPY", exch="NYSE/OTHER")) == "SPY" and market.tv_symbol(s(cls="CRYPTO")) == ""


def _net(fail=0):
    n = {"q": 0}
    def hook(url, headers):
        R = lambda b, c=200: httpx.Response(c, content=b if isinstance(b, bytes) else json.dumps(b).encode())
        if "company_tickers" in url:
            return R({"0": {"ticker": "HUB", "cik_str": 1, "title": "Hubcorp Inc"}, "1": {"ticker": "BOLT", "cik_str": 2, "title": "Boltmaker Inc"}, "2": {"ticker": "CHPS", "cik_str": 3, "title": "Chipworks Corp"}})
        if "submissions" in url:
            return R({"name": "Hubcorp", "filings": {"recent": {"form": ["10-K"], "filingDate": ["2026-02-01"], "reportDate": ["2025-12-31"], "acceptanceDateTime": ["2026-02-01T10:00:00Z"], "accessionNumber": ["0000000001-26-000001"], "primaryDocument": ["hub.htm"], "primaryDocDescription": ["10-K"], "items": [""]}}})
        if "search-index" in url:
            n["q"] += 1
            if n["q"] <= fail:
                return R(b"", 403)
            return R({"hits": {"hits": [{"_id": "0000000002-26-000001:bolt.htm", "_source": {"ciks": ["0000000002"], "display_names": ["Boltmaker Inc  (BOLT)  (CIK 0000000002)"], "file_type": "10-K", "file_date": "2026-03-01", "form": "10-K"}}]}})
        if "bolt.htm" in url:
            return R("<html><p>Hubcorp Inc accounted for 42% of our net sales in 2025, and no other customer reached 10%.</p></html>".encode())
        return R("<html><p>We purchase processors from Chipworks Corp under a long-term agreement that renews yearly.</p><p>For 2025, one customer represented 17% of our total revenue and is not named here.</p></html>".encode())
    return hook


def test_chain_reads_both_directions(monkeypatch):
    monkeypatch.setattr(http, "transport_hook", _net())
    http._mem.clear()
    http.db().execute("DELETE FROM http_cache")
    r = supply.chain("0000000001", "HUB", "Hubcorp Inc", fresh=True)
    got = {x["sym"]: x for x in r["links"]}
    assert got["BOLT"]["rel"] == "SUPPLIER" and got["BOLT"]["share"] == .42 and got["BOLT"]["by"] == "BOLT" and got["BOLT"]["url"].endswith("/2/000000000226000001/bolt.htm")
    assert got["CHPS"]["rel"] == "SUPPLIER" and got["CHPS"]["by"] == "HUB"
    assert len(r["anon"]) == 1 and not r["miss"]


def test_partial_search_is_reported_and_not_kept(monkeypatch):
    monkeypatch.setattr(http, "transport_hook", _net(fail=2))
    monkeypatch.setattr(supply, "kv_set", lambda *a: pytest.fail("an incomplete map must not be stored"))
    http._mem.clear()
    http.db().execute("DELETE FROM http_cache")
    assert supply.chain("0000000001", "HUB", "Hubcorp Inc", fresh=True)["miss"].startswith("2 of 19")
