"""
Yerel SQLite deposu: gorev gecmisi, islem (denetim) kaydi ve kalici notlar.

Kullanici kayitlari gorebilir ve silebilir (manager uzerinden).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_lock = threading.RLock()
_db_path: Path | None = None


def db_path() -> Path:
    global _db_path
    if _db_path is None:
        from app_paths import data_path

        _db_path = data_path("memory", "erhan_desktop.db")
    return _db_path


def set_db_path(path: Path | str) -> None:
    """Testler ve ozel kurulumlar icin."""
    global _db_path
    _db_path = Path(path)


@contextmanager
def _conn():
    with _lock:
        con = sqlite3.connect(str(db_path()), timeout=10)
        con.row_factory = sqlite3.Row
        try:
            try:        # WAL: ig_worker.py gibi AYRI bir surec de ayni dosyayi acabilir; kilitlenmeyi azaltir
                con.execute("PRAGMA journal_mode=WAL")
            except Exception:
                pass
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started REAL, finished REAL,
                    goal TEXT, status TEXT, summary TEXT, steps INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS audit(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL, task_id INTEGER, tool TEXT, args TEXT,
                    result TEXT, risk TEXT, approved INTEGER
                );
                CREATE TABLE IF NOT EXISTS notes(
                    key TEXT PRIMARY KEY, value TEXT, updated REAL
                );
                CREATE TABLE IF NOT EXISTS apps(
                    name TEXT PRIMARY KEY, path TEXT, opens INTEGER DEFAULT 0,
                    first_seen REAL, last_opened REAL
                );
                CREATE TABLE IF NOT EXISTS playbooks(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    goal TEXT, steps TEXT, ok INTEGER, summary TEXT,
                    created REAL, uses INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS scenarios(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE, goal TEXT, created REAL, last_run REAL, runs INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS follows(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    hint TEXT, task_name TEXT, status TEXT, last_line TEXT,
                    started REAL, last_change REAL, last_check REAL, completed REAL,
                    error TEXT, active INTEGER DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS ig_tasks(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT, contact TEXT, status TEXT, desired_state TEXT,
                    created REAL, started REAL, stopped REAL, last_check REAL,
                    last_error TEXT, worker_pid INTEGER
                );
                CREATE TABLE IF NOT EXISTS ig_messages(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT, message_id TEXT, contact_id TEXT, ts REAL,
                    UNIQUE(platform, message_id)
                );
                CREATE TABLE IF NOT EXISTS ig_outbox(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    contact TEXT, text TEXT, ts REAL, consumed INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS conversations(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT, created REAL, updated REAL, deleted INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS chat_messages(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conv_id INTEGER, who TEXT, text TEXT, ts TEXT, extra TEXT, created REAL
                );
                """
            )
            yield con
            con.commit()
        finally:
            con.close()


# ── Gorevler ────────────────────────────────────────────────────────────────
def start_task(goal: str) -> int:
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO tasks(started, goal, status) VALUES(?,?,?)",
            (time.time(), goal, "running"),
        )
        return int(cur.lastrowid)


def finish_task(task_id: int, status: str, summary: str, steps: int) -> None:
    with _conn() as c:
        c.execute(
            "UPDATE tasks SET finished=?, status=?, summary=?, steps=? WHERE id=?",
            (time.time(), status, summary[:4000], steps, task_id),
        )


def recent_tasks(limit: int = 10, query: str = "") -> list[dict]:
    with _conn() as c:
        if query:
            like = f"%{query}%"
            rows = c.execute(
                "SELECT * FROM tasks WHERE goal LIKE ? OR summary LIKE ? "
                "ORDER BY id DESC LIMIT ?",
                (like, like, int(limit)),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(r) for r in rows]


def mark_stale_running_as_interrupted() -> int:
    """Uygulama beklenmedik kapandiysa 'running' kalan gorevleri duzeltir."""
    with _conn() as c:
        cur = c.execute(
            "UPDATE tasks SET status='interrupted', finished=? WHERE status='running'",
            (time.time(),),
        )
        return cur.rowcount


