"""Zamanlanmis isler: "15:30'da gruba mesaj at", "her 30 saniyede maili kontrol et", "yarin 09:00'da hatirlat".

Is turleri:
  task       → belirtilen anda SARI'ye bilgisayar gorevi verir (ornek: WhatsApp Web'den su gruba su mesaji yaz)
  notify     → belirtilen anda sesli/yazili hatirlatir
  mail_watch → her N saniyede Gmail'e bakar, yeni (eslesen) e-posta gelirse haber verir
Isler diske kaydedilir; SARI kapanip acilinca devam eder. SARI kapaliyken isler CALISMAZ (acilinca gecmis isler atlanir, kullaniciya bildirilir).
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta

MIN_WATCH_SECONDS = 15      # Gmail IMAP'i yormamak icin alt sinir (yanlis/gec algilama olmasin diye dusuk tutuldu)
MAX_JOBS = 40
_lock = threading.RLock()


def _file():
    from app_paths import data_path

    return data_path("config", "sari_zamanli.json")


def _load() -> list[dict]:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except Exception:
        return []


def _save(jobs: list[dict]) -> None:
    _file().write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")


def parse_when(text: str, now: datetime | None = None) -> float | None:
    """'15:30' (gecmisse yarin), '2026-12-14 09:00', '14.12.2026 09:00' → epoch. Anlasilmazsa None."""
    now = now or datetime.now()
    t = (text or "").strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", t)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if h > 23 or mi > 59:
            return None
        dt = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if dt <= now:
            dt += timedelta(days=1)
        return dt.timestamp()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%d.%m.%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(t, fmt).timestamp()
        except ValueError:
            pass
    return None


def add(kind: str, *, goal: str = "", text: str = "", at: str = "", in_minutes: float = 0, every_seconds: float = 0,
        daily: bool = False, query: str = "") -> str:
    kind = (kind or "").strip()
    if kind not in ("task", "notify", "mail_watch"):
        return ("Hata: kind task | notify | mail_watch olmali. (indirim_watch isi ayrica kendi araciyla, "
                "discount_tracker.add() tarafindan OTOMATIK olusturulur, elle eklenmez.)")
    job = {"id": f"j{int(time.time() * 1000) % 10**9}", "kind": kind, "goal": goal.strip(), "text": text.strip(),
           "query": query.strip(), "daily": bool(daily), "created": time.time()}
    if kind == "task" and not job["goal"]:
        return "Hata: task icin 'goal' (yapilacak is) gerekli."
    if kind == "notify" and not (job["text"] or job["goal"]):
        return "Hata: notify icin 'text' gerekli."
    if kind == "mail_watch":
        from . import mail_tools

        if not mail_tools.configured():
            return "Hata: Gmail bagli degil; once Ayarlar > Gmail'den bagla."
        every = max(MIN_WATCH_SECONDS, float(every_seconds or 60))
        job.update(every=every, next=time.time() + 2, seen=[])
        desc = f"her {int(every)} sn'de Gmail kontrol" + (f" ('{query}')" if query else "")
    else:
        if every_seconds:
            job["every"] = max(10.0, float(every_seconds))
            job["next"] = time.time() + job["every"]
            desc = f"her {int(job['every'])} sn'de bir"
        else:
            when = parse_when(at) if at else (time.time() + float(in_minutes) * 60 if in_minutes else None)
            if when is None:
                return "Hata: zaman anlasilamadi. 'at' = 'HH:MM' veya 'YYYY-MM-DD HH:MM', ya da 'in_minutes' ver."
            if when < time.time() - 5:
                return "Hata: bu zaman gecmis."
            job["next"] = when
            desc = "saat " + datetime.fromtimestamp(when).strftime("%d.%m %H:%M") + (" (her gun)" if daily else "")
    with _lock:
        jobs = _load()
        if len(jobs) >= MAX_JOBS:
            return f"Hata: en fazla {MAX_JOBS} zamanli is olabilir; once biri silinsin."
        jobs.append(job)
        _save(jobs)
    return f"Zamanli is eklendi [{job['id']}] {kind}: {desc} — {(job['goal'] or job['text'])[:80]}. SARI acik oldugu surece calisir."


def listing() -> str:
    jobs = _load()
    if not jobs:
        return "Zamanli is yok."
    out = []
    for j in jobs:
        nxt = datetime.fromtimestamp(j.get("next", 0)).strftime("%d.%m %H:%M:%S")
        ev = f" her {int(j['every'])} sn" if j.get("every") else (" her gun" if j.get("daily") else "")
        out.append(f"[{j['id']}] {j['kind']}{ev} | siradaki: {nxt} | {(j.get('goal') or j.get('text') or j.get('query') or '')[:70]}")
    return "\n".join(out)


def remove(job_id: str) -> str:
    with _lock:
        jobs = _load()
        keep = [j for j in jobs if j["id"] != job_id and job_id != "hepsi"]
        if len(keep) == len(jobs):
            return "Bu numarada zamanli is yok."
        _save(keep)
    return f"{len(jobs) - len(keep)} zamanli is silindi."


def run(kind: str, a: dict) -> str:
    kind = (kind or "").lower()
    if kind == "add":
        return add(str(a.get("job_kind", "")), goal=str(a.get("goal", "")), text=str(a.get("text", "")), at=str(a.get("at", "")),
                   in_minutes=float(a.get("in_minutes") or 0), every_seconds=float(a.get("every_seconds") or 0),
                   daily=bool(a.get("daily")), query=str(a.get("query", "")))
    if kind == "list":
        return listing()
    if kind == "remove":
        return remove(str(a.get("id", "")))
    return "Gecerli kind: add, list, remove."


class Scheduler:
    def __init__(self, manager):
        self.m = manager
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._skip_missed()
        threading.Thread(target=self._loop, daemon=True, name="sari-scheduler").start()

    def _skip_missed(self) -> None:
        with _lock:
            jobs, now, missed = _load(), time.time(), []
            keep = []
            for j in jobs:
                if j.get("every") or j.get("daily") or j.get("next", 0) >= now - 30:
                    keep.append(j)
                else:
                    missed.append(j)
            if missed:
                _save(keep)
        if missed:
            threading.Timer(8.0, lambda: self.m._log("Kapalıyken zamanı geçen işler atlandı: " + "; ".join(
                (j.get("goal") or j.get("text") or "")[:40] for j in missed))).start()

    def _loop(self) -> None:
        while True:
            time.sleep(1.0)
            try:
                self.tick()
            except Exception as e:  # noqa: BLE001
                print(f"[SARI:SCHED] {type(e).__name__}: {e}")

    def tick(self, now: float | None = None) -> None:
        now = now or time.time()
        try:
            from . import task_center

            task_center.poll_and_notify(self.m)
        except Exception as e:  # noqa: BLE001
            print(f"[SARI:SCHED] gorev merkezi: {type(e).__name__}: {e}")
        try:
            from . import screen_follow

            screen_follow.poll(self.m)
        except Exception as e:  # noqa: BLE001
            print(f"[SARI:SCHED] ekran takibi: {type(e).__name__}: {e}")
        try:
            from . import ig_tasks

            ig_tasks.poll_and_notify(self.m)
        except Exception as e:  # noqa: BLE001
            print(f"[SARI:SCHED] instagram izleme: {type(e).__name__}: {e}")
        with _lock:
            jobs = _load()
            due = [j for j in jobs if j.get("next", 0) <= now]
            if not due:
                return
            for j in due:
                if j.get("every"):
                    j["next"] = now + j["every"]
                elif j.get("daily"):
                    j["next"] = j["next"] + 86400
                else:
                    jobs.remove(j)
            _save(jobs)
        for j in due:
            threading.Thread(target=self._fire, args=(j,), daemon=True).start()

    def _fire(self, j: dict) -> None:
        k = j["kind"]
        if k == "task":
            r = self.m.start_task(j["goal"])
            self.m._log(f"Zamanlı görev: {j['goal'][:80]} → {r[:80]}")
        elif k == "notify":
            txt = j.get("text") or j.get("goal")
            self.m._log("Hatırlatma: " + txt)
            self.m._notify_live(f"[ZAMANLI HATIRLATMA] Kullaniciya simdi sesli soyle: {txt}")
        elif k == "mail_watch":
            self._watch(j)
        elif k == "indirim_watch":
            self._watch_indirim(j)

    def _watch(self, j: dict) -> None:
        from . import mail_tools

        try:
            uids = mail_tools.count_new(j.get("query", ""))
        except Exception as e:  # noqa: BLE001
            print(f"[SARI:SCHED] mail izleme: {type(e).__name__}")
            return
        with _lock:
            jobs = _load()
            rec = next((x for x in jobs if x["id"] == j["id"]), None)
            if rec is None:
                return
            first = not rec.get("primed")
            seen = set(rec.get("seen", []))
            new = [u for u in uids if u not in seen]
            rec["seen"] = uids[-200:]
            rec["primed"] = True
            _save(jobs)
        if first or not new:
            return      # ilk bakista eski okunmamislar haber verilmez
        try:
            head = mail_tools.list_mail("inbox", j.get("query", ""), min(len(new), 3), True)
        except Exception:
            head = f"{len(new)} yeni e-posta"
        self.m._log(f"Yeni e-posta ({len(new)}): " + head.replace("\n", " | ")[:300])
        self.m._notify_live(f"[YENI E-POSTA] {len(new)} yeni e-posta geldi"
                            + (f" (izleme: {j['query']})" if j.get("query") else "") + ":\n" + head[:600]
                            + "\nKullaniciya kisaca ve sesli haber ver (kimden, konu).")

    def _watch_indirim(self, j: dict) -> None:
        """~30 dk'da bir: tum takip edilen urunleri tarar, yeni indirim bulunursa SESLI haber verir.
        Takip edilen urun yoksa bu is kendini sessizce siler (gereksiz yere taramaya devam etmesin)."""
        from . import discount_tracker

        if not discount_tracker._load():
            with _lock:
                jobs = _load()
                keep = [x for x in jobs if x["id"] != j["id"]]
                if len(keep) != len(jobs):
                    _save(keep)
            return
        try:
            ozet, hits = discount_tracker.check_all()
        except Exception as e:  # noqa: BLE001
            print(f"[SARI:SCHED] indirim taramasi: {type(e).__name__}: {e}")
            return
        if not hits:
            return      # yeni indirim yok: sessizce gec, kullaniciyi her 30 dk'da bosuna rahatsiz etme
        self.m._log("Indirim bulundu: " + ozet.replace("\n", " | ")[:300])
        self.m._notify_live("[INDIRIM BULUNDU] Arka plan taramasi su indirimleri buldu:\n" + ozet[:900]
                            + "\nKullaniciya SESLI, kisaca haber ver (hangi urun, en ucuzu hangi "
                              "magazada ne kadar); tam liste sohbette.")
