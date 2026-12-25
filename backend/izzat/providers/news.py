"""Official feeds -> deduplicated headlines -> rule-based catalyst classification.

Feed text is untrusted: it is parsed with defusedxml, stripped of markup, length-capped and never executed or used as instructions.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from defusedxml import ElementTree as ET

from ..core import Unavailable, db, now_iso, rows
from .http import fetch

FEEDS = [  # name, url, category, reliability tier (1 = the issuer of the information itself)
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml", "CENTRAL BANK", 1),
    ("SEC press", "https://www.sec.gov/news/pressreleases.rss", "REGULATORY", 1),
    ("ECB", "https://www.ecb.europa.eu/rss/press.html", "CENTRAL BANK", 1),
    ("Bank of England", "https://www.bankofengland.co.uk/rss/news", "CENTRAL BANK", 1),
    ("FDA", "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml", "FDA", 1),
    ("BLS", "https://www.bls.gov/feed/bls_latest.rss", "MACRO", 1),
    ("BEA", "https://apps.bea.gov/rss/rss.xml", "MACRO", 1),
    ("SEC 8-K stream", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&count=100&output=atom", "FILING", 1),
]
# 8-K item codes -> (category, default direction, confidence, comment)
ITEMS = {"1.01": ("MATERIAL AGREEMENT", "?", .35), "1.02": ("AGREEMENT TERMINATED", "-", .45), "1.03": ("BANKRUPTCY", "-", .95), "1.05": ("CYBER INCIDENT", "-", .7),
         "2.01": ("ACQUISITION CLOSED", "?", .4), "2.02": ("EARNINGS", "?", .3), "2.05": ("RESTRUCTURING", "?", .4), "2.06": ("IMPAIRMENT", "-", .7), "3.01": ("DELISTING NOTICE", "-", .85),
         "3.02": ("UNREGISTERED EQUITY SALE", "-", .6), "4.01": ("AUDITOR CHANGE", "-", .5), "4.02": ("RESTATEMENT", "-", .9), "5.01": ("CONTROL CHANGE", "?", .5), "5.02": ("MANAGEMENT CHANGE", "?", .3),
         "7.01": ("REG FD", "?", .2), "8.01": ("OTHER EVENT", "?", .2)}
RULES = [  # regex, category, direction, confidence
    (r"\b(chapter 11|chapter 7|bankruptcy)\b", "BANKRUPTCY", "-", .9), (r"complete response letter|\brefus\w+ to approve|clinical hold", "FDA", "-", .85),
    (r"\bfda\b.*\bapprov|approv\w+.*\bfda\b", "FDA", "+", .7), (r"\brecall", "FDA", "-", .5), (r"to be acquired|agreement to acquire|\bmerger\b|tender offer|take.?private", "M&A", "+", .6),
    (r"terminat\w+.*(merger|acquisition)", "M&A", "-", .75), (r"(public|registered direct|at-the-market|secondary) offering|convertible (senior )?notes", "DILUTION", "-", .65),
    (r"(raises?|increases?|lifts?).{0,40}(guidance|outlook|forecast)", "GUIDANCE", "+", .7), (r"(lowers?|cuts?|withdraws?|reduces?).{0,40}(guidance|outlook|forecast)", "GUIDANCE", "-", .8),
    (r"(share repurchase|buyback)", "BUYBACK", "+", .4), (r"(cuts?|suspends?|eliminates?).{0,30}dividend", "DIVIDEND", "-", .75), (r"(raises?|increases?|special).{0,30}dividend", "DIVIDEND", "+", .45),
    (r"restat(e|ement)", "RESTATEMENT", "-", .85), (r"\b(charges?|charged|fraud|subpoena|investigation|penalt)", "LEGAL", "-", .55),
    (r"(resign|steps? down|appoint|names).{0,40}(ceo|cfo|chief)", "MANAGEMENT CHANGE", "?", .3), (r"(downgrade)", "RATING", "-", .5), (r"(upgrade)", "RATING", "+", .5),
    (r"\b(fomc|federal funds|policy rate|monetary policy|bank rate)\b", "POLICY", "?", .4), (r"\b(cpi|consumer price|payroll|employment situation|gdp|personal income)\b", "MACRO", "?", .4),
]
MIXED = [  # good-looking headline that often trades down, and the reverse
    (r"approv.*(boxed warning|restrict|limited|narrow)", "Approval carries restrictions"), (r"(beat|record).*(lower|cut|below).*(guidance|outlook)", "Strong print with weaker outlook"),
    (r"(acqui\w+|agreement).*(stock|share) (issuance|consideration)", "Equity-funded: dilution for the acquirer"), (r"(offering).*(debt|repay|refinanc)", "Dilutive, but removes balance-sheet risk"),
    (r"(narrower|smaller).{0,20}loss", "Loss, though smaller than before"), (r"(settle)", "Negative event that removes an overhang")]


def clean(s: str, n=400) -> str:
    s = html.unescape(html.unescape(s or ""))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()[:n]


def classify(title: str, summary: str = "", items: str = "") -> dict:
    t = f"{title} {summary}".lower()
    hits = [(c, d, p) for rx, c, d, p in RULES if re.search(rx, t)]
    hits += [ITEMS[i] for i in re.findall(r"\d\.\d\d", items or " ".join(re.findall(r"item (\d\.\d\d)", t))) if i in ITEMS]
    flags = [m for rx, m in MIXED if re.search(rx, t)]
    if not hits:
        return {"category": "GENERAL", "direction": "?", "confidence": .1, "flags": flags}
    hits.sort(key=lambda h: -h[2])
    c, d, p = hits[0]
    dirs = {h[1] for h in hits} - {"?"}
    if len(dirs) > 1:
        flags.append("Conflicting signals in the same item: " + ", ".join(sorted({h[0] for h in hits if h[1] != "?"})))
        d, p = "?", p / 2
    return {"category": c, "direction": d, "confidence": round(p * (.7 if flags else 1), 2), "flags": flags}


_STOP = {"THE", "INC", "CORP", "CO", "LTD", "PLC", "COMPANY", "GROUP", "HOLDINGS", "&", "CORPORATION", "CLASS", "A", "B", "C", "(CLASS", "A)", "B)", "C)"}
_names: list | None = None


def entities(text: str) -> list[str]:
    """Match issuer names from the security master; bare tickers only when written like (NYSE: XYZ)."""
    global _names
    if _names is None:
        _names = []
        for r in rows("SELECT sym,name FROM securities WHERE cls='EQUITY' AND sector!=''"):
            w = [x for x in re.sub(r"[.,]", "", r["name"]).upper().split() if x not in _STOP]
            if w and len(" ".join(w)) >= 5:
                _names.append((re.compile(r"\b" + re.escape(" ".join(w)) + r"\b"), r["sym"]))
    out = re.findall(r"\((?:NYSE|NASDAQ|Nasdaq|NYSE American)\s*:\s*([A-Z.]{1,6})\)", text)
    u = re.sub(r"[.,]", "", text).upper()
    return sorted(set(out + [s for rx, s in _names if rx.search(u)]))[:8]


def _iso(s: str) -> str:
    if not s:
        return ""
    try:
        d = parsedate_to_datetime(s) if "," in s[:5] else datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, TypeError):
        return ""


def parse_feed(b: bytes, source: str, cat: str, tier: int, by_cik: dict | None = None) -> list[dict]:
    out = []
    root = ET.fromstring(b)
    for e in [x for x in root.iter() if x.tag.split("}")[-1] in ("item", "entry")]:
        g = {}
        for c in e:
            k = c.tag.split("}")[-1]
            g.setdefault(k, c.attrib.get("href") if k == "link" and c.attrib.get("href") else (c.text or ""))
        title, summ = clean(g.get("title", ""), 240), clean(g.get("description") or g.get("summary") or "")
        link = g.get("link", "").strip()
        if not title or not link.startswith("https://") and not link.startswith("http://"):
            continue
        k = classify(title, summ)
        tk = entities(title + " " + summ)
        m = re.search(r"\((\d{10})\)", title)
        if m and by_cik is not None:        # the filing states who it is: never guess from the name
            tk = [by_cik[m.group(1)]] if m.group(1) in by_cik else []
        norm = re.sub(r"\W+", "", title.lower())
        m = re.match(r"([\w/-]+(?: [\w/]+)?) - (.+?) \(\d{10}\) \(.*\)$", title)       # SEC style: "8-K - NAME (0000000000) (Filer)"
        if m:
            what = [ITEMS[i][0].capitalize() for i in dict.fromkeys(re.findall(r"Item (\d\.\d\d)", summ)) if i in ITEMS]
            title = f"{m.group(2)}: {m.group(1)}" + (f", {', '.join(what)}" if what else "")
        out.append({"id": hashlib.sha1((norm + (link if cat == "FILING" else "")).encode()).hexdigest()[:16], "published": _iso(g.get("pubDate") or g.get("updated") or g.get("date") or ""), "detected": now_iso(),
                    "source": source, "tier": tier, "title": title, "url": link, "summary": summ, "tickers": " ".join(tk),
                    "category": k["category"] if k["category"] != "GENERAL" else cat, "direction": k["direction"], "confidence": k["confidence"], "flags": json.dumps(k["flags"])})
    return out


def store(items: list[dict]) -> list[dict]:
    new = []
    for i in items:
        c = db().execute("INSERT OR IGNORE INTO news VALUES(:id,:published,:detected,:source,:tier,:title,:url,:summary,:tickers,:category,:direction,:confidence,:flags)", i)
        if c.rowcount:
            new.append(i)
    return new


def poll(ttl=120) -> dict:
    ciks = {r["cik"]: r["sym"] for r in rows("SELECT cik,sym FROM securities WHERE cik!=''")}
    try:
        from .sec import tickers
        for t, (c, _) in reversed(tickers().items()):
            ciks.setdefault(c, t)
    except Unavailable:
        pass
    entities("")        # build the name index once, before threads start
    def one_(f):
        try:
            prov = "sec" if "sec.gov" in f[1] else "rss"
            from . import sec as S
            b, _, stale = fetch(prov, f[1], ttl, S._hdr() if prov == "sec" else None)
            return f[0], None, parse_feed(b, f[0], f[2], f[3], ciks)
        except (Unavailable, ET.ParseError) as e:
            return f[0], str(e), []
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one_, FEEDS))
    new = [n for _, _, items in res for n in store(items)]
    return {"new": new, "status": [(n, e or "OK", len(i)) for n, e, i in res]}