# ── Denetim kaydi ───────────────────────────────────────────────────────────
_SECRET_KEYS = ("password", "sifre", "şifre", "token", "secret", "api_key", "apikey")


def _redact(args: dict) -> dict:
    out = {}
    for k, v in (args or {}).items():
        if any(s in str(k).lower() for s in _SECRET_KEYS):
            out[k] = "***"
        else:
            sv = v if isinstance(v, (int, float, bool)) or v is None else str(v)
            if isinstance(sv, str) and len(sv) > 400:
                sv = sv[:400] + "…"
            out[k] = sv
    return out


def log_audit(task_id: int | None, tool: str, args: dict, result: str,
              risk: str = "ok", approved: bool | None = None) -> None:
    try:
        with _conn() as c:
            c.execute(
                "INSERT INTO audit(ts, task_id, tool, args, result, risk, approved) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    time.time(), task_id, tool,
                    json.dumps(_redact(args), ensure_ascii=False),
                    str(result)[:600], risk,
                    None if approved is None else int(bool(approved)),
                ),
            )
    except Exception:
        pass


def recent_audit(limit: int = 30, task_id: int | None = None) -> list[dict]:
    with _conn() as c:
        if task_id is not None:
            rows = c.execute(
                "SELECT * FROM audit WHERE task_id=? ORDER BY id DESC LIMIT ?",
                (task_id, int(limit)),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM audit ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(r) for r in rows]


# ── Kalici notlar (ajanin remember/recall araclari) ────────────────────────
def remember(key: str, value: str) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO notes(key,value,updated) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
            (key.strip()[:120], value.strip()[:2000], time.time()),
        )


def recall(query: str = "", limit: int = 20) -> list[dict]:
    with _conn() as c:
        if query:
            like = f"%{query}%"
            rows = c.execute(
                "SELECT key,value FROM notes WHERE key LIKE ? OR value LIKE ? "
                "ORDER BY updated DESC LIMIT ?",
                (like, like, int(limit)),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT key,value FROM notes ORDER BY updated DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(r) for r in rows]


def forget_note(key: str) -> int:
    with _conn() as c:
        return c.execute("DELETE FROM notes WHERE key=?", (key,)).rowcount


# ── Silme (kullanici istegiyle) ─────────────────────────────────────────────
def clear_history(include_notes: bool = False) -> dict:
    with _conn() as c:
        t = c.execute("DELETE FROM tasks").rowcount
        a = c.execute("DELETE FROM audit").rowcount
        n = 0
        if include_notes:
            n = c.execute("DELETE FROM notes").rowcount
        return {"tasks": t, "audit": a, "notes": n}


# ── Ogrenilen uygulamalar ───────────────────────────────────────────────────
def learn_app(name: str, path: str = "") -> None:
    """Acilan uygulamayi kaydeder; her acilista sayaci artirir."""
    name = (name or "").strip()[:120]
    if not name:
        return
    now = time.time()
    with _conn() as c:
        c.execute(
            "INSERT INTO apps(name,path,opens,first_seen,last_opened) VALUES(?,?,1,?,?) "
            "ON CONFLICT(name) DO UPDATE SET opens=opens+1, last_opened=excluded.last_opened, "
            "path=CASE WHEN excluded.path!='' THEN excluded.path ELSE apps.path END",
            (name, (path or "")[:500], now, now),
        )


def list_apps(limit: int = 50) -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM apps ORDER BY opens DESC, last_opened DESC LIMIT ?",
                         (int(limit),)).fetchall()
        return [dict(r) for r in rows]


def forget_app(name: str) -> int:
    with _conn() as c:
        return c.execute("DELETE FROM apps WHERE name=?", (name,)).rowcount


