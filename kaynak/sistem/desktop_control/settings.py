"""
Kullanici ayarlari (config/sari_settings.json): Tam Kontrol, Sesli Mod,
gizli mod, Windows ile baslat vb. Basit, thread-guvenli, hata toleransli.
"""

from __future__ import annotations

import json
import threading

_lock = threading.RLock()
DEFAULTS = {
    "full_control": True,       # onay gerektirenlerin cogunu otomatik onayla (guvenlik/odeme/silme HARIC)
    "voice_mode": True,
    "hidden_mode": False,
    "keyboard": True,           # SARI tus basabilir / yazabilir
    "mouse": True,              # SARI tiklayabilir / surukleyebilir
    "autostart": False,
    "mouse_fps": 144,           # fare hareketi kare hizi
    "weather_city": "",         # bos = otomatik konum
    "theme": "",                # tema paketi kimligi (bos = altin)
    "hidden_ui": [],            # gizlenen arayuz ogeleri
    "screen_watch": True,       # surekli ekran izleme (son kare hazir, pencere olaylari)
    "screen_watch_fps": 60,     # 0 = alabildigi en yuksek hiz
    "screen_scope": "active",   # active | primary | all
    "accent": "",               # arayuz vurgu rengi (bos = varsayilan altin)
    "auto_approve_all": False,  # TAM YETKI: onay isteyen her seyi otomatik onayla (engellenenler hariç)
    "ollama_auto_setup_tried": False,  # Gemini ulasilamazsa YAZILI yedek icin Ollama bir kez otomatik kurulmaya calisildi mi
    "auto_location": True,      # hava durumu icin bilgisayarin konumunu kullan
    "own_browser": True,        # SARI kendi tarayicisini (gercek sayfa kontrolu) kullansin
    "perms_asked": False,       # ilk acilista izin penceresi gosterildi mi
    "cursor_badge": True,       # fare yaninda "SARI Yapay Zeka" rozeti
    "barge_in": True,           # SARI konusurken sen konusursan susar ve seni dinler
    "onboarded": False,         # ilk acilis ogreticisi tamamlandi/atlandi mi
    "tts_voice": "aoede",       # dogal anlatim sesi (Gemini TTS)
    "remote_enabled": False,    # telefon baglantisi (ayni Wi-Fi) — varsayilan KAPALI
    "remote_token": "",         # bu bilgisayara ozgu rastgele anahtar
    "remote_port": 0,
    "license_enforced": True,   # lisans yoksa bilgisayar kontrolu calismaz
    "update_repo": "yamannerhan/erhann",          # GitHub deposu 'kullanici/depo' (guncelleme + lisans kayit defteri)
    "update_auto": True,        # acilista yeni surum var mi bak (kendiliginden KURMAZ, sorar)
    "perf_mode": False,         # performans modu: animasyonlar durur, tam hiz
    "reuse_tab": True,          # tarayicida adresleri ACIK sekmede ac (yeni sekme acma)
    "ui_simple_mode": False,    # SADE MOD: yalniz orta logo + dinleme durumu + yazi kutusu, geri kalan her sey gizli
    "ai_provider_mode": "otomatik",  # otomatik | gemini | ollama | yerel | chatgpt — METIN sohbetinin GERCEKTEN hangi saglayiciya gittigini belirler (ses her zaman Gemini Live)
    "browser_choice": "chrome",  # chrome | edge — SARI'nin KENDI otomasyon tarayicisi icin tercih (Windows'un varsayilan tarayicisini DEGISTIRMEZ)
    "admin_autostart": False,   # acilista UAC sormadan YONETICI olarak baslasin mi (admin_autostart.py'deki kayitli Gorev Zamanlayicisi gorevi uzerinden) — varsayilan KAPALI, acik onayla kurulur
    "chatgpt_browser_mode": "izole",  # izole | kendi_chrome — ChatGPT tarayici araci (Build -66) SARI'nin kendi, ayri/izole profilini mi, yoksa kullanicinin GUNLUK Chrome'unu mu kullansin (Build -68)
}
_cache: dict | None = None


def _path():
    from app_paths import data_path

    return data_path("config", "sari_settings.json")


def load() -> dict:
    global _cache
    with _lock:
        if _cache is None:
            data = dict(DEFAULTS)
            try:
                raw = json.loads(_path().read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data.update({k: raw[k] for k in DEFAULTS if k in raw})
            except Exception:
                pass
            _cache = data
        return dict(_cache)


def get(key: str):
    return load().get(key, DEFAULTS.get(key))


def set_value(key: str, value) -> dict:
    global _cache
    with _lock:
        cur = load()
        if key in DEFAULTS:
            cur[key] = value
            _cache = cur
            try:
                _path().write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
        return dict(cur)


def reset_cache() -> None:
    global _cache
    _cache = None
