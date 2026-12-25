from __future__ import annotations

import difflib
import re
import statistics as st
from datetime import datetime, timedelta, timezone

import numpy as np

from ..analytics import series as S, valuation as va
from ..core import BadInput, Unavailable, rows as q_
from ..providers import ghdata, keyed, macro, market, sec as SEC, supply
from . import screener
from .ui import *

today = lambda: datetime.now(timezone.utc).date()


def cik_of(s) -> str:
    if s.cls != "EQUITY":
        raise BadInput(f"{s.id} is not a company")
    if s.cik:
        return s.cik
    t = SEC.tickers().get(s.sym)
    if not t:
        raise Unavailable(f"{s.sym} has no SEC filer number", "Funds and some foreign issuers do not file company facts.", "missing")
    return t[0]


def soft(f, warn):
    """Run an optional part of a screen; a missing source becomes a visible warning rather than an invented value."""
    try:
        return f()
    except Unavailable as e:
        warn.append(f"{e.reason}. {e.remedy}".strip())
        return None


@screen("DES")
def des(s, p, u):
    w, prov = [], []
    q = soft(lambda: market.quote(s), w)
    info = [("Identifier", s.id, "s"), ("Class", s.cls, "s"), ("Venue", s.exch, "s"), ("Currency", s.ccy, "s")]
    if s.cls != "EQUITY":
        b = [kv("a", s.name, info)]
        if q:
            prov.append(q["prov"])
            a, _ = market.bars(s, "1d", today() - timedelta(days=370))
            b += [kv("b", "Last", [("Price", q["px"], "n4"), ("Change", q["chg"], "n4", "t"), ("Change %", q["pct"], "pct", "t"), ("52w high", a[:, 2].max(), "n4"), ("52w low", a[:, 3].min(), "n4")]),
                  chart("c", "One year", [ser(s.sym, pts(a[:, 0], a[:, 4]))])]
        return doc('"a c" auto "b c" 1fr / 300px 1fr', b, prov, w)
    info += [("Sector", s.sector or "-", "s"), ("Industry", s.industry or "-", "s"), ("SEC CIK", s.cik or "-", "s")]
    if q:
        prov.append(q["prov"])
        info = [("Price", q["px"], "n2"), ("Change %", q["pct"], "pct", "t")] + info
    b = [kv("a", s.name, info)]
    sub = soft(lambda: SEC.submissions(cik_of(s)), w)
    snap = screener.lookup(s.sym)
    if sub:
        j, pr = sub
        prov.append(pr)
        ad = j.get("addresses", {}).get("business", {})
        b += [kv("b", "Registrant", [("Legal name", j["name"], "s"), ("SIC", f"{j.get('sic', '')} {j.get('sicDescription', '')}", "s"), ("State of inc.", j.get("stateOfIncorporationDescription") or "-", "s"),
                                     ("Fiscal year end", j.get("fiscalYearEnd") or "-", "s"), ("Filer status", re.sub("<[^>]+>", " ", j.get("category") or "-"), "s"), ("Office", f"{ad.get('city', '')} {ad.get('stateOrCountry', '')}", "s"),
                                     ("Former names", ", ".join(x["name"] for x in j.get("formerNames", [])) or "-", "s")]),
              table("d", "Recent filings", [col("filed", "Filed", "s", 11), col("form", "Form", "s", 9), col("desc", "Description", "s"), col("url", "Doc", "link", 5)], j["list"][:40])]
    if snap:
        r, pr = snap
        prov.append(pr)
        b.append(kv("c", f"Fiscal year to {r['fye']}", [("Revenue", r["rev"], "big"), ("Operating income", r["ebit"], "big"), ("Net income", r["ni"], "big"), ("Diluted EPS", r["eps"], "n2"), ("Operating cash flow", r["cfo"], "big"),
                 ("Total assets", r["assets"], "big"), ("Equity", r["equity"], "big"), ("Net margin", r["net_margin"], "pct1"), ("ROE", r["roe"], "pct1"), ("ROA", r["roa"], "pct1"), ("Diluted shares", r["shares"], "big"), ("10-K filed", r["filed"], "s")]))
    menu = [{"c": c, "n": n} for c, n in (("FA", "Statements"), ("GP", "Chart"), ("SPLC", "Supply map"), ("RV", "Peers"), ("DCF", "Valuation"), ("ERN", "Earnings"), ("DVD", "Dividends"), ("FIL", "Filings"), ("INS", "Insiders"), ("CN", "News"), ("RPT", "Report"))]
    b.append(table("m", "Go to", [col("c", "Code", "s", 7, cmd=s.id + " {c}"), col("n", "Function", "s")], menu, numbered=True))
    return doc('"a b m" auto "c d d" 1fr / 1fr 1.2fr 220px', b, prov, w)


