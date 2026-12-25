"""Typed screen documents. A screen function returns blocks placed on its own CSS grid; the client only draws them."""
from __future__ import annotations

import math
from datetime import date, datetime, timezone

import numpy as np

from ..core import BadInput, Prov

SCREENS: dict = {}


def screen(code):
    def deco(f):
        SCREENS[code] = f
        return f
    return deco


class Params(dict):
    def s(self, k, d=""):
        v = self.get(k)
        return str(v).strip() if v not in (None, "") else d

    def n(self, k, d=0.0, lo=None, hi=None) -> float:
        v = self.get(k)
        if v in (None, ""):
            return d
        try:
            x = float(str(v).replace(",", "").replace("%", ""))
        except ValueError:
            raise BadInput(f"{k}: '{v}' is not a number")
        if not math.isfinite(x) or (lo is not None and x < lo) or (hi is not None and x > hi):
            raise BadInput(f"{k} must be between {lo} and {hi}")
        return x

    def i(self, k, d=0, lo=None, hi=None) -> int:
        return int(self.n(k, d, lo, hi))

    def d(self, k, d: date) -> date:
        v = self.s(k)
        if not v:
            return d
        try:
            return date.fromisoformat(v)
        except ValueError:
            raise BadInput(f"{k}: use YYYY-MM-DD")

    def b(self, k, d=False) -> bool:
        return str(self.get(k, d)).lower() in ("1", "true", "yes", "on")


def J(x):
    """JSON-safe: numpy scalars to python, NaN and inf to None."""
    if isinstance(x, dict):
        return {k: J(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [J(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    return x


def col(k, t, f="n2", w=0, tone=False, cmd=""):
    """f: s n0 n2 n4 n6 pct pct1 big bps date; tone colours by sign; cmd is a template such as '{id} DES'."""
    return {"k": k, "t": t, "f": f, "w": w, "tone": tone, "cmd": cmd}


def table(area, title, cols, rows, **o):
    return {"type": "table", "area": area, "title": title, "cols": cols, "rows": rows, **o}


def kv(area, title, rows, cols=1):
    """rows: (label, value, format, tone?)"""
    return {"type": "kv", "area": area, "title": title, "cols": cols, "rows": [list(r) + [""] * (4 - len(r)) for r in rows]}


def chart(area, title, series, x="time", kind="line", **o):
    return {"type": "chart", "area": area, "title": title, "kind": kind, "x": x, "series": series, **o}


def ser(name, data, color="", **o):
    return {"name": name, "data": data, "color": color, **o}


def field(k, label, v="", t="text", opts=None, w=9):
    return {"k": k, "label": label, "v": v, "t": t, "opts": opts or [], "w": w}


def form(area, title, fields, post="", submit="Run", **o):
    return {"type": "form", "area": area, "title": title, "fields": fields, "post": post, "submit": submit, **o}


def embed(area, title, kind, symbol, **o):
    """A free TradingView widget, shown as published with its attribution. Its data never enters the terminal."""
    return {"type": "embed", "area": area, "title": title, "kind": kind, "symbol": symbol, **o}


def graph(area, title, centre, left, right, **o):
    """Relationship map: nodes {name, sym, share, quote, by, filed, cmd, url} on each side of one company."""
    return {"type": "graph", "area": area, "title": title, "centre": centre, "left": left, "right": right, **o}


def heat(area, title, rlab, clab, vals, f="pct1", scale=None, **o):
    return {"type": "heat", "area": area, "title": title, "rows": rlab, "cols": clab, "vals": vals, "f": f, "scale": scale, **o}


def text(area, title, body, **o):
    return {"type": "text", "area": area, "title": title, "body": body, **o}


def doc(grid, blocks, provs=(), warn=(), **o):
    seen, src = set(), []
    for p in provs:
        d = p.dict() if isinstance(p, Prov) else p
        k = (d["source"], d["asof"], d["status"])
        if k not in seen:
            seen.add(k)
            src.append(d)
    return {"grid": grid, "blocks": blocks, "sources": src, "warnings": [w for w in warn if w], **o}


def day(ts) -> str:
    return datetime.fromtimestamp(ts / 1000, timezone.utc).date().isoformat()


def pts(ts, v, cap=1500):
    """Pair up a series, thinning evenly when it is longer than a screen can show."""
    n = len(ts)
    idx = range(n) if n <= cap else sorted(set(np.linspace(0, n - 1, cap).astype(int)))
    return [[float(ts[i]), v[i]] for i in idx]


def ms(d: str) -> float:
    return datetime.fromisoformat(d).replace(tzinfo=timezone.utc).timestamp() * 1000


USERP = Prov("Your inputs", "USER")
MODEL = Prov("IZZAT analytics", "MODEL", note="Calculated in this terminal")
