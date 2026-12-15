"""SARI arayuz API'si: her fonksiyon (ui, veri) -> dict. Sahte basari mesaji uretmez."""

from __future__ import annotations

import base64
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import sysinfo

IS_WIN = sys.platform == "win32"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
VOICES = ["Charon", "Puck", "Kore", "Aoede", "Fenrir", "Zephyr", "Leda", "Orus"]
CRITICAL_PROCS = {"system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
                  "lsass.exe", "dwm.exe", "fontdrvhost.exe", "memory compression"}


def _err(msg: str) -> dict:
    return {"ok": False, "error": msg}


def _when(ts) -> str:
    try:
        return time.strftime("%d.%m %H:%M", time.localtime(float(ts)))
    except Exception:
        return ""


def _controller(ui):
    return getattr(ui, "controller", None)


# ── Metin / durdurma ───────────────────────────────────────────────────────
def text(ui, d):
    t = str(d.get("text", "")).strip()
    if not t:
        return _err("Boş komut.")
    if ui.paused:
        ui.write_log("SYS: SARI duraklatılmış durumda. Devam etmek için duraklatmayı kapat.")
        return {"ok": True}
    if t.lower() in ("sus", "dur", "stop", "sessiz", "kes", "iptal"):
        ui.write_log(f"Siz: {t}")
        if ui.on_stop_command:
            threading.Thread(target=ui.on_stop_command, daemon=True).start()
        return {"ok": True}
    if not ui.on_text_command:
        ui.write_log(f"Siz: {t}")
        ui.write_log("ERR: SARI henüz hazır değil (sesli bağlantı kuruluyor).")
        return {"ok": False, "error": "SARI henüz hazır değil."}
    ui.mark_user_activity(True)
    threading.Thread(target=ui.on_text_command, args=(t,), daemon=True).start()
    return {"ok": True}


def stop(ui, d):
    try:
        from desktop_control import safety

        safety.request_stop()
    except Exception:
        pass
    if ui.on_stop_command:
        threading.Thread(target=ui.on_stop_command, daemon=True).start()
    ui.write_log("SYS: ⏹ Acil durdurma: çalışan görev ve ses kesiliyor.")
    return {"ok": True, "message": "Acil durdurma gönderildi."}


def stop_audio(ui, d):
    if ui.on_stop_command:
        threading.Thread(target=ui.on_stop_command, daemon=True).start()
        return {"ok": True, "message": "Konuşma kesildi."}
    return _err("Sesli oturum henüz hazır değil.")


def pause(ui, d):
    ui.toggle_pause()
    return {"ok": True, "message": "Duraklatıldı." if ui.paused else "Devam ediyor."}


# ── Ayarlar ────────────────────────────────────────────────────────────────
def setting(ui, d):
    from desktop_control import power_tools, settings

    key, val = d.get("key"), d.get("value")
    msg = ""
    if key == "voice_mode":
        ui.set_muted(not bool(val))
        msg = "Mikrofon açık." if val else "Mikrofon kapalı."
        settings.set_value("voice_mode", bool(val))
    elif key in ("full_control", "keyboard", "mouse", "reuse_tab", "auto_approve_all", "auto_location", "perms_asked", "own_browser", "onboarded", "perf_mode"):
        settings.set_value(key, bool(val))
    elif key == "theme":
        from . import customize

        tid = customize.parse_theme(str(val or "altin")) or "altin"
        settings.set_value("theme", "" if tid == "altin" else tid)
        settings.set_value("accent", "")
        msg = "Tema: " + customize.THEME_NAMES[tid]
    elif key == "hidden_ui":
        from . import customize

        lst = [x for x in (val if isinstance(val, list) else []) if x in customize.HIDEABLE_IDS]
        settings.set_value("hidden_ui", lst)
    elif key == "browser_choice":
        v = str(val or "chrome").strip().lower()
        if v not in ("chrome", "edge"):
            v = "chrome"
        settings.set_value("browser_choice", v)
        msg = f"SARI'nin kendi tarayicisi artik {'Chrome' if v == 'chrome' else 'Edge'} ile acilmaya calisacak (Windows'un varsayilan tarayicisi DEGISMEDI)."
    elif key == "ui_simple_mode":
        settings.set_value("ui_simple_mode", bool(val))
        msg = "Sade mod açık." if val else "Sade mod kapalı."
    elif key == "ai_provider_mode":
        from desktop_control import ai_status

        ok, msg = ai_status.switch(val)
        ui.write_log(("SYS: " if ok else "ERR: ") + msg)
        if not ok:
            ui.push_settings()
            return {"ok": False, "error": msg, "settings": ui.settings_payload()}
    elif key == "cursor_badge":
        settings.set_value(key, bool(val))
        getattr(ui, "set_badge_enabled", lambda *_: None)(bool(val))
    elif key == "hidden_mode":
        c = _controller(ui)
        if bool(val):
            msg = "Gizli moda geçiliyor; geri getirmek için Ctrl+Alt+F11."
            threading.Timer(0.8, lambda: (c.set_hidden(True) if c else (power_tools.hide_windows(), settings.set_value("hidden_mode", True)))).start()
        else:
            if c:
                c.set_hidden(False)
            else:
                power_tools.show_windows()
            settings.set_value("hidden_mode", False)
    elif key == "autostart":
        msg = power_tools.set_autostart(bool(val))
        if "baslayacak" in msg or "başlayacak" in msg or "kapatildi" in msg:
            settings.set_value("autostart", bool(val))
        else:
            ui.push_settings()
            return {"ok": False, "error": msg, "settings": ui.settings_payload()}
    else:
        return _err("Bilinmeyen ayar.")
    ui.push_settings()
    return {"ok": True, "settings": ui.settings_payload(), "message": msg, "muted": ui.muted}


def check_gemini_key(key: str):
    """Anahtari Google'a sorar: True = gecerli, False = reddedildi, None = dogrulanamadi (ag yok vb.)."""
    import urllib.error
    import urllib.request

    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return False if e.code in (400, 401, 403) else None
    except Exception:
        return None


_EXTRA_KEYS = {"tavily": "tavily_api_key", "brave": "brave_api_key", "serpapi": "serpapi_api_key", "firecrawl": "firecrawl_api_key"}


def apikey(ui, d):
    name = str(d.get("name", "") or "gemini").strip().lower()
    k = str(d.get("key", "")).strip()
    if name != "gemini":
        field = _EXTRA_KEYS.get(name)
        if not field:
            return _err("Bilinmeyen anahtar türü.")
        from app_config import save_app_config

        if not k:
            save_app_config({field: ""})
            return {"ok": True, "message": "Anahtar silindi."}
        if len(k) < 10 or " " in k:
            return _err("Anahtar geçersiz görünüyor.")
        save_app_config({field: k})
        return {"ok": True, "message": "Kaydedildi — arka plan fiyat araştırmasında kullanılacak."}
    if len(k) < 20 or " " in k:
        return _err("Anahtar geçersiz görünüyor (en az 20 karakter, boşluksuz).")
    ok = check_gemini_key(k)
    if ok is False:
        return _err("Bu anahtar Google tarafından reddedildi. aistudio.google.com/apikey adresinden yeniden kopyala.")
    from app_config import save_app_config

    save_app_config({"gemini_api_key": k})
    ui.api_key_ready = True
    return {"ok": True, "message": "Anahtar doğrulandı ve kaydedildi. Bağlanılıyor..." if ok else "Anahtar kaydedildi (internet yok, doğrulanamadı). Bağlanılıyor..."}


def _voice_payload():
    import voices

    return {"chips": voices.listing(), "chip": voices.chip_id_from_config()}


def voice(ui, d):
    """Cip tak: secilen ses ANINDA gecerli olur (oturum yeni sesle yeniden kurulur)."""
    import voices

    ref = str(d.get("chip") or d.get("voice") or "")
    try:
        chip = voices.select(ref)
    except ValueError as e:
        return _err(str(e))
    cb = getattr(ui, "on_voice_change", None)
    live = False
    if cb:
        try:
            cb(True)
            live = True
        except Exception:
            live = False
    nm = voices.display_name(chip)
    msg = f"“{nm}” çipi takıldı — ses hemen değişiyor." if live else f"“{nm}” çipi seçildi (bağlantı kurulunca geçerli)."
    try:
        ui.write_log(f"SYS: Ses çipi: {nm}")
    except Exception:
        pass
    return {"ok": True, "message": msg, **_voice_payload()}


