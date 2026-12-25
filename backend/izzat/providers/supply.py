"""Customers and suppliers, read out of annual reports on SEC EDGAR.

Two directions: names in the company's own 10-K, and other companies' 10-Ks that name it (SEC full-text search).
Every relationship keeps the sentence it came from. Nothing is inferred without one."""
from __future__ import annotations

import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from urllib.parse import urlencode

from ..core import Unavailable, kv_get, kv_set, rows
from . import sec
from .http import fetch

SUFFIX = r"(?i)(?:,? (?:Inc|Incorporated|Corp|Corporation|Company|Co|Ltd|Limited|PLC|plc|LLC|L\.?P|N\.?V|S\.?A|AG|SE|Holdings?|Group|& Co)\b\.?|,? ?/[A-Z]+/?)+$"
# Single words that are also ordinary English or places: only matched together with a corporate suffix.
PLAIN = {"Target", "Gap", "Block", "Visa", "Match", "Unity", "Snap", "Best", "Global", "National", "American", "United", "General", "First", "Carrier", "Ball", "Ford", "Key", "Progress", "Root", "Life", "Energy", "Power", "Liberty", "Western",
         "Southern", "Pacific", "Atlantic", "Northern", "Eastern", "Universal", "Standard", "Premier", "Core", "Summit", "Federal", "Capital", "Trade", "Service", "Services", "Public", "Digital", "Data", "Smart", "Solutions", "Advanced", "Strategic", "Dynamics",
         "Innovative", "Community", "Eagle", "Vision", "Signature", "Applied", "Medical", "Health", "International", "Franklin", "Sun", "Star", "Post", "Shell", "Sprout", "Republic", "Matrix", "Focus", "Trust", "Sound", "Hope", "Open", "Opera", "Nature", "Compass", "Cloud", "Alpha", "Delta",
         "Paramount", "Enterprise", "Enterprises", "Marathon", "Compute", "Arrow", "Celebrate", "Upwork", "Amplify", "Nova", "Allied", "Assurance", "Real", "Life360", "Ares", "Ally", "Bill", "Toast", "Dave", "Hut", "Frontier", "Lucky", "Zone", "Alliance", "Beyond", "Evolution", "Grid", "Legacy", "Now", "Pool", "System", "Systems"}
# Names a report uses that differ from the registered name
ALSO = {"AMZN": ["Amazon", "Amazon Web Services", "AWS"], "GOOGL": ["Google", "Alphabet"], "META": ["Facebook", "Meta Platforms"], "WMT": ["Walmart", "Wal-Mart", "Sam’s Club"], "TSM": ["TSMC", "Taiwan Semiconductor Manufacturing"], "IBM": ["IBM"], "T": ["AT&T"], "HPQ": ["HP Inc"],
        "HD": ["Home Depot"], "ORCL": ["Oracle"], "DELL": ["Dell"], "MU": ["Micron"], "SSNLF": ["Samsung"], "HNHPF": ["Foxconn", "Hon Hai"], "BA": ["Boeing"], "TGT": ["Target Corporation"], "F": ["Ford Motor"], "GM": ["General Motors"], "UNH": ["UnitedHealth", "Optum"], "MCK": ["McKesson"], "CAH": ["Cardinal Health"],
        "COR": ["Cencora", "AmerisourceBergen"], "KO": ["Coca-Cola"], "V": ["Visa Inc"], "PLTR": ["Palantir"], "BRK-B": ["Berkshire Hathaway"], "JPM": ["JPMorgan", "J.P. Morgan"], "GE": ["GE Aerospace", "General Electric"], "NVDA": ["NVIDIA", "Nvidia"], "INTC": ["Intel"], "AMD": ["AMD", "Advanced Micro Devices"], "FLEX": ["Flex Ltd"]}


def short(name: str) -> str:
    n = re.sub(r"\s*\(.*?\)", "", html.unescape(name)).strip()
    n = re.sub(r"(?i)(?: -)? (?:class [a-z] )?(?:common (?:stock|shares?)|ordinary shares?|american depositary shares?|subordinate voting shares?)\b.*$", "", n)
    n = re.sub(r" / ?[A-Z]{2}/?$", "", n)
    n = re.sub(r"^The ", "", n)
    n = re.sub(r"\.com\b", "", n)
    p = None
    while p != n:
        p, n = n, re.sub(SUFFIX, "", n).strip(" ,.")
    return n


