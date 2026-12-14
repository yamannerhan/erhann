"""BackgroundTaskManager: Instagram izleme gorevlerinin yasam dongusu + AYRI worker sureci yonetimi.

Mimari: izleme islemi, SARI'nin ana arayuz surecinden BAGIMSIZ bir Python surecinde
(instagram_worker.py) calisir (spec'in istedigi gibi). Iki surec arasindaki tek "IPC" GERCEK bir
soket/boru DEGIL — paylasilan SQLite veritabanidir (store.py, WAL modunda): bu yonetici
(ana SARI sureci icinde calisir) gorevlerin "desired_state"ini (calistir/duraklat/durdur) DB'ye
yazar; worker sureci bunu okuyup GERCEK durumu ("status") geri yazar. Boylece her gorevin hatasi
digerinden BAGIMSIZDIR (worker, her gorevi ayri try/except icinde calistirir) ve ana SARI
crash/yeniden baslatilsa bile worker (eger Windows oturum baslangicinda ayri baslatildiysa)
calismaya devam edebilir.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

IS_WIN = sys.platform == "win32"
_NOWIN = 0x08000000 if IS_WIN else 0
DESIRED = ("calistir", "duraklat", "durdur")


def _pid_file() -> Path:
    from app_paths import data_path

    return data_path("ig_profile", "worker.pid")


def _stop_file() -> Path:
    from app_paths import data_path

    return data_path("ig_profile", "worker.stop")


def _worker_script() -> Path:
    """instagram_worker.py projenin KOKUNDE (sistem/ klasorunun bir ust dizininde, main.py'nin yaninda
    DEGIL — bu modul sistem/desktop_control/ icinde oldugu icin, worker da sistem/ icine konur, cunku
    worker ayni desktop_control paketini import eder)."""
    return Path(__file__).resolve().parent.parent / "instagram_worker.py"


def _worker_pid() -> int | None:
    try:
        txt = _pid_file().read_text(encoding="utf-8").strip()
        return int(txt) if txt else None
    except Exception:
        return None


def worker_alive() -> bool:
    pid = _worker_pid()
    if not pid:
        return False
    try:
        import psutil

        return psutil.pid_exists(pid)
    except Exception:
        return False  # psutil requirements.txt'te var; yoksa durustce "calismiyor" varsayilir


def ensure_worker_running() -> tuple[bool, str]:
    """Worker surecini (yoksa) baslatir. Zaten calisiyorsa dokunmaz."""
    if worker_alive():
        return True, "Worker zaten calisiyor."
    script = _worker_script()
    if not script.exists():
        return False, f"instagram_worker.py bulunamadi: {script}"
    try:
        _stop_file().unlink(missing_ok=True)   # eski bir durdurma isareti kalmis olabilir
    except Exception:
        pass
    try:
        kw = {}
        if IS_WIN:
            kw["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
        proc = subprocess.Popen([sys.executable, str(script)], cwd=str(script.parent),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
    except Exception as e:  # noqa: BLE001
        return False, f"Worker baslatilamadi: {type(e).__name__}: {e}"
    try:
        _pid_file().write_text(str(proc.pid), encoding="utf-8")
    except Exception:
        pass
    for _ in range(40):
        if worker_alive():
            return True, f"Worker baslatildi (PID {proc.pid})."
        time.sleep(0.1)
    return True, f"Worker baslatildi (PID {proc.pid}, henuz dogrulanamadi)."


def signal_worker_stop_nowait() -> None:
    """SARI kapanirken (quit()) cagirilir: 'dur' dosyasini HIZLICA birakir ama BEKLEMEZ (SARI sureci
    birkac yuz milisaniye icinde os._exit ile cikacagi icin). Worker, SARI cikisindan SONRA bile
    (bagimsiz bir surec oldugu icin) bu isareti gorup kendi tarayicilarini DUZGUNCE kapatabilir."""
    try:
        _stop_file().write_text(str(time.time()), encoding="utf-8")
    except Exception:
        pass


def stop_worker_process(wait_sec: float = 8.0) -> tuple[bool, str]:
    """Worker surecini GUVENLE durdurur: ONCE bir 'dur' dosyasi birakir (worker kendi dongusunde bunu
    gorup acik tarayicilari DUZGUNCE kapatip kendisi cikar — Windows'ta psutil.terminate() GERCEK bir
    sinyal DEGIL, zorla sonlandirmadir ve temizlik kodu CALISMAZ; bu yuzden dosya tabanli bu yontem
    TERCIH EDILIR). Worker zamaninda cikmazsa SON CARE olarak zorla sonlandirilir (bu durumda acik
    tarayici penceresi/surecleri GERI KALMIS olabilir, bu durustce bildirilir)."""
    if not worker_alive():
        try:
            _pid_file().unlink(missing_ok=True)
        except Exception:
            pass
        return True, "Worker zaten calismiyor."
    try:
        _stop_file().write_text(str(time.time()), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        return False, f"Durdurma sinyali yazilamadi: {type(e).__name__}: {e}"
    deadline = time.time() + wait_sec
    while time.time() < deadline:
        if not worker_alive():
            return True, "Worker guvenle durduruldu (acik tarayicilar kapatildi)."
        time.sleep(0.3)
    # zamaninda cikmadi: zorla sonlandir
    pid = _worker_pid()
    try:
        import psutil

        if pid and psutil.pid_exists(pid):
            psutil.Process(pid).terminate()
    except Exception as e:  # noqa: BLE001
        return False, f"Worker zamaninda durmadi ve zorla sonlandirma da basarisiz oldu: {type(e).__name__}: {e}"
    try:
        _pid_file().unlink(missing_ok=True)
        _stop_file().unlink(missing_ok=True)
    except Exception:
        pass
    return True, ("Worker zamaninda yanit vermedigi icin ZORLA sonlandirildi; acik kalmis bir tarayici "
                  "sureci olabilir (Gorev Yoneticisi'nden kontrol edilebilir).")


class BackgroundTaskManager:
    # ---- spec: createTask() ----
    def create_task(self, name: str, contact: str = "") -> int:
        from . import store

        return store.ig_create_task(name=name, contact=contact)

    # ---- spec: startTask() ----
    def start_task(self, task_id: int) -> tuple[bool, str]:
        from . import store

        row = store.ig_get_task(task_id)
        if not row:
            return False, f"Gorev bulunamadi: {task_id}"
        store.ig_update_task(task_id, desired_state="calistir", started=time.time())
        ok, msg = ensure_worker_running()
        if not ok:
            store.ig_update_task(task_id, last_error=msg)
            return False, msg
        return True, f"Gorev baslatilmak uzere isaretlendi ({msg})"

    # ---- spec: pauseTask() ----
    def pause_task(self, task_id: int) -> tuple[bool, str]:
        from . import store

        if not store.ig_get_task(task_id):
            return False, f"Gorev bulunamadi: {task_id}"
        store.ig_update_task(task_id, desired_state="duraklat")
        return True, "Gorev duraklatilmak uzere isaretlendi (worker bir sonraki dongude uygular)."

    # ---- spec: resumeTask() ----
    def resume_task(self, task_id: int) -> tuple[bool, str]:
        return self.start_task(task_id)

    # ---- spec: stopTask() ----
    def stop_task(self, task_id: int) -> tuple[bool, str]:
        from . import store

        if not store.ig_get_task(task_id):
            return False, f"Gorev bulunamadi: {task_id}"
        store.ig_update_task(task_id, desired_state="durdur", stopped=time.time())
        return True, "Gorev durdurulmak uzere isaretlendi."

    # ---- spec: deleteTask() ----
    def delete_task(self, task_id: int) -> tuple[bool, str]:
        from . import store

        if not store.ig_get_task(task_id):
            return False, f"Gorev bulunamadi: {task_id}"
        store.ig_update_task(task_id, desired_state="durdur", stopped=time.time())
        store.ig_delete_task(task_id)
        return True, "Gorev silindi."

    # ---- spec: restoreTasks() ----
    def restore_tasks(self) -> tuple[bool, str]:
        """SARI yeniden acilinca cagirilir: daha once 'calistir' durumunda birakilmis gorev varsa
        worker surecini (yoksa) yeniden baslatir ki onlari devam ettirsin."""
        from . import store

        rows = store.ig_list_tasks()
        active = [r for r in rows if r.get("desired_state") == "calistir"]
        if not active:
            return True, "Devam ettirilecek aktif Instagram gorevi yok."
        ok, msg = ensure_worker_running()
        return ok, f"{len(active)} gorev geri yuklenecek. {msg}"

    # ---- spec: getTaskStatus() ----
    def get_task_status(self, task_id: int | None = None):
        from . import store

        if task_id is not None:
            return store.ig_get_task(task_id)
        rows = store.ig_list_tasks()
        for r in rows:
            r["worker_alive"] = worker_alive()
        return rows


def poll_and_notify(manager) -> None:
    """scheduler.tick() tarafindan cagirilir: worker surecinin biriktirdigi YENI Instagram mesajlarini
    (store.ig_outbox) okuyup ana SARI surecinin SESLI canli bildirimine cevirir (screen_follow.poll ile
    AYNI desen — iki ayri surec arasindaki tek baglanti paylasilan SQLite'tir)."""
    from . import store

    for row in store.ig_outbox_pending():
        try:
            manager._notify_live(f"[INSTAGRAM YENI MESAJ] {row.get('contact') or 'bilinmeyen kisi'}: {row.get('text', '')[:300]}")
        except Exception:
            pass
        try:
            store.ig_outbox_mark_consumed(row["id"])
        except Exception:
            pass


def _fmt_rows(rows: list[dict]) -> str:
    if not rows:
        return "Instagram izleme gorevi yok."
    lines = []
    for r in rows:
        lines.append(f"[{r['id']}] {r['name']} — kisi: {r.get('contact') or '(ayarlanmadi)'} — "
                     f"durum: {r.get('status') or 'OLUSTURULDU'} — istenen: {r.get('desired_state')}"
                     + (f" — SON HATA: {r['last_error']}" if r.get("last_error") else ""))
    return "\n".join(lines)


def run(ctx, kind: str, a: dict) -> str:
    """SARI toolset'inin cagirdigi tek giris noktasi. Gorev baslatma/silme, kullanicinin kisisel
    Instagram oturumuna erisen arka plan islemi baslattigi/sildigi icin ONAY ister (safety.gate)."""
    from . import safety

    m = BackgroundTaskManager()
    k = (kind or "").strip().lower()

    if k == "olustur":
        name = str(a.get("name", "") or "Instagram izleme").strip()
        contact = str(a.get("contact", "") or "").strip()
        tid = m.create_task(name, contact)
        return f"Gorev olusturuldu (id={tid}): {name}" + (f" — kisi: {contact}" if contact else " — kisi henuz belirtilmedi.")

    if k == "baslat":
        tid = a.get("id")
        if tid is None:
            return "Gecerli bir gorev id'si gerekiyor (once kind=liste ile ogren)."
        row = m.get_task_status(int(tid))
        if not row:
            return f"Gorev bulunamadi: {tid}"
        safety.gate(ctx.task_id if ctx else None, "instagram_watch",
                    {"kind": "baslat", "id": tid, "contact": row.get("contact")},
                    safety.Risk(safety.CONFIRM, "Instagram hesabina erisen arka plan izleme baslatiliyor"),
                    f"'{row.get('name')}' gorevi Instagram'i ({row.get('contact') or 'henuz kisi belirtilmedi'}) "
                    "arka planda, kalici oturumla izlemeye baslayacak. Devam edilsin mi?")
        ok, msg = m.start_task(int(tid))
        return msg

    if k in ("duraklat", "pause"):
        tid = a.get("id")
        if tid is None:
            return "Gecerli bir gorev id'si gerekiyor."
        ok, msg = m.pause_task(int(tid))
        return msg

    if k in ("devam", "resume"):
        tid = a.get("id")
        if tid is None:
            return "Gecerli bir gorev id'si gerekiyor."
        ok, msg = m.resume_task(int(tid))
        return msg

    if k == "durdur":
        tid = a.get("id")
        if tid is None:
            return "Gecerli bir gorev id'si gerekiyor."
        ok, msg = m.stop_task(int(tid))
        return msg

    if k == "sil":
        tid = a.get("id")
        if tid is None:
            return "Gecerli bir gorev id'si gerekiyor."
        row = m.get_task_status(int(tid))
        if not row:
            return f"Gorev bulunamadi: {tid}"
        safety.gate(ctx.task_id if ctx else None, "instagram_watch", {"kind": "sil", "id": tid},
                    safety.Risk(safety.CONFIRM, "izleme gorevi kalici siliniyor"),
                    f"'{row.get('name')}' gorevi SILINECEK. Devam edilsin mi?")
        ok, msg = m.delete_task(int(tid))
        return msg

    if k in ("liste", "durum"):
        tid = a.get("id")
        if tid is not None:
            row = m.get_task_status(int(tid))
            return _fmt_rows([row]) if row else f"Gorev bulunamadi: {tid}"
        return _fmt_rows(m.get_task_status())

    if k == "worker_durdur":
        ok, msg = stop_worker_process()
        return msg

    return "Gecersiz tur. Kullanilabilir: olustur (name, contact), baslat (id), duraklat (id), devam (id), durdur (id), sil (id), liste, durum (id), worker_durdur."
