"""Time the running terminal. Usage: python scripts/measure.py [http://127.0.0.1:8400]   Prints a Markdown table; about 30 seconds."""
import json
import platform
import statistics as st
import sys
import time
import urllib.request as u

B = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8400").rstrip("/")


def post(p, d):
    r = u.Request(B + p, json.dumps(d).encode(), {"Content-Type": "application/json"})
    return u.urlopen(r, timeout=60).read()


def get(p):
    return u.urlopen(B + p, timeout=60).read()


scr = lambda f, s="", **p: lambda: post("/api/screen", {"fn": f, "sec": s, "params": p})
C = "BTCUSDT CRYPTO"
T = [("Autocomplete", lambda: get("/api/suggest?q=appl"), 40), ("Parse a command", lambda: post("/api/command", {"text": "AAPL US EQUITY FA"}), 40), ("Price chart, 2 years daily", lambda: get("/api/bars?sec=BTC&days=730"), 20),
     ("Screen 503 companies", scr("EQS"), 20), ("Bond calculator", scr("YAS"), 10), ("Option model, all Greeks", scr("OVME", C), 10), ("Correlation, 7 securities", scr("CORR"), 8), ("Peer comparison", scr("RV", "AAPL US EQUITY"), 10),
     ("Backtest, 6 years daily, 100 null tests", scr("LAB", C), 4)]
print(f"{platform.system()} {platform.machine()}, Python {platform.python_version()}, {__import__('os').cpu_count()} CPUs\n\n| Operation | First, ms | Median, ms | Worst after first, ms | Runs |\n|---|---:|---:|---:|---:|")
for n, f, k in T:
    v = []
    for _ in range(k + 1):
        a = time.perf_counter(); f(); v.append((time.perf_counter() - a) * 1e3)
    print(f"| {n} | {v[0]:.0f} | {st.median(v[1:]):.1f} | {max(v[1:]):.1f} | {k} |")