def names(sym: str, title: str) -> list[str]:
    s = short(title)
    if s.isupper() and len(s) > 5:
        s = s.title()
    out = list(ALSO.get(sym, []))
    out.append(f"{s} Inc" if s in PLAIN else s)
    w = s.split()
    if len(w) > 1 and re.fullmatch(r"Technologies|Technology|Systems|Platforms|Computer|Semiconductor|Pharmaceuticals|Motors|Stores|Laboratories|Networks|Software|International", w[-1]) and len(w) == 2 and w[0] not in PLAIN and len(w[0]) > 3:
        out.append(w[0])
    return [x for x in dict.fromkeys(out) if len(x) > 2]


def rx(ns: list[str]) -> str:
    return r"(?<![\w&-])(?:" + "|".join(re.escape(n).replace(r"\ ", r"\s+").replace("’", "[’']") for n in sorted(ns, key=len, reverse=True)) + r")(?![\w-]| (?:Bank|Pay|Store|App Store|Center|Street|Avenue|Watch|Pulitzer|HBC|Consolidated|Europacific|FEMSA|Foundation|Beverages|Ventures|Credit|Financial Services)\b)"


LIST = r"[^.;]{0,160}?"
GAP = r"[^.;]{0,60}?"


NOT = (r"\b(?:lawsuit|plaintiff|director of|served as|prior to joining|previously|former(?:ly)?|audit|underwriter|trademark|common stock of|index\b|peer group|employ(?:ed|ment)|acquired by|board of directors|vice president|officer at"
       r"|dispute|court|arbitration|13G|13D|beneficial(?:ly)? own|private placement|shares of|investment rights|leased to|tenants?|seller|easements?|partnerships? such as|differentiated partnerships|acquired certain assets|business to|designing and developing|originally produced|commerciali[sz]\w*|royalt(?:y|ies)|collaborations?|milestones?|(?:exclusive(?:ly)?|in-?) ?-?licen[sc]e|licen[sc]e(?:d|s)? (?:agreements?|from)|patents?|supplier (?:for|to)|deferred consideration|equipment business|timely and accurate information|intellectual property|trade secrets|asset purchase|retained rights|cybersecurity incident|alleged|infring\w+|creative partnerships|wind down|expected to succeed|anticipated to succeed|partnership with)\b")
WE = r"\b(?:we|our|us|the company|the company['’]s|the group|the registrant)\b"
PCT = r"(\d{1,2}(?:\.\d+)?) ?(?:%|percent)"


