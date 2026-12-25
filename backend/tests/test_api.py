"""API behaviour, security controls and trading rules, on real public data from the local cache."""
import io

import pytest

import izzat.app  # noqa: F401  registers every screen
from izzat import commands, core, trading
from izzat.core import BadInput
from izzat.registry import FNS
from izzat.screens import screener
from izzat.screens.ui import SCREENS

BTC = "BTCUSDT CRYPTO"


def scr(c, fn, sec="", **p):
    r = c.post("/api/screen", json={"fn": fn, "sec": sec, "params": p})
    return r.json()


def blk(d, area):
    return next(b for b in d["blocks"] if b["area"] == area)


def kvs(b):
    return {r[0]: r[1] for r in b["rows"]}


def test_registry_and_screens_agree():
    assert set(FNS) == set(SCREENS)


@pytest.mark.parametrize("fn", sorted(FNS))
def test_every_screen_answers_honestly(client, fn):
    """Each function returns blocks, or states why not. Any price-bearing screen names a source."""
    r = client.post("/api/screen", json={"fn": fn, "sec": BTC if FNS[fn].needs_sec else ""})
    j = r.json()
    assert r.status_code in (200, 400), j
    if "blocks" in j:
        areas = set(j.get("grid", "").replace('"', " ").split())
        assert all(b["area"] in areas for b in j["blocks"])
        for s in j["sources"]:
            assert s["source"] and s["status"] in core.STATUSES
    else:
        assert j.get("error") or j["unavailable"]["reason"]


@pytest.mark.parametrize("t,fn,sec", [("AAPL US EQUITY FA", "FA", "AAPL US EQUITY"), ("fa aapl", "FA", "AAPL US EQUITY"), ("EURUSD CURNCY GP", "GP", "EURUSD CURNCY"), ("btc gip", "GIP", BTC), ("AAPL", "DES", "AAPL US EQUITY"), ("ECO <GO>", "ECO", ""), ("US10Y GOVT", "GP", "US10Y GOVT"), ("CF AAPL", "FIL", "AAPL US EQUITY")])
def test_commands(client, t, fn, sec):
    r = commands.parse(t)
    assert (r["fn"], r["sec"]) == (fn, sec)


def test_bad_inputs(client):
    assert client.post("/api/command", json={"text": "qqqqzz"}).status_code == 400
    assert client.post("/api/command", json={"text": "GP"}).status_code == 400
    for fn, p in (("YAS", {"mat": "2020-01-01"}), ("YAS", {"px": "abc"}), ("YAS", {"px": "nan"}), ("OVME", {"v": "-5"}), ("DCF", {"rf": "-9", "erp": "0"}), ("FWCV", {"curve": "x"}), ("LAB", {"p_fast": "200", "_was": "SMA CROSS"}), ("SWPM", {"freq": "12"})):
        assert "error" in scr(client, fn, BTC if FNS[fn].needs_sec else "", **p), fn


def test_yas_roundtrip(client):
    a = kvs(blk(scr(client, "YAS", settle="2026-03-17", mat="2036-02-15", cpn=4.5, px=98), "o"))
    b = kvs(blk(scr(client, "YAS", settle="2026-03-17", mat="2036-02-15", cpn=4.5, mode="YIELD", yld=a["Yield to maturity"] * 100), "o"))
    assert b["Clean price"] == pytest.approx(98, abs=1e-8)


def test_screener_language():
    r = {k: None for k in screener.FIELDS} | {"roe": .3, "ni": 5, "sector": "Energy", "rev": 100}
    e = lambda q: screener.compile_expr(q)(r)
    assert e("roe > 20%") is True and e("(roe > 0.5 OR ni > 1) AND NOT sector = 'Tech'") is True and e("ni/rev*100 >= 5") is True
    assert e("ebit > 0") is None and e("ebit > 0 OR roe > 0.1") is True and e("ebit > 0 AND roe > 1") is False
    for bad in ("__import__('os')", "roe.__class__", "().__class__", "[1]", "lambda: 1", "roe ** 9", "nofield > 1", "sector > 3", "roe if ni else 1", "(" * 400):
        with pytest.raises(BadInput):
            e(bad)


def test_fundamentals_tie_to_source(client):
    a = next(r for r in screener.universe()[0] if r["sym"] == "AAPL")
    assert a["net_margin"] == pytest.approx(a["ni"] / a["rev"]) and a["liab"] == a["assets"] - a["equity"]


def test_fx_convention(client):
    from izzat.providers.market import fx_to_usd, quote, resolve
    assert 50 < 1 / fx_to_usd("JPY") < 400 and .5 < fx_to_usd("EUR") < 2          # quoted as units per dollar for every currency
    e, u = quote(resolve("EURUSD CURNCY"))["px"], quote(resolve("USDEUR CURNCY"))["px"]
    assert e * u == pytest.approx(1)
    assert quote(resolve("EURJPY CURNCY"))["px"] == pytest.approx(e * quote(resolve("USDJPY CURNCY"))["px"], rel=1e-9)


