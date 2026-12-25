"""Screening over the S&P 500 fundamentals set with a safe expression language: AND, OR, NOT, brackets, arithmetic, comparisons."""
from __future__ import annotations

import ast
import operator as O
import re

from ..core import BadInput, kv_get
from ..providers import ghdata
from .ui import *

FIELDS = {"rev": "Revenue", "ebit": "Operating income", "ni": "Net income", "eps": "Diluted EPS", "assets": "Total assets", "equity": "Shareholders' equity", "cfo": "Operating cash flow", "shares": "Diluted shares", "liab": "Total liabilities (assets less equity)",
          "net_margin": "Net margin", "op_margin": "Operating margin", "cfo_margin": "Cash flow margin", "roe": "Return on equity", "roa": "Return on assets", "liab_eq": "Liabilities / equity", "turn": "Asset turnover", "accrual": "(Net income less cash flow) / assets",
          "bvps": "Book value per share", "cfps": "Cash flow per share", "founded": "Year founded", "sector": "GICS sector (text)", "ind": "GICS sub-industry (text)", "hq": "Headquarters (text)", "sym": "Ticker (text)"}
FMT = {k: "pct1" for k in ("net_margin", "op_margin", "cfo_margin", "roe", "roa", "accrual")} | {k: "big" for k in ("rev", "ebit", "ni", "assets", "equity", "cfo", "shares", "liab")}
PRESETS = {"High quality": ("roe > 0.2 AND net_margin > 0.15 AND liab_eq < 2 AND cfo > ni", "roe"), "Low leverage": ("liab_eq < 0.5 AND net_margin > 0.05", "roa"), "Cash rich earnings": ("accrual < -0.05 AND ni > 0", "cfo_margin"),
           "Low quality earnings": ("accrual > 0.03 AND ni > 0", "accrual"), "Distress signs": ("ni < 0 OR equity < 0", "liab"), "Asset-light growth base": ("turn > 1 AND op_margin > 0.15", "op_margin"),
           "Efficient large caps": ("rev > 50e9 AND roa > 0.1", "roa"), "Possible shorts": ("(ni < 0 OR accrual > 0.05) AND liab_eq > 3", "accrual")}
_c: dict = {}


def universe():
    fin, pr = ghdata.load("financials")
    if _c.get("k") != pr.ingested:
        con = {r["Symbol"]: r for r in ghdata.load("constituents")[0]}
        out = []
        f = lambda v: float(v) if v not in ("", None) else None
        dv = lambda a, b: a / b if a is not None and b else None
        for r in fin:
            c = con.get(r["Symbol"], {})
            x = {"sym": r["Symbol"], "name": r["Name"], "sector": c.get("GICS Sector", ""), "ind": r["Sector"], "hq": c.get("Headquarters Location", ""), "fye": r["Fiscal Year End"], "filed": r["10-K Filed"], "rev": f(r["Revenue"]), "ebit": f(r["Operating Income"]), "ni": f(r["Net Income"]),
                 "eps": f(r["EPS Diluted"]), "assets": f(r["Total Assets"]), "equity": f(r["Stockholders Equity"]), "cfo": f(r["Operating Cash Flow"]), "shares": f(r["Diluted Shares"])}
            m = re.match(r"\d{4}", c.get("Founded", ""))
            x["founded"] = int(m.group()) if m else None
            x["liab"] = x["assets"] - x["equity"] if x["assets"] is not None and x["equity"] is not None else None
            pos = x["equity"] if x["equity"] and x["equity"] > 0 else None
            x.update(net_margin=dv(x["ni"], x["rev"]), op_margin=dv(x["ebit"], x["rev"]), cfo_margin=dv(x["cfo"], x["rev"]), roe=dv(x["ni"], pos), roa=dv(x["ni"], x["assets"]), liab_eq=dv(x["liab"], pos), turn=dv(x["rev"], x["assets"]),
                     accrual=dv(x["ni"] - x["cfo"], x["assets"]) if x["ni"] is not None and x["cfo"] is not None else None, bvps=dv(x["equity"], x["shares"]), cfps=dv(x["cfo"], x["shares"]))
            out.append(x)
        _c.update(k=pr.ingested, u=out)
    pr.status, pr.source, pr.note = "REPORTED", "SEC XBRL via datahub", "Last fiscal year per company"
    pr.asof = max(r["filed"] for r in _c["u"] if r["filed"])
    return [dict(r) for r in _c["u"]], pr


def lookup(sym):
    U, p = universe()
    r = next((x for x in U if x["sym"] == sym), None)
    if r:
        p.asof = r["fye"]
    return (r, p) if r else None


_BIN = {ast.Add: O.add, ast.Sub: O.sub, ast.Mult: O.mul, ast.Div: O.truediv}
_CMP = {ast.Lt: O.lt, ast.LtE: O.le, ast.Gt: O.gt, ast.GtE: O.ge, ast.Eq: O.eq, ast.NotEq: O.ne}