def classify(s: str, n: str) -> tuple[str, float | None] | None:
    """How the filer describes the company matched by regex n: CUSTOMER, SUPPLIER or COMPETITOR of the filer, plus the stated share.

    Deliberately strict: an ambiguous sentence gives nothing, because a missing link is better than a false one."""
    has = lambda p: re.search(p.replace("@", n), s)
    if re.match(r"\W*(?:suppliers?|companies|vendors?|manufacturers?|providers?)\b[^.]{0,80}\b(?:of|that|with)\b", s):
        return None             # a bullet from a list whose heading (often "our competitors include") is not in the sentence
    if has(r"\b[Ss]ales of @") and re.search(r"products|services", s) or has(r"\b(?:[Pp]roducts?|[Mm]erchandise) (?:\w+ ){0,2}(?:manufactured|supplied|published|purchased|made)? ?(?:by|from) @") and not re.search(r"\bcompete", s, re.I):
        return "SUPPLIER", None         # a reseller describing whose goods it sells
    pc = has(rf"@([^.;%]{{0,130}}?)\b(?:accounted for|represented|representing|comprised|constituted|contributed|accounting for)([^.;%]{{0,60}}?){PCT}") or has(rf"@([^.;%]{{0,60}}?)\b(?:were|was|amounted to)( (?:approximately )?){PCT}")
    if pc and not re.search(r"\b(?:shares|voting|stock|purchases|costs?|suppl(?:y|ier|iers)|vendors?|payable|ownership|interest in)\b", s, re.I):
        before = s[:pc.start()]         # the figure belongs to this company only if no other name shares the subject
        joined = re.search(r"[A-Z][\w&’']+,? (?:and|&)(?: [Tt]he)? $|[A-Z][\w&’']+, $", before) or re.match(r"(?:,? Inc)?,? (?:and|&) [A-Z]|, [A-Z][a-z]+(?:,| and)", pc.group(1)) or re.search(r"\b(?:and|or|&) (?!(?:its|affiliates|subsidiaries|Subsidiaries)\b)[A-Z]\w+", pc.group(1))
        if re.match(r"['’]s\b", pc.group(1)):
            return None         # revenue tied to that company's product, not paid by it
        if re.match(r" (?!Inc|Corp|Co\b|Company|Stores|Technologies|Systems|Ltd|PLC|International|Martin)[A-Z][a-z]+", pc.group(1)):
            return None         # "Name Something": a product, a brand or another company
        vague = joined or re.search(r"receivable", s, re.I) or re.search(r"more than|less than|over ", pc.group(2))
        return "CUSTOMER", None if vague else float(pc.group(3)) / 100
    if re.search(r"\bcompet(?:e|es|ing|itors?|ition|itive)\b", s, re.I):
        return ("COMPETITOR", None) if re.search(r"\bcompetitors?\b|\bcompet(?:e|es|ing) (?:\w+ ){0,3}(?:with|against)|competition (?:from|includes)", s, re.I) and not re.search(r"\b(?:customers?|suppliers?|vendors?)\b", s, re.I) else None
    if re.search(NOT, s, re.I):
        return None
    we = re.search(WE, s, re.I)
    named = r"(?:,|:|\(|including|includes?|such as|like|are|is|was|were)"
    cus = [rf"{PCT} of {GAP}(?:revenue|sales){GAP}(?:from|to|by|attributable to|was|were) {GAP}@", rf"\b(?:[Oo]ur|[Tt]he Company['’]s|[Ll]argest|[Mm]ajor|[Ss]ignificant|[Pp]rincipal|[Kk]ey|top|[Tt]op[- ]tier|[Bb]lue-chip) (?:[\w-]+ ){{0,3}}(?:customers?|clients?)\b(?! (?:contracts|relationships|demand)){GAP}{named} {LIST}@"]
    cus += [rf"\bcustomers? agreements? with {GAP}@"] if we else []
    cus += [rf"\b(?:[Ss]ales|sells?|sold|[Ss]hipments?|shipped|[Rr]evenues?|products) (?:[\w-]+ ){{0,4}}(?:to|from) (?:[\w&’'.-]+,? ){{0,4}}@(?!['’]s? | (?:Solutions|products|software))", rf"@{GAP}\b(?:is|was|are|were|as|remains) (?:our|a|the Company['’]s) (?:[\w-]+ ){{0,3}}(?:customers?|clients?)\b", rf"\b(?:its|our) (?:[\w-]+ ){{0,2}}customer, @"] if we or has(r"[Ss]egment") else []
    sup = [rf"\b(?:[Oo]ur|[Tt]he Company['’]s) (?:[\w-]+ ){{0,3}}(?:suppliers?|vendors?|vendor partners?|foundry|contract manufacturers?|cloud providers?)\b{GAP}{named} {LIST}@", rf"@{GAP}(?:supplies|manufactures|fabricates|provides|hosts) (?:us|our|the Company)\b"]
    sup += [rf"\b(?:[Pp]urchas(?:e|ed|es|ing)|[Ss]ourc(?:e|ed|es|ing)|[Pp]rocur(?:e|ed|es|ing)|buy|bought|obtain)\b{GAP}\bfrom {LIST}@", rf"\b(?:purchased|bought){GAP}\b(?:manufactured|made|supplied) by {GAP}@", rf"\b(?:supplied|manufactured|fabricated|hosted|provided|produced) (?:to us )?by {GAP}@",
            rf"\b(?:use|utilize|engage with|work with) (?:[\w-]+ ){{0,4}}(?:foundries|contract manufacturers|suppliers|vendors|providers){GAP}{named} {LIST}@", rf"\b(?:rel(?:y|ies|iance)|depend(?:s|ent|ence)?) (?:[a-z]+ )?(?:up)?on (?!.{{0,60}}(?:collaborat|partnership|relationship)){LIST}@",
            rf"\b(?:[Ss]uppliers?|[Vv]endors?|[Vv]endor partners|cloud providers?)\b{GAP}(?:including|includes?|such as){LIST}@", rf"\b(?:hosted|run) (?:on|by|in) {GAP}@"] if we else []
    c, u = any(has(p) for p in cus), any(has(p) for p in sup)
    if c == u:                  # neither, or a sentence that could be read both ways
        return None
    return ("CUSTOMER" if c else "SUPPLIER"), None


