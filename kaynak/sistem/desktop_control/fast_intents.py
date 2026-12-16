"""Hizli yol: basit, belirgin komutlar yapay zeka dongusunu (her adimda model + ekran goruntusu) BEKLEMEDEN dogrudan arac olarak calisir.

Ornek: "kendini tam ekrana al", "driverlari tara", "virus taramasi yap", "chrome ac". Eslesmezse None doner ve normal ajan calisir.
Belirsiz/riskli komutlar buraya GIRMEZ; onlar ajan dongusunde dogrulanarak yapilir.
"""
from __future__ import annotations

import re

_TR = str.maketrans("çğıöşüâîûÇĞİÖŞÜ", "cgiosuaiucgiosu")


def fold(s: str) -> str:
    s = (s or "").replace("İ", "i").replace("I", "i")
    return re.sub(r"[^a-z0-9+ ]+", " ", s.lower().translate(_TR)).strip()


def _has(t: str, *words: str) -> bool:
    return any(w in t for w in words)


def match(goal: str) -> dict | None:
    t = " " + re.sub(r"\s+", " ", fold(goal)) + " "
    if len(t) > 90:
        return None                                  # uzun/karmasik is → ajan
    selfish = _has(t, " kendini ", " kendin ", " sari ", " pencereni ", " arayuzu ", " seni ")
    if _has(t, "tam ekran", "ekrani kapla", "buyut", "maximize", "f11") and not selfish:
        mode = "maximize" if _has(t, "buyut", "maximize") and not _has(t, "tam ekran") else "full"
        for word, hint in (("tarayici", "tarayici"), ("browser", "tarayici"), ("youtube", "youtube"), ("chrome", "chrome"), ("edge", "msedge"),
                           ("firefox", "firefox"), ("vlc", "vlc"), ("spotify", "spotify"), ("discord", "discord"), ("steam", "steam"),
                           ("code", "code"), ("explorer", "explorer"), ("oyun", "")):
            if word in t:
                return {"tool": "fullscreen", "args": {"mode": mode, "title": hint}, "label": "tam ekran", "fallback": True}
        if _has(t, "bu pencere", "aktif pencere", "acik pencere", "pencereyi", "tam ekran yap", "tam ekrana al"):
            return {"tool": "fullscreen", "args": {"mode": mode, "title": ""}, "label": "tam ekran", "fallback": True}
    if _has(t, "telefon") and _has(t, "bagla", "baglan", "qr", "uzaktan", "kontrol et", "izle"):
        return {"tool": "set_ui_option", "args": {"option": "phone", "value": "kapat" if _has(t, "kapat", "kes") else "ac"}, "label": "telefon baglantisi"}
    if _has(t, "performans") and _has(t, "mod", "ac", "kapat"):
        return {"tool": "set_ui_option", "args": {"option": "perf", "value": "kapat" if _has(t, "kapat", "kapali") else "ac"}, "label": "performans modu"}
    app = next((a for a in ("spotify", "vlc", "discord") if a in t), "")
    if (app or _has(t, " ses", "sesi")) and not _has(t, "youtube", "video", "mikrofon", "sesli", "sesle", "kaydet") and _has(t, "kis", "azalt", "arttir", "yukselt", "ac ", "kapat", "sessiz", "yap", "sonraki", "onceki", "duraklat", "durdur", "devam"):
        pct = re.search(r"%\s*(\d{1,3})|(\d{1,3})\s*(?:yap|olsun|e al|a al)", t)
        val = (pct.group(1) or pct.group(2)) if pct else ""
        if _has(t, "sonraki", "ileri sar"):
            act = "next"
        elif _has(t, "onceki", "geri sar"):
            act = "prev"
        elif _has(t, "duraklat", "durdur", "devam", "oynat"):
            act = "play_pause"
        elif val:
            act = "volume_set"
        elif _has(t, "sessiz", "sessize"):
            act = "mute"
        elif _has(t, "kis", "azalt", "kapat"):
            act = "volume_down"
        elif _has(t, "arttir", "yukselt", " ac", "yuksek"):
            act = "volume_up"
        else:
            act = ""
        if act and not (act == "volume_down" and _has(t, "ekran", "pencere", "tarayici")):
            return {"tool": "media_control", "args": {"action": act, "app": app, "value": val}, "label": "ses/medya"}
    if _has(t, "rozet", "fare simge", "mouse simge", "imlec simge", "fare yanindaki") and _has(t, "ac", "kapat", "gizle", "goster"):
        on = _has(t, " ac", "goster") and not _has(t, "kapat", "gizle")
        return {"tool": "set_ui_option", "args": {"option": "badge", "value": "ac" if on else "kapat"}, "label": "fare simgesi"}
    if _has(t, "kapat") and _has(t, "tarayici", "chrome", "edge", "firefox") and not _has(t, "sekme", "ses", "ekran", "reklam", "bildirim") and not selfish:
        hint = "tarayici"
        for w, hh in (("chrome", "chrome"), ("edge", "msedge"), ("firefox", "firefox")):
            if w in t:
                hint = hh
        return {"tool": "fullscreen", "args": {"mode": "close", "title": hint}, "label": "pencere kapatma", "fallback": True}
    if _has(t, "tam ekran", "ekrani kapla", "pencereyi buyut", "buyut ") and selfish:
        return {"tool": "ui_window", "args": {"action": "maximize"}, "label": "EROAI penceresi tam ekran"}
    if _has(t, " kucult", "simge durumuna") and selfish:
        return {"tool": "ui_window", "args": {"action": "min"}, "label": "EROAI penceresi kucultuldu"}
    if _has(t, "driver", "surucu") and _has(t, " tara", "kontrol", "bak", "eksik", "var mi", "denetle") and not _has(t, "kur ", "yukle", "guncelle"):
        return {"tool": "pc_care", "args": {"kind": "drivers_check"}, "label": "surucu taramasi"}
    if _has(t, "virus", "defender", "antivirus") and _has(t, "durum", "guncel mi", "acik mi") and not _has(t, "kaldir", "kapat"):
        return {"tool": "pc_care", "args": {"kind": "virus_status"}, "label": "virus korumasi durumu"}
    if _has(t, "virus") and _has(t, " tara", "tarama", "kontrol"):
        return {"tool": "pc_care", "args": {"kind": "virus_scan", "arg": "full" if _has(t, "tam ", "derin") else "quick"}, "label": "virus taramasi"}
    if _has(t, "disk sagligi", "disk durumu", "bilgisayar sagligi", "bilgisayari kontrol et"):
        return {"tool": "pc_care", "args": {"kind": "health"}, "label": "bilgisayar sagligi"}
    m = re.fullmatch(r"\s*([a-z0-9+ ]{2,30}?)\s+(ac|baslat|calistir|ac lutfen)\s*", t)
    if m and not _has(t, "dosya", "klasor", "link", "site", "http", "youtube", "mail", "gmail", "whatsapp web", "sekme"):
        name = re.sub(r" (ni|nu|yi|yu|i|u)$", "", m.group(1).strip())
        if 1 <= len(name.split()) <= 3 and name not in ("bunu", "onu", "sunu", "hepsini"):
            return {"tool": "open_app", "args": {"app_name": name}, "label": f"{name} acildi", "fallback": True}
    return None