@screen("FA")
def fa(s, p, u):
    asof, orig = p.s("asof"), p.s("basis", "LATEST") == "AS FIRST REPORTED"
    if asof:
        p.d("asof", None)
    n, pr = SEC.company(cik_of(s), asof or None, orig)
    per, stmt = p.s("per", "ANNUAL"), p.s("stmt", "IS")
    data = n[{"ANNUAL": "A", "QUARTERLY": "Q", "TTM": "T"}.get(per, "A")]
    ends = sorted(data)[-(p.i("n", 8, 2, 40)):]
    if not ends:
        raise Unavailable(f"No {per.lower()} periods in SEC data for {s.sym}", kind="missing")
    allends = sorted(data)
    lag = 4 if per != "ANNUAL" else 1
    pv = lambda e: data[allends[allends.index(e) - lag]] if allends.index(e) >= lag else None
    fm = lambda l: "n2" if l in ("Diluted EPS", "Dividends per share") else "big"
    if stmt == "RATIOS":
        rr = {e: SEC.ratios(data[e], pv(e), 4 if per == "QUARTERLY" else 1) for e in ends}
        names = list(dict.fromkeys(k for r in rr.values() for k in r))
        pct = lambda k: not any(x in k for x in ("ratio", "Debt", "debt", "coverage", "turnover", "capital")) or k == "Payout ratio"
        rows = [{"line": k, "_f": "big" if k == "Working capital" else "pct1" if pct(k) else "n2", **{e: rr[e].get(k) for e in ends}} for k in names]
    else:
        lines = SEC.STMT.get(stmt, SEC.STMT["IS"]) + {"IS": ["EBITDA"], "CF": ["Free cash flow"], "BS": ["Total debt", "Net debt"]}.get(stmt, [])
        rows = [{"line": l, "_f": fm(l), "_b": l in ("Revenue", "Net income", "Free cash flow", "Total assets", "Equity", "Operating income"), **{e: data[e].get(l) for e in ends}} for l in lines if any(l in data[e] for e in ends)]
    cs = [ser(k, [[ms(e), data[e].get(k)] for e in ends if data[e].get(k) is not None], c) for k, c in (("Revenue", "a"), ("Net income", "b"), ("Free cash flow", "c"))]
    m = [ser(k, [[ms(e), SEC.ratios(data[e]).get(k)] for e in ends if k in SEC.ratios(data[e])], c) for k, c in (("Gross margin", "a"), ("Operating margin", "b"), ("Net margin", "c"))]
    f = form("f", "", [field("stmt", "Statement", stmt, "tabs", ["IS", "BS", "CF", "RATIOS"]), field("per", "Period", per, "select", ["ANNUAL", "QUARTERLY", "TTM"]), field("n", "Columns", len(ends), w=4),
                       field("basis", "Basis", p.s("basis", "LATEST"), "select", ["LATEST", "AS FIRST REPORTED"]), field("asof", "Known as of", asof, w=11)])
    return doc('"f f" auto "t t" 1fr "x y" 190px / 1fr 1fr', [f, table("t", f"{s.name}: {stmt}, {per.lower()}, USD", [col("line", "Period ending", "s", 22)] + [col(e, e, "row", 11) for e in ends], rows, freeze=True),
        chart("x", "Revenue, net income, free cash flow", cs, kind="bar", f="big"), chart("y", "Margins", m, f="pct1")], [pr], ["Reported figures from company filings. FCF, EBITDA and ratios are calculated here."])


@screen("GF")
def gf(s, p, u):
    f, per = p.s("field", "Revenue"), p.s("per", "TTM")
    names = [x.strip() for x in p.s("vs").split(",") if x.strip()][:4]
    opts = list(dict.fromkeys(SEC.STMT["IS"] + SEC.STMT["CF"] + SEC.STMT["BS"] + ["Free cash flow", "Net debt", "Gross margin", "Operating margin", "Net margin"]))
    out, pr, w = [], [], []
    for i, x in enumerate([s] + [market.resolve(n) for n in names]):
        r = soft(lambda: SEC.company(cik_of(x)), w)
        if not r:
            continue
        n, q = r
        D = n[{"ANNUAL": "A", "QUARTERLY": "Q", "TTM": "T"}.get(per, "T")]
        v = {e: D[e].get(f, SEC.ratios(D[e]).get(f)) for e in sorted(D)}
        out.append((x, [[ms(e), y] for e, y in v.items() if y is not None], v))
        pr.append(q)
    if not any(o[1] for o in out):
        raise Unavailable(f"No reported {f} for {s.sym}", "; ".join(w) or "Choose another line.", "outage" if w else "missing")
    fm = "pct1" if "margin" in f.lower() else "n2" if f in ("Diluted EPS", "Dividends per share") else "big"
    ends = sorted({e for o in out for e in o[2]}, reverse=True)
    return doc('"f" auto "c" 1.6fr "t" 1fr / 1fr', [form("f", "", [field("field", "Line", f, "select", opts), field("per", "Period", per, "tabs", ["ANNUAL", "QUARTERLY", "TTM"]), field("vs", "Against", ", ".join(names), w=24)]),
        chart("c", f"{f}, {per.lower()}", [ser(o[0].sym, o[1], "abcde"[i]) for i, o in enumerate(out)], f=fm), table("t", "Values", [col("e", "Period end", "s", 11)] + [col(f"c{i}", o[0].sym, fm) for i, o in enumerate(out)], [{"e": e, **{f"c{i}": o[2].get(e) for i, o in enumerate(out)}} for e in ends])], pr, w)


@screen("ERN")
def ern(s, p, u):
    n, pr = SEC.company(cik_of(s))
    Q = n["Q"]
    ends = sorted(e for e in Q if "Revenue" in Q[e] or "Net income" in Q[e])
    rows = []
    for i, e in enumerate(ends):
        v, y = Q[e], Q[ends[i - 4]] if i >= 4 else {}
        g = lambda k: v[k] / y[k] - 1 if v.get(k) is not None and y.get(k) and y[k] > 0 else None
        lag = (datetime.fromisoformat(n["filed"][e]) - datetime.fromisoformat(e)).days if e in n["filed"] else None
        rows.append({"e": e, "eps": v.get("Diluted EPS"), "epsg": g("Diluted EPS"), "rev": v.get("Revenue"), "revg": g("Revenue"), "ni": v.get("Net income"), "nm": SEC.ratios(v).get("Net margin"), "filed": n["filed"].get(e), "lag": lag})
    rows = rows[::-1][:40]
    r2 = rows[::-1]
    return doc('"t x" 1fr "t y" 1fr / 1.4fr 1fr', [
        table("t", f"{s.name}: quarterly results", [col("e", "Quarter end", "s", 11), col("eps", "EPS"), col("epsg", "YoY", "pct1", tone=True), col("rev", "Revenue", "big"), col("revg", "YoY", "pct1", tone=True), col("ni", "Net income", "big"), col("nm", "Margin", "pct1"), col("filed", "First filed", "s", 11), col("lag", "Lag d", "n0")], rows),
        chart("x", "Diluted EPS", [ser("EPS", [[ms(r["e"]), r["eps"]] for r in r2 if r["eps"] is not None])], kind="bar"), chart("y", "Revenue growth, year on year", [ser("Revenue YoY", [[ms(r["e"]), r["revg"]] for r in r2 if r["revg"] is not None], "b")], f="pct1", zero=True)],
        [pr], ["Fourth-quarter EPS is not reported separately in XBRL and is left blank rather than derived."])