def text(b: bytes) -> str:
    t = b.decode("utf-8", "replace")
    t = re.sub(r"(?is)<(script|style|ix:header)\b.*?</\1>", " ", t)
    t = re.sub(r"(?i)</?(p|div|tr|li|br|h\d|table)\b[^>]*>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    return re.sub(r"[ \t\r\f]+", " ", t)


def sentences(t: str) -> list[str]:
    out = []
    for p in re.split(r"\n+", t):
        p = p.strip()
        if 40 <= len(p) <= 6000:
            p = re.sub(r"\b(Inc|Corp|Co|Ltd|No|U\.S|vs|L\.P|N\.V|S\.A)\.(?=[ ,)])", r"\1", p)
            out += [x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z“\"])", p) if 40 <= len(x) <= 900]
    return out


def best(items: list[tuple[str, float | None, str]]) -> dict | None:
    """One company, several sentences: take the relation most sentences support; a stated share outweighs all."""
    if not items:
        return None
    w = {}
    for k, sh, _ in items:
        w[k] = w.get(k, 0) + (10 if sh else 1 if k != "COMPETITOR" else .9)
    k = max(w, key=w.get)
    x = sorted((i for i in items if i[0] == k), key=lambda i: (-(i[1] or 0), len(i[2])))[0]
    return {"rel": k, "share": x[1], "quote": x[2], "n": sum(i[0] == k for i in items)}


def _doc(url: str) -> str:
    return text(fetch("sec", url, float("inf"), sec._hdr(), store=False)[0])


def _search(phrase: str, days: int) -> list[dict]:
    q = {"q": phrase, "forms": "10-K", "dateRange": "custom", "startdt": str(date.today() - timedelta(days=days)), "enddt": str(date.today())}
    j = json.loads(sec._get("https://efts.sec.gov/LATEST/search-index?" + urlencode(q), 86400 * 3)[0])
    return j.get("hits", {}).get("hits", [])


OWN_CUE = re.compile(r"customer|supplier|vendor|foundr|manufactur|purchase|rel(?:y|ies|iance)|depend|\bcompet|client|cloud|sales to|revenue from", re.I)


def own_report(cik: str, sym: str) -> tuple[list[dict], list[str], dict]:
    subs, _ = sec.submissions(cik)
    f = next((x for x in subs["list"] if x["form"] in ("10-K", "20-F", "10-K405")), None)
    if not f:
        return [], [], {}
    S = [s for s in sentences(_doc(f["url"])) if OWN_CUE.search(s)]
    blob, found = "\n".join(S), {}
    master = {r["sym"]: r["name"] for r in rows("SELECT sym,name FROM securities WHERE cls='EQUITY' AND sector!=''")}
    big = sec.tickers()
    top = list(big)[:4000]                      # SEC lists filers largest first
    for t in list(dict.fromkeys(list(master) + top + list(ALSO))):
        if t == sym or t in ("NDAQ", "ICE", "SPGI", "MCO", "CBOE") or big.get(t, ("",))[0] == cik:
            continue
        ns = names(t, master.get(t) or big.get(t, ("", t))[1])
        if not any(n in blob for n in ns):
            continue
        r = rx(ns)
        hits = [(*c, s) for s in S if re.search(r, s) and (c := classify(s, r))]
        b = best(hits)
        if b:
            found.setdefault(big.get(t, (t,))[0], {**b, "sym": t, "name": short(master.get(t) or big.get(t, ("", t))[1]), "url": f["url"], "filed": f["filed"], "by": sym, "form": f["form"]})
    anon = [s for s in S if re.search(r"\b(?:Customer [A-Z]\b|(?:one|two|three|four|no|single|largest|top \w+) (?:\w+ )?customers?)[^.]{0,140}\d+ ?%|\d+ ?%[^.]{0,120}(?:one|two|three|single|largest|top) (?:\w+ )?customers?", s)]
    return list(found.values()), sorted(set(anon), key=len)[:6], f