def voice_rename(ui, d):
    import voices

    try:
        nm = voices.rename(str(d.get("chip", "")), str(d.get("name", "")))
    except ValueError as e:
        return _err(str(e))
    return {"ok": True, "message": f"Çip adı “{nm}” oldu.", **_voice_payload()}


def permissions(ui, d):
    from . import geoloc

    return {"ok": True, "items": geoloc.permission_status()}


def permission_request(ui, d):
    """İzin iste: konum için Windows'tan gerçekten sorar (konum okuma denemesi) ve ilgili Gizlilik sayfasını açar."""
    import threading

    from . import geoloc

    kind = str(d.get("kind", ""))
    kinds = list(geoloc.PERMS) if kind in ("all", "") else [kind]
    opened = []
    for k in kinds:
        st = {i["id"]: i["state"] for i in geoloc.permission_status()}.get(k)
        if st == "acik" and k != "location":
            continue
        if k == "location":
            def _loc():
                c = geoloc.coords(0)
                if c:
                    ui.refresh_weather()
            threading.Thread(target=_loc, daemon=True).start()
            if st != "acik":
                geoloc.open_permission(k)
                opened.append(geoloc.PERMS[k][0])
            continue
        if geoloc.open_permission(k):
            opened.append(geoloc.PERMS[k][0])
    if kinds == ["location"] and opened:
        msg = ("Konum sayfası açıldı. Şunları AÇ yap: 1) “Konum hizmetleri”, 2) “Uygulamaların konumuna erişmesine izin ver”, "
               "3) “Masaüstü uygulamalarının konumuna erişmesine izin ver”. Sonra hava durumu otomatik yenilenir. Bu izni yalnızca sen verebilirsin.")
    else:
        msg = ("Windows ayar sayfası açıldı: " + ", ".join(opened) + ". Açılan sayfada izni AÇ. "
               "Windows izni yalnızca sen verebilirsin.") if opened else "İstenen izinler zaten açık görünüyor."
    return {"ok": True, "message": msg, "items": geoloc.permission_status()}


def sysdetail(ui, d):
    """Ayrintili donanim bilgisi (anakart, RAM markasi/modeli, GPU, disk, monitor...)."""
    from . import sysinfo

    det = sysinfo.detail(bool(d.get("force")))
    if not det:
        return _err("Donanım bilgisi okunamadı (yalnızca Windows'ta çalışır).")
    return {"ok": True, "sections": [{"title": t, "rows": [[a, b] for a, b in r]} for t, r in sysinfo.detail_lines(det)]}


def attach_image(ui, d):
    """Sohbete eklenen gorseli kaydeder; SARI o gorselin aynisini yapmak icin yolunu kullanir."""
    import base64
    import re
    import time as _t

    from desktop_control.context import default_workspace

    raw = str(d.get("data", ""))
    m = re.match(r"data:image/(png|jpeg|jpg|webp|gif);base64,(.+)$", raw, re.S)
    if not m:
        return _err("Geçerli bir görsel değil (png/jpg/webp/gif).")
    b = base64.b64decode(m.group(2))
    if len(b) > 12 * 1024 * 1024:
        return _err("Görsel 12 MB'dan büyük.")
    folder = default_workspace() / "_gorseller"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"gorsel_{int(_t.time())}.{ 'jpg' if m.group(1) == 'jpeg' else m.group(1)}"
    f.write_bytes(b)
    try:
        ui.show_image(str(f), "Yüklediğin görsel", who="u")
    except Exception:
        pass
    return {"ok": True, "path": str(f)}


