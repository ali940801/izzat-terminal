"""SEC EDGAR: filings index, XBRL company facts normalised into statements, Form 4 and 13F parsing."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone

from defusedxml import ElementTree as ET

from ..core import Prov, Unavailable, secret
from .http import fetch


def _hdr():
    ua = secret("IZZAT_SEC_USER_AGENT")
    return {"User-Agent": ua} if ua else None


def _get(url, ttl):
    try:
        return fetch("sec", url, ttl, _hdr())
    except Unavailable as e:
        if "HTTP 403" in e.reason and not secret("IZZAT_SEC_USER_AGENT"):
            e.remedy = "SEC may refuse unidentified clients. Set IZZAT_SEC_USER_AGENT (name and email) in SET."
        raise


def _prov(at, stale, asof="", url="", note=""):
    return Prov("SEC EDGAR", "REPORTED", asof, datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"), url, note, stale)


def tickers() -> dict[str, tuple[str, str]]:
    b, _, _ = _get("https://www.sec.gov/files/company_tickers.json", 86400)
    return {v["ticker"]: (f"{v['cik_str']:010d}", v["title"]) for v in json.loads(b).values()}


def submissions(cik: str) -> tuple[dict, Prov]:
    b, at, st = _get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", 900)
    j = json.loads(b)
    f = j["filings"]["recent"]
    j["list"] = [{"form": f["form"][i], "filed": f["filingDate"][i], "period": f["reportDate"][i], "accepted": f["acceptanceDateTime"][i],
                  "acc": f["accessionNumber"][i], "doc": f["primaryDocument"][i], "desc": f["primaryDocDescription"][i], "items": f["items"][i],
                  "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{f['accessionNumber'][i].replace('-', '')}/{f['primaryDocument'][i]}"}
                 for i in range(len(f["form"]))]
    return j, _prov(at, st, j["list"][0]["filed"] if j["list"] else "", f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}")


# line -> (kind, unit, candidate tags in priority order).  D = duration (flow), I = instant (stock)
LINES: dict[str, tuple[str, str, list[str]]] = {
    "Revenue": ("D", "USD", ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RegulatedAndUnregulatedOperatingRevenue", "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense"]),
    "Cost of revenue": ("D", "USD", ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"]),
    "Gross profit": ("D", "USD", ["GrossProfit"]),
    "R&D": ("D", "USD", ["ResearchAndDevelopmentExpense"]),
    "SG&A": ("D", "USD", ["SellingGeneralAndAdministrativeExpense"]),
    "Operating income": ("D", "USD", ["OperatingIncomeLoss"]),
    "Interest expense": ("D", "USD", ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"]),
    "Pretax income": ("D", "USD", ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                                   "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"]),
    "Income tax": ("D", "USD", ["IncomeTaxExpenseBenefit"]),
    "Net income": ("D", "USD", ["NetIncomeLoss", "ProfitLoss"]),
    "Diluted EPS": ("D", "USD/shares", ["EarningsPerShareDiluted"]),
    "Diluted shares": ("D", "shares", ["WeightedAverageNumberOfDilutedSharesOutstanding"]),
    "Dividends per share": ("D", "USD/shares", ["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"]),
    "Cash": ("I", "USD", ["CashAndCashEquivalentsAtCarryingValue"]),
    "Short-term investments": ("I", "USD", ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"]),
    "Receivables": ("I", "USD", ["AccountsReceivableNetCurrent"]),
    "Inventory": ("I", "USD", ["InventoryNet"]),
    "Current assets": ("I", "USD", ["AssetsCurrent"]),
    "PP&E net": ("I", "USD", ["PropertyPlantAndEquipmentNet"]),
    "Goodwill": ("I", "USD", ["Goodwill"]),
    "Total assets": ("I", "USD", ["Assets"]),
    "Payables": ("I", "USD", ["AccountsPayableCurrent"]),
    "Current liabilities": ("I", "USD", ["LiabilitiesCurrent"]),
    "Current debt": ("I", "USD", ["DebtCurrent", "LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"]),
    "Long-term debt": ("I", "USD", ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "LongTermNotesAndLoans", "LongTermNotesPayable", "LongTermDebt"]),
    "Total liabilities": ("I", "USD", ["Liabilities"]),
    "Equity": ("I", "USD", ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]),
    "Operating cash flow": ("D", "USD", ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]),
    "D&A": ("D", "USD", ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet"]),
    "Stock compensation": ("D", "USD", ["ShareBasedCompensation"]),
    "Capex": ("D", "USD", ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]),
    "Acquisitions": ("D", "USD", ["PaymentsToAcquireBusinessesNetOfCashAcquired"]),
    "Dividends paid": ("D", "USD", ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"]),
    "Buybacks": ("D", "USD", ["PaymentsForRepurchaseOfCommonStock"]),
}
STMT = {
    "IS": ["Revenue", "Cost of revenue", "Gross profit", "R&D", "SG&A", "Operating income", "Interest expense", "Pretax income", "Income tax", "Net income", "Diluted EPS", "Diluted shares", "Dividends per share"],
    "BS": ["Cash", "Short-term investments", "Receivables", "Inventory", "Current assets", "PP&E net", "Goodwill", "Total assets", "Payables", "Current liabilities", "Current debt", "Long-term debt", "Total liabilities", "Equity"],
    "CF": ["Operating cash flow", "D&A", "Stock compensation", "Capex", "Acquisitions", "Dividends paid", "Buybacks"],
}


def _d(s):
    return date.fromisoformat(s)


FULL_REVENUE = {"RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet", "RegulatedAndUnregulatedOperatingRevenue"}


def normalise(facts: dict, asof: str | None = None, original: bool = False) -> dict:
    """Company facts -> {'A','Q','T'} -> period end -> line -> value.

    asof      point-in-time cut: ignore anything filed after this date (prevents look-ahead)
    original  use the first-reported figure rather than the latest restated one
    """
    gaap = facts.get("facts", {}).get("us-gaap", {})
    out = {"A": {}, "Q": {}, "T": {}, "tags": {}, "filed": {}}
    for line, (kind, unit, tags) in LINES.items():
        per: dict[tuple[str, str], dict] = {}
        for tag in tags:
            for x in gaap.get(tag, {}).get("units", {}).get(unit, []):
                if asof and x["filed"] > asof or kind == "D" and not x.get("start"):      # some filers tag a dated amount as a period
                    continue
                k = (x.get("start", ""), x["end"])
                cur = per.get(k)
                if cur is None:
                    per[k] = {**x, "tag": tag}
                elif line == "Revenue" and tag in FULL_REVENUE and cur["tag"] in FULL_REVENUE and cur["tag"] != tag:
                    if x["val"] > cur["val"]:       # contract revenue can be a part of the total: keep the total
                        per[k] = {**x, "tag": tag}
                elif cur["tag"] == tag and (x["filed"] < cur["filed"] if original else x["filed"] >= cur["filed"]):
                    per[k] = {**x, "tag": tag}
        if not per:
            continue
        out["tags"][line] = sorted({v["tag"] for v in per.values()})
        if kind == "I":
            for (_, e), x in per.items():
                v = x["val"]
                if x["tag"] == "LongTermDebt":          # this tag includes the current portion, held on its own line
                    v -= out["Q"].get(e, {}).get("Current debt", 0)
                out["Q"].setdefault(e, {})[line] = v
                out["filed"][e] = min(out["filed"].get(e, "9"), x["filed"])
            continue
        spans: dict[str, dict[int, tuple[float, str]]] = {}
        for (s, e), x in per.items():
            days = (_d(e) - _d(s)).days
            m = 3 if 75 <= days <= 105 else 6 if 165 <= days <= 200 else 9 if 255 <= days <= 290 else 12 if 345 <= days <= 380 else 0
            if m:
                spans.setdefault(e, {})[m] = (x["val"], s)
                out["filed"][e] = min(out["filed"].get(e, "9"), x["filed"])
        additive = unit == "USD"
        for e, m in spans.items():
            if additive and 3 in m and 12 in m and m[12][0] and abs(m[3][0] / m[12][0] - 1) < 1e-3:      # full-year figure filed under a three-month period
                del m[3]
            if 12 in m:
                out["A"].setdefault(e, {})[line] = m[12][0]
            if 3 in m:
                out["Q"].setdefault(e, {})[line] = m[3][0]
            elif additive:      # derive Q2/Q3/Q4 from cumulative figures that share a start date
                for big, small in ((12, 9), (9, 6), (6, 3)):
                    if big in m:
                        prev = [(ee, mm[small][0]) for ee, mm in spans.items() if small in mm and mm[small][1] == m[big][1]]
                        if prev:
                            out["Q"].setdefault(e, {})[line] = m[big][0] - max(prev)[1]
                        break
    fy = {e for e, v in out["A"].items() if "Net income" in v or "Revenue" in v or "Operating cash flow" in v}
    out["A"] = {e: v for e, v in out["A"].items() if e in fy}
    for e in fy:
        for line in STMT["BS"]:
            if line in out["Q"].get(e, {}):
                out["A"][e][line] = out["Q"][e][line]
    flows = [k for k, v in LINES.items() if v[0] == "D" and v[1] == "USD"] + ["Diluted EPS", "Dividends per share"]
    out["Q"] = {e: v for e, v in out["Q"].items() if any(f in v for f in ("Net income", "Revenue", "Total assets"))}
    ends = sorted(out["Q"])
    for i, e in enumerate(ends):
        w = ends[max(0, i - 3):i + 1]
        if len(w) == 4 and 255 <= (_d(e) - _d(w[0])).days <= 290:
            t = {}
            for f in flows:
                v = [out["Q"][x].get(f) for x in w]
                if None not in v:
                    t[f] = sum(v)
            if e in out["A"]:       # audited annual figure wins at fiscal year end
                t.update({k: out["A"][e][k] for k in flows if k in out["A"][e]})
            for b in STMT["BS"] + ["Diluted shares"]:
                if b in out["Q"][e]:
                    t[b] = out["Q"][e][b]
            if len(t) > 3:
                out["T"][e] = t
    for per in ("A", "Q", "T"):
        for v in out[per].values():
            derive(v)
    return out


def derive(v: dict) -> None:
    g = v.get
    def put(k, f):
        if k not in v:
            try:
                r = f()
                if r is not None:
                    v[k] = r
            except (TypeError, ZeroDivisionError):
                pass
    put("Gross profit", lambda: g("Revenue") - g("Cost of revenue"))
    put("Free cash flow", lambda: g("Operating cash flow") - g("Capex"))
    put("EBITDA", lambda: g("Operating income") + g("D&A"))
    if g("Long-term debt") is not None or g("Current debt") is not None:
        put("Total debt", lambda: (g("Long-term debt") or 0) + (g("Current debt") or 0))
    put("Net debt", lambda: g("Total debt") - g("Cash") - (g("Short-term investments") or 0))


def ratios(v: dict, prev: dict | None = None, ann: float = 1) -> dict:
    """ann: 1 for annual/TTM, 4 to annualise quarterly returns. Averages balance sheet when a prior period exists."""
    g = v.get
    r = {}
    def put(k, f):
        try:
            x = f()
            if x is not None:
                r[k] = x
        except (TypeError, ZeroDivisionError):
            pass
    avg = lambda k: (g(k) + prev[k]) / 2 if prev and prev.get(k) is not None else g(k)
    put("Gross margin", lambda: g("Gross profit") / g("Revenue"))
    put("Operating margin", lambda: g("Operating income") / g("Revenue"))
    put("Net margin", lambda: g("Net income") / g("Revenue"))
    put("FCF margin", lambda: g("Free cash flow") / g("Revenue"))
    put("ROE", lambda: ann * g("Net income") / avg("Equity") if avg("Equity") > 0 else None)
    put("ROA", lambda: ann * g("Net income") / avg("Total assets"))
    def roic():
        tax = min(max(g("Income tax") / g("Pretax income"), 0), .5) if g("Income tax") is not None and g("Pretax income") else .21
        ic = avg("Equity") + (avg("Total debt") or 0) - (avg("Cash") or 0)
        return ann * g("Operating income") * (1 - tax) / ic if ic > 0 else None
    put("ROIC", roic)
    put("Current ratio", lambda: g("Current assets") / g("Current liabilities"))
    put("Debt/Equity", lambda: g("Total debt") / g("Equity") if g("Equity") > 0 else None)
    put("Net debt/EBITDA", lambda: g("Net debt") / (ann * g("EBITDA")) if g("EBITDA") > 0 else None)
    put("Interest coverage", lambda: g("Operating income") / g("Interest expense"))
    put("Asset turnover", lambda: ann * g("Revenue") / avg("Total assets"))
    put("Payout ratio", lambda: g("Dividends paid") / g("Net income") if g("Net income") > 0 else None)
    put("Capex/Revenue", lambda: g("Capex") / g("Revenue"))
    put("Working capital", lambda: g("Current assets") - g("Current liabilities"))
    if prev:
        for k, n in (("Revenue", "Revenue growth"), ("Net income", "Earnings growth"), ("Diluted EPS", "EPS growth"), ("Free cash flow", "FCF growth")):
            put(n, lambda k=k: g(k) / prev[k] - 1 if prev[k] > 0 else None)
    return r


_facts_cache: dict = {}


# A reorganised company gets a new SEC number; its history stays under the old one.
PREDECESSOR = {"0002115436": "0000034088"}      # ExxonMobil Holdings Corporation <- Exxon Mobil Corporation


def merge(new: dict, old: dict) -> None:
    g = new.setdefault("facts", {}).setdefault("us-gaap", {})
    for tag, v in old.get("facts", {}).get("us-gaap", {}).items():
        for unit, xs in v["units"].items():
            u = g.setdefault(tag, {"units": {}})["units"]
            u[unit] = xs + u.get(unit, [])


def company(cik: str, asof=None, original=False) -> tuple[dict, Prov]:
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
    b, at, st = _get(url, 21600)
    k = (cik, at, asof, original)
    if k not in _facts_cache:
        if len(_facts_cache) > 40:
            _facts_cache.clear()
        f = json.loads(b)
        if cik in PREDECESSOR:
            merge(f, json.loads(_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{PREDECESSOR[cik]}.json", 86400)[0]))
        _facts_cache[k] = normalise(f, asof, original)
    n = _facts_cache[k]
    return n, _prov(at, st, max(n["Q"], default=""), url, "XBRL company facts; Q4 derived as FY less nine months")


def form4(url: str) -> list[dict]:
    """url: the filing's primary document; the raw XML lives next to it without the xsl prefix."""
    raw = re.sub(r"/xslF345X\d+/", "/", url)
    b, _, _ = _get(raw, float("inf"))
    return parse_form4(b)