def named_by_others(cik: str, sym: str, title: str, cap: int = 36) -> tuple[list[dict], int, str]:
    ns = names(sym, title)
    n = min((x for x in ns if " Inc" not in x and "Corporation" not in x), key=len, default=ns[0])
    if len(n) <= 4 and not n.isupper():
        n = ns[0]
    q = [f'"{n} accounted for"', f'"sales to {n}"', f'"revenue from {n}"', f'"customers such as {n}"', f'"customers including {n}"', f'"customers include {n}"', f'"customer {n}"', f'"purchased from {n}"', f'"supplied by {n}"', f'"suppliers such as {n}"', f'"suppliers including {n}"', f'"manufactured by {n}"', f'"rely on {n}"', f'"depend on {n}"', f'"provided by {n}"', f'"{n}" "largest customer"', f'"{n}" "sole supplier"', f'"hosted by {n}"', f'"{n}"']
    score, src = {}, {}
    own = rx(ns)
    head = next((w for w in short(title).split() if len(w) > 4 and w not in PLAIN), "")
    kin = lambda d: bool(head) and head.lower() in d.lower().split()        # a subsidiary that files its own report
    def go(x):
        try:
            return _search(x, 400)
        except Unavailable:
            return None
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(go, q))
    if all(r is None for r in res):
        raise Unavailable("SEC full-text search is not answering", "It retries automatically. Your network must allow efts.sec.gov.", "outage")
    lost = sum(r is None for r in res)
    for i, r in enumerate(res):
        for rank, h in enumerate(r or []):
            s = h["_source"]
            if not s.get("ciks") or cik in s["ciks"] or not s.get("file_type", "").startswith("10-K") or kin(s["display_names"][0].split("  (")[0]):
                continue
            c = s["ciks"][0]
            score[c] = score.get(c, 0) + (3 if i < 7 else 2 if i < len(q) - 1 else .5) / (1 + rank / 20)
            if c not in src or s["file_date"] > src[c]["filed"]:
                a, d = h["_id"].split(":", 1)
                m = re.match(r"(.*?)\s+\(([A-Z][\w., -]*)\)\s+\(CIK", s["display_names"][0]) or re.match(r"(.*?)\s+()\(CIK", s["display_names"][0])
                src[c] = {"name": short(m.group(1)), "sym": m.group(2).split(",")[0].strip(), "filed": s["file_date"], "form": s["form"], "url": f"https://www.sec.gov/Archives/edgar/data/{int(c)}/{a.replace('-', '')}/{d}"}
    pick = sorted(score, key=lambda c: -score[c])[:cap]
    r = own
    def read(c):
        try:
            S = [s for s in sentences(_doc(src[c]["url"])) if re.search(r, s)]
        except Unavailable:
            return None
        b = best([(*k, s) for s in S if (k := classify(s, r))])
        return {**src[c], **b, "by": src[c]["sym"] or src[c]["name"]} if b else None
    with ThreadPoolExecutor(6) as ex:
        out = [x for x in ex.map(read, pick) if x]
    flip = {"CUSTOMER": "SUPPLIER", "SUPPLIER": "CUSTOMER", "COMPETITOR": "COMPETITOR"}        # their customer is this company, so they supply it
    return [{**x, "rel": flip[x["rel"]]} for x in out], len(score), f"{lost} of {len(q)} SEC searches got no answer, so some companies may be missing" if lost else ""


def chain(cik: str, sym: str, title: str, fresh: bool = False) -> dict:
    """Customers, suppliers and named competitors of one company. Kept for a week: annual reports change once a year."""
    k = f"chain3:{cik}"
    c = kv_get("_shared", k)
    if c and not fresh and time.time() - c["at"] < 7 * 86400:
        return c
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.submit(own_report, cik, sym), ex.submit(named_by_others, cik, sym, title)
        mine, anon, f = a.result()
        try:
            theirs, seen, miss = b.result()
        except Unavailable as e:
            theirs, seen, miss = [], 0, e.reason
    m = {}
    for x in mine + theirs:
        i = (x["sym"] or x["name"], x["rel"])
        if i not in m or (x["share"] or 0) > (m[i]["share"] or 0):
            m[i] = x
    out = {"at": time.time(), "links": list(m.values()), "anon": anon, "own": f, "seen": seen, "miss": miss}
    if not miss:
        kv_set("_shared", k, out)
    return out
