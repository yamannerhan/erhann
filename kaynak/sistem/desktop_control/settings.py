"""
Kullanici ayarlari (config/eroai_settings.json): Tam Kontrol, Sesli Mod,
gizli mod, Windows ile baslat vb. Basit, thread-guvenli, hata toleransli.

BUILD -73: SARI artik EROAI -- ayar dosyasi adi degisti (sari_settings.json ->
eroai_settings.json). Eski kurulumlarin ayarlarini KAYBETMEMESI icin, yeni dosya
yoksa ESKI dosya bir KEREYE MAHSUS okunur (bkz. _path/load asagida); sonraki
yazimlar hep YENI isimle olur.
"""

from __future__ import annotations

import json
import threading

_lock = threading.RLock()
DEFAULTS = {
    "full_control": True,       # onay gerektirenlerin cogunu otomatik onayla (guvenlik/odeme/silme HARIC)
    "voice_mode": True,
    "hidden_mode": False,
    "keyboard": True,           # EROAI tus basabilir / yazabilir
    "mouse": True,              # EROAI tiklayabilir / surukleyebilir
    "autostart": False,
    "mouse_fps": 144,           # fare hareketi kare hizi
    "weather_city": "",         # bos = otomatik konum
    "theme": "safir",            # tema paketi kimligi (varsayilan: safir/mavi)
    "hidden_ui": [],            # gizlenen arayuz ogeleri
    "screen_watch": True,       # surekli ekran izleme (son kare hazir, pencere olaylari)
    "screen_watch_fps": 60,     # 0 = alabildigi en yuksek hiz
    "screen_scope": "active",   # active | primary | all
    "accent": "mavi",           # arayuz vurgu rengi (varsayilan: mavi)
    "auto_approve_all": False,  # TAM YETKI: onay isteyen her seyi otomatik onayla (engellenenler hariç)
    "ollama_auto_setup_tried": False,  # Gemini ulasilamazsa YAZILI yedek icin Ollama bir kez otomatik kurulmaya calisildi mi
    "auto_location": True,      # hava durumu icin bilgisayarin konumunu kullan
    "own_browser": True,        # EROAI kendi tarayicisini (gercek sayfa kontrolu) kullansin
    "perms_asked": False,       # ilk acilista izin penceresi gosterildi mi
    "cursor_badge": True,       # fare yaninda "EROAI Yapay Zeka" rozeti
    "barge_in": True,           # EROAI konusurken sen konusursan susar ve seni dinler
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
    "ai_provider_mode": "otomatik",  # otomatik | gemini | ollama | yerel — METIN sohbetinin GERCEKTEN hangi saglayiciya gittigini belirler (ses her zaman Gemini Live)
    "browser_choice": "chrome",  # chrome | edge — EROAI'nin KENDI otomasyon tarayicisi icin tercih (Windows'un varsayilan tarayicisini DEGISTIRMEZ)
    "admin_autostart": False,   # acilista UAC sormadan YONETICI olarak baslasin mi (admin_autostart.py'deki kayitli Gorev Zamanlayicisi gorevi uzerinden) — varsayilan KAPALI, acik onayla kurulur
    "wake_word_enabled": False,  # Build -76: "eroai" uyandirma kelimesi dinleyicisi — varsayilan KAPALI (ayri mikrofon akisi, acik onayla acilir)
    "wake_word_phrase": "eroai",  # dinlenecek uyandirma kelimesi
}
_cache: dict | None = None


def _path():
    from app_paths import data_path

    return data_path("config", "eroai_settings.json")


def _old_path():
    """Eski (SARI donemi) ayar dosyasi -- sadece bir kereye mahsus gocur icin."""
    from app_paths import data_path

    return data_path("config", "sari_settings.json")


def load() -> dict:
    global _cache
    with _lock:
        if _cache is None:
            data = dict(DEFAULTS)
            raw = None
            try:
                raw = json.loads(_path().read_text(encoding="utf-8"))
            except Exception:
                raw = None
            if raw is None:
                # Yeni dosya yok -- eski SARI ayar dosyasi varsa bir kereye
                # mahsus oradan oku, kullanicinin ayarlari kaybolmasin.
                try:
                    old = _old_path()
                    if old.exists():
                        raw = json.loads(old.read_text(encoding="utf-8"))
                except Exception:
                    raw = None
            if isinstance(raw, dict):
                data.update({k: raw[k] for k in DEFAULTS if k in raw})
            # Build -73: eski "chatgpt" ana-beyin modu tamamen kaldirildi (bkz. ai_status.py) --
            # eski bir kurulumdan gocen bu deger varsa sessizce otomatik moda dusur.
            if data.get("ai_provider_mode") == "chatgpt":
                data["ai_provider_mode"] = "otomatik"
            # Build -75: kullanici istegiyle Ollama "ana beyin" secenegi tamamen kaldirildi --
            # TEK bulut/metin saglayicisi artik Gemini. Eski bir kurulumdan gocen "ollama"/
            # "yerel" degeri varsa sessizce Gemini'ye dusur (Ollama modulu silinmedi, sadece
            # ana-beyin olarak secilemiyor).
            if data.get("ai_provider_mode") in ("ollama", "yerel"):
                data["ai_provider_mode"] = "gemini"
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