def attach_doc(ui, d):
    """Sohbete eklenen (resim olmayan) bir belgeyi kullanicinin KENDI baloncugunda dosya karti olarak gosterir
    (icerigin TAMAMI ayrica normal 'text' komutuyla modele gonderilir; bu sadece GORSEL onizlemedir)."""
    import re
    import time as _t

    from desktop_control.context import default_workspace

    name = str(d.get("name", "") or "dosya")[:120]
    text = str(d.get("text", ""))
    if len(text.encode("utf-8", "ignore")) > 200 * 1024:
        return _err("Dosya 200 KB'dan büyük.")
    folder = default_workspace() / "_belgeler"
    folder.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w.\-]+", "_", name)[:80] or "dosya.txt"
    f = folder / f"{int(_t.time())}_{safe}"
    try:
        f.write_text(text, encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        return _err(f"Dosya kaydedilemedi: {e}")
    try:
        ui.show_file(str(f), f"Yüklediğin dosya: {name}", who="u")
    except Exception:
        pass
    return {"ok": True, "path": str(f)}


def about(ui, d):
    from app_config import load_app_config
    from app_paths import data_dir
    from version import BUILD, VERSION

    k = str(load_app_config().get("gemini_api_key", "") or "")
    admin = False
    try:
        import ctypes

        admin = bool(IS_WIN and ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        pass
    return {"ok": True, "version": f"{VERSION} (yapı {BUILD})", "data_dir": str(data_dir()),
            "key_masked": (k[:4] + "…" + k[-3:]) if len(k) > 10 else "yok", "admin": admin,
            "voices": VOICES, "voice": load_app_config().get("voice", "Charon"), **_voice_payload()}


def elevate(ui, d):
    if not IS_WIN:
        return _err("Yalnızca Windows.")
    import ctypes

    script = os.path.abspath(sys.argv[0])
    params = " ".join(f'"{a}"' for a in [script] + [x for x in sys.argv[1:] if x != "--elevated-restart"] + ["--elevated-restart"])
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, os.path.dirname(script), 1)
    if rc <= 32:
        return _err("Yönetici izni verilmedi veya başlatılamadı.")
    threading.Timer(1.2, ui.quit).start()
    return {"ok": True, "message": "Yönetici olarak yeniden başlatılıyor..."}


def win(ui, d):
    a = d.get("action")
    if a == "close":
        threading.Timer(0.3, ui.quit).start()
        return {"ok": True}
    ui.window_action(a)
    return {"ok": True}


# ── Görevler / geçmiş ─────────────────────────────────────────────────────
def task(ui, d):
    c = _controller(ui)
    goal = str(d.get("goal", "")).strip()
    if not goal:
        return _err("Görev boş.")
    if not c:
        return _err("SARI henüz hazır değil.")
    ui.write_log(f"Siz: {goal}")
    return {"ok": True, "message": c.start_task(goal)}


def status(ui, d):
    c = _controller(ui)
    return {"ok": True, "message": c.status() if c else "SARI henüz hazır değil."}


def history(ui, d):
    from desktop_control import store

    rows = store.recent_tasks(int(d.get("limit") or 30))
    return {"ok": True, "items": [{"goal": r["goal"], "status": r["status"], "summary": r.get("summary") or "",
                                   "steps": r.get("steps") or 0, "when": _when(r["started"])} for r in rows]}


def tasks(ui, d):
    from desktop_control import store, task_center

    c = _controller(ui)
    cur = c._goal if c and c.running else ""
    rows = store.recent_audit(25)
    from desktop_control import updater

    return {"ok": True, "current": cur, "items": [{"tool": r["tool"], "result": r["result"] or "", "ok": r["approved"] != 0 and r["risk"] != "blocked",
                                                   "when": _when(r["ts"])} for r in rows],
            "background": task_center.snapshot(), "update": updater.update_status()}


def windows_list(ui, d):
    from desktop_control import task_center

    ok, rows = task_center.windows_snapshot()
    if not ok:
        return {"ok": False, "error": f"Pencereler listelenemedi: {rows}"}
    return {"ok": True, "items": [{"title": w.get("title", ""), "process": w.get("process", ""),
                                   "minimized": bool(w.get("minimized"))} for w in rows]}


def audit(ui, d):
    from desktop_control import store

    rows = store.recent_audit(int(d.get("limit") or 60))
    return {"ok": True, "items": [{"ts": r["ts"], "tool": r["tool"], "risk": r["risk"], "result": r["result"] or ""} for r in rows]}


def clear_chat(ui, d):
    if hasattr(ui, "clear_chat"):
        ui.clear_chat()
    return {"ok": True, "message": "Sohbet temizlendi."}


# ── Coklu sohbet gecmisi (Build -63) ─────────────────────────────────────────
def sohbet_listele(ui, d):
    if not hasattr(ui, "list_conversations"):
        return _err("Bu arayuz coklu sohbet gecmisini desteklemiyor.")
    return {"ok": True, "items": ui.list_conversations()}


def sohbet_yeni(ui, d):
    if not hasattr(ui, "new_conversation"):
        return _err("Bu arayuz coklu sohbet gecmisini desteklemiyor.")
    cid = ui.new_conversation(str(d.get("title", "") or ""))
    return {"ok": True, "id": cid, "message": "Yeni sohbet acildi."}


def sohbet_sec(ui, d):
    if not hasattr(ui, "switch_conversation"):
        return _err("Bu arayuz coklu sohbet gecmisini desteklemiyor.")
    try:
        cid = int(d.get("id"))
    except (TypeError, ValueError):
        return _err("Gecersiz sohbet id.")
    if not ui.switch_conversation(cid):
        return _err("Sohbet bulunamadi.")
    return {"ok": True, "chat": list(getattr(ui, "_chat", []))}


def sohbet_sil(ui, d):
    if not hasattr(ui, "delete_conversation"):
        return _err("Bu arayuz coklu sohbet gecmisini desteklemiyor.")
    try:
        cid = int(d.get("id"))
    except (TypeError, ValueError):
        return _err("Gecersiz sohbet id.")
    if not ui.delete_conversation(cid):
        return _err("Sohbet bulunamadi.")
    return {"ok": True, "message": "Sohbet silindi.", "chat": list(getattr(ui, "_chat", []))}


def sohbet_yeniden_adlandir(ui, d):
    if not hasattr(ui, "rename_conversation"):
        return _err("Bu arayuz coklu sohbet gecmisini desteklemiyor.")
    try:
        cid = int(d.get("id"))
    except (TypeError, ValueError):
        return _err("Gecersiz sohbet id.")
    title = str(d.get("title", "") or "").strip()
    if not title:
        return _err("Bos ad verilemez.")
    if not ui.rename_conversation(cid, title):
        return _err("Sohbet bulunamadi.")
    return {"ok": True, "message": "Ad guncellendi."}


def clear_history(ui, d):
    from desktop_control import store

    r = store.clear_history(False)
    return {"ok": True, "message": f"Silindi: {r['tasks']} görev, {r['audit']} işlem kaydı."}


def scenarios(ui, d):
    from desktop_control import store

    act = d.get("action")
    if act == "list":
        return {"ok": True, "items": store.list_scenarios()}
    if act == "add":
        n, g = str(d.get("name", "")).strip(), str(d.get("goal", "")).strip()
        if not n or not g:
            return _err("Ad ve görev gerekli.")
        store.add_scenario(n, g)
        return {"ok": True, "message": f"“{n}” kaydedildi."}
    if act == "delete":
        store.delete_scenario(int(d.get("id", 0)))
        return {"ok": True}
    if act == "run":
        sc = next((s for s in store.list_scenarios() if s["id"] == int(d.get("id", 0))), None)
        if not sc:
            return _err("Senaryo bulunamadı.")
        c = _controller(ui)
        if not c:
            return _err("SARI henüz hazır değil.")
        store.mark_scenario_run(sc["id"])
        ui.write_log(f"Siz: [Senaryo: {sc['name']}] {sc['goal']}")
        return {"ok": True, "message": c.start_task(sc["goal"])}
    return _err("Bilinmeyen eylem.")


# ── Uygulamalar ───────────────────────────────────────────────────────────
def apps(ui, d):
    from desktop_control import store

    return {"ok": True, "items": store.list_apps(100)}


# ── GitHub eklentileri (acik kaynak, indirilip onayla calistirilan) ───────
def ext_list(ui, d):
    from desktop_control import gh_extensions

    return {"ok": True, "items": gh_extensions.list_installed()}


def ext_search(ui, d):
    from desktop_control import gh_extensions

    q = str(d.get("query", ""))
    items, err = gh_extensions.search_items_ex(q, int(d.get("limit") or 8))
    if err and not items:
        return {"ok": False, "error": err, "items": []}
    return {"ok": True, "items": items}


def _ext_ctx(ui):
    from desktop_control.context import ToolContext

    return ToolContext(ui=ui)


def ext_install(ui, d):
    from desktop_control import gh_extensions

    msg = gh_extensions.install(_ext_ctx(ui), str(d.get("repo", "")))
    return {"ok": True, "message": msg, "items": gh_extensions.list_installed()}


# ── Indirim takipcisi (urun/kategori bazli, arka planda ~30 dk'da bir tarama) ──
def indirim_list(ui, d):
    from desktop_control import discount_tracker

    return {"ok": True, "items": discount_tracker.items()}


def indirim_add(ui, d):
    from desktop_control import discount_tracker

    msg = discount_tracker.add(str(d.get("ad", "")), str(d.get("tag", "")))
    ok = not msg.startswith("Hata") and "zaten" not in msg
    return {"ok": ok, "message": msg, "items": discount_tracker.items()}


def indirim_remove(ui, d):
    from desktop_control import discount_tracker

    msg = discount_tracker.remove(str(d.get("id", "")))
    return {"ok": "cikarildi" in msg, "message": msg, "items": discount_tracker.items()}


def indirim_tag_add(ui, d):
    from desktop_control import discount_tracker

    msg = discount_tracker.tag_add(str(d.get("id", "")), str(d.get("tag", "")))
    ok = "eklendi" in msg
    return {"ok": ok, "message": msg, "items": discount_tracker.items()}


def indirim_tag_remove(ui, d):
    from desktop_control import discount_tracker

    msg = discount_tracker.tag_remove(str(d.get("id", "")), str(d.get("tag", "")))
    ok = "kaldirildi" in msg
    return {"ok": ok, "message": msg, "items": discount_tracker.items()}


def indirim_check_now(ui, d):
    from desktop_control import discount_tracker

    ozet, hits = discount_tracker.check_all()
    return {"ok": True, "message": ozet, "hits": hits, "items": discount_tracker.items()}


def ext_run(ui, d):
    from desktop_control import gh_extensions

    msg = gh_extensions.run_extension(_ext_ctx(ui), str(d.get("name", "")))
    return {"ok": True, "message": msg}


def ext_disable(ui, d):
    from desktop_control import gh_extensions

    msg = gh_extensions.disable(_ext_ctx(ui), str(d.get("name", "")))
    return {"ok": True, "message": msg, "items": gh_extensions.list_installed()}


def ext_enable(ui, d):
    from desktop_control import gh_extensions

    msg = gh_extensions.enable(_ext_ctx(ui), str(d.get("name", "")))
    return {"ok": True, "message": msg, "items": gh_extensions.list_installed()}


def ext_update(ui, d):
    from desktop_control import gh_extensions

    msg = gh_extensions.update_by_name(_ext_ctx(ui), str(d.get("name", "")))
    return {"ok": True, "message": msg, "items": gh_extensions.list_installed()}


def ext_restore(ui, d):
    from desktop_control import gh_extensions

    msg = gh_extensions.restore(_ext_ctx(ui), str(d.get("name", "")))
    return {"ok": True, "message": msg, "items": gh_extensions.list_installed()}


def ext_check_updates(ui, d):
    from desktop_control import gh_extensions

    return {"ok": True, "message": gh_extensions.check_updates()}


def ext_remove(ui, d):
    from desktop_control import gh_extensions

    msg = gh_extensions.remove(_ext_ctx(ui), str(d.get("name", "")))
    return {"ok": True, "message": msg, "items": gh_extensions.list_installed()}


def provider_status(ui, d):
    """Model secici (sade mod disinda da) icin HIZLI durum: Gemini'ye canli sorgu ATMAZ (yavaslatmamak icin),
    yalniz anahtar var mi/var. Ollama icin kurulu/calisir/model durumunu gercekten kontrol eder."""
    from desktop_control import ollama_tools, settings
    try:
        from app_config import has_gemini_api_key
        gemini_key = bool(has_gemini_api_key())
    except Exception:
        gemini_key = False
    if not gemini_key:
        try:
            from desktop_control import env_loader
            gemini_key = bool(env_loader.env_api_key())
        except Exception:
            gemini_key = False
    oll_installed = False
    oll_running = False
    oll_models: list[str] = []
    try:
        oll_installed = ollama_tools.installed()
        if oll_installed:
            oll_running = ollama_tools.running()
            if oll_running:
                oll_models = ollama_tools.installed_models()
    except Exception:
        pass
    rec_model, rec_level = "", ""
    try:
        from desktop_control import hw_profile

        r = hw_profile.recommend()
        rec_level = r.get("seviye") or ""
        rec_model = r.get("kod") or r.get("bilgi") or ""
    except Exception:
        pass
    already = bool(rec_model and (rec_model in oll_models or any(m.split(":")[0] == rec_model.split(":")[0] for m in oll_models)))
    return {"ok": True, "mode": settings.get("ai_provider_mode"), "gemini_key": gemini_key,
            "ollama_installed": oll_installed, "ollama_running": oll_running, "ollama_models": oll_models,
            "recommended_model": rec_model, "hw_level": rec_level, "recommended_model_ready": already}


def ollama_install_bg(ui, d):
    """Ollama kurulumunu ARKA PLANDA baslatir (winget kurulumu dakikalar surebilir; HTTP istegini bloklamaz).
    Onay (safety.confirm) zaten install() icinde gercek bir pencere olarak acilir."""
    import threading
    from types import SimpleNamespace
    from desktop_control import ollama_tools

    c = _controller(ui)
    if not c:
        return _err("SARI henüz hazır değil.")
    if ollama_tools.installed():
        return {"ok": True, "message": "Ollama zaten kurulu."}

    def run():
        try:
            msg = ollama_tools.install(SimpleNamespace(task_id=None))
        except Exception as e:  # noqa: BLE001
            msg = f"Kurulum başarısız: {type(e).__name__}: {e}"
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-ollama-install").start()
    return {"ok": True, "message": "Ollama kurulumu başlatıldı; bittiğinde sohbette haber verilecek (onay penceresi açılabilir)."}


def ollama_model_bg(ui, d):
    """Donanima uygun onerilen modeli ARKA PLANDA indirir (bir kac GB, dakikalar surebilir)."""
    import threading
    from types import SimpleNamespace
    from desktop_control import ollama_tools

    c = _controller(ui)
    if not c:
        return _err("SARI henüz hazır değil.")
    if not ollama_tools.installed():
        return _err("Önce Ollama kurulmalı.")

    def run():
        try:
            msg = ollama_tools.ensure_model(SimpleNamespace(task_id=None), "kod")
        except Exception as e:  # noqa: BLE001
            msg = f"Model indirilemedi: {type(e).__name__}: {e}"
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-ollama-model").start()
    return {"ok": True, "message": "Model indirme başlatıldı; bittiğinde sohbette haber verilecek."}


def software_categories(ui, d):
    from desktop_control import software_center
    return {"ok": True, "items": software_center.categories()}


def software_category_apps(ui, d):
    from desktop_control import software_center
    key = str(d.get("key", "") or "")
    items = software_center.category_apps(key)
    installed = {r.get("id", "").lower() for r in software_center.installed()}
    for it in items:
        it["installed"] = it["id"].lower() in installed
    return {"ok": True, "items": items}


def software_search(ui, d):
    from desktop_control import software_center
    q = str(d.get("q", "") or "").strip()
    if not q:
        return {"ok": True, "items": []}
    if not software_center.IS_WIN:
        return _err("Yazılım Mağazası yalnızca Windows'ta çalışır.")
    items = software_center.search(q)
    installed = {r.get("id", "").lower() for r in software_center.installed()}
    for it in items:
        it["installed"] = it.get("id", "").lower() in installed
    return {"ok": True, "items": items}


def software_upgrades(ui, d):
    from desktop_control import software_center
    return {"ok": True, "items": software_center.list_upgrades()}


def software_history(ui, d):
    from desktop_control import software_center
    return {"ok": True, "items": software_center.history(int(d.get("limit") or 30))}


def software_install_bg(ui, d):
    """Program kurulumunu ARKA PLANDA baslatir (winget indirme/kurulum dakikalar surebilir).
    Onay (safety.confirm) install() icinde GERCEK bir pencere olarak acilir."""
    import threading
    from types import SimpleNamespace
    from desktop_control import software_center

    c = _controller(ui)
    if not c:
        return _err("SARI henüz hazır değil.")
    app_id = str(d.get("id", "") or "").strip()
    name = str(d.get("name", "") or "")
    if not app_id:
        return _err("Program ID'si boş.")

    def run():
        ctx = SimpleNamespace(task_id=None, step=lambda t, s="calisiyor", p=None: ui.write_log(f"ADIM[{s}{':'+str(max(0,min(100,int(p)))) if p is not None else ''}]: {t}"))
        msg = software_center.install(ctx, app_id, name)
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-sw-install").start()
    return {"ok": True, "message": f"'{name or app_id}' kurulumu başlatıldı; bittiğinde sohbette haber verilecek (onay penceresi açılabilir)."}


def software_uninstall_bg(ui, d):
    import threading
    from types import SimpleNamespace
    from desktop_control import software_center

    c = _controller(ui)
    if not c:
        return _err("SARI henüz hazır değil.")
    app_id = str(d.get("id", "") or "").strip()
    name = str(d.get("name", "") or "")
    if not app_id:
        return _err("Program ID'si boş.")

    def run():
        ctx = SimpleNamespace(task_id=None, step=lambda t, s="calisiyor", p=None: ui.write_log(f"ADIM[{s}{':'+str(max(0,min(100,int(p)))) if p is not None else ''}]: {t}"))
        msg = software_center.uninstall(ctx, app_id, name)
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-sw-uninstall").start()
    return {"ok": True, "message": f"'{name or app_id}' kaldırma işlemi başlatıldı; bittiğinde sohbette haber verilecek (onay penceresi açılabilir)."}


def software_upgrade_bg(ui, d):
    import threading
    from types import SimpleNamespace
    from desktop_control import software_center

    c = _controller(ui)
    if not c:
        return _err("SARI henüz hazır değil.")
    app_id = str(d.get("id", "") or "").strip()

    def run():
        ctx = SimpleNamespace(task_id=None, step=lambda t, s="calisiyor", p=None: ui.write_log(f"ADIM[{s}{':'+str(max(0,min(100,int(p)))) if p is not None else ''}]: {t}"))
        msg = software_center.upgrade(ctx, app_id)
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-sw-upgrade").start()
    label = app_id or "tüm programlar"
    return {"ok": True, "message": f"Güncelleme başlatıldı ({label}); bittiğinde sohbette haber verilecek (onay penceresi açılabilir)."}


def follow_list(ui, d):
    from desktop_control import screen_follow
    return {"ok": True, "items": screen_follow.list_active()}


def chatgpt_status(ui, d):
    from desktop_control import chatgpt_oauth, settings
    s = chatgpt_oauth.status()
    s["ok"] = True
    s["is_main_brain"] = (settings.get("ai_provider_mode") == "chatgpt")
    return s


def chatgpt_connect_bg(ui, d):
    """OAuth akisini ARKA PLANDA baslatir (tarayicida giris + kullanici onayi dakikalar surebilir)."""
    import threading
    from desktop_control import chatgpt_oauth

    def run():
        msg = chatgpt_oauth.connect()
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-chatgpt-connect").start()
    return {"ok": True, "message": "ChatGPT girişi için tarayıcı açılıyor; bittiğinde sohbette haber verilecek."}


def chatgpt_disconnect(ui, d):
    from desktop_control import chatgpt_oauth
    return {"ok": True, "message": chatgpt_oauth.disconnect()}


def chatgpt_test_bg(ui, d):
    import threading
    from desktop_control import chatgpt_oauth

    def run():
        msg = chatgpt_oauth.test()
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-chatgpt-test").start()
    return {"ok": True, "message": "Bağlantı testi başlatıldı; sonuç sohbette görünecek."}


def chatgpt_set_api_key(ui, d):
    from desktop_control import chatgpt_oauth
    key = str(d.get("key", "") or "")
    msg = chatgpt_oauth.set_api_key(key)
    return {"ok": not msg.lower().startswith("hata"), "message": msg}


def chatgpt_clear_api_key(ui, d):
    from desktop_control import chatgpt_oauth
    return {"ok": True, "message": chatgpt_oauth.clear_api_key()}


# ── ChatGPT TARAYICI (Build -66) — API/OAuth motorundan AYRI, GERCEK bir web oturumu ──────────

def chatgpt_web_status(ui, d):
    from desktop_control import chatgpt_browser
    bm = chatgpt_browser.get_manager()
    st = bm.get_browser_status()
    st["ok"] = True
    return st


def chatgpt_web_connect_bg(ui, d):
    """Tarayiciyi GORUNUR acip chatgpt.com'a goturur (ARKA PLANDA; kullanici kendi hesabiyla
    giris yapana kadar dakikalar surebilir). SARI parola/2FA kodu YAZMAZ."""
    import threading
    from desktop_control import chatgpt_browser

    def run():
        bm = chatgpt_browser.get_manager()
        ok, msg = bm.recover_session()
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-chatgpt-web-connect").start()
    return {"ok": True, "message": "ChatGPT için tarayıcı GÖRÜNÜR açılıyor; bittiğinde sohbette haber verilecek."}


def chatgpt_web_send_bg(ui, d):
    """Mesaji ARKA PLANDA gonderir (cevap 90 saniyeye kadar surebilir); hem gonderilen mesaj hem
    GERCEK cevap normal sohbet balonlarinda ('ChatGPT - tarayıcı' etiketiyle) gorunur."""
    import threading
    from desktop_control import chatgpt_browser

    text = str(d.get("text", "") or "").strip()
    if not text:
        return _err("Mesaj boş.")

    def run():
        bm = chatgpt_browser.get_manager()
        sess = bm.check_session()
        if not sess.get("logged_in"):
            ui.write_log("Err: ChatGPT (tarayıcı): " + (sess.get("error") or "oturum yok") + " — önce bağlan.")
            return
        ok, out = bm.send_message(text)
        if ok:
            ui.write_log("SARI (ChatGPT - tarayıcı): " + out)
        else:
            ui.write_log("Err: ChatGPT (tarayıcı): " + out)

    ui.write_log("Siz (ChatGPT - tarayıcı): " + text)
    threading.Thread(target=run, daemon=True, name="sari-chatgpt-web-send").start()
    return {"ok": True, "message": "Gönderildi; cevap geldiğinde sohbette görünecek."}


def chatgpt_web_close(ui, d):
    from desktop_control import chatgpt_browser
    chatgpt_browser.get_manager().close_browser()
    return {"ok": True, "message": "ChatGPT tarayıcısı kapatıldı."}


def chatgpt_web_set_mode(ui, d):
    """Build -68: ChatGPT tarayıcısı için bağlantı yöntemi — 'izole' (SARI'nin kendi, ayrı profili,
    varsayılan) ya da 'kendi_chrome' (kullanıcının günlük Chrome'u; zaten o tarayıcıda muhtemelen
    ChatGPT'ye giriş yapılmış olduğu için Google'ın 'robot' kontrolü genelde çıkmaz, ama bedeli var:
    SARI bağlıyken o Chrome penceresini teknik olarak kontrol edebilir, ve mod değişirse açık olan
    tarayıcı GERÇEKTEN kapatılmalı — bu yüzden burada otomatik kapatma YAPILMAZ, sadece ayar
    değişir; kullanıcı yeni modda 'Giriş Yap' dediğinde gerçek geçiş (ve gerekiyorsa onay) olur."""
    from desktop_control import settings

    mode = str(d.get("mode", "")).strip().lower()
    if mode not in ("izole", "kendi_chrome", "masaustu"):
        return _err("Geçersiz mod (izole|kendi_chrome|masaustu olmalı).")
    settings.set_value("chatgpt_browser_mode", mode)
    etiket = {"kendi_chrome": "kendi Chrome'unuz", "masaustu": "ChatGPT masaüstü uygulaması"}.get(mode, "SARI'nin izole profili")
    return {"ok": True, "mode": mode, "message": f"ChatGPT tarayıcı modu: {etiket}. Değişiklik bir sonraki bağlantıda geçerli olur."}


def set_main_brain(ui, d):
    """Ana beyin secimini (Ayarlar'dan) GERCEKTEN dogrulayarak degistirir; yeniden baslatma AYRI bir
    api cagrisiyla (app_restart) yapilir, boylece kullanici onayi arada alinabilir."""
    from desktop_control import ai_status
    mode = str(d.get("mode", "") or "").strip().lower()
    ok, msg = ai_status.switch(mode)
    return {"ok": ok, "message": msg}


def app_restart(ui, d):
    import threading
    from desktop_control import updater
    threading.Thread(target=updater.restart, daemon=True, name="sari-restart").start()
    return {"ok": True, "message": "SARI yeniden başlatılıyor..."}


def ig_list(ui, d):
    from desktop_control import ig_tasks
    m = ig_tasks.BackgroundTaskManager()
    return {"ok": True, "items": m.get_task_status(), "worker_alive": ig_tasks.worker_alive()}


def ig_create(ui, d):
    from desktop_control import ig_tasks
    name = str(d.get("name", "") or "Instagram izleme").strip()
    contact = str(d.get("contact", "") or "").strip()
    if not contact:
        return _err("İzlenecek kişinin Instagram'daki görünen adı boş olamaz.")
    m = ig_tasks.BackgroundTaskManager()
    tid = m.create_task(name, contact)
    return {"ok": True, "id": tid, "message": f"Görev oluşturuldu (id={tid})."}


def ig_start_bg(ui, d):
    """Baslatma GERCEK bir onay penceresi acabilir (kisisel Instagram hesabina erisim) ve tarayici
    acilisi/profil olusturma zaman alabilir; bu yuzden ARKA PLANDA calistirilir."""
    import threading
    from types import SimpleNamespace
    from desktop_control import ig_tasks

    tid = d.get("id")
    if tid is None:
        return _err("Görev id'si boş.")

    def run():
        msg = ig_tasks.run(SimpleNamespace(task_id=None), "baslat", {"id": tid})
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-ig-start").start()
    return {"ok": True, "message": "Görev başlatılıyor (onay penceresi açılabilir); sonuç sohbette görünecek."}


def ig_pause(ui, d):
    from desktop_control import ig_tasks
    tid = d.get("id")
    if tid is None:
        return _err("Görev id'si boş.")
    m = ig_tasks.BackgroundTaskManager()
    ok, msg = m.pause_task(int(tid))
    return {"ok": ok, "message": msg}


def ig_resume(ui, d):
    import threading
    from types import SimpleNamespace
    from desktop_control import ig_tasks

    tid = d.get("id")
    if tid is None:
        return _err("Görev id'si boş.")

    def run():
        msg = ig_tasks.run(SimpleNamespace(task_id=None), "devam", {"id": tid})
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-ig-resume").start()
    return {"ok": True, "message": "Görev devam ettiriliyor."}


def ig_stop(ui, d):
    from desktop_control import ig_tasks
    tid = d.get("id")
    if tid is None:
        return _err("Görev id'si boş.")
    m = ig_tasks.BackgroundTaskManager()
    ok, msg = m.stop_task(int(tid))
    return {"ok": ok, "message": msg}


def ig_delete(ui, d):
    import threading
    from types import SimpleNamespace
    from desktop_control import ig_tasks

    tid = d.get("id")
    if tid is None:
        return _err("Görev id'si boş.")

    def run():
        msg = ig_tasks.run(SimpleNamespace(task_id=None), "sil", {"id": tid})
        ui.write_log("SYS: " + msg)

    threading.Thread(target=run, daemon=True, name="sari-ig-delete").start()
    return {"ok": True, "message": "Silme işlemi için onay isteniyor (gerekirse); sonuç sohbette görünecek."}


def ig_worker_stop(ui, d):
    from desktop_control import ig_tasks
    ok, msg = ig_tasks.stop_worker_process()
    return {"ok": ok, "message": msg}


def ui_error(ui, d):
    """Arayuz JS hatasi bildirdi: yeni bir ozel degisiklikten hemen sonraysa otomatik geri al."""
    from . import customize

    return {"ok": True, "reverted": customize.report_js_error(str(d.get("msg", "")))}


def ui_option(ui, d):
    from . import customize

    try:
        return {"ok": True, "message": customize.set_option(ui, str(d.get("option", "")), str(d.get("value", "")))}
    except ValueError as e:
        return _err(str(e))


def ui_restore(ui, d):
    from . import customize

    return {"ok": True, "message": customize.restore(str(d.get("file", "")))}


def playbooks(ui, d):
    """SARI'nin gorevlerden ogrendigi yontemler (ise yarayan / yaramayan)."""
    from desktop_control import store

    return {"ok": True, "items": store.list_playbooks(40)}


def apps_forget(ui, d):
    from desktop_control import store

    store.forget_app(str(d.get("name", "")))
    return {"ok": True}


def open_app(ui, d):
    name = str(d.get("name", "")).strip()
    if not name:
        return _err("Program adı boş.")
    from actions.open_app import open_app as _open
    from desktop_control import power_tools

    res = str(_open(name) or "")
    bad = any(k in res.lower() for k in ("bulunamad", "acilamad", "açılamad", "hata", "belirtilmedi"))
    if not bad:
        threading.Thread(target=power_tools.learn_after_open, args=(name,), daemon=True).start()
    return {"ok": not bad, "message": res or f"{name} açıldı.", "error": res if bad else ""}


def dev_check(ui, d):
    from desktop_control import power_tools

    return {"ok": True, "text": power_tools.dev_environment_check()}


# ── Dosyalar ──────────────────────────────────────────────────────────────
def _special(name: str) -> Path:
    home = Path.home()
    if name == "desktop":
        try:
            from desktop_control.publish_tools import desktop_dir

            return Path(desktop_dir())
        except Exception:
            return home / "Desktop"
    if name == "projects":
        from desktop_control.context import default_workspace

        return default_workspace()
    return home / {"documents": "Documents", "downloads": "Downloads", "pictures": "Pictures"}.get(name, "")


def files_list(ui, d):
    p = str(d.get("path", "") or "@desktop")
    path = _special(p[1:]) if p.startswith("@") else Path(os.path.expandvars(p)).expanduser()
    try:
        path = path.resolve()
    except Exception:
        pass
    if not path.is_dir():
        return _err(f"Klasör bulunamadı: {path}")
    items = []
    try:
        with os.scandir(path) as it:
            for e in it:
                try:
                    st = e.stat()
                    isdir = e.is_dir()
                    items.append({"name": e.name, "path": str(Path(e.path)), "dir": isdir,
                                  "size": "" if isdir else sysinfo.fmt_bytes(st.st_size), "mtime": st.st_mtime,
                                  "ext": Path(e.name).suffix.lstrip(".").upper()})
                except OSError:
                    continue
                if len(items) >= 800:
                    break
    except PermissionError:
        return _err("Bu klasöre erişim izni yok.")
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return {"ok": True, "path": str(path), "items": items}


def files_open(ui, d):
    from desktop_control import safety

    p = Path(str(d.get("path", "")))
    if not p.exists():
        return _err("Yol bulunamadı.")
    if d.get("reveal") and IS_WIN:
        subprocess.Popen(["explorer", "/select,", str(p)])
        return {"ok": True}
    if p.is_file() and safety.is_executable_name(p.name) and not d.get("confirmed"):
        return {"ok": False, "needs_confirm": True, "reason": f"Çalıştırılabilir dosya: {p.name}"}
    try:
        if IS_WIN:
            os.startfile(str(p))  # noqa: S606 — kullanıcı tıklaması
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except Exception as e:
        return _err(f"Açılamadı: {e}")
    return {"ok": True}


_SKIP = {"node_modules", ".git", "appdata", "$recycle.bin", "__pycache__", ".venv", "venv"}


def find(ui, d):
    q = str(d.get("query", "")).strip().lower()
    if len(q) < 2:
        return _err("En az 2 karakter yaz.")
    roots = [_special(n) for n in ("desktop", "documents", "downloads", "pictures", "projects")]
    roots += [Path.home() / "Videos", Path.home() / "Music"]
    out, deadline = [], time.time() + 7
    for root in roots:
        if not root.is_dir():
            continue
        base_depth = len(root.parts)
        for dp, dn, fn in os.walk(root, onerror=lambda e: None):
            dn[:] = [x for x in dn if x.lower() not in _SKIP and len(Path(dp).parts) - base_depth < 6]
            for f in fn + dn:
                if q in f.lower():
                    fp = Path(dp) / f
                    try:
                        size = "klasör" if fp.is_dir() else sysinfo.fmt_bytes(fp.stat().st_size)
                    except OSError:
                        size = ""
                    out.append({"name": f, "dir": dp, "path": str(fp), "size": size})
                    if len(out) >= 60:
                        return {"ok": True, "items": out, "truncated": True}
            if time.time() > deadline:
                return {"ok": True, "items": out, "truncated": True}
    return {"ok": True, "items": out}


# ── Komut ─────────────────────────────────────────────────────────────────
def cmd(ui, d):
    from desktop_control import safety, store

    command = str(d.get("command", "")).strip()
    if not command:
        return _err("Komut boş.")
    risk = safety.classify_command(command)
    if risk.level == safety.BLOCKED:
        store.log_audit(None, "ui_command", {"command": command}, f"ENGELLENDI: {risk.reason}", safety.BLOCKED, False)
        return _err(f"Güvenlik: bu komut engellendi ({risk.reason}). Bunu kendin, bilinçli olarak yapmalısın.")
    if risk.level == safety.CONFIRM and not d.get("confirmed"):
        return {"ok": False, "needs_confirm": True, "reason": risk.reason}
    try:
        if IS_WIN:
            args = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command]
        else:
            args = ["bash", "-lc", command]
        r = subprocess.run(args, capture_output=True, text=True, timeout=60, creationflags=_NOWIN,
                           encoding="utf-8", errors="replace", cwd=str(Path.home()))
        out = ((r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")).strip()
        store.log_audit(None, "ui_command", {"command": command}, f"kod={r.returncode}", risk.level, True)
        return {"ok": r.returncode == 0, "output": out[:8000] or "(çıktı yok)", "code": r.returncode,
                "error": "" if r.returncode == 0 else "Komut hata koduyla bitti."}
    except subprocess.TimeoutExpired:
        return _err("Komut 60 saniyede bitmedi; durduruldu.")
    except Exception as e:
        return _err(f"{type(e).__name__}: {e}")


def record(ui, d):
    from desktop_control import gui, settings

    if not IS_WIN:
        return _err("Ekran kaydı Xbox Game Bar (Windows) gerektirir.")
    if settings.get("keyboard") is False:
        return _err("Klavye kontrolü kapalı; kısayol gönderilemez.")
    try:
        ui.window_action("min")
        time.sleep(0.7)
        gui.press_keys("win+alt+r", 1)
    except Exception as e:
        return _err(f"Kısayol gönderilemedi: {e}")
    return {"ok": True, "message": "Win+Alt+R gönderildi (SARI küçültüldü). Xbox Game Bar açıksa kayıt başlar; başlamazsa Windows Ayarları → Oyun → Game Bar’ı etkinleştir."}


def screenshot(ui, d):
    from desktop_control import gui

    try:
        ui.window_action("min")
        time.sleep(0.6)
        img = gui.screenshot_jpeg()
    except Exception as e:
        return _err(f"Ekran görüntüsü alınamadı: {e}")
    finally:
        ui.window_action("restore")
    return {"ok": True, "image": base64.b64encode(img).decode()}


# ── İzleme / işlemler / ağ ────────────────────────────────────────────────
def monitor(ui, d):
    import psutil

    up = int(time.time() - psutil.boot_time())
    bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    top = sorted(sysinfo.process_snapshot(), key=lambda p: p["cpu"], reverse=True)[:8]
    return {"ok": True, "uptime": f"{up // 86400} gün {up % 86400 // 3600} sa {up % 3600 // 60} dk",
            "battery": (f"%{bat.percent:.0f} ({'şarjda' if bat.power_plugged else 'pilde'})" if bat else "Pil yok (masaüstü)"),
            "top": [{"name": p["name"], "pid": p["pid"], "cpu": p["cpu"], "mem": p["mem"]} for p in top]}


def procs(ui, d):
    rows = sysinfo.process_snapshot()
    q = str(d.get("q", "")).lower()
    if q:
        rows = [r for r in rows if q in r["name"].lower()]
    key = {"cpu": lambda r: -r["cpu"], "mem": lambda r: -r["rss"], "name": lambda r: r["name"].lower()}.get(d.get("sort"), lambda r: -r["cpu"])
    rows.sort(key=key)
    return {"ok": True, "items": rows[:150]}


def procs_kill(ui, d):
    import psutil

    pid = int(d.get("pid", 0))
    if pid in (os.getpid(), os.getppid(), 0, 4):
        return _err("Bu işlem sonlandırılamaz.")
    try:
        p = psutil.Process(pid)
        name = p.name()
        if name.lower() in CRITICAL_PROCS:
            return _err(f"{name} bir sistem işlemi; sonlandırmak Windows'u çökertebilir. Engellendi.")
        p.terminate()
        try:
            p.wait(2)
        except psutil.TimeoutExpired:
            p.kill()
        from desktop_control import store

        store.log_audit(None, "ui_kill_process", {"pid": pid, "name": name}, "sonlandirildi", "confirm", True)
        return {"ok": True, "message": f"{name} sonlandırıldı."}
    except psutil.NoSuchProcess:
        return _err("İşlem zaten kapanmış.")
    except psutil.AccessDenied:
        return _err("Erişim reddedildi (yönetici işlemi olabilir).")


def net(ui, d):
    import psutil

    rows = [("Bağlantı", "Çevrimiçi" if ui.online else "Çevrimdışı"),
            ("Gemini gecikmesi", f"{ui.last_ping} ms" if ui.last_ping is not None else "ulaşılamadı"),
            ("Bilgisayar adı", socket.gethostname())]
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        rows.append(("Yerel IP", s.getsockname()[0]))
        s.close()
    except Exception:
        pass
    try:
        for name, st in psutil.net_if_stats().items():
            if st.isup and not name.lower().startswith(("lo", "loopback")):
                rows.append((f"Bağdaştırıcı: {name}", f"{st.speed} Mbps" if st.speed else "bağlı"))
    except Exception:
        pass
    if IS_WIN:
        try:
            r = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, timeout=5,
                               creationflags=_NOWIN, encoding="utf-8", errors="replace")
            for ln in r.stdout.splitlines():
                k = ln.strip()
                if k.startswith(("SSID", "Signal", "Sinyal")) and "BSSID" not in k:
                    a, _, b = k.partition(":")
                    rows.append((f"Wi-Fi {a.strip()}", b.strip()))
        except Exception:
            pass
    return {"ok": True, "rows": rows}


def net_test(ui, d):
    hosts = [sysinfo.GEMINI_HOST, "www.google.com", "www.youtube.com", "github.com", "1.1.1.1"]
    res = {}

    def one(h):
        res[h] = sysinfo.tcp_ping(h, 443, 3.0)

    ts = [threading.Thread(target=one, args=(h,)) for h in hosts]
    [t.start() for t in ts]
    [t.join(4) for t in ts]
    return {"ok": True, "items": [{"host": h, "ms": res.get(h)} for h in hosts]}


def plugins(ui, d):
    from desktop_control import power_tools

    def mod(n):
        try:
            return importlib.util.find_spec(n) is not None
        except Exception:
            return False

    def exe(n):
        return bool(shutil.which(n))

    base = Path(__file__).resolve().parent.parent
    items = [
        ("Gemini Live (google-genai)", "Sesli ve akıllı çekirdek", mod("google.genai"), "pip install google-genai"),
        ("Mikrofon / hoparlör (pyaudio)", "Sesli konuşma", mod("pyaudio"), "pip install pyaudio"),
        ("Fare & klavye (pyautogui)", "Tıklama, yazma, sürükleme", mod("pyautogui"), "pip install pyautogui"),
        ("Hızlı ekran görüntüsü (mss)", "Ekran analizi", mod("mss"), "pip install mss"),
        ("Pencere kontrolü (pywin32)", "Pencere/pano işlemleri", mod("win32gui"), "pip install pywin32"),
        ("UI Automation (pywinauto)", "Düğme/alan adıyla tıklama", mod("pywinauto"), "pip install pywinauto"),
        ("Tarayıcı otomasyonu (playwright)", "Web sitelerinde işlem", mod("playwright"), "pip install playwright && playwright install chromium"),
        ("Sistem izleme (psutil)", "CPU/RAM/ağ", mod("psutil"), "pip install psutil"),
        ("Telefon modu (jarvis_web)", "Telefondan erişim", (base / "jarvis_web").is_dir(), "TELEFON.bat ile başlatılır"),
        ("winget", "Program kurulumu", exe("winget"), "Microsoft Store → Uygulama Yükleyicisi"),
        ("Git / GitHub CLI", "Kodu GitHub'a yükleme", exe("git") and exe("gh"), "SARI'ya: “Git'i kur”"),
        ("Visual Studio", "C#/C++ geliştirme", bool(power_tools.find_visual_studio()), "SARI'ya: “Visual Studio'yu kur”"),
        ("VS Code", "Kod düzenleyici", power_tools.is_installed("vscode"), "SARI'ya: “VS Code'u kur”"),
        ("Python", "Python projeleri", exe("python") or exe("py"), "SARI'ya: “Python'u kur”"),
        ("Node.js", "JS/TS projeleri", exe("node"), "SARI'ya: “Node'u kur”"),
    ]
    return {"ok": True, "items": [{"name": a, "desc": b, "ok": c, "hint": h} for a, b, c, h in items]}


# ---------- profil, Gmail, zamanli isler, dogal ses (ogretici) ----------
TTS_VOICES = {"aoede": "Aoede", "leda": "Leda", "sulafat": "Sulafat", "kore": "Kore", "zephyr": "Zephyr", "puck": "Puck", "charon": "Charon"}


def profile_get(ui, d):
    from desktop_control import mail_tools, profile, settings

    return {"ok": True, "profile": profile.load(), "gmail": mail_tools._addr() if mail_tools.configured() else "",
            "onboarded": bool(settings.get("onboarded"))}


def profile_set(ui, d):
    from desktop_control import profile

    p = d.get("profile") if isinstance(d.get("profile"), dict) else {}
    age = str(p.get("yas", "")).strip()
    if age and not age.isdigit():
        return _err("Yaş sayı olmalı.")
    return {"ok": True, "profile": profile.save({k: p[k] for k in profile.FIELDS if k in p})}


def remote_status(ui, d):
    from . import remote
    from desktop_control import settings

    import socket
    return {"ok": True, "enabled": bool(settings.get("remote_enabled")), "running": remote.running(), "address": remote.address(),
            "pc": socket.gethostname()}


def remote_set(ui, d):
    from . import remote
    from desktop_control import settings

    on = bool(d.get("enabled"))
    try:
        if on:
            remote.start(ui)
        else:
            remote.stop()
    except Exception as e:  # noqa: BLE001
        return _err(f"Telefon bağlantısı açılamadı: {e}")
    settings.set_value("remote_enabled", on)
    return remote_status(ui, {})


def remote_regen(ui, d):
    from . import remote

    remote.regen_token()
    return remote_status(ui, {})


def license_status(ui, d):
    from desktop_control import license_tools, settings, updater

    s = license_tools.status()
    lat = updater._state.get("latest") or {}
    return {"ok": True, "valid": s["valid"], "text": s["text"], "plan": s.get("plan", ""), "tier": s.get("tier", ""),
            "build": updater.current_build(), "enforced": bool(settings.get("license_enforced")),
            "update": lat.get("build") if lat.get("newer") else ""}


def license_set(ui, d):
    from desktop_control import license_tools

    ok, msg = license_tools.activate(str(d.get("key", "")))
    return {"ok": ok, "message": msg, "error": "" if ok else msg}


def license_clear(ui, d):
    from desktop_control import license_tools

    return {"ok": True, "message": license_tools.remove()}


def update_repo_set(ui, d):
    from desktop_control import secrets_store, settings, updater

    repo = str(d.get("repo", "")).strip().replace("https://github.com/", "").strip("/")
    if repo and not updater.valid_repo(repo):
        return _err("Depo 'kullanici/depo' biçiminde olmalı (ör. erhan/sari).")
    settings.set_value("update_repo", repo)
    tok = str(d.get("token", "")).strip()
    if tok:
        secrets_store.put("github_token", tok)       # yalniz ozel depo icin; DPAPI ile sifreli saklanir
    return {"ok": True, "message": "Güncelleme deposu kaydedildi."}


def update_check(ui, d):
    from desktop_control import settings, updater

    r = updater.check(str(settings.get("update_repo") or ""))
    if not r.get("ok"):
        return _err(r.get("error", "Denetlenemedi."))
    return {"ok": True, "newer": r["newer"], "build": r["build"], "notes": r["notes"],
            "message": f"Yeni sürüm var: {r['build']}" if r["newer"] else "SARI güncel."}


def update_apply(ui, d):
    from desktop_control import safety, settings, updater

    r = updater.check(str(settings.get("update_repo") or ""))
    if not r.get("ok"):
        return _err(r.get("error", "Denetlenemedi."))
    if not r["newer"]:
        return {"ok": True, "message": "SARI zaten güncel."}
    if not safety.confirm("SARI — Güncelleme", f"SARI {r['build']} sürümüne güncellenecek ve yeniden başlayacak.\nAyarların ve verilerin korunur; eski dosyalar yedeklenir.\n\nDevam edilsin mi?"):
        return _err("Güncelleme onaylanmadı.")
    ok, msg = updater.apply(r, log=lambda m: ui.write_log("SYS: " + m))
    if not ok:
        return _err(msg)
    ui.write_log("SYS: " + msg + " SARI yeniden başlatılıyor...")
    updater.restart()
    return {"ok": True, "message": msg + " Yeniden başlatılıyor..."}


def mail_connect(ui, d):
    from desktop_control import mail_tools

    ok, msg = mail_tools.connect(str(d.get("email", "")), str(d.get("password", "")))
    if not ok:
        return _err(msg)
    try:    # baglanti gercekten calisiyor mu: gelen kutusunu say ve onayla
        msg += f" — onaylandı: gelen kutusunda {len(mail_tools.count_new())} okunmamış e-posta var."
    except Exception:
        pass
    return {"ok": True, "message": msg}


def mail_disconnect(ui, d):
    from desktop_control import mail_tools

    return {"ok": True, "message": mail_tools.disconnect()}


def schedule_list(ui, d):
    from desktop_control import scheduler

    return {"ok": True, "text": scheduler.listing()}


_TTS_MODELS: list = []


def _tts_models(key: str) -> list:
    """Hesabin gercekten sahip oldugu TTS modellerini bulur (isimler surume gore degisir)."""
    import json
    import urllib.request

    if _TTS_MODELS:
        return _TTS_MODELS
    found = []
    try:
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", headers={"x-goog-api-key": key})
        with urllib.request.urlopen(req, timeout=20) as r:
            for m in json.loads(r.read().decode("utf-8")).get("models", []):
                n = str(m.get("name", "")).replace("models/", "")
                if "tts" in n and "generateContent" in (m.get("supportedGenerationMethods") or []):
                    found.append(n)
    except Exception:  # noqa: BLE001
        pass
    found.sort(key=lambda n: 0 if "flash" in n else 1)
    res = found or ["gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"]
    if found:
        _TTS_MODELS.extend(res)
    return res


def tts(ui, d):
    """Metni dogal Turkce sesle okur (Gemini TTS); tarayici /media/<id> adresinden calar. Basarisizsa istemci tarayici sesine duser."""
    import base64
    import hashlib
    import json
    import struct
    import urllib.request

    from app_config import get_app_config_value
    from app_paths import data_path
    from desktop_control import settings

    text = str(d.get("text", "")).strip()[:600]
    spoken = text.replace("Gemini", "Cemini").replace("API", "ey pi ay")
    if not text:
        return _err("Metin boş.")
    want = str(d.get("voice") or "").lower()
    if want in TTS_VOICES:
        voice = TTS_VOICES[want]
    else:   # kullanicinin sectigi ses (cip) ile ayni ses; yoksa Kore
        try:
            import voices
            voice = voices.gemini_voice(voices.chip_id_from_config()) or "Kore"
        except Exception:
            voice = "Kore"
    cache = data_path("config", "tts_cache", hashlib.sha1((voice + text).encode("utf-8")).hexdigest()[:20] + ".wav")
    if not cache.is_file():
        key = str(get_app_config_value("gemini_api_key", "") or "").strip()
        if not key:
            return _err("API anahtarı yok.")
        body = {"contents": [{"parts": [{"text": spoken}]}],
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
        last = ""
        pcm = b""
        for model in _tts_models(key):
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                         data=json.dumps(body).encode(), headers={"x-goog-api-key": key, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    j = json.loads(r.read().decode("utf-8"))
                for part in j["candidates"][0]["content"]["parts"]:
                    if "inlineData" in part:
                        pcm = base64.b64decode(part["inlineData"]["data"])
                        break
                if pcm:
                    break
            except Exception as e:  # noqa: BLE001
                last = f"{type(e).__name__}: {str(e)[:80]}"
        if not pcm:
            return _err("Doğal ses üretilemedi (" + last + ").")
        hdr = b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 24000, 48000, 2, 16) + b"data" + struct.pack("<I", len(pcm))
        cache.write_bytes(hdr + pcm)
    import secrets

    mid = secrets.token_hex(6)
    ui._media[mid] = str(cache)
    return {"ok": True, "url": "/media/" + mid}


def onboarding_done(ui, d):
    from desktop_control import settings

    settings.set_value("onboarded", True)
    ui.push_settings()
    return {"ok": True}


def research_keys(ui, d):
    """Arka plan coklu-site fiyat arastirmasi icin opsiyonel API anahtarlarinin durumu (deger donmez, yalniz var/yok)."""
    from app_config import get_app_config_value

    fields = {"tavily": "tavily_api_key", "brave": "brave_api_key", "serpapi": "serpapi_api_key", "firecrawl": "firecrawl_api_key"}
    return {"ok": True, "keys": {name: bool(str(get_app_config_value(field, "") or "").strip()) for name, field in fields.items()}}


def open_url(ui, d):
    import webbrowser

    u = str(d.get("url", ""))
    if u not in ("https://myaccount.google.com/apppasswords", "https://aistudio.google.com/apikey", "https://mail.google.com/", "https://myaccount.google.com/signinoptions/twosv",
                 "https://tavily.com", "https://brave.com/search/api/", "https://serpapi.com", "https://firecrawl.dev"):
        return _err("Bu adres açılamaz.")
    webbrowser.open(u)
    return {"ok": True}


def set_refresh(ui, d):
    from . import sysinfo

    msg = sysinfo.set_max_refresh()
    return {"ok": "yapildi" in msg or "zaten" in msg, "message": msg, "error": "" if ("yapildi" in msg or "zaten" in msg) else msg}


HANDLERS = {n: f for n, f in globals().items() if callable(f) and not n.startswith("_") and n in {
    "text", "stop", "stop_audio", "pause", "setting", "apikey", "voice", "voice_rename", "permissions", "permission_request", "about", "elevate", "win", "task", "status",
    "history", "tasks", "windows_list", "audit", "clear_history", "clear_chat", "sohbet_listele", "sohbet_yeni", "sohbet_sec", "sohbet_sil", "sohbet_yeniden_adlandir", "scenarios", "apps", "apps_forget", "open_app", "dev_check",
    "files_list", "files_open", "find", "cmd", "record", "screenshot", "monitor", "procs", "procs_kill", "net",
    "net_test", "open_url", "set_refresh", "profile_get", "profile_set", "mail_connect", "mail_disconnect", "license_status", "license_set", "license_clear", "update_repo_set", "update_check", "update_apply", "remote_status", "remote_set", "remote_regen", "schedule_list", "tts", "onboarding_done", "sysdetail", "attach_image", "attach_doc", "plugins", "playbooks", "ui_error", "ui_option", "ui_restore", "research_keys",
    "ext_list", "ext_search", "ext_install", "ext_run", "ext_remove", "ext_disable", "ext_enable", "ext_update", "ext_restore", "ext_check_updates", "provider_status", "ollama_install_bg", "ollama_model_bg",
    "software_categories", "software_category_apps", "software_search", "software_upgrades", "software_history", "software_install_bg", "software_uninstall_bg", "software_upgrade_bg",
    "follow_list", "chatgpt_status", "chatgpt_connect_bg", "chatgpt_disconnect", "chatgpt_test_bg",
    "chatgpt_set_api_key", "chatgpt_clear_api_key", "chatgpt_web_status", "chatgpt_web_connect_bg",
    "chatgpt_web_send_bg", "chatgpt_web_close", "chatgpt_web_set_mode", "set_main_brain", "app_restart",
    "ig_list", "ig_create", "ig_start_bg", "ig_pause", "ig_resume", "ig_stop", "ig_delete", "ig_worker_stop",
    "indirim_list", "indirim_add", "indirim_remove", "indirim_tag_add", "indirim_tag_remove", "indirim_check_now"}}


# Lisans yoksa/bittiyse ayarlari degistiren cagrilar kapali (lisans ve guncelleme cagrilari acik)
_LOCKED = ("setting", "profile_set", "mail_connect", "mail_disconnect", "remote_set", "remote_regen", "set_refresh", "plugins", "playbooks")


def _lock_wrap(fn):
    def w(ui, d):
        try:
            from desktop_control import license_tools
            ok, why = license_tools.require()
        except Exception:
            ok, why = True, ""
        if not ok:
            return {"ok": False, "error": "Lisans yok veya süresi bitti: ayarlar kilitli. Sadece seri anahtar bölümü açık."}
        return fn(ui, d)
    return w


for _n in _LOCKED:
    if _n in HANDLERS:
        HANDLERS[_n] = _lock_wrap(HANDLERS[_n])
