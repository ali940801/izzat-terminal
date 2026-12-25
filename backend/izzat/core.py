"""Settings, local database, provenance contract, encrypted secrets and the audit chain."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("IZZAT_DATA", ROOT / "data"))
DATA.mkdir(parents=True, exist_ok=True)


def _load_env() -> None:
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip())


_load_env()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Unavailable(Exception):
    """Raised instead of inventing data. `remedy` tells the user how to unlock it."""

    def __init__(self, reason: str, remedy: str = "", kind: str = "unavailable"):
        super().__init__(reason)
        self.reason, self.remedy, self.kind = reason, remedy, kind


class BadInput(ValueError):
    pass


# Status vocabulary for every figure shown on screen.
STATUSES = ("LIVE", "DELAYED", "EOD", "HISTORICAL", "REPORTED", "ESTIMATED", "MODEL", "USER", "SIMULATED")


@dataclass
class Prov:
    source: str
    status: str
    asof: str = ""          # original timestamp / reporting period of the data
    ingested: str = ""      # when this terminal fetched it
    url: str = ""
    note: str = ""
    stale: bool = False

    def dict(self):
        return asdict(self)


# ------------------------------------------------------------------ database
_local = threading.local()
SCHEMA = """
CREATE TABLE IF NOT EXISTS http_cache(key TEXT PRIMARY KEY, provider TEXT, url TEXT, body BLOB, fetched REAL);
CREATE TABLE IF NOT EXISTS securities(id TEXT PRIMARY KEY, sym TEXT, cls TEXT, name TEXT, exch TEXT, ccy TEXT,
  sector TEXT, industry TEXT, cik TEXT, etf INTEGER DEFAULT 0, src TEXT);
CREATE INDEX IF NOT EXISTS ix_sec_sym ON securities(sym);
CREATE TABLE IF NOT EXISTS imported_bars(sec TEXT, ts INTEGER, o REAL,h REAL,l REAL,c REAL,v REAL, src TEXT, PRIMARY KEY(sec,ts));
CREATE TABLE IF NOT EXISTS secrets(k TEXT PRIMARY KEY, v BLOB);
CREATE TABLE IF NOT EXISTS kv(user TEXT, k TEXT, v TEXT, PRIMARY KEY(user,k));
CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, salt BLOB, hash BLOB, role TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user TEXT, expires REAL);
CREATE TABLE IF NOT EXISTS portfolios(id INTEGER PRIMARY KEY, user TEXT, name TEXT, ccy TEXT, UNIQUE(user,name));
CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, pf INTEGER, d TEXT, kind TEXT, sec TEXT, qty REAL, px REAL, fee REAL DEFAULT 0, ccy TEXT DEFAULT 'USD', note TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, user TEXT, created TEXT, sec TEXT, side TEXT, qty REAL, typ TEXT, lim REAL, stp REAL,
  tp REAL, sl REAL, status TEXT, filled REAL DEFAULT 0, avgpx REAL, reason TEXT DEFAULT '', parent INTEGER, oco INTEGER, triggered INTEGER DEFAULT 0, allow_stale INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS fills(id INTEGER PRIMARY KEY, ord INTEGER, ts TEXT, qty REAL, px REAL, fee REAL, pxstatus TEXT, pxasof TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts TEXT, user TEXT, event TEXT, detail TEXT, prev TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, user TEXT, kind TEXT, sec TEXT, op TEXT, level REAL, text TEXT, active INTEGER DEFAULT 1, created TEXT, fired TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, ts TEXT, frm TEXT, too TEXT, body TEXT, read INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, user TEXT, ts TEXT, sec TEXT, title TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, user TEXT, ts TEXT, sec TEXT, kind TEXT, version INTEGER, html TEXT);
