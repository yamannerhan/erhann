"""SQLite önbellek: aynı arama belirli süre içinde tekrar API'ye gitmez."""
import json
import sqlite3
import threading
import time
from . import config

_DB = config.DATA_DIR / "cache.db"
_lock = threading.Lock()


def _conn():
    c = sqlite3.connect(_DB, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, t REAL, v TEXT)")
    return c


def get(key: str):
    ttl = float(config.get("CACHE_SAAT") or 6) * 3600
    with _lock, _conn() as c:
        row = c.execute("SELECT t, v FROM cache WHERE k=?", (key,)).fetchone()
    if row and time.time() - row[0] < ttl:
        return json.loads(row[1])
    return None


def put(key: str, value):
    with _lock, _conn() as c:
        c.execute("REPLACE INTO cache VALUES (?,?,?)", (key, time.time(), json.dumps(value, ensure_ascii=False)))


def clear():
    with _lock, _conn() as c:
        c.execute("DELETE FROM cache")
