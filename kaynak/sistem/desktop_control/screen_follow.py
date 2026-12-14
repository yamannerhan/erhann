"""Gercek zamanli ekran/pencere takibi.

"Claude'u takip et", "Steam indirmesini takip et" gibi istekler icin: adi
verilen bir pencereyi bulur, SQLite'a kalici bir takip kaydi acar ve
zamanlayicinin (scheduler) her tikinde (1sn) deger kontrol edilir — ama
GERCEK bir goruntu/metin analizi (Gemini vision) yalnizca her kontrol
araligindan (varsayilan 20sn) sonra yapilir, boylece gereksiz API cagrisi
yapilmaz.

En onemli kural (kullanicinin kendi talimati): SARI bir isi "takip ediyorum"
deyip GERCEKTE takip etmeden beklemesin; ekran okunamiyorsa bunu ACIKCA
soylesin, islem bitmediyse "tamamlandi" DEMESIN. Bu yuzden:
  - Pencere bulunamazsa KONTROL_EDILEMIYOR durumuna gecilir (asla TAMAMLANDI degil).
  - "TAKILDI" durumuna SADECE uzun bir sessizlik (degisiklik yok) + pencere hala
    acikken gecilir; tek bir kontrolde degil, ardisik kontrollerde dogrulanir.
  - Vision cagrisi basarisiz olursa durum degismez, hata GORUNUR sekilde loglanir.
"""
from __future__ import annotations

import sys
import time

IS_WIN = sys.platform == "win32"

CHECK_INTERVAL = 20.0   # iki vision kontrolu arasi minimum sure (sn)
STUCK_AFTER = 90.0      # bu kadar sure degisiklik olmazsa TAKILDI sayilir (ardisik kontrol sonrasi)

STATES = ("CALISIYOR", "YANIT_BEKLIYOR", "ISLEM_DEVAM_EDIYOR", "TAMAMLANDI",
          "HATA_OLUSTU", "TAKILDI", "KONTROL_EDILEMIYOR")

# Aktif takiplerin bellek ici durumu: {follow_id: {"next_check": float, "stuck_strikes": int}}
_runtime: dict[int, dict] = {}


def _find_window(hint: str) -> dict | None:
    if not IS_WIN:
        return None
    try:
        from . import gui
        hl = (hint or "").strip().lower()
        if not hl:
            return None
        for w in gui.list_windows(80):
            if hl in w.get("title", "").lower() or hl in w.get("process", "").lower():
                return w
    except Exception:
        return None
    return None


def start(ctx, hint: str, task_name: str = "") -> str:
    from . import store

    hint = (hint or "").strip()
    if not hint:
        return "Hata: hangi pencereyi/uygulamayi takip edecegimi soylemedin."
    if not IS_WIN:
        return "Ekran takibi yalnizca Windows'ta calisir."
    win = _find_window(hint)
    if not win:
        return f"'{hint}' adinda acik bir pencere bulamadim; takip baslatilamadi. Pencerenin acik oldugundan emin ol."
    fid = store.start_follow(hint, task_name or win.get("title", hint))
    _runtime[fid] = {"next_check": time.time(), "stuck_strikes": 0}
    return f"'{win.get('title', hint)}' penceresi bulundu. Takip basladi (id {fid})."


def stop(fid_or_hint) -> str:
    from . import store

    fid = None
    try:
        fid = int(fid_or_hint)
    except (TypeError, ValueError):
        for row in store.list_follows(active_only=True, limit=50):
            if str(fid_or_hint or "").strip().lower() in (row.get("hint") or "").lower():
                fid = row["id"]
                break
    if fid is None:
        return "Takip bulunamadi (id veya pencere adi gecersiz)."
    store.stop_follow(fid)
    _runtime.pop(fid, None)
    return f"Takip durduruldu (id {fid})."


def list_active() -> list[dict]:
    from . import store

    return store.list_follows(active_only=True, limit=30)


def status_text(fid: int) -> str:
    from . import store

    row = store.get_follow(fid)
    if not row:
        return "Böyle bir takip kaydi yok."
    return f"[{row['status']}] {row.get('task_name') or row.get('hint')} — {row.get('last_line') or '(henuz icerik okunmadi)'}"


_STATUS_MSG = {
    "TAMAMLANDI": "{name} isini tamamladi. Son durum kontrol edildi: {line}",
    "HATA_OLUSTU": "{name} sirasinda bir hata tespit edildi: {line}",
    "TAKILDI": "{name} uzun suredir yanit vermiyor gibi gorunuyor (ekranda degisiklik yok). Kontrol etmek isteyebilirsin.",
}