CREATE TABLE IF NOT EXISTS experiments(id INTEGER PRIMARY KEY, user TEXT, ts TEXT, sec TEXT, strategy TEXT, params TEXT, metrics TEXT, holdout INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS news(id TEXT PRIMARY KEY, published TEXT, detected TEXT, source TEXT, tier INTEGER, title TEXT, url TEXT, summary TEXT,
  tickers TEXT, category TEXT, direction TEXT, confidence REAL, flags TEXT);
CREATE INDEX IF NOT EXISTS ix_news_pub ON news(published);
CREATE TABLE IF NOT EXISTS models(id INTEGER PRIMARY KEY, user TEXT, ts TEXT, sec TEXT, kind TEXT, name TEXT, params TEXT);
"""


def db() -> sqlite3.Connection:
    path = str(DATA / "izzat.db")
    con = getattr(_local, "con", None)
    if con is None or getattr(_local, "path", None) != path:
        con = sqlite3.connect(path, timeout=30, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.executescript(SCHEMA)
        _local.con, _local.path = con, path
    return con


def rows(sql: str, *a) -> list[dict]:
    return [dict(r) for r in db().execute(sql, a).fetchall()]


def one(sql: str, *a) -> dict | None:
    r = db().execute(sql, a).fetchone()
    return dict(r) if r else None


def kv_get(user: str, k: str, default=None):
    r = one("SELECT v FROM kv WHERE user=? AND k=?", user, k)
    return json.loads(r["v"]) if r else default


def kv_set(user: str, k: str, v) -> None:
    db().execute("INSERT OR REPLACE INTO kv VALUES(?,?,?)", (user, k, json.dumps(v)))


# ------------------------------------------------------------------ secrets
SECRET_NAMES = ["IZZAT_SEC_USER_AGENT", "FRED_API_KEY", "ALPACA_KEY_ID", "ALPACA_SECRET_KEY", "TWELVEDATA_API_KEY",
                "ALPHAVANTAGE_API_KEY", "FINNHUB_API_KEY", "OLLAMA_URL", "OLLAMA_MODEL", "ALERT_WEBHOOK_URL"]


def _fernet():
    from cryptography.fernet import Fernet
    f = DATA / "master.key"
    if not f.exists():
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as h:
            h.write(Fernet.generate_key())
    return Fernet(f.read_bytes())


def secret(name: str) -> str:
    r = one("SELECT v FROM secrets WHERE k=?", name)
    if r:
        return _fernet().decrypt(r["v"]).decode()
    return os.environ.get(name, "")


def set_secret(name: str, value: str) -> None:
    if name not in SECRET_NAMES:
        raise BadInput(f"Unknown setting {name}")
    if value:
        db().execute("INSERT OR REPLACE INTO secrets VALUES(?,?)", (name, _fernet().encrypt(value.encode())))
    else:
        db().execute("DELETE FROM secrets WHERE k=?", (name,))


# ------------------------------------------------------------------ audit chain
_audit_lock = threading.Lock()


def audit(user: str, event: str, detail) -> None:
    """Append-only log; each entry hashes the previous one so edits are detectable."""
    with _audit_lock:
        p = one("SELECT hash FROM audit ORDER BY id DESC LIMIT 1")
        prev = p["hash"] if p else "GENESIS"
        ts, d = now_iso(), json.dumps(detail, sort_keys=True, default=str)
        h = hashlib.sha256(f"{prev}|{ts}|{user}|{event}|{d}".encode()).hexdigest()
        db().execute("INSERT INTO audit(ts,user,event,detail,prev,hash) VALUES(?,?,?,?,?,?)", (ts, user, event, d, prev, h))


def audit_verify() -> bool:
    prev = "GENESIS"
    for r in rows("SELECT * FROM audit ORDER BY id"):
        if r["prev"] != prev or hashlib.sha256(f"{prev}|{r['ts']}|{r['user']}|{r['event']}|{r['detail']}".encode()).hexdigest() != r["hash"]:
            return False
        prev = r["hash"]
    return True


# ------------------------------------------------------------------ backup
def backup() -> Path:
    d = DATA / "backups"
    d.mkdir(exist_ok=True)
    f = d / f"izzat-{time.strftime('%Y%m%d-%H%M%S')}.db"
    dst = sqlite3.connect(f)
    db().backup(dst)
    dst.close()
    for old in sorted(d.glob("izzat-*.db"))[:-7]:
        old.unlink()
    return f