def test_portfolio_flow(client):
    act = lambda n, **d: client.post(f"/api/action/{n}", json=d)
    assert act("portfolio.create", name="T1").status_code == 200 and act("portfolio.create", name="T1").status_code == 400
    csv = "date,type,security,quantity,price,fee\n2025-01-02,DEPOSIT,,100000,,\n2025-01-06,BUY,BTC,0.5,95000,10\n2025-02-03,BUY,EURUSD CURNCY,1000,1.03,0\n"
    assert act("trade.import", pf="T1", csv=csv).json()["msg"].startswith("3")
    assert act("trade.import", pf="T1", csv=csv + "2025-01-06,BUY,NOSUCHSEC,1,1,0\n").status_code == 400
    d = scr(client, "PORT", pf="T1")
    k = kvs(blk(d, "k"))
    assert k["Net asset value"] - 100000 == pytest.approx(k["Total P&L"]) and k["Total P&L"] == pytest.approx(k["Unrealised"] + k["Realised, net of fees"] + k["Income"], abs=1e-6)
    p = kvs(blk(scr(client, "PORT", pf="T1", tab="PERFORMANCE"), "k"))
    assert p["Time-weighted return"] == pytest.approx(k["Net asset value"] / 100000 - 1, abs=1e-9)     # one deposit: TWR equals simple return
    assert "blocks" in scr(client, "PORT", pf="T1", tab="RISK") and "blocks" in scr(client, "MARS", pf="T1")
    assert act("trade.add", pf="T1", kind="BUY", sec="BTC", qty=1, px=1, d="2999-01-01").status_code == 400


def test_paper_trading_rules(client):
    s = lambda **d: client.post("/api/action/order.submit", json={"sec": BTC, "side": "BUY", "qty": .1, "typ": "MARKET", **d})
    r = s()                                        # no live quote here: must wait, never fill silently on an old price
    q = trading.quote_of(BTC)
    if q["age"] > 20:
        assert "WORKING" in r.json()["msg"] and "waiting" in r.json()["msg"]
        client.post("/api/action/order.cancel", json={"id": core.one("SELECT MAX(id) i FROM orders")["i"]})
    assert "FILLED" in s(allow_stale=True, tp=q["px"] * 2, sl=q["px"] * .5).json()["msg"]
    kids = core.rows("SELECT * FROM orders WHERE parent IS NOT NULL")
    assert {k["typ"] for k in kids} == {"LIMIT", "STOP"} and all(k["side"] == "SELL" for k in kids)
    for bad in ({"qty": 10}, {"qty": -1}, {"qty": "inf"}, {"typ": "LIMIT"}, {"side": "HOLD"}, {"tp": 1}, {"qty": "x"}):
        assert s(allow_stale=True, **bad).status_code == 400, bad
    assert s(allow_stale=True, typ="LIMIT", lim=q["px"] * .5).json()["msg"].endswith("WORKING")
    client.post("/api/action/order.kill", json={"on": "1"})
    assert not core.one("SELECT 1 FROM orders WHERE status='WORKING'") and s(allow_stale=True).status_code == 400
    client.post("/api/action/order.kill", json={"on": "0"})
    assert core.audit_verify()
    core.db().execute("UPDATE audit SET detail='{}' WHERE id=1")
    assert not core.audit_verify()


def test_lab_locks_holdout_and_records_once(client):
    p = {"_run": 1, "null": 5, "strat": "MOMENTUM", "_was": "MOMENTUM"}
    a = scr(client, "LAB", BTC, **p)
    assert {r["n"] for r in blk(a, "m")["rows"]} == {"TRAIN", "VALIDATE", "Buy and hold, same span"}
    scr(client, "LAB", BTC, **p)
    assert core.one("SELECT COUNT(*) c FROM experiments")["c"] == 1
    b = scr(client, "LAB", BTC, **p, holdout=True)
    assert "HOLDOUT" in {r["n"] for r in blk(b, "m")["rows"]} and core.one("SELECT 1 x FROM audit WHERE event='HOLDOUT_OPENED'")


