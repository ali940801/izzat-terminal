import os
import shutil
import tempfile
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="izzat-test-")
_real = Path(__file__).resolve().parents[2] / "data" / "izzat.db"
if _real.exists() and os.environ.get("IZZAT_TEST_REUSE_CACHE", "1") == "1":      # reuse downloaded public data, never user data
    import sqlite3
    s, d = sqlite3.connect(_real), sqlite3.connect(Path(_tmp) / "izzat.db")
    for (q,) in s.execute("SELECT sql FROM sqlite_master WHERE name IN ('http_cache','securities') AND type='table'"):
        d.execute(q)
    d.executemany("INSERT INTO http_cache VALUES(?,?,?,?,?)", s.execute("SELECT * FROM http_cache"))
    d.executemany("INSERT INTO securities VALUES(?,?,?,?,?,?,?,?,?,?,?)", s.execute("SELECT * FROM securities"))
    d.commit(); d.close(); s.close()
os.environ["IZZAT_DATA"] = _tmp


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from izzat.app import app
    with TestClient(app) as c:
        yield c


def pytest_sessionfinish(session):
    shutil.rmtree(_tmp, ignore_errors=True)