def parse_form4(b: bytes) -> list[dict]:
    x = ET.fromstring(b)
    who = x.findtext(".//reportingOwner/reportingOwnerId/rptOwnerName", "")
    rel = x.find(".//reportingOwnerRelationship")
    title = (rel.findtext("officerTitle") or ("Director" if (rel.findtext("isDirector") or "") in ("1", "true") else "10% owner")) if rel is not None else ""
    out = []
    for t in x.findall(".//nonDerivativeTransaction"):
        f = lambda p: t.findtext(p + "/value") or ""
        out.append({"who": who, "title": title, "date": f("transactionDate"), "code": t.findtext(".//transactionCode", ""),
                    "ad": f("transactionAmounts/transactionAcquiredDisposedCode"), "sh": float(f("transactionAmounts/transactionShares") or 0),
                    "px": float(f("transactionAmounts/transactionPricePerShare") or 0), "held": float(f("postTransactionAmounts/sharesOwnedFollowingTransaction") or 0)})
    return out


def parse_13f(b: bytes) -> list[dict]:
    b = re.sub(rb'xmlns(:\w+)?="[^"]+"', b"", b)
    b = re.sub(rb"<(/?)\w+:", rb"<\1", b)
    b = re.sub(rb'\s\w+:\w+="[^"]*"', b"", b)
    agg: dict = {}
    for i in ET.fromstring(b).iter("infoTable"):
        k = (i.findtext("cusip"), i.findtext("putCall") or "")
        r = agg.setdefault(k, {"name": i.findtext("nameOfIssuer"), "cls": i.findtext("titleOfClass"), "cusip": k[0], "pc": k[1], "val": 0, "sh": 0})
        r["val"] += float(i.findtext("value") or 0)
        r["sh"] += float(i.findtext("shrsOrPrnAmt/sshPrnamt") or 0)
    return sorted(agg.values(), key=lambda r: -r["val"])


def holdings13f(cik: str, n: int = 2) -> list[dict]:
    """Latest n 13F-HR filings of a manager with parsed information tables."""
    sub, p = submissions(cik)
    out = []
    for f in [f for f in sub["list"] if f["form"] == "13F-HR"][:n]:
        base = f["url"].rsplit("/", 1)[0]
        if "/xsl" in base:
            base = base.split("/xsl")[0]
        b, _, _ = _get(base + "/index.json", float("inf"))
        xml = [i["name"] for i in json.loads(b)["directory"]["item"] if i["name"].lower().endswith(".xml") and "primary_doc" not in i["name"].lower()]
        if xml:
            t, _, _ = _get(base + "/" + xml[0], float("inf"))
            rows = parse_13f(t)
            if f["filed"] < "2023-01-03":   # values were reported in $ thousands before 2023
                for r in rows:
                    r["val"] *= 1000
            out.append({"period": f["period"], "filed": f["filed"], "url": base, "rows": rows, "manager": sub["name"]})
    if not out:
        raise Unavailable("No 13F-HR filings found for this CIK", kind="missing")
    return out