def _classify(manager, win: dict, prev_line: str) -> tuple[str, str] | None:
    """Gercek bir Gemini vision cagrisiyla pencerenin durumunu siniflandirir.
    Donus: (durum, ozet) veya basarisizsa None (durum DEGISTIRILMEZ, sessizce 'tamamlandi' denmez)."""
    try:
        from . import gui
        img = gui.screenshot_jpeg(mark_last_point=False, quality=55)
    except Exception:
        return None
    prompt = (
        f"EKRANDA '{win.get('title','')}' basligindaki ({win.get('process','')}) pencereye bak. "
        "Bu uygulamanin su anki durumunu belirle. SADECE JSON don: "
        '{"durum": "CALISIYOR|YANIT_BEKLIYOR|ISLEM_DEVAM_EDIYOR|TAMAMLANDI|HATA_OLUSTU|KONTROL_EDILEMIYOR", '
        '"ozet": "gorulen son satir/durumun kisa Turkce ozeti (en fazla 140 karakter)"}. '
        "Belirsizse KONTROL_EDILEMIYOR de, asla tahminle TAMAMLANDI deme."
    )
    try:
        raw = manager._vision_ask(prompt, [img])
    except Exception:
        return None
    try:
        from . import vision
        d = vision.parse_json(raw) or {}
    except Exception:
        d = {}
    durum = str(d.get("durum", "")).strip().upper()
    ozet = str(d.get("ozet", "")).strip()[:200]
    if durum not in STATES:
        return None
    return durum, ozet


def poll(manager) -> None:
    """Scheduler'in her tikinde cagrilir; yalnizca zamani gelen takipleri GERCEKTEN kontrol eder."""
    from . import store

    if not IS_WIN:
        return
    now = time.time()
    for row in store.list_follows(active_only=True, limit=30):
        fid = row["id"]
        rt = _runtime.setdefault(fid, {"next_check": now, "stuck_strikes": 0})
        if now < rt["next_check"]:
            continue
        rt["next_check"] = now + CHECK_INTERVAL
        win = _find_window(row["hint"])
        if not win:
            if row["status"] != "KONTROL_EDILEMIYOR":
                store.update_follow(fid, status="KONTROL_EDILEMIYOR", last_check=now,
                                     error="Pencere artik bulunamiyor (kapatilmis olabilir).")
            continue
        result = _classify(manager, win, row.get("last_line") or "")
        if result is None:
            store.update_follow(fid, last_check=now, error="Son kontrolde ekran okunamadi.")
            continue
        durum, ozet = result
        changed = ozet and ozet != (row.get("last_line") or "")
        prev_status = row["status"]
        if durum in ("CALISIYOR", "YANIT_BEKLIYOR", "ISLEM_DEVAM_EDIYOR"):
            if changed:
                rt["stuck_strikes"] = 0
                store.update_follow(fid, status=durum, last_line=ozet, last_change=now, last_check=now, error="")
            else:
                rt["stuck_strikes"] += 1
                stuck_for = now - (row.get("last_change") or now)
                if rt["stuck_strikes"] >= 2 and stuck_for >= STUCK_AFTER:
                    store.update_follow(fid, status="TAKILDI", last_check=now)
                    if prev_status != "TAKILDI":
                        name = row.get("task_name") or row.get("hint")
                        manager._notify_live(_STATUS_MSG["TAKILDI"].format(name=name))
                else:
                    store.update_follow(fid, status=durum, last_check=now)
            continue
        # TAMAMLANDI / HATA_OLUSTU / KONTROL_EDILEMIYOR — tek sinyalle de kabul edilir
        store.update_follow(fid, status=durum, last_line=ozet or row.get("last_line") or "",
                             last_check=now, completed=now if durum in ("TAMAMLANDI", "HATA_OLUSTU") else None)
        if durum in ("TAMAMLANDI", "HATA_OLUSTU") and prev_status != durum:
            name = row.get("task_name") or row.get("hint")
            msg = _STATUS_MSG[durum].format(name=name, line=ozet or "(detay yok)")
            manager._notify_live(msg)
        if durum in ("TAMAMLANDI", "HATA_OLUSTU"):
            store.stop_follow(fid)
            _runtime.pop(fid, None)


def run(ctx, kind: str, a: dict) -> str:
    k = (kind or "").strip().lower()
    if k in ("basla", "takip_et", "izle"):
        return start(ctx, str(a.get("hint", "") or ""), str(a.get("task_name", "") or ""))
    if k in ("durdur", "birak"):
        return stop(a.get("id") or a.get("hint") or "")
    if k == "liste":
        items = list_active()
        if not items:
            return "Su an takip edilen bir uygulama yok."
        return "\n".join(f"[{r['status']}] {r.get('task_name') or r['hint']} (id {r['id']})" for r in items)
    if k == "durum":
        try:
            fid = int(a.get("id"))
        except (TypeError, ValueError):
            return "Hata: gecerli bir takip id'si gerekli (once kind=liste ile bak)."
        return status_text(fid)
    return "Gecersiz tur. Kullanilabilir: basla (hint, task_name), durdur (id), liste, durum (id)."
