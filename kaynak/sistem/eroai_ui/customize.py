"""
SARI'nin KENDI arayuzunu degistirebilmesi (guvenli, geri alinabilir).

- Degisiklikler orijinal dosyalara DEGIL, veri klasorundeki `ui_custom` katmanina yazilir.
  Katmani silmek (ui_restore) orijinal arayuze doner; orijinal dosyalar hic bozulmaz.
- Yalnizca arayuz dosyalari duzenlenebilir (index.html, style.css, app.js, pages.js).
- Degisiklikten sonra arayuzde JavaScript hatasi olursa 90 sn icinde katman OTOMATIK geri alinir.
- Ayrica kolay secenekler: hava durumu sehri, vurgu rengi.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

ALLOWED = ("index.html", "style.css", "app.js", "pages.js")
AUTO_REVERT_WINDOW = 90.0

ACCENTS = {
    "altin": ("#ffc21a", "#ffd84d", "#ff9f0a", "#a9780f"), "sari": ("#ffc21a", "#ffd84d", "#ff9f0a", "#a9780f"),
    "mavi": ("#3aa0ff", "#6cc0ff", "#1f7ae0", "#16508f"), "yesil": ("#37e06a", "#7dff9f", "#1fb04a", "#176f33"),
    "kirmizi": ("#ff4d4d", "#ff7a7a", "#d63030", "#8f1f1f"), "mor": ("#a66bff", "#c49bff", "#7b3fe0", "#4f2a91"),
    "turuncu": ("#ff8a1f", "#ffae5c", "#e06a00", "#8f4400"), "pembe": ("#ff5fa8", "#ff8fc2", "#e03587", "#8f2255"),
    "turkuaz": ("#1fd1c4", "#6ff0e6", "#10a89d", "#0b6b64"), "beyaz": ("#e8e8e8", "#ffffff", "#bdbdbd", "#7a7a7a"),
}

_last_edit = 0.0
_reload_cb = None


def overlay_dir() -> Path:
    from app_paths import data_path

    d = data_path("ui_custom", ".keep").parent
    d.mkdir(parents=True, exist_ok=True)
    return d


def builtin_dir() -> Path:
    return Path(__file__).resolve().parent / "web"


def set_reload_callback(fn) -> None:
    global _reload_cb
    _reload_cb = fn


def _notify() -> None:
    if _reload_cb:
        try:
            _reload_cb()
        except Exception:
            pass


def check_name(name: str) -> str:
    n = (name or "").strip().replace("\\", "/").split("/")[-1]
    if n not in ALLOWED:
        raise ValueError(f"Yalnizca su arayuz dosyalari duzenlenebilir: {', '.join(ALLOWED)}")
    return n


def overlay_file(name: str) -> Path | None:
    """Sunucu icin: katmanda varsa o dosya (EROAI_UI_SAFE=1 ise katman yok sayilir)."""
    import os

    if os.environ.get("EROAI_UI_SAFE") == "1" or os.environ.get("SARI_UI_SAFE") == "1" or name not in ALLOWED:
        return None
    f = overlay_dir() / name
    return f if f.is_file() else None


def read(name: str) -> str:
    n = check_name(name)
    f = overlay_file(n) or (builtin_dir() / n)
    return f.read_text(encoding="utf-8")


def edit(name: str, old: str, new: str, replace_all: bool = False) -> str:
    global _last_edit
    n = check_name(name)
    if not old:
        raise ValueError("old (degisecek birebir metin) bos.")
    text = read(n)
    cnt = text.count(old)
    if cnt == 0:
        raise ValueError("old metni dosyada bulunamadi (birebir eslesmeli; once ui_read ile bak).")
    if cnt > 1 and not replace_all:
        raise ValueError(f"old metni {cnt} yerde geciyor; daha uzun/benzersiz yap veya replace_all=true ver.")
    out = text.replace(old, new) if replace_all else text.replace(old, new, 1)
    if n == "app.js" or n == "pages.js":
        if out.count("{") != out.count("}") or out.count("(") != out.count(")"):
            raise ValueError("Degisiklik parantez/suslu parantez dengesini bozuyor; reddedildi.")
    d = overlay_dir()
    hist = d / "_history"
    hist.mkdir(exist_ok=True)
    cur = d / n
    if cur.is_file():
        (hist / f"{int(time.time())}_{n}").write_text(cur.read_text(encoding="utf-8"), encoding="utf-8")
    cur.write_text(out, encoding="utf-8")
    _last_edit = time.time()
    _notify()
    return f"{n} guncellendi ({cnt if replace_all else 1} yer). Arayuz yeniden yukleniyor; JS hatasi olursa otomatik geri alinir."


def restore(name: str = "") -> str:
    d = overlay_dir()
    names = [check_name(name)] if name else list(ALLOWED)
    n = 0
    for nm in names:
        f = d / nm
        if f.is_file():
            f.unlink()
            n += 1
    _notify()
    return f"{n} dosya orijinaline dondu." if n else "Geri alinacak degisiklik yok."


def has_changes() -> bool:
    return any((overlay_dir() / n).is_file() for n in ALLOWED)


def report_js_error(msg: str) -> bool:
    """Arayuz JS hatasi bildirdi: yeni bir degisiklikten hemen sonraysa katmani geri al."""
    if has_changes() and time.time() - _last_edit < AUTO_REVERT_WINDOW:
        restore()
        print(f"[SARI] Arayuz degisikligi hata verdi, geri alindi: {str(msg)[:150]}")
        return True
    return False


# ── Kolay secenekler ─────────────────────────────────────────────────────────
THEME_NAMES = {
    "altin": "Altin (varsayilan)", "safir": "Safir mavisi", "zumrut": "Zumrut yesili", "yakut": "Yakut kirmizisi",
    "ametist": "Ametist moru", "gunes": "Gun batimi", "okyanus": "Okyanus", "neon": "Neon", "cam": "Cam (buzlu)",
    "minimal": "Minimal (sade)",
}
_THEME_ALIAS = {
    "altin": ("altin", "sari", "varsayilan", "default", "gold"), "safir": ("safir", "mavi", "blue"),
    "zumrut": ("zumrut", "yesil", "green"), "yakut": ("yakut", "kirmizi", "red"), "ametist": ("ametist", "mor", "purple"),
    "gunes": ("gunes", "gun batimi", "turuncu", "orange"), "okyanus": ("okyanus", "turkuaz", "deniz"),
    "neon": ("neon", "siber", "cyber"), "cam": ("cam", "buzlu", "glass", "seffaf"), "minimal": ("minimal", "sade", "duz", "flat", "gri"),
}
# arayuz ogesi kimligi -> (aciklama, anahtar kelimeler); JS tarafindaki HIDEABLE ile ayni kimlikler
HIDEABLE_IDS = {
    "sistem": ("sistem durumu karti", ("sistem", "cpu", "ram", "islemci")), "saat": ("saat ve tarih", ("saat", "tarih")),
    "hava": ("hava durumu", ("hava",)), "avatar": ("merkez avatar ve halkalar", ("avatar", "robot", "halka", "orta", "merkez")),
    "baslik": ("SARI yazisi ve alt baslik", ("baslik", "yazi", "isim", "wordmark")),
    "mikrofon": ("mikrofon cubugu", ("mikrofon", "mik", "ses cubugu", "dalga")), "hizli": ("hizli eylem kartlari", ("hizli", "kart", "eylem", "program ac")),
    "sohbet": ("sohbet paneli", ("sohbet", "chat", "konusma")), "yan": ("sol menu", ("yan", "sol menu", "menu", "sidebar")),
    "profil": ("profil karti", ("profil",)), "sekmeler": ("ust sekmeler", ("sekme", "ust", "nav")), "marka": ("sol ust logo", ("marka", "logo")),
    "cevrimici": ("cevrimici gostergesi", ("cevrimici", "online")), "durum": ("alt durum cubugu", ("durum cubugu", "alt cubuk", "alt", "statusbar")),
    "fps": ("FPS ve ping", ("fps", "ping")),
}


def _fold(v: str) -> str:
    return (v or "").strip().lower().translate(str.maketrans("ığüşöçİâîû", "igusociaiu"))


def parse_theme(value: str):
    v = _fold(value)
    for tid, al in _THEME_ALIAS.items():
        if v == tid or v in al:
            return tid
    for tid, al in _THEME_ALIAS.items():
        if any(a in v for a in al) and tid != "altin":
            return tid
    return None


def parse_hideable(value: str) -> list:
    v = _fold(value)
    if v in HIDEABLE_IDS:
        return [v]
    out = []
    # tam esleme once, sonra kelime icerme
    for k, (_, kws) in HIDEABLE_IDS.items():
        if v in kws:
            out.append(k)
    if out:
        return out
    for k, (_, kws) in HIDEABLE_IDS.items():
        if any(w in v for w in kws if len(w) > 2):
            out.append(k)
    return out

def parse_accent(value: str) -> str:
    v = (value or "").strip().lower()
    tr = str.maketrans("ığüşöçİ", "igusocI")
    v = v.translate(tr)
    if v in ACCENTS:
        return v
    if re.fullmatch(r"#[0-9a-f]{6}", v):
        return v
    for k in ACCENTS:
        if k in v:
            return k
    raise ValueError("Renk anlasilamadi. Su adlardan birini kullan: " + ", ".join(sorted(set(ACCENTS))) + " veya #rrggbb.")


def set_option(ui, option: str, value: str) -> str:
    from desktop_control import settings

    opt = (option or "").strip().lower().replace(" ", "_")
    if opt in ("weather_city", "hava_durumu", "hava_durumu_sehri", "sehir", "weather"):
        city = (value or "").strip()
        settings.set_value("weather_city", city)
        if ui is not None and hasattr(ui, "refresh_weather"):
            ui.refresh_weather()
        return f"Hava durumu sehri: {city or 'otomatik konum'}."
    if opt in ("perf", "performans", "performance"):
        on = _fold(value) in ("ac", "acik", "on", "true", "1", "aktif", "evet")
        settings.set_value("perf_mode", on)
        if ui is not None and hasattr(ui, "push_settings"):
            ui.push_settings()
        return "Performans modu " + ("ACIK: animasyonlar durdu, tam hiz." if on else "KAPALI.")
    if opt in ("phone", "telefon", "remote", "uzaktan"):
        from . import remote

        if _fold(value) in ("kapat", "kapali", "off", "false", "0"):
            remote.stop()
            settings.set_value("remote_enabled", False)
            return "Telefon bağlantısı kapatıldı."
        addr = remote.start(ui)
        settings.set_value("remote_enabled", True)
        return ("Telefon bağlantısı AÇIK (aynı Wi-Fi). Adres: " + addr + " — Ayarlar > Hesaplar ve Profil > Telefon bağlantısı kartında QR kodu var. "
                "İlk bağlanan telefonu bilgisayarda onaylaman gerekir.")
    if opt in ("badge", "rozet", "cursor_badge", "fare_simgesi", "fare_rozeti"):
        on = _fold(value) in ("ac", "acik", "on", "true", "1", "goster", "aktif", "evet")
        settings.set_value("cursor_badge", on)
        if ui is not None:
            getattr(ui, "set_badge_enabled", lambda *_: None)(on)
            if hasattr(ui, "push_settings"):
                ui.push_settings()
        return "Fare yanindaki SARI simgesi " + ("ACIK." if on else "KAPALI.")
    if opt in ("theme", "tema", "tasarim", "gorunum_temasi", "tema_paketi"):
        tid = parse_theme(value)
        if tid is None:
            # tema adi degil, renk adi olabilir
            try:
                a = parse_accent(value)
            except ValueError:
                raise ValueError("Tema anlasilamadi. Temalar: " + ", ".join(THEME_NAMES))
            settings.set_value("accent", a)
            if ui is not None and hasattr(ui, "push_settings"):
                ui.push_settings()
            return f"Arayuz rengi: {a}."
        settings.set_value("theme", "" if tid == "altin" else tid)
        settings.set_value("accent", "")
        if ui is not None and hasattr(ui, "push_settings"):
            ui.push_settings()
        return f"Tema degisti: {THEME_NAMES[tid]}."
    if opt in ("hide", "gizle", "show", "goster", "ui_visibility", "gorunurluk"):
        show = opt in ("show", "goster")
        cur = list(settings.get("hidden_ui") or [])
        v = _fold(value)
        if v.startswith("!"):
            show, v = True, v[1:].strip()
        if v in ("hepsi", "hepsini", "tum", "tumu", "all", "sifirla", "reset"):
            ids = list(HIDEABLE_IDS) if not show else []
        else:
            ids = parse_hideable(v)
            if not ids:
                raise ValueError("Oge anlasilamadi. Ogeler: " + ", ".join(f"{k} ({a[0]})" for k, a in HIDEABLE_IDS.items()))
        if show and (v in ("hepsi", "hepsini", "tum", "tumu", "all", "sifirla", "reset")):
            cur = []
        elif show:
            cur = [x for x in cur if x not in ids]
        else:
            cur = cur + [x for x in ids if x not in cur]
        settings.set_value("hidden_ui", cur)
        if ui is not None and hasattr(ui, "push_settings"):
            ui.push_settings()
        return ("Gosterilen: " if show else "Gizlenen: ") + (", ".join(ids) if ids else "hepsi") + ". Gizli ogeler: " + (", ".join(cur) or "yok")
    if opt in ("accent", "renk", "vurgu", "tema_rengi"):
        a = parse_accent(value)
        settings.set_value("accent", a)
        if ui is not None and hasattr(ui, "push_settings"):
            ui.push_settings()
        return f"Arayuz rengi: {a}."
    raise ValueError("Bilinmeyen secenek. Kullanilabilir: weather_city, accent (renk), theme (tema), hide / show (arayuz ogesi gizle/goster).")