def compile_expr(q: str):
    """Returns f(row) -> value or None when a needed field is missing. Only whitelisted syntax is accepted."""
    if len(q) > 1000:
        raise BadInput("Expression is too long")
    s = re.sub(r"(?<![<>=!])=(?!=)", "==", q)
    s = re.sub(r"\bAND\b", "and", re.sub(r"\bOR\b", "or", re.sub(r"\bNOT\b", "not", s, flags=re.I), flags=re.I), flags=re.I)
    s = re.sub(r"(\d(?:\.\d+)?)%", lambda m: str(float(m.group(1)) / 100), re.sub(r"(\d+(?:\.\d+)?)%", lambda m: str(float(m.group(1)) / 100), s))
    try:
        t = ast.parse(s.strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise BadInput(f"Cannot read the expression: {q}")
    def ev(n, r):
        if isinstance(n, ast.BoolOp):
            v = [ev(x, r) for x in n.values]
            if isinstance(n.op, ast.And):
                return False if False in v else None if None in v else True
            return True if True in v else None if None in v else False
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand, r)
            return None if v is None else (not v if isinstance(n.op, ast.Not) else -v)
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left, r), ev(n.right, r)
            return None if a is None or b is None or (isinstance(n.op, ast.Div) and b == 0) else _BIN[type(n.op)](a, b)
        if isinstance(n, ast.Compare):
            a = ev(n.left, r)
            for o, c in zip(n.ops, n.comparators):
                b = ev(c, r)
                if a is None or b is None:
                    return None
                if isinstance(a, str) and isinstance(b, str):
                    a, b = a.lower(), b.lower()
                    ok = {ast.Eq: b in a, ast.NotEq: b not in a}.get(type(o))
                    if ok is None:
                        raise BadInput("Text fields support = and != only")
                elif isinstance(a, str) or isinstance(b, str):
                    raise BadInput("Cannot compare text with a number")
                else:
                    ok = _CMP[type(o)](a, b)
                if not ok:
                    return False
                a = b
            return True
        if isinstance(n, ast.Name):
            return r[n.id.lower()]
        return n.value
    def chk(n):
        if isinstance(n, ast.Name):
            if n.id.lower() not in FIELDS:
                raise BadInput(f"Unknown field '{n.id}'. See the field list.")
            return
        if isinstance(n, ast.Constant):
            if not isinstance(n.value, (int, float, str)):
                raise BadInput("Only numbers and quoted text are allowed")
            return
        ok = isinstance(n, ast.BoolOp) or isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.Not, ast.USub)) or isinstance(n, ast.BinOp) and type(n.op) in _BIN or isinstance(n, ast.Compare) and all(type(o) in _CMP for o in n.ops)
        if not ok:
            raise BadInput(f"'{type(n).__name__}' is not allowed in a screen")
        for c in ast.iter_child_nodes(n):
            if isinstance(c, ast.expr):
                chk(c)
    chk(t)
    def run(r):
        try:
            return ev(t, r)
        except TypeError:
            raise BadInput("Text fields cannot be used in arithmetic")
    return run


def names(q):
    return [n for n in dict.fromkeys(x.lower() for x in re.findall(r"[A-Za-z_]+", re.sub(r"'[^']*'|\"[^\"]*\"", "", q))) if n in FIELDS]


def view(p, user):
    U, pr = universe()
    saved = kv_get(user, "screens", {})
    pre = p.s("preset")
    if pre in PRESETS and pre != p.s("_was"):
        q, sort = PRESETS[pre]
    elif pre in saved and pre != p.s("_was"):
        q, sort = saved[pre]
    else:
        q, sort = p.s("q", PRESETS["High quality"][0]), p.s("sort", "roe")
    f, sf = compile_expr(q), compile_expr(sort)
    res = [(f(r), r) for r in U]
    hit = [r for ok, r in res if ok is True]
    miss = sum(ok is None for ok, _ in res)
    for r in hit:
        r["_s"] = sf(r)
    txt = any(isinstance(r["_s"], str) for r in hit)
    hit.sort(key=lambda r: (r["_s"] is None, r["_s"] if txt else -(r["_s"] or 0)))
    base = [n for n in names(q) + names(sort) if n not in ("sym", "sector", "ind")]
    show = list(dict.fromkeys(base + ["rev", "net_margin", "roe", "liab_eq", "eps"]))[:9]
    cols = [col("sym", "Ticker", "s", 7, cmd="{sym} US EQUITY DES"), col("name", "Company", "s", 24), col("sector", "Sector", "s", 22)] + [col(k, FIELDS[k].split(" (")[0], FMT.get(k, "n2") if k not in ("founded", "hq") else "s" if k == "hq" else "y") for k in show]
    if sort.lower() not in FIELDS:
        cols.append(col("_s", "Rank formula", "n4"))
    by = {}
    for r in hit:
        by[r["sector"] or "Unclassified"] = by.get(r["sector"] or "Unclassified", 0) + 1
    return doc('"f f" auto "t s" 1fr "t l" 1fr / 1fr 330px', [form("f", "Criteria", [field("preset", "Load", pre, "select", [""] + list(PRESETS) + list(saved), 22), field("q", "Where", q, w=70), field("sort", "Rank by", sort, w=22), field("_was", "", pre, "hidden")], save="screen"),
        table("t", f"{len(hit)} of {len(U)} companies match", cols, hit), table("s", "Matches by sector", [col("k", "Sector", "s"), col("n", "Count", "n0")], [{"k": k, "n": v} for k, v in sorted(by.items(), key=lambda x: -x[1])]),
        table("l", "Fields", [col("k", "Name", "s", 11), col("d", "Meaning", "s")], [{"k": k, "d": v} for k, v in FIELDS.items()])], [pr], [f"{miss} companies skipped because a field used in the criteria is not reported" if miss else "", "Debt is not itemised in this source: liab_eq uses total liabilities, so it is stricter than debt-to-equity." if "liab" in q else ""])
