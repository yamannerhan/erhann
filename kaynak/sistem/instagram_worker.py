#!/usr/bin/env python3
"""instagram_worker.py — SARI'nin ana arayuz surecinden BAGIMSIZ Instagram izleme sureci.

Bu dosya KASITLI olarak minimal baglilikla yazildi: main.py'yi (pyaudio/google-genai/ses motoru)
ICE AKTARMAZ, boylece SARI'nin ana sesli asistani kapali/cokmus olsa bile (veya Windows oturum
baslangicinda ayri baslatilmissa) calismaya devam edebilir.

Calisma mantigi: BackgroundTaskManager'in SQLite'a yazdigi "desired_state" (calistir/duraklat/durdur)
alanini her donguyu baslatinca okur; her GOREV kendi try/except'i icinde calisir (biri hata verirse
digerleri ETKILENMEZ). Windows uyku modundan donusu, iki donguleme arasindaki GERCEK gecen sureye
bakarak tespit eder (beklenenden COK daha uzun bir bosluk varsa oturumlar yeniden dogrulanir).

Kapanis: SIGTERM/SIGINT (BackgroundTaskManager.stop_worker_process ya da Windows'un kendisi) alinca
ACIK tum tarayicilari GUVENLE kapatir, pid dosyasini siler, 0 ile cikar.
"""
from __future__ import annotations

import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

LOOP_INTERVAL = 25.0
SLEEP_GAP_FACTOR = 3.0  # beklenen araligin bu katindan fazla gecikme = muhtemelen Windows uykudan dondu
ERROR_RENOTIFY_SEC = 30 * 60  # ayni gorevin hatasi icin tekrar bildirim araligi (spam yapma)

_stop = False


