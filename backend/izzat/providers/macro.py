"""FRED (memory-only per its terms), US Treasury par curve, FRED API release calendar and vintages."""
import csv
import io
import json
from datetime import date, datetime, timedelta, timezone

from defusedxml import ElementTree as ET

from ..core import Prov, Unavailable, secret
from .http import fetch

# id -> (label, group, unit, transform shown)
FRED = {
    "GDPC1": ("Real GDP", "GROWTH", "$bn SAAR"), "INDPRO": ("Industrial production", "GROWTH", "index"), "RSAFS": ("Retail sales", "GROWTH", "$mn"),
    "HOUST": ("Housing starts", "GROWTH", "k SAAR"), "PERMIT": ("Building permits", "GROWTH", "k SAAR"), "DGORDER": ("Durable goods orders", "GROWTH", "$mn"),
    "OPHNFB": ("Nonfarm productivity", "GROWTH", "index"),
    "CPIAUCSL": ("CPI all items", "PRICES", "index"), "CPILFESL": ("CPI core", "PRICES", "index"), "PCEPI": ("PCE price index", "PRICES", "index"),
    "PCEPILFE": ("PCE core", "PRICES", "index"), "PPIFIS": ("PPI final demand", "PRICES", "index"), "T5YIE": ("5Y breakeven", "PRICES", "%"), "T10YIE": ("10Y breakeven", "PRICES", "%"),
    "UNRATE": ("Unemployment rate", "LABOR", "%"), "PAYEMS": ("Nonfarm payrolls", "LABOR", "k"), "ICSA": ("Initial jobless claims", "LABOR", "persons"),
    "CES0500000003": ("Average hourly earnings", "LABOR", "$"), "JTSJOL": ("Job openings", "LABOR", "k"),
    "DFF": ("Fed funds effective", "RATES", "%"), "DFEDTARU": ("Fed funds upper bound", "RATES", "%"), "DFEDTARL": ("Fed funds lower bound", "RATES", "%"), "SOFR": ("SOFR", "RATES", "%"),
    "DGS3MO": ("Treasury 3M", "RATES", "%"), "DGS2": ("Treasury 2Y", "RATES", "%"), "DGS10": ("Treasury 10Y", "RATES", "%"), "DGS30": ("Treasury 30Y", "RATES", "%"),
    "T10Y2Y": ("10Y less 2Y", "RATES", "%"), "T10Y3M": ("10Y less 3M", "RATES", "%"),
    "M2SL": ("M2 money stock", "MONEY", "$bn"), "WALCL": ("Fed total assets", "MONEY", "$mn"), "RRPONTSYD": ("Overnight reverse repo", "MONEY", "$bn"),
    "GFDEBTN": ("Federal debt", "FISCAL", "$mn"), "FYFSD": ("Federal surplus/deficit", "FISCAL", "$mn"), "BOPGSTB": ("Trade balance", "FISCAL", "$mn"),
    "BAMLC0A0CM": ("IG credit OAS", "CREDIT", "%"), "BAMLH0A0HYM2": ("HY credit OAS", "CREDIT", "%"), "NFCI": ("Chicago Fed NFCI", "CREDIT", "index"),
    "UMCSENT": ("Consumer sentiment", "SURVEY", "index"), "USREC": ("NBER recession flag", "CYCLE", "0/1"), "SAHMREALTIME": ("Sahm rule", "CYCLE", "%"),
    "SP500": ("S&P 500", "MARKETS", "index"), "NASDAQCOM": ("Nasdaq Composite", "MARKETS", "index"), "DJIA": ("Dow Jones Industrial", "MARKETS", "index"),
    "NIKKEI225": ("Nikkei 225", "MARKETS", "index"), "VIXCLS": ("VIX", "MARKETS", "index"), "DTWEXBGS": ("Broad dollar index", "MARKETS", "index"),
}


def fred(sid: str) -> tuple[list[tuple[str, float]], Prov]:
    b, at, st = fetch("fred", f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", 3600)
    out = []
    for r in list(csv.reader(io.StringIO(b.decode())))[1:]:
        if len(r) > 1 and r[1] not in ("", "."):
            out.append((r[0], float(r[1])))
    if not out:
        raise Unavailable(f"FRED returned no observations for {sid}", kind="missing")
    return out, Prov(f"FRED {sid}", "HISTORICAL", out[-1][0], datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"),
                     f"https://fred.stlouisfed.org/series/{sid}", "Latest revised vintage", st)


TENORS = [("BC_1MONTH", 1 / 12), ("BC_2MONTH", 2 / 12), ("BC_3MONTH", .25), ("BC_4MONTH", 4 / 12), ("BC_6MONTH", .5), ("BC_1YEAR", 1), ("BC_2YEAR", 2), ("BC_3YEAR", 3),
          ("BC_5YEAR", 5), ("BC_7YEAR", 7), ("BC_10YEAR", 10), ("BC_20YEAR", 20), ("BC_30YEAR", 30)]


def parse_treasury(b: bytes) -> list[tuple[str, dict[float, float]]]:
    out = []
    for e in ET.fromstring(b).iter("{http://schemas.microsoft.com/ado/2007/08/dataservices/metadata}properties"):
        d = {c.tag.split("}")[1]: c.text for c in e}
        out.append((d["NEW_DATE"][:10], {t: float(d[k]) for k, t in TENORS if d.get(k)}))
    return sorted(out)


def treasury_curve(year: int | None = None) -> tuple[list[tuple[str, dict[float, float]]], Prov]:
    y = year or datetime.now(timezone.utc).year
    url = f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value={y}"
    b, at, st = fetch("treasury", url, 3600)
    out = parse_treasury(b)
    if not out and not year:
        return treasury_curve(y - 1)
    if not out:
        raise Unavailable("Treasury returned no curve", kind="missing")
    return out, Prov("US Treasury par yield curve", "EOD", out[-1][0], datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"), "https://home.treasury.gov", stale=st)


def release_calendar(days: int = 14) -> tuple[list[dict], Prov]:
    k = secret("FRED_API_KEY")
    t = date.today()
    b, at, st = fetch("fredapi", f"https://api.stlouisfed.org/fred/releases/dates?file_type=json&include_release_dates_with_no_data=true&sort_order=asc&limit=1000"
                      f"&realtime_start={t - timedelta(days=3)}&realtime_end={t + timedelta(days=days)}&api_key={k}", 3600)
    return json.loads(b)["release_dates"], Prov("FRED release calendar", "REPORTED", str(t), datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds"),
                                                "https://fred.stlouisfed.org/releases/calendar", "Dates are agency schedules; times and consensus are not published here", st)
