"""Command interpreter: '<security> <class> <function> <args>' in any sensible shorthand, then plain-language routing."""
from __future__ import annotations

import re

from .core import BadInput
from .providers import market
from .registry import ALIASES, FNS

KEYCLS = {"GOVT", "CORP", "MTGE", "M-MKT", "MUNI", "PFD", "COMDTY", "INDEX", "CURNCY", "EQUITY", "CRYPTO"}

INTENTS = [  # plain-language patterns -> (function, params builder)
    (r"zero debt|no debt|debt.?free", "EQS", lambda m: {"q": "liab_eq < 0.5 AND net_margin > 0.1 AND cfo > 0", "sort": "cfo_margin"}),
    (r"(high|best).*(roe|return on equity|quality)|quality (stocks|compan)", "EQS", lambda m: {"q": "roe > 0.2 AND net_margin > 0.15 AND liab_eq < 2", "sort": "roe"}),
    (r"profitable|screen|find .*(stocks|companies)", "EQS", lambda m: {"q": "net_margin > 0.15 AND roa > 0.08", "sort": "net_margin"}),
    (r"correlat", "CORR", lambda m: {}), (r"yield curve", "GC", lambda m: {}), (r"\b(recession|business cycle|regime)\b", "CYCL", lambda m: {}),
    (r"\bdcf\b|intrinsic|fair value|valu(e|ation)", "DCF", lambda m: {}), (r"what changed|risk factor|10-?k (change|diff)", "FDIF", lambda m: {}), (r"backtest|strategy", "LAB", lambda m: {}),
    (r"insider", "INS", lambda m: {}), (r"hedge fund|13f|holdings", "HDS", lambda m: {}), (r"option (price|value|calc)", "OVME", lambda m: {}), (r"option|implied vol", "OMON", lambda m: {}),
    (r"catalyst|unusual", "CATS", lambda m: {}), (r"seasonal", "SEAS", lambda m: {}), (r"beta\b", "BETA", lambda m: {}), (r"dividend", "DVD", lambda m: {}),
    (r"earnings", "ERN", lambda m: {}), (r"balance sheet", "FA", lambda m: {"stmt": "BS"}), (r"cash flow", "FA", lambda m: {"stmt": "CF"}), (r"income statement|financials|margins", "FA", lambda m: {}),
    (r"compare|versus|\bvs\b", "COMP", lambda m: {}), (r"inflation|cpi|unemployment|payroll", "ECST", lambda m: {}), (r"fed|fomc|rate (hike|cut)", "WIRP", lambda m: {}), (r"calendar", "ECO", lambda m: {}),
    (r"currenc|\bfx\b", "FXC", lambda m: {}), (r"news|headline", "TOP", lambda m: {}), (r"chart|graph|price of", "GP", lambda m: {}), (r"portfolio|my positions", "PORT", lambda m: {}), (r"filing", "FIL", lambda m: {}),
]


def _find_names(text: str) -> list[market.Sec]:
    out = []
    for w in re.findall(r"\b[A-Z]{2,6}\b", text):
        if w not in FNS:
            try:
                out.append(market.resolve(w))
            except BadInput:
                pass
    from .providers.news import entities
    for s in entities(text):
        try:
            x = market.resolve(s)
            if x.id not in [o.id for o in out]:
                out.append(x)
        except BadInput:
            pass
    return out


def parse(text: str, current: str = "") -> dict:
    raw = re.sub(r"<GO>|\bGO\b\s*$", "", text.strip(), flags=re.I).strip()
    if not raw:
        raise BadInput("Type a security, a function, or both")
    w = raw.upper().split()
    code = lambda x: ALIASES.get(x, x)
    if code(w[0]) in FNS and not (len(w) > 1 and w[1] in KEYCLS | {"US"}):
        f, args = code(w[0]), w[1:]
        if f == "HELP":
            return {"fn": "HELP", "sec": current, "params": {"topic": code(args[0]) if args else ""}}
        sec, params = current, {}
        if args:
            try:
                sec = market.resolve(" ".join(args)).id
            except BadInput:
                if f in ("N", "EQS", "ASK", "HDS", "MENU"):
                    params["q"] = " ".join(raw.split()[1:])
                elif f in ("CORR", "OPTM", "COMP"):
                    params["secs"] = ", ".join(args)
                else:
                    raise
        return {"fn": f, "sec": sec, "params": params}
    fn = code(w[-1]) if len(w) > 1 and code(w[-1]) in FNS else ""
    body = w[:-1] if fn else w
    try:
        s = market.resolve(" ".join(body))
        return {"fn": fn or ("DES" if s.cls == "EQUITY" else "GP"), "sec": s.id, "params": {}}
    except BadInput:
        if len(w) <= 3 and not re.search(r"\b(find|show|what|compare|news|build)\b", raw.lower()):
            hit = market.search(" ".join(body), 3)
            raise BadInput(f"No security or function matches '{raw}'" + (". Did you mean " + ", ".join(h["id"] for h in hit) + "?" if hit else ". MENU lists every function."))
    secs = _find_names(raw)
    for rx, f, b in INTENTS:
        m = re.search(rx, raw.lower())
        if m:
            p = b(m)
            if f in ("COMP", "CORR") and len(secs) > 1:
                p["secs"] = ", ".join(s.id for s in secs)
            if f == "FA" and re.search("compare", raw.lower()):
                f = "RV"
            return {"fn": f, "sec": secs[0].id if secs else current, "params": p, "nl": f"Read as {f}: {FNS[f].name}"}
    if secs:
        return {"fn": "DES", "sec": secs[0].id, "params": {}, "nl": "Showing the security that was mentioned"}
    return {"fn": "ASK", "sec": current, "params": {"q": raw}}


def suggest(text: str, n=10) -> list[dict]:
    t = text.upper().strip()
    if not t:
        return []
    w = t.split()
    out = [{"cmd": f.code, "label": f.name, "kind": "FUNCTION"} for f in FNS.values() if f.code.startswith(t) or (len(t) > 2 and t in f.name.upper())]
    out.sort(key=lambda x: (x["cmd"] != t, len(x["cmd"])))
    if len(w) > 1:
        try:
            s = market.resolve(" ".join(w[:-1]))
            fx = [{"cmd": f"{s.id} {f.code}", "label": f"{f.name} - {s.name}", "kind": "RUN"} for f in FNS.values() if f.code.startswith(w[-1]) and f.needs_sec]
            out = fx + out
        except BadInput:
            pass
    sec = [{"cmd": r["id"], "label": r["name"], "kind": r["cls"]} for r in market.search(t, 8)]
    return (out[:4] + sec + out[4:])[:n]