def _log(msg: str) -> None:
    try:
        from app_paths import data_path

        with open(data_path("ig_profile", "worker.log"), "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass
    print(msg, flush=True)


def _handle_signal(signum, frame):  # noqa: ANN001
    global _stop
    _stop = True


def _install_signal_handlers():
    try:
        signal.signal(signal.SIGTERM, _handle_signal)
    except Exception:
        pass
    try:
        signal.signal(signal.SIGINT, _handle_signal)
    except Exception:
        pass


def _write_pid():
    from app_paths import data_path

    try:
        data_path("ig_profile", "worker.pid").write_text(str(__import__("os").getpid()), encoding="utf-8")
    except Exception:
        pass


def _clear_pid():
    from app_paths import data_path

    try:
        data_path("ig_profile", "worker.pid").unlink(missing_ok=True)
    except Exception:
        pass


def _stop_requested() -> bool:
    """SARI ana sureci (ig_tasks.stop_worker_process) bir 'dur' dosyasi birakti mi? Windows'ta
    psutil.terminate() GERCEK bir yakalanabilir sinyal DEGILDIR (TerminateProcess, temizlik kodu
    CALISMAZ); bu yuzden GUVENLI/TEMIZ kapanis icin birincil yontem budur, SIGTERM/SIGINT ikincildir."""
    try:
        from app_paths import data_path

        p = data_path("ig_profile", "worker.stop")
        if p.exists():
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
            return True
    except Exception:
        pass
    return False


class _Session:
    """Tek bir gorev icin canli tutulan BrowserManager+InstagramConnector cifti."""

    __slots__ = ("bm", "conn", "last_error_notify")

    def __init__(self, bm, conn):
        self.bm = bm
        self.conn = conn
        self.last_error_notify = 0.0


def _tick_task(row: dict, sessions: dict[int, _Session]) -> None:
    from desktop_control import ig_browser, ig_connector, ig_notify, store

    tid = row["id"]
    name = row.get("name") or f"gorev-{tid}"
    contact = row.get("contact") or ""

    sess = sessions.get(tid)
    if sess is None:
        bm = ig_browser.BrowserManager("instagram")
        conn = ig_connector.InstagramConnector(bm)
        sess = _Session(bm, conn)
        sessions[tid] = sess

    auth = sess.conn.check_authentication()
    if not auth.get("logged_in"):
        store.ig_update_task(tid, status="OTURUM_GECERSIZ", last_check=time.time(),
                              last_error=auth.get("error", ""))
        now = time.time()
        if now - sess.last_error_notify > ERROR_RENOTIFY_SEC:
            ig_notify.notify_session_expired(contact)
            sess.last_error_notify = now
            # headless calismiyor olabilir: GORUNUR modda yeniden acip kullaniciya kontrollu
            # giris firsati ver (SARI parola/2FA YAZMAZ).
            ok, msg = sess.bm.recover_session()
            _log(f"[{name}] oturum gecersiz; kurtarma denendi: ok={ok} msg={msg}")
        return

    if not contact:
        store.ig_update_task(tid, status="BEKLIYOR_KISI", last_check=time.time(), last_error="")
        return

    ok, msg = sess.conn.locate_conversation(contact)
    if not ok:
        store.ig_update_task(tid, status="KISI_BULUNAMADI", last_check=time.time(), last_error=msg)
        now = time.time()
        if now - sess.last_error_notify > ERROR_RENOTIFY_SEC:
            ig_notify.notify_task_error(name, msg)
            sess.last_error_notify = now
        return

    ok2, new_msgs = sess.conn.detect_new_messages(contact)
    if not ok2:
        store.ig_update_task(tid, status="OKUMA_HATASI", last_check=time.time(), last_error="mesajlar okunamadi")
        return

    for m in new_msgs:
        sess.conn.save_last_message(contact, m["text"])
        ig_notify.notify_new_message(contact, m["text"])
        try:        # ana SARI surecine (canli, sesli bildirim icin) — bkz. ig_tasks.poll_and_notify
            store.ig_outbox_add(contact, m["text"])
        except Exception:
            pass
        _log(f"[{name}] yeni mesaj: {m['text'][:60]!r}")

    store.ig_update_task(tid, status="CALISIYOR", last_check=time.time(), last_error="")


def main() -> int:
    _install_signal_handlers()
    _write_pid()
    _log("instagram_worker baslatildi.")

    from desktop_control import store

    sessions: dict[int, _Session] = {}
    last_tick = time.time()
    try:
        while not _stop and not _stop_requested():
            now = time.time()
            gap = now - last_tick
            if gap > LOOP_INTERVAL * SLEEP_GAP_FACTOR:
                _log(f"Buyuk zaman bosluk tespit edildi ({gap:.0f}sn) — Windows uykudan donmus olabilir; "
                     "oturumlar bir sonraki kontrolde yeniden dogrulanacak.")
            last_tick = now

            try:
                rows = store.ig_list_tasks()
            except Exception as e:  # noqa: BLE001
                _log(f"Gorev listesi okunamadi: {type(e).__name__}: {e}")
                rows = []

            seen_ids = set()
            for row in rows:
                tid = row["id"]
                desired = row.get("desired_state")
                if desired == "calistir":
                    seen_ids.add(tid)
                    try:
                        _tick_task(row, sessions)
                    except Exception as e:  # noqa: BLE001
                        _log(f"[gorev {tid}] BEKLENMEDIK hata (bu gorev DURDURULMADI, bir sonraki "
                             f"dongude tekrar denenecek): {type(e).__name__}: {e}")
                        try:
                            store.ig_update_task(tid, status="HATA", last_check=time.time(),
                                                  last_error=f"{type(e).__name__}: {e}")
                        except Exception:
                            pass
                elif desired in ("duraklat", "durdur"):
                    sess = sessions.pop(tid, None)
                    if sess is not None:
                        try:
                            sess.conn.disconnect()
                        except Exception:
                            pass
                    try:
                        store.ig_update_task(tid, status="DURAKLATILDI" if desired == "duraklat" else "DURDURULDU")
                    except Exception:
                        pass

            for tid in list(sessions):
                if tid not in seen_ids:
                    try:
                        sessions.pop(tid).conn.disconnect()
                    except Exception:
                        pass

            for _ in range(int(LOOP_INTERVAL * 10)):
                if _stop or _stop_requested():
                    break
                time.sleep(0.1)
    finally:
        for sess in sessions.values():
            try:
                sess.conn.disconnect()
            except Exception:
                pass
        _clear_pid()
        _log("instagram_worker durduruldu (tum tarayicilar kapatildi).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