@screen("DVD")
def dvd(s, p, u):
    n, pr = SEC.company(cik_of(s))
    A, rows, prev = n["A"], [], None
    for e in sorted(A):
        v = A[e]
        d = v.get("Dividends per share")
        fcf, paid = v.get("Free cash flow"), v.get("Dividends paid")
        rows.append({"e": e, "d": d, "g": d / prev - 1 if d and prev else None, "eps": v.get("Diluted EPS"), "pay": d / v["Diluted EPS"] if d and v.get("Diluted EPS", 0) > 0 else None, "paid": paid, "fcf": fcf,
                     "cov": fcf / paid if fcf and paid else None, "bb": v.get("Buybacks")})
        prev = d or prev
    if not any(r["d"] or r["paid"] for r in rows):
        raise Unavailable(f"{s.sym} reports no dividends in its XBRL filings", kind="missing")
    return doc('"t" 1fr "x" 220px / 1fr', [table("t", f"{s.name}: dividends by fiscal year", [col("e", "Year end", "s", 11), col("d", "Per share", "n4"), col("g", "Growth", "pct1", tone=True), col("eps", "EPS"), col("pay", "Payout", "pct1"), col("paid", "Cash paid", "big"), col("fcf", "Free cash flow", "big"), col("cov", "FCF cover"), col("bb", "Buybacks", "big")], rows[::-1]),
        chart("x", "Dividends per share", [ser("DPS", [[ms(r["e"]), r["d"]] for r in rows if r["d"]])], kind="bar")], [pr], ["Shown as reported; earlier years are not split-adjusted unless the company restated them."])


@screen("FIL")
def fil(s, p, u):
    j, pr = SEC.submissions(cik_of(s))
    f = p.s("form").upper()
    r = [x for x in j["list"] if not f or x["form"].startswith(f)]
    for x in r:
        x["what"] = ", ".join(SEC_ITEMS.get(i, i) for i in x["items"].split(",")) if x["items"] else x["desc"]
    return doc('"f" auto "t" 1fr / 1fr', [form("f", "", [field("form", "Form", f or "", "tabs", ["", "10-K", "10-Q", "8-K", "4", "SC 13", "DEF 14A", "S-", "424B"])]),
        table("t", f"{j['name']}: {len(r)} filings", [col("filed", "Filed", "s", 11), col("period", "Period", "s", 11), col("form", "Form", "s", 10), col("what", "Content", "s"), col("accepted", "Accepted (UTC)", "s", 25), col("url", "Doc", "link", 6)], r)], [pr])


from ..providers.news import ITEMS as _IT  # noqa: E402
SEC_ITEMS = {k: v[0].title() for k, v in _IT.items()}


@screen("INS")
def ins(s, p, u):
    j, pr = SEC.submissions(cik_of(s))
    fs = [x for x in j["list"] if x["form"] == "4"][:p.i("n", 25, 1, 60)]
    from concurrent.futures import ThreadPoolExecutor
    def g(f):
        try:
            return [{**t, "filed": f["filed"], "url": f["url"]} for t in SEC.form4(f["url"])]
        except Exception:
            return None
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(g, fs))
    rows, bad = [t for r in res if r for t in r], sum(r is None for r in res)
    names = {"P": "Open-market buy", "S": "Open-market sale", "A": "Award", "M": "Option exercise", "F": "Tax withholding", "G": "Gift", "D": "Return to issuer", "C": "Conversion"}
    for t in rows:
        t["kind"], t["val"], t["signed"] = names.get(t["code"], t["code"]), t["sh"] * t["px"], t["sh"] * (1 if t["ad"] == "A" else -1)
    buy, sell = sum(t["val"] for t in rows if t["code"] == "P"), sum(t["val"] for t in rows if t["code"] == "S")
    return doc('"k" auto "t" 1fr / 1fr', [kv("k", f"{s.name}: last {len(fs)} Form 4 filings", [("Open-market buys", buy, "big"), ("Open-market sales", sell, "big"), ("Net", buy - sell, "big", "t"), ("Buyers", len({t["who"] for t in rows if t["code"] == "P"}), "n0")], 4),
        table("t", "Transactions", [col("date", "Traded", "s", 11), col("filed", "Filed", "s", 11), col("who", "Insider", "s"), col("title", "Role", "s"), col("kind", "Type", "s"), col("signed", "Shares", "n0", tone=True), col("px", "Price"), col("val", "Value", "big"), col("held", "Held after", "n0"), col("url", "Doc", "link", 5)], rows)],
        [pr], [f"{bad} filings could not be parsed" if bad else ""])


@screen("OWN")
def own(s, p, u):
    j, pr = SEC.submissions(cik_of(s))
    big = [x for x in j["list"] if x["form"].replace("SCHEDULE", "SC").startswith(("SC 13D", "SC 13G"))]
    d = ins(s, Params(n=40), u)
    last = {}
    for t in d["blocks"][1]["rows"]:
        if t["who"] not in last:
            last[t["who"]] = t
    sh = screener.lookup(s.sym)
    so = sh[0]["shares"] if sh else None
    rows = sorted(({**t, "pct": t["held"] / so if so else None} for t in last.values()), key=lambda t: -t["held"])
    return doc('"a b" 1fr / 1fr 1fr', [table("a", "Insiders by last reported direct holding", [col("who", "Holder", "s"), col("title", "Role", "s"), col("held", "Shares", "n0"), col("pct", "% diluted", "pct"), col("date", "As of", "s", 11)], rows),
        table("b", "Holders above 5%: 13D and 13G filings", [col("filed", "Filed", "s", 11), col("form", "Form", "s", 14), col("desc", "Description", "s"), col("url", "Doc", "link", 5)], big)], [pr], ["Holdings are as of each filing, not today. Institutional totals need the bulk 13F file; HDS shows them manager by manager."])


