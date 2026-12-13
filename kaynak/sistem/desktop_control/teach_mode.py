"""OGRENME MODU: kullanici bir programi ilk kez gosterirken SARI ekrani izler, fare imlecinin
altindakini/yanindakini Gemini ile 'okur' ve sorulan soruyu cevaplar; kullanici bir dugmenin/alanin
NE ISE YARADIGINI soylerse (ornek: 'bu cikis plaka alani') bunu o PROGRAMA bagli olarak beyne (brain) yazar.
Hicbir sey gizli/sessiz calismaz: sadece SARI acikken ve kullanici 'ogrenme modu' ile baslattiginda isler;
sifre/kisisel veri ALGILANIRSA kaydedilmez (brain.is_secret)."""
from __future__ import annotations

import time

_state = {"on": False, "app": "", "since": 0.0, "notes": 0}


def active_app() -> str:
    try:
        from . import gui

        wins = gui.list_windows(5)
        fg = next((w for w in wins if w.get("foreground")), wins[0] if wins else None)
        return (fg or {}).get("title", "") or (fg or {}).get("process", "")
    except Exception:  # noqa: BLE001
        return ""


def start(app_name: str = "") -> str:
    from . import screen_watch

    app = (app_name or active_app() or "bilinmeyen program").strip()
    _state.update(on=True, app=app, since=time.time(), notes=0)
    screen_watch.get().ensure_started()
    return (f"Öğrenme modu açık: '{app}'. Şimdi programı normal kullan, bir düğmeye/alana basmadan önce ne olduğunu söyle "
            "(örnek: 'bu çıkış için plaka alanı'); SARI dinler ve bu programa özel olarak hafızasına yazar. "
            "'bu ne' dersen SARI fareni izleyip açıklar. Bitince 'öğrenme modunu kapat' de.")


def stop() -> str:
    n, app = _state["notes"], _state["app"]
    _state.update(on=False, app="", since=0.0, notes=0)
    return f"Öğrenme modu kapatıldı ('{app}'). {n} bilgi kaydedildi." if app else "Öğrenme modu zaten kapalıydı."


def status() -> str:
    if not _state["on"]:
        return "Öğrenme modu kapalı."
    return f"Öğrenme modu açık: '{_state['app']}' (açıldığından beri {int(time.time() - _state['since'])} sn, {_state['notes']} bilgi kaydedildi)."


def _cursor_png(radius: int = 170) -> tuple[bytes | None, tuple[int, int] | None]:
    try:
        import io

        import pyautogui
        from PIL import Image, ImageDraw

        from . import gui

        x, y = pyautogui.position()
        img = gui.grab_all_screens()
        l, t, w, h = gui._cap_rect
        cx, cy = x - l, y - t
        box = (max(0, cx - radius), max(0, cy - radius), min(img.width, cx + radius), min(img.height, cy + radius))
        crop = img.crop(box).convert("RGB")
        d = ImageDraw.Draw(crop)
        mx, my = cx - box[0], cy - box[1]
        d.ellipse((mx - 9, my - 9, mx + 9, my + 9), outline=(255, 60, 60), width=3)
        b = io.BytesIO()
        crop.save(b, "PNG")
        return b.getvalue(), (x, y)
    except Exception:  # noqa: BLE001
        return None, None


def explain_cursor(ctx) -> str:
    """Fare imlecinin civarini gorsel olarak aciklar (kirmizi daire = imlec)."""
    png, pos = _cursor_png()
    if not png:
        return "Ekran/fare konumu okunamadı (ekran görüntüsü alınamıyor)."
    ask = getattr(ctx, "vision_ask", None)
    if not ask:
        return "Görsel analiz şu an kullanılamıyor."
    desc = ask("Kirmizi daire isaretli yerdeki (fare imleci) dugme/simge/alan NEDIR ve NE ISE YARAR? "
               "Turkce, 1-2 kisa cumle, dogal konusma dilinde.", [png])
    if _state["on"]:
        from . import brain

        app = _state["app"] or active_app()
        topic = f"{app} - ekrandaki öge ({time.strftime('%H:%M:%S')})"
        if not brain.is_secret(desc):
            st, _ = brain.learn(topic, f"[{app}] Fare ile gösterilen yerde: {desc}", [app])
            if st in ("yeni", "birlesti"):
                _state["notes"] += 1
    return desc


def learn_note(app_name: str, text: str) -> str:
    """Kullanicinin soylediginden ogren: 'bu cikis plaka alani' gibi. Programa bagli brain kaydi."""
    from . import brain

    app = (app_name or _state["app"] or active_app() or "genel").strip()
    text = (text or "").strip()
    if not text:
        return "Öğrenilecek bir şey söylenmedi."
    if brain.is_secret(text):
        return "Bu bilgi şifre/kişisel veri gibi göründüğü için kaydedilmedi."
    topic = f"{app} - {text[:60]}"
    st, msg = brain.learn(topic, f"[{app}] {text}", [app])
    if st in ("yeni", "birlesti") and _state["on"]:
        _state["notes"] += 1
    return msg


def run(kind: str, a: dict, ctx=None) -> str:
    kind = (kind or "").strip()
    if kind in ("baslat", "ac", "on"):
        return start(str(a.get("app", "")))
    if kind in ("bitir", "kapat", "off"):
        return stop()
    if kind == "durum":
        return status()
    if kind == "ogren":
        return learn_note(str(a.get("app", "")), str(a.get("text", "")))
    if kind == "neresi":
        return explain_cursor(ctx) if ctx else "İç hata: bağlam yok."
    return "kind = baslat | bitir | durum | ogren | neresi"