# ── Otomasyon senaryolari ───────────────────────────────────────────────────
def add_scenario(name: str, goal: str) -> int:
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO scenarios(name,goal,created) VALUES(?,?,?) "
            "ON CONFLICT(name) DO UPDATE SET goal=excluded.goal",
            (name.strip()[:80], goal.strip()[:2000], time.time()),
        )
        return int(cur.lastrowid or 0)


def list_scenarios() -> list[dict]:
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM scenarios ORDER BY name").fetchall()]


def delete_scenario(sid: int) -> int:
    with _conn() as c:
        return c.execute("DELETE FROM scenarios WHERE id=?", (int(sid),)).rowcount


def mark_scenario_run(sid: int) -> None:
    with _conn() as c:
        c.execute("UPDATE scenarios SET last_run=?, runs=runs+1 WHERE id=?", (time.time(), int(sid)))


# ── Ogrenilen yontemler (playbook): basarili/basarisiz gorevlerden ders cikarma ──
_STOP = {"ve", "ile", "bir", "bu", "su", "icin", "yap", "yapar", "misin", "mi", "mu", "de", "da", "ki", "ben", "sen",
         "bana", "benim", "lutfen", "the", "a", "to", "of", "and", "tum", "her", "sey", "gibi", "olarak"}


def _tokens(text: str) -> set[str]:
    import re

    tr = str.maketrans("ığüşöçİĞÜŞÖÇ", "igusocIGUSOC")
    words = re.findall(r"[a-z0-9]{3,}", (text or "").translate(tr).lower())
    out = set()
    for w in words:
        if w in _STOP:
            continue
        out.add(w[:6])          # Turkce ek farklarini tolere et (youtube'u / youtube'dan)
    return out


def save_playbook(goal: str, steps: list[str], ok: bool, summary: str = "") -> None:
    if not goal.strip() or (ok and not steps):
        return
    with _conn() as c:
        c.execute("INSERT INTO playbooks(goal,steps,ok,summary,created) VALUES(?,?,?,?,?)",
                  (goal.strip()[:300], "\n".join(steps)[:2500], 1 if ok else 0, summary.strip()[:400], time.time()))
        c.execute("DELETE FROM playbooks WHERE id NOT IN (SELECT id FROM playbooks ORDER BY created DESC LIMIT 300)")


def find_playbooks(goal: str, limit: int = 2, min_score: float = 0.34) -> list[dict]:
    """Benzer gorev icin daha once ise yarayan (ok=1) ve ise yaramayan (ok=0) yontemleri getirir."""
    want = _tokens(goal)
    if not want:
        return []
    with _conn() as c:
        rows = c.execute("SELECT id,goal,steps,ok,summary FROM playbooks ORDER BY created DESC LIMIT 300").fetchall()
    scored = []
    for r in rows:
        have = _tokens(r["goal"])
        if not have:
            continue
        score = len(want & have) / max(1, min(len(want), len(have)))
        if score >= min_score:
            scored.append((score, r))
    scored.sort(key=lambda t: (-t[0], -t[1]["ok"]))
    out = [dict(r) for _, r in scored[: int(limit)]]
    if out:
        with _conn() as c:
            for r in out:
                c.execute("UPDATE playbooks SET uses=uses+1 WHERE id=?", (r["id"],))
    return out


def list_playbooks(limit: int = 30) -> list[dict]:
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT id,goal,ok,summary,uses,created FROM playbooks ORDER BY created DESC LIMIT ?", (int(limit),)).fetchall()]


# ── Ekran takibi (screen_follow) ─────────────────────────────────────────────
def start_follow(hint: str, task_name: str = "") -> int:
    now = time.time()
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO follows(hint, task_name, status, last_line, started, last_change, last_check, completed, error, active) "
            "VALUES(?,?,?,?,?,?,?,?,?,1)",
            (hint, task_name, "CALISIYOR", "", now, now, now, None, ""))
        return cur.lastrowid