MANAGERS = {"Berkshire Hathaway": "1067983", "Bridgewater": "1350694", "Renaissance Technologies": "1037389", "Citadel Advisors": "1423053", "Two Sigma": "1179392", "Pershing Square": "1336528", "Third Point": "1040273", "Appaloosa": "1656456", "Scion": "1649339", "Tiger Global": "1167483"}


@screen("HDS")
def hds(s, p, u):
    m = p.s("mgr", "Berkshire Hathaway")
    h = SEC.holdings13f(p.s("cik") or MANAGERS.get(m, "1067983"))
    cur, old = h[0], {(r["cusip"], r["pc"]): r for r in h[1]["rows"]} if len(h) > 1 else {}
    tot, rows = sum(r["val"] for r in cur["rows"]), []
    for r in cur["rows"]:
        o = old.pop((r["cusip"], r["pc"]), None)
        rows.append({**r, "w": r["val"] / tot, "d": r["sh"] - o["sh"] if o else r["sh"], "dp": r["sh"] / o["sh"] - 1 if o and o["sh"] else None, "st": "NEW" if not o else "ADDED" if r["sh"] > o["sh"] else "CUT" if r["sh"] < o["sh"] else "HELD"})
    rows += [{**o, "val": 0, "w": 0, "d": -o["sh"], "dp": -1, "sh": 0, "st": "SOLD OUT"} for o in old.values()]
    q = p.s("q").upper()
    rows = [r for r in rows if not q or q in (r["name"] or "").upper()]
    age = (today() - datetime.fromisoformat(cur["period"]).date()).days
    return doc('"f f" auto "k k" auto "t t" 1fr / 1fr 1fr', [form("f", "", [field("mgr", "Manager", m, "select", list(MANAGERS), 24), field("cik", "or CIK", p.s("cik"), w=11), field("q", "Issuer contains", p.s("q"), w=16)]),
        kv("k", cur["manager"], [("Position date", cur["period"], "s"), ("Filed", cur["filed"], "s"), ("Age today, days", age, "n0"), ("Reported value", tot, "big"), ("Lines", len(cur["rows"]), "n0"), ("Top 10 weight", sum(sorted((r["w"] for r in rows), reverse=True)[:10]), "pct1")], 3),
        table("t", "Reported positions", [col("name", "Issuer", "s"), col("cls", "Class", "s", 12), col("pc", "P/C", "s", 5), col("cusip", "CUSIP", "s", 11), col("val", "Value", "big"), col("w", "Weight", "pct"), col("sh", "Shares", "n0"), col("d", "Change", "n0", tone=True), col("dp", "Change %", "pct1", tone=True), col("st", "Status", "s", 9)], rows)],
        [Prov("SEC EDGAR 13F-HR", "REPORTED", cur["period"], url=cur["url"])], [f"Positions are as of {cur['period']} and were disclosed {cur['filed']}. They are not current trading activity."])


def _sections(html_: bytes, which: str) -> str:
    import html as H
    t = H.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style|ix:header).*?</\1>", " ", re.sub(r"(?i)</(p|div|tr|h\d)>", ". ", html_.decode("utf8", "ignore")))))
    t = re.sub(r"[\s\u00a0]+", " ", t)
    a, b = {"RISK FACTORS": (r"item\s*1a\W{1,5}risk factors", r"item\s*(1b|2)\W"), "MD&A": (r"item\s*7\W{1,5}management.s discussion", r"item\s*(7a|8)\W")}[which]
    best = ""
    for m in re.finditer(a, t, re.I):
        e = re.search(b, t[m.end():], re.I)
        seg = t[m.end():m.end() + (e.start() if e else 400000)]
        best = max(best, seg, key=len)
    return best


@screen("FDIF")
def fdif(s, p, u):
    which = p.s("part", "RISK FACTORS")
    j, pr = SEC.submissions(cik_of(s))
    k = [x for x in j["list"] if x["form"] == "10-K"][:2]
    if len(k) < 2:
        raise Unavailable("Fewer than two 10-K filings on record", kind="missing")
    a, b = (_sections(SEC._get(x["url"], float("inf"))[0], which) for x in k[::-1])
    if len(a) < 500 or len(b) < 500:
        raise Unavailable(f"Could not locate the {which} section in both filings", "Open them from FIL.", "missing")
    add, rem = diff_sentences(a, b)
    return doc('"f f" auto "k k" auto "a b" 1fr / 1fr 1fr', [form("f", "", [field("part", "Section", which, "tabs", ["RISK FACTORS", "MD&A"])]),
        kv("k", s.name, [("Older 10-K", k[1]["filed"], "s"), ("Newer 10-K", k[0]["filed"], "s"), ("Words before", len(a.split()), "n0"), ("Words after", len(b.split()), "n0"), ("Sentences added", len(add), "n0"), ("Sentences removed", len(rem), "n0")], 3),
        table("a", "Added or rewritten", [col("t", "Sentence", "s")], [{"t": x} for x in add], wrap=True), table("b", "Removed", [col("t", "Sentence", "s")], [{"t": x} for x in rem], wrap=True)], [pr])