def test_import_alert_export_report(client):
    act = lambda n, **d: client.post(f"/api/action/{n}", json=d)
    csv = "date,open,high,low,close,volume\n" + "".join(f"2026-01-{i:02d},{i+9},{i+11},{i+8},{i+10},100\n" for i in range(5, 25))
    assert act("bars.import", sec="AAPL", csv=csv).json()["msg"].startswith("20")
    assert act("bars.import", sec="AAPL", csv="date,open,high,low,close\n2026-01-01,1,0.5,2,1").status_code == 400
    h = client.get("/api/bars?sec=AAPL&days=700").json()
    assert h["source"]["status"] == "USER" and len(h["bars"]) == 20
    act("bars.delete", sec="AAPL US EQUITY")
    act("alert.add", kind="PRICE", sec="BTC", op="ABOVE", level=1)
    from izzat.app import tick
    assert any("BTCUSDT" in m["text"] for _, m in tick()) and tick() == []
    act("note.add", title="=HYPERLINK(1)", body="+cmd")
    from openpyxl import load_workbook
    r = client.post("/api/export", json={"fn": "NOTE", "params": {"all": True}})
    w = load_workbook(io.BytesIO(r.content))
    assert all(c.data_type != "f" for s in w for row in s.iter_rows() for c in row) and "Sources" in w.sheetnames
    u = act("report.create", sec=BTC, kind="MARKET NOTE", thesis="<script>alert(1)</script>").json()["open"]
    t = client.get(u)
    assert "<script>" not in t.text and "Sources" in t.text and "default-src 'none'" in t.headers["content-security-policy"]


def test_spreadsheet_api(client):
    from izzat.providers.market import quote, resolve
    assert float(client.get("/sheet/IZZAT_PRICE", params={"sec": BTC}).text) == quote(resolve(BTC))["px"]
    assert client.get("/sheet/IZZAT_PRICE", params={"sec": BTC, "meta": 1}).text.startswith("source,status,asof")
    assert .1 < float(client.get("/sheet/IZZAT_FUNDAMENTAL", params={"sec": "AAPL", "field": "net_margin"}).text) < .5
    assert len(client.get("/sheet/IZZAT_HISTORY", params={"sec": "EURUSD CURNCY", "from": "2026-01-01"}).text.splitlines()) > 200
    assert client.get("/sheet/IZZAT_PRICE", params={"sec": "NOPE"}).status_code == 400


def test_request_guards(client):
    assert client.get("/api/me", headers={"host": "evil.test"}).status_code == 421                       # DNS rebinding
    assert client.post("/api/command", json={"text": "ECO"}, headers={"origin": "https://evil.test"}).status_code == 403
    assert client.post("/api/command", content="{}", headers={"content-type": "text/plain"}).status_code == 415
    for p in ("/../../etc/passwd", "/%2e%2e/%2e%2e/backend/izzat/app.py", "/..%2f..%2fdata/izzat.db"):
        r = client.get(p)
        assert "root:" not in r.text and "FastAPI" not in r.text and not r.content.startswith(b"SQLite")
    assert client.post("/api/action/trade.delete", json={"id": "1 OR 1=1"}).status_code == 200 and core.one("SELECT COUNT(*) c FROM trades")["c"] >= 3


def test_secrets_are_encrypted_and_never_returned(client):
    client.post("/api/action/secret.set", json={"k": "FRED_API_KEY", "v": "TOPSECRETVALUE"})
    assert core.secret("FRED_API_KEY") == "TOPSECRETVALUE"
    assert b"TOPSECRETVALUE" not in core.one("SELECT v FROM secrets WHERE k='FRED_API_KEY'")["v"]
    assert "TOPSECRETVALUE" not in str(scr(client, "SET")) + str(scr(client, "AUD")) + str(scr(client, "DATA"))
    client.post("/api/action/secret.set", json={"k": "FRED_API_KEY", "v": ""})


def test_zz_accounts(client):
    """Last: creating the first user turns sign-in on."""
    act = lambda n, **d: client.post(f"/api/action/{n}", json=d)
    assert act("user.create", name="ali", pw="short").status_code == 400
    assert act("user.create", name="ali", pw="long enough pw").status_code == 200
    assert client.get("/api/me").status_code == 401 and client.get(f"/sheet/IZZAT_PRICE?sec={BTC}").status_code == 401
    assert client.post("/api/login", json={"name": "ali", "pw": "wrong"}).status_code == 403
    assert client.post("/api/login", json={"name": "ali", "pw": "long enough pw"}).status_code == 200
    assert client.get("/api/me").json()["user"] == "ali" and "T1" in str(scr(client, "PRTU"))              # data carried over
    act("user.create", name="bob", pw="another long pw")
    k = act("sheet.key").json()["msg"].split(": ")[1]
    act("msg.send", to="bob", body="hi")
    client.post("/api/logout", json={}); client.cookies.clear()
    assert client.get(f"/sheet/IZZAT_PRICE?sec={BTC}&key={k}").status_code == 200
    client.post("/api/login", json={"name": "bob", "pw": "another long pw"})
    assert "T1" not in str(scr(client, "PRTU")) and "hi" in str(scr(client, "MSG"))
    assert act("secret.set", k="FRED_API_KEY", v="x").status_code == 400 and act("user.create", name="eve", pw="another long pw").status_code == 400