def update_follow(fid: int, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    with _conn() as c:
        c.execute(f"UPDATE follows SET {cols} WHERE id=?", (*fields.values(), fid))


def stop_follow(fid: int) -> None:
    with _conn() as c:
        c.execute("UPDATE follows SET active=0 WHERE id=?", (fid,))


def get_follow(fid: int) -> dict | None:
    with _conn() as c:
        r = c.execute("SELECT * FROM follows WHERE id=?", (fid,)).fetchone()
        return dict(r) if r else None


def list_follows(active_only: bool = True, limit: int = 30) -> list[dict]:
    with _conn() as c:
        if active_only:
            rows = c.execute("SELECT * FROM follows WHERE active=1 ORDER BY started DESC LIMIT ?", (int(limit),)).fetchall()
        else:
            rows = c.execute("SELECT * FROM follows ORDER BY started DESC LIMIT ?", (int(limit),)).fetchall()
        return [dict(r) for r in rows]


# ── Instagram arka plan gorevleri (ig_tasks) ───────────────────────────────
# "desired_state" SARI'nin (veya kullanicinin) ISTEDIGI durumdur (calistir/duraklat/durdur);
# worker.py bunu okuyup GERCEK durumu "status"a yazar — bu iki surecin ortak IPC'si SQLite'tir.
def ig_create_task(name: str, contact: str = "") -> int:
    now = time.time()
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO ig_tasks(name, contact, status, desired_state, created, started, stopped, "
            "last_check, last_error, worker_pid) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (name, contact, "OLUSTURULDU", "duraklat", now, None, None, None, "", None))
        return int(cur.lastrowid)


def ig_update_task(tid: int, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    with _conn() as c:
        c.execute(f"UPDATE ig_tasks SET {cols} WHERE id=?", (*fields.values(), tid))


def ig_delete_task(tid: int) -> None:
    with _conn() as c:
        c.execute("DELETE FROM ig_tasks WHERE id=?", (tid,))


def ig_get_task(tid: int) -> dict | None:
    with _conn() as c:
        r = c.execute("SELECT * FROM ig_tasks WHERE id=?", (tid,)).fetchone()
        return dict(r) if r else None


def ig_list_tasks(include_deleted: bool = False) -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM ig_tasks ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]


def ig_message_seen(platform: str, message_id: str) -> bool:
    with _conn() as c:
        r = c.execute("SELECT 1 FROM ig_messages WHERE platform=? AND message_id=?", (platform, message_id)).fetchone()
        return r is not None


def ig_mark_message_seen(platform: str, message_id: str, contact_id: str = "") -> bool:
    """True: YENI kaydedildi (ilk kez goruldu). False: zaten vardi (tekrar bildirim YAPILMAZ)."""
    with _conn() as c:
        try:
            c.execute("INSERT INTO ig_messages(platform, message_id, contact_id, ts) VALUES(?,?,?,?)",
                      (platform, message_id, contact_id, time.time()))
            return True
        except sqlite3.IntegrityError:
            return False


# ── Instagram bildirim kutusu (worker surecinden ana SARI surecine) ───────
# Worker (ayri surec) yeni mesaj bulunca buraya yazar; ana SARI sureci (scheduler.tick -> ig_tasks.poll_and_notify)
# bunu okuyup SESLI canli bildirime cevirir. Iki surec arasindaki IPC yine paylasilan SQLite'tir.
def ig_outbox_add(contact: str, text: str) -> None:
    with _conn() as c:
        c.execute("INSERT INTO ig_outbox(contact, text, ts, consumed) VALUES(?,?,?,0)", (contact, text, time.time()))


def ig_outbox_pending(limit: int = 20) -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM ig_outbox WHERE consumed=0 ORDER BY id ASC LIMIT ?", (int(limit),)).fetchall()
        return [dict(r) for r in rows]


def ig_outbox_mark_consumed(oid: int) -> None:
    with _conn() as c:
        c.execute("UPDATE ig_outbox SET consumed=1 WHERE id=?", (oid,))


# ── Coklu sohbet gecmisi (Build -63): birden fazla ADLANDIRILMIS sohbet, her biri kendi
# mesaj listesiyle, kalici olarak saklanir (SARI kapanip acilsa bile kaybolmaz). O ana kadar
# tek, surekli ve SADECE bellekte tutulan bir sohbet vardi (server.py'nin _chat deque'i); artik
# o deque "su an ACIK olan sohbetin" canli tamponu, GERCEK kayit burada.
def create_conversation(title: str = "") -> int:
    now = time.time()
    with _conn() as c:
        cur = c.execute("INSERT INTO conversations(title, created, updated, deleted) VALUES(?,?,?,0)",
                        (title.strip() or "", now, now))
        cid = int(cur.lastrowid)
        if not title.strip():
            c.execute("UPDATE conversations SET title=? WHERE id=?", (f"Sohbet {cid}", cid))
        return cid


def list_conversations(limit: int = 100) -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT co.id, co.title, co.created, co.updated, "
            "(SELECT COUNT(*) FROM chat_messages m WHERE m.conv_id=co.id) AS msg_count, "
            "(SELECT text FROM chat_messages m WHERE m.conv_id=co.id ORDER BY m.id DESC LIMIT 1) AS last_text "
            "FROM conversations co WHERE co.deleted=0 ORDER BY co.updated DESC LIMIT ?", (int(limit),)
        ).fetchall()
        return [dict(r) for r in rows]


def get_conversation(conv_id: int) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT * FROM conversations WHERE id=? AND deleted=0", (int(conv_id),)).fetchone()
        return dict(row) if row else None


def rename_conversation(conv_id: int, title: str) -> bool:
    title = (title or "").strip()
    if not title:
        return False
    with _conn() as c:
        cur = c.execute("UPDATE conversations SET title=?, updated=? WHERE id=? AND deleted=0",
                        (title, time.time(), int(conv_id)))
        return cur.rowcount > 0


def delete_conversation(conv_id: int) -> bool:
    """Yumusak silme (deleted=1) — mesajlar DB'de kalir ama listede/erisimde gorunmez."""
    with _conn() as c:
        cur = c.execute("UPDATE conversations SET deleted=1 WHERE id=? AND deleted=0", (int(conv_id),))
        return cur.rowcount > 0


def add_chat_message(conv_id: int, who: str, text: str, ts: str = "", extra: dict | None = None) -> int:
    with _conn() as c:
        cur = c.execute("INSERT INTO chat_messages(conv_id, who, text, ts, extra, created) VALUES(?,?,?,?,?,?)",
                        (int(conv_id), who, text, ts, json.dumps(extra, ensure_ascii=False) if extra else "", time.time()))
        c.execute("UPDATE conversations SET updated=? WHERE id=?", (time.time(), int(conv_id)))
        return int(cur.lastrowid)


def clear_conversation_messages(conv_id: int) -> None:
    """Sohbeti TEMIZLER (mesajlari siler) ama sohbetin kendisini (ad/id) SILMEZ — 'sohbeti sil'den FARKLI."""
    with _conn() as c:
        c.execute("DELETE FROM chat_messages WHERE conv_id=?", (int(conv_id),))
        c.execute("UPDATE conversations SET updated=? WHERE id=?", (time.time(), int(conv_id)))


def get_chat_messages(conv_id: int, limit: int = 300) -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT * FROM chat_messages WHERE conv_id=? ORDER BY id ASC LIMIT ?",
                         (int(conv_id), int(limit))).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            extra = {}
            if d.get("extra"):
                try:
                    extra = json.loads(d["extra"])
                except Exception:
                    extra = {}
            entry = {"who": d["who"], "text": d["text"], "ts": d["ts"]}
            entry.update(extra)
            out.append(entry)
        return out