def diff_sentences(a: str, b: str):
    sp = lambda t: [x.strip() for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", t) if len(x.split()) > 6]
    nz = lambda x: re.sub(r"\W+", " ", x.lower()).strip()
    A, B = sp(a), sp(b)
    na, nb = {nz(x) for x in A}, {nz(x) for x in B}
    return [x for x in B if nz(x) not in na], [x for x in A if nz(x) not in nb]


@screen("EE")
def ee(s, p, u):
    d, pr = keyed.finnhub(f"stock/earnings?symbol={s.sym}")
    rows = [{"e": r["period"], "a": r["actual"], "c": r["estimate"], "s": (r["actual"] or 0) - (r["estimate"] or 0), "sp": (r["surprisePercent"] or 0) / 100} for r in d]
    return doc('"t" 1fr / 1fr', [table("t", f"{s.name}: reported against consensus", [col("e", "Period", "s", 11), col("a", "Actual EPS", "n4"), col("c", "Consensus", "n4"), col("s", "Surprise", "n4", tone=True), col("sp", "Surprise %", "pct1", tone=True)], rows)], [pr])


@screen("ANR")
def anr(s, p, u):
    d, pr = keyed.finnhub(f"stock/recommendation?symbol={s.sym}")
    ks = ["strongBuy", "buy", "hold", "sell", "strongSell"]
    for r in d:
        n = sum(r[k] for k in ks)
        r["n"], r["score"] = n, sum(r[k] * x for k, x in zip(ks, (5, 4, 3, 2, 1))) / n if n else None
    return doc('"t" 1fr "c" 1fr / 1fr', [table("t", f"{s.name}: analyst ratings by month", [col("period", "Month", "s", 11)] + [col(k, t, "n0") for k, t in zip(ks, ("Strong buy", "Buy", "Hold", "Sell", "Strong sell"))] + [col("n", "Analysts", "n0"), col("score", "Score, 5 best")], d),
        chart("c", "Average score", [ser("Score", [[ms(r["period"]), r["score"]] for r in d[::-1]])])], [pr])


def _nolicence(code, why, alt):
    @screen(code)
    def f(s, p, u):
        raise Unavailable(why, alt, "licence")
    return f




@screen("SPLC")
def splc(s, p, u):
    r = supply.chain(cik_of(s), s.sym, s.name, p.b("new", False))
    known = {x["sym"]: x["name"] for x in q_("SELECT sym,name FROM securities WHERE cls='EQUITY'")}
    def row(x):
        t = x["sym"].replace("-", ".") if x["sym"].replace("-", ".") in known else x["sym"]
        n = known.get(t) if t in known else x["name"]
        n = supply.ALSO.get(x["sym"], [x["name"]])[0] if n == x["sym"] else supply.short(n)
        return {**x, "rel": x["rel"].title(), "sym": t, "name": n.title() if n.isupper() and len(n) > 5 else n, "cmd": f"{t} US EQUITY SPLC" if t in known else ""}
    L = sorted(map(row, r["links"]), key=lambda x: (-(x["share"] or 0), x["by"] != s.sym, x["name"].lower()))
    if not L and not r["anon"]:
        raise Unavailable(f"No annual report names a customer or supplier of {s.sym}", "Companies must disclose a customer above 10% of sales, but often without naming it. " + r["miss"], "empty")
    f = r["own"]
    side = lambda k: [x for x in L if x["rel"] == k]
    sup, cus, com = side("Supplier"), side("Customer"), side("Competitor")
    C = [col("rel", "Is a", "s", 11), col("sym", "Ticker", "s", 8, cmd="{cmd}"), col("name", "Company", "s", 24), col("share", "Share of sales", "pct1"), col("by", "Said by", "s", 9), col("filed", "Filed", "s", 11), col("quote", "Sentence in the annual report", "s"), col("url", "Read", "link", 5)]
    b = [graph("g", f"Who {supply.short(s.name)} buys from, and who buys from it", {"name": supply.short(s.name), "sym": s.sym}, sup, cus), table("t", f"Evidence: {len(sup)} suppliers, {len(cus)} customers, {len(com)} named competitors", C, sup + cus + [{"rel": "Unnamed", "by": s.sym, "filed": f.get("filed", ""), "quote": a, "url": f.get("url", "")} for a in r["anon"]] + com)]
    w = ["Read by rule from annual reports, so it is incomplete, and about 2 lines in 10 misread the sentence. Check the evidence before relying on one. Private and most foreign companies do not appear."]
    if r["miss"]:
        w.append(r["miss"] + ". Open the screen again to retry.")
    pr = Prov("SEC EDGAR 10-K text and full-text search", "FILING", f.get("filed", ""), datetime.fromtimestamp(r["at"], timezone.utc).isoformat(timespec="seconds"), f.get("url", ""), "Share of sales is the seller's own figure from its latest report; a few are for one segment")
    return doc('"g" 3fr "t" minmax(5em,1fr) / 1fr', b, [pr], w)


_nolicence("CRPR", "Credit ratings are licensed by the rating agencies", "Issuers often state their own ratings in the 10-K liquidity section: open FDIF and choose MD&A.")
_nolicence("SRCH", "Corporate and municipal bond reference data is licensed", "Analyse any bond by typing its terms in YAS, CALL or FIW.")
_nolicence("ECFC", "Consensus economic forecasts are proprietary survey data", "ECST shows actual releases; WIRP and FWCV show market-implied paths.")


@screen("EQS")
def eqs(s, p, u):
    return screener.view(p, u)


@screen("RV")
def rv(s, p, u):
    U, pr = screener.universe()
    me = next((r for r in U if r["sym"] == s.sym), None)
    if not me:
        raise Unavailable(f"{s.sym} is outside the S&P 500 fundamentals set", kind="missing")
    lvl = p.s("level", "SUB-INDUSTRY")
    pe = [r for r in U if (r["ind"] == me["ind"] if lvl == "SUB-INDUSTRY" else r["sector"] == me["sector"])]
    w = []
    cols = [("rev", "Revenue", "big"), ("net_margin", "Net margin", "pct1"), ("op_margin", "Op margin", "pct1"), ("roe", "ROE", "pct1"), ("roa", "ROA", "pct1"), ("cfo_margin", "CFO margin", "pct1"), ("liab_eq", "Liab/equity", "n2"), ("turn", "Asset turn", "n2")]
    px = {}
    if market.keyed.P["alpaca"].configured or q_("SELECT 1 FROM imported_bars LIMIT 1"):
        for r in pe[:25]:
            try:
                px[r["sym"]] = market.quote(market.resolve(r["sym"]))["px"]
            except (Unavailable, BadInput):
                pass
    if px:
        for r in pe:
            c = px.get(r["sym"])
            r = r.update(pe=c / r["eps"] if c and r["eps"] and r["eps"] > 0 else None, ps=c * r["shares"] / r["rev"] if c and r["shares"] and r["rev"] else None, pb=c * r["shares"] / r["equity"] if c and r["shares"] and r["equity"] and r["equity"] > 0 else None)
        cols += [("pe", "P/E", "n2"), ("ps", "P/S", "n2"), ("pb", "P/B", "n2")]
    else:
        w.append("Price multiples need an equity price source. Add a free key in SET.")
    med = {k: st.median([r[k] for r in pe if r.get(k) is not None]) if any(r.get(k) is not None for r in pe) else None for k, *_ in cols}
    rank = [{"k": t, "me": me.get(k), "med": med[k], "_f": f, "pct": (sum(r[k] <= me[k] for r in pe if r.get(k) is not None) / sum(r.get(k) is not None for r in pe)) if me.get(k) is not None else None} for k, t, f in cols]
    rows = [{**r, "_b": r["sym"] == s.sym} for r in sorted(pe, key=lambda r: -(r["rev"] or 0))]
    return doc('"f f" auto "t r" 1fr "t x" 1fr / 1.7fr 1fr', [form("f", "", [field("level", "Peers", lvl, "tabs", ["SUB-INDUSTRY", "SECTOR"])]),
        table("t", f"{len(pe)} peers: {me['ind'] if lvl == 'SUB-INDUSTRY' else me['sector']}", [col("sym", "Ticker", "s", 7, cmd="{sym} US EQUITY RV"), col("name", "Company", "s", 22), col("fye", "FY end", "s", 11)] + [col(k, t, f) for k, t, f in cols], rows),
        table("r", f"{s.sym} against the median", [col("k", "Measure", "s"), col("me", s.sym, "row"), col("med", "Median", "row"), col("pct", "Percentile", "pct1")], rank),
        chart("x", "Net margin against ROE", [ser("Peers", [[r["net_margin"], r["roe"], r["sym"]] for r in pe if r["net_margin"] is not None and r["roe"] is not None and abs(r["roe"]) < 2], "c"), ser(s.sym, [[me["net_margin"], me["roe"], s.sym]] if me["roe"] is not None else [], "a")], kind="scatter", x="num", f="pct1", xf="pct1")], [pr], w)


@screen("BI")
def bi(s, p, u):
    U, pr = screener.universe()
    sec = p.s("sector") or s and s.sector or "Information Technology"
    def agg(rs):
        t = lambda k: sum(r[k] or 0 for r in rs)
        rev, ok = t("rev"), [r for r in rs if r["ebit"] is not None]
        top = sorted((r["rev"] or 0 for r in rs), reverse=True)
        return {"n": len(rs), "rev": rev, "ni": t("ni"), "nm": t("ni") / rev if rev else None, "om": sum(r["ebit"] for r in ok) / sum(r["rev"] for r in ok if r["rev"]) if ok and sum(r["rev"] or 0 for r in ok) else None,
                "roe": t("ni") / t("equity") if t("equity") > 0 else None, "hhi": sum((x / rev) ** 2 for x in top) * 1e4 if rev else None, "c4": sum(top[:4]) / rev if rev else None}
    secs = sorted({r["sector"] for r in U if r["sector"]})
    A = [{"g": x, **agg([r for r in U if r["sector"] == x])} for x in secs]
    inds = sorted({r["ind"] for r in U if r["sector"] == sec})
    B = [{"g": x, **agg([r for r in U if r["ind"] == x and r["sector"] == sec])} for x in inds]
    c = [col("n", "Cos", "n0"), col("rev", "Revenue", "big"), col("ni", "Net income", "big"), col("om", "Op margin", "pct1"), col("nm", "Net margin", "pct1"), col("roe", "ROE", "pct1"), col("c4", "Top 4 share", "pct1"), col("hhi", "HHI", "n0")]
    lead = sorted((r for r in U if r["sector"] == sec), key=lambda r: -(r["rev"] or 0))
    return doc('"f f" auto "a l" 1fr "b l" 1.2fr / 1.6fr 1fr', [form("f", "", [field("sector", "Sector", sec, "select", secs, 26)]), table("a", "All sectors", [col("g", "Sector", "s")] + c, [{**r, "_b": r["g"] == sec} for r in A]), table("b", f"{sec}: sub-industries", [col("g", "Sub-industry", "s")] + c, B),
        table("l", "Companies by revenue", [col("sym", "Ticker", "s", 7, cmd="{sym} US EQUITY DES"), col("name", "Company", "s"), col("rev", "Revenue", "big"), col("net_margin", "Net margin", "pct1")], lead)], [pr], ["Aggregates of S&P 500 members' last fiscal year. Concentration is within the index, not the whole market."])


@screen("DCF")
def dcf(s, p, u):
    w, prov, base = [], [USERP, MODEL], {}
    if s.cls == "EQUITY":
        r = soft(lambda: SEC.company(cik_of(s)), w)
        if r and r[0]["T"]:
            t = r[0]["T"][max(r[0]["T"])]
            prov.append(r[1])
            base = {"rev": t.get("Revenue"), "margin": SEC.ratios(t).get("Operating margin"), "nd": t.get("Net debt"), "sh": t.get("Diluted shares"), "tax": (t["Income tax"] / t["Pretax income"]) if t.get("Income tax") and t.get("Pretax income", 0) > 0 else None}
        else:
            sn = screener.lookup(s.sym)
            if sn:
                prov.append(sn[1])
                w.append("Using last fiscal-year figures; net debt is not in this source and starts at zero, so enter it.")
                base = {"rev": sn[0]["rev"], "margin": sn[0]["op_margin"], "sh": sn[0]["shares"]}
    if not base.get("rev") and not p.get("rev"):
        w.append("No reported figures available: type your own.")
    d = lambda k, x, m=1: round((base.get(k) or x) * m, 4)
    rev, g, gT = p.n("rev", d("rev", 1000, 1e-6), 1e-6), p.n("g", 8, -50, 150), p.n("tg", 2.5, -5, 6)
    mg, mT = p.n("margin", d("margin", .2, 100), -100, 100), p.n("marginT", d("margin", .2, 100), -100, 100)
    tax, re_, nd, sh = p.n("tax", min(max(d("tax", .21, 100), 0), 50), 0, 60), p.n("reinv", 25, -100, 100), p.n("nd", d("nd", 0, 1e-6)), p.n("sh", d("sh", 100, 1e-6), 1e-9)
    rf, beta, erp, kd, dw, px, yrs = p.n("rf", 4.5), p.n("beta", 1, -1, 5), p.n("erp", 4.5), p.n("kd", 5.5), p.n("dw", 10, 0, 95), p.n("px", 0, 0), p.i("yrs", 10, 3, 20)
    if not px and s.cls == "EQUITY":
        q = soft(lambda: market.quote(s), w)
        if q:
            px = q["px"]
            prov.append(q["prov"])
    W = va.wacc(rf / 100, beta, erp / 100, kd / 100, tax / 100, 100 - dw, dw)
    k = dict(rev=rev, g=g / 100, gT=gT / 100, margin=mg / 100, marginT=mT / 100, tax=tax / 100, reinv=re_ / 100, w=W["wacc"], tg=gT / 100, net_debt=nd, shares=sh, years=yrs)
    r = va.dcf(**k)
    sc = [{"n": n, **{x: v[x] for x in ("ev", "equity", "ps", "tvshare")}, "up": v["ps"] / px - 1 if px else None} for n, v in ((n, va.dcf(**{**k, "g": k["g"] + dg, "marginT": k["marginT"] * mm, "w": k["w"] + dw_})) for n, dg, mm, dw_ in (("Bear", -.04, .8, .01), ("Base", 0, 1, 0), ("Bull", .04, 1.15, -.005)))]
    ws, ts = [k["w"] + x / 200 for x in range(-3, 4)], [k["tg"] + x / 200 for x in range(-2, 3)]
    sens = [[va.dcf(**{**k, "w": a, "tg": b, "gT": b})["ps"] if a > b + .002 else None for b in ts] for a in ws]
    mc = va.monte_carlo(k, n=3000)
    h, e = np.histogram(np.clip(mc, *np.quantile(mc, [.005, .995])), 40)
    kr = {a: b for a, b in k.items() if a != "g"}
    ig = va.reverse_dcf(px, **kr) if px else None
    out = [("Enterprise value, mn", r["ev"], "n0"), ("Equity value, mn", r["equity"], "n0"), ("Value per share", r["ps"], "n2"), ("Market price", px or None, "n2"), ("Upside", r["ps"] / px - 1 if px else None, "pct1", "t"), ("Margin of safety", 1 - px / r["ps"] if px and r["ps"] > 0 else None, "pct1", "t"),
           ("Growth implied by price", ig, "pct1"), ("Terminal share of EV", r["tvshare"], "pct1"), ("Cost of equity", W["ke"], "pct"), ("WACC", W["wacc"], "pct"), ("Simulated P10 / share", np.quantile(mc, .1), "n2"), ("Simulated P90 / share", np.quantile(mc, .9), "n2")]
    F = [field(a, b, c, w=w_) for a, b, c, w_ in (("rev", "Revenue, mn", rev, 12), ("g", "Growth yr 1 %", g, 7), ("tg", "Terminal growth %", gT, 7), ("margin", "EBIT margin now %", mg, 7), ("marginT", "EBIT margin end %", mT, 7), ("tax", "Tax %", tax, 7), ("reinv", "Reinvestment, % NOPAT", re_, 7), ("nd", "Net debt, mn", nd, 12), ("sh", "Diluted shares, mn", sh, 12),
         ("rf", "Risk-free %", rf, 7), ("beta", "Beta", beta, 7), ("erp", "Equity premium %", erp, 7), ("kd", "Pre-tax debt cost %", kd, 7), ("dw", "Debt weight %", dw, 7), ("px", "Price", px or "", 9), ("yrs", "Years", yrs, 4))]
    return doc('"f o m" auto "t t m" 1fr "s x x" 1fr / 1fr 1fr 1fr', [form("f", "Assumptions (all editable)", F, cols=2, save="DCF"), kv("o", "Result", out), table("t", "Projection, mn", [col("y", "Yr", "n0", 4), col("g", "Growth", "pct1"), col("rev", "Revenue", "n0"), col("m", "Margin", "pct1"), col("nopat", "NOPAT", "n0"), col("fcf", "Free cash flow", "n0"), col("df", "Discount", "n4"), col("pv", "Present value", "n0")], r["rows"]),
        table("m", "Scenarios", [col("n", "Case", "s"), col("ev", "EV, mn", "n0"), col("ps", "Per share"), col("up", "Upside", "pct1", tone=True)], sc), heat("s", "Per share: WACC down, terminal growth across", [f"{x:.2%}" for x in ws], [f"{x:.2%}" for x in ts], sens, "n2"),
        chart("x", "Monte Carlo value per share, 3,000 draws (growth sd 3pt, margin 3pt, WACC 1pt)", [ser("Draws", [[(a + b) / 2, int(n)] for a, b, n in zip(e, e[1:], h)])], kind="bar", x="num", f="n0", xf="n2", vline=px or None)], prov, w + ["Forecasts are your assumptions, not company guidance."])


@screen("DDM")
def ddm(s, p, u):
    d0, g1, n, g2, ke = p.n("d0", 2, 0), p.n("g1", 7, -50, 60) / 100, p.i("n", 7, 1, 50), p.n("g2", 3, -5, 10) / 100, p.n("ke", 9, 0, 50) / 100
    b0, roe, po = p.n("b0", 25, 0), p.n("roe", 15, -50, 200) / 100, p.n("po", 40, 0, 100) / 100
    v, ri = va.ddm(d0, g1, n, g2, ke), va.residual_income(b0, roe, po, ke, n)
    ks, gs = [ke + i / 200 for i in range(-3, 4)], [g2 + i / 200 for i in range(-2, 3)]
    return doc('"f o" auto "h h" 1fr / 1.3fr 1fr', [form("f", "Inputs", [field(a, b, c, w=7) for a, b, c in (("d0", "Dividend, last 12m", d0), ("g1", "Stage 1 growth %", g1 * 100), ("n", "Stage 1 years", n), ("g2", "Terminal growth %", g2 * 100), ("ke", "Cost of equity %", ke * 100), ("b0", "Book value per share", b0), ("roe", "ROE %", roe * 100), ("po", "Payout %", po * 100))], cols=2),
        kv("o", "Value per share", [("Dividend discount", v, "n2"), ("Residual income", ri, "n2"), ("Forward yield at DDM value", d0 * (1 + g1) / v if v else None, "pct"), ("Sustainable growth", roe * (1 - po), "pct")]),
        heat("h", "Dividend value: cost of equity down, terminal growth across", [f"{x:.2%}" for x in ks], [f"{x:.2%}" for x in gs], [[va.ddm(d0, g1, n, b, a) if a > b else None for b in gs] for a in ks], "n2")], [USERP, MODEL], ["Residual income fades at 0.6 persistence after the explicit period."])


@screen("LBO")
def lbo(s, p, u):
    k = dict(ebitda=p.n("ebitda", 100, 1e-9), entry=p.n("entry", 10, .1, 100), exit_=p.n("exit", 10, .1, 100), lev=p.n("lev", 5, 0, 20), rate=p.n("rate", 9, 0, 40) / 100, g=p.n("g", 6, -50, 100) / 100, tax=p.n("tax", 25, 0, 60) / 100, capex=p.n("capex", 15, 0, 100) / 100, da=p.n("da", 15, 0, 100) / 100, years=p.i("yrs", 5, 1, 15), sweep=p.n("sweep", 100, 0, 100) / 100)
    r = va.lbo(**k)
    xs, ls = [k["exit_"] + i for i in (-2, -1, 0, 1, 2)], [k["lev"] + i / 2 for i in (-2, -1, 0, 1, 2)]
    def irr(**z):
        try:
            return va.lbo(**{**k, **z})["irr"]
        except BadInput:
            return None
    return doc('"f o" auto "t h" 1fr / 1.3fr 1fr', [form("f", "Transaction", [field(a, b, c, w=7) for a, b, c in (("ebitda", "EBITDA, mn", k["ebitda"]), ("entry", "Entry multiple", k["entry"]), ("exit", "Exit multiple", k["exit_"]), ("lev", "Debt / EBITDA", k["lev"]), ("rate", "Interest %", k["rate"] * 100), ("g", "EBITDA growth %", k["g"] * 100), ("tax", "Tax %", k["tax"] * 100), ("capex", "Capex, % EBITDA", k["capex"] * 100), ("da", "D&A, % EBITDA", k["da"] * 100), ("yrs", "Hold, years", k["years"]), ("sweep", "Cash sweep %", k["sweep"] * 100))], cols=2),
        kv("o", "Returns", [("Purchase EV", r["ev"], "n2"), ("Debt", r["debt"], "n2"), ("Sponsor equity incl. 2% fees", r["equity"], "n2"), ("Exit equity", r["exit"], "n2"), ("MOIC", r["moic"], "n2"), ("IRR", r["irr"], "pct1", "t")]),
        table("t", "Debt schedule", [col("y", "Yr", "n0", 4), col("ebitda", "EBITDA"), col("interest", "Interest"), col("fcf", "Cash for debt"), col("paydown", "Paydown"), col("debt", "Debt"), col("lev", "Leverage"), col("cov", "Coverage")], r["rows"]),
        heat("h", "IRR: exit multiple down, leverage across", [f"{x:g}x" for x in xs], [f"{x:g}x" for x in ls], [[irr(exit_=a, lev=b) for b in ls] for a in xs])], [USERP, MODEL])


@screen("MA")
def ma(s, p, u):
    w = []
    px, of, rf, days, unaff = p.n("px", 47, 0), p.n("offer", 50, 0), p.n("rf", 4.3) / 100, p.i("days", 120, 1, 2000), p.n("un", 38, 0)
    sp = of / px - 1 if px else 0
    prob = (px * (1 + rf * days / 365) - unaff) / (of - unaff) if of != unaff else None
    b = [form("f", "Merger arbitrage", [field(a, l, v, w=8) for a, l, v in (("px", "Target price", px), ("offer", "Cash offer", of), ("un", "Unaffected price", unaff), ("days", "Days to close", days), ("rf", "Risk-free %", rf * 100))], cols=2),
         kv("o", "Implied", [("Gross spread", sp, "pct", "t"), ("Annualised", (1 + sp) ** (365 / days) - 1, "pct", "t"), ("Market-implied completion", prob, "pct1"), ("Upside if closes", of - px, "n2", "t"), ("Downside if breaks", unaff - px, "n2", "t")])]
    prov = [USERP, MODEL]
    r = soft(lambda: current_filings(["DEFM14A", "SC TO-T", "SC 14D9", "425", "PREM14A"]), w)
    if r:
        b.append(table("t", "Latest merger-related filings", [col("published", "Filed", "s", 26), col("title", "Filing", "s"), col("url", "Doc", "link", 5)], r[0]))
        prov.append(r[1])
    return doc('"f o" auto "t t" 1fr / 1fr 1fr', b, prov, w + ["Probability assumes the price returns to the unaffected level if the deal breaks."])


def current_filings(forms):
    from ..providers import news
    from ..providers.http import fetch
    out, ck = [], {c: t for t, (c, _) in reversed(SEC.tickers().items())}
    for f in forms:
        b, at, _ = fetch("sec", f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={f.replace(' ', '+')}&count=40&output=atom", 600, SEC._hdr())
        out += news.parse_feed(b, "SEC", "FILING", 1, ck)
    return sorted(out, key=lambda x: x["published"], reverse=True), SEC._prov(at, False)


@screen("IPO")
def ipo(s, p, u):
    r, pr = current_filings(["S-1", "F-1", "424B4"])
    return doc('"t" 1fr / 1fr', [table("t", "Registrations and priced offerings", [col("when", "Filed (UTC)", "s", 17), col("tickers", "Ticker", "s", 8), col("title", "Filing", "s"), col("url", "Doc", "link", 5)], [{**x, "when": x["published"][:16].replace("T", " ")} for x in r])], [pr], ["424B4 marks a priced offering; S-1 and F-1 are registrations and may include resales. Offer prices are in the documents."])
