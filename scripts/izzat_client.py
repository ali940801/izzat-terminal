"""Python access to a running terminal. Example: from izzat_client import Izzat; Izzat().price("BTCUSDT CRYPTO")"""
import csv
import io
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener


class Izzat:
    def __init__(self, base="http://127.0.0.1:8400", key=""):
        self.base, self.key, self._o = base.rstrip("/"), key, build_opener(ProxyHandler({}))

    def _get(self, fn, **q):
        q = {k: v for k, v in {**q, "key": self.key}.items() if v not in ("", None)}
        try:
            return self._o.open(f"{self.base}/sheet/{fn}?{urlencode(q)}", timeout=60).read().decode()
        except HTTPError as e:
            raise RuntimeError(e.read().decode()) from None

    def _rows(self, fn, **q):
        return list(csv.DictReader(io.StringIO(self._get(fn, **q))))

    def price(self, sec): return float(self._get("IZZAT_PRICE", sec=sec))
    def meta(self, sec): return self._rows("IZZAT_PRICE", sec=sec, meta=1)[0]
    def history(self, sec, start=""): return self._rows("IZZAT_HISTORY", sec=sec, **{"from": start})
    def fundamental(self, sec, field=""): return float(self._get("IZZAT_FUNDAMENTAL", sec=sec, field=field)) if field else {r["field"]: r["value"] for r in self._rows("IZZAT_FUNDAMENTAL", sec=sec)}
    def economic(self, series): return self._rows("IZZAT_ECONOMIC", series=series)
    def portfolio(self, name=""): return self._rows("IZZAT_PORTFOLIO", pf=name)

    def screen(self, fn, sec="", **params):
        r = Request(self.base + "/api/screen", json.dumps({"fn": fn, "sec": sec, "params": params}).encode(), {"Content-Type": "application/json"})
        return json.load(self._o.open(r, timeout=120))
