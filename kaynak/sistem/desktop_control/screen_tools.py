"""
Gorsel (insan gibi) ekran araclari: ogeyi tarifle bul → tikla / uzerine gel / surukle /
kaydirarak ara / bekle / oku; YouTube oynatici kontrolu; dosya secme penceresi.

Hicbir arac "oldu" demez: sonucu gordugu ekranla dogrular veya dogrulayamadigini soyler.
"""

from __future__ import annotations

import os
import re
import time

from . import browser_nav, gui, safety, vision
from .context import ToolContext, ToolResult


# ── yardimcilar ──────────────────────────────────────────────────────────────
_TR = str.maketrans("ığüşöçİĞÜŞÖÇ", "igusocIGUSOC")


def fold(s: str) -> str:
    """Kucuk harf + Turkce karakterleri ASCII'ye indir."""
    return (s or "").translate(_TR).lower().strip()


def _ask(ctx: ToolContext):
    fn = getattr(ctx, "vision_ask", None)
    if not fn:
        raise gui.GuiUnavailable("gorsel analiz (Gemini) bagli degil; API anahtarini kontrol et")
    return fn


_PAY = re.compile(r"\b(odeme|ode|odemeyi|satin al|siparis ver|sepeti onayla|pay now|buy now|purchase|checkout|place order)\b")
_DEL = re.compile(r"\b(sil|silme|kalici sil|hesabi sil|delete|remove account|delete account|permanently)\b")
_XFER = re.compile(r"\b(para gonder|havale|eft|transfer|send money)\b")


def risky_click_reason(desc: str) -> str | None:
    d = fold(desc)
    if _PAY.search(d) or _XFER.search(d):
        return "odeme / para islemi"
    if _DEL.search(d):
        return "silme (geri alinmasi zor)"
    return None


def _guard(ctx: ToolContext, tool: str, desc: str) -> None:
    reason = risky_click_reason(desc)
    if reason:
        safety.gate(ctx.task_id, tool, {"hedef": desc[:120]}, safety.Risk(safety.CONFIRM, reason),
                    f"EROAI su ogeye tiklamak istiyor: '{desc[:120]}'")


def _not_found(desc: str, img=None) -> ToolResult:
    msg = (f"BULUNAMADI: '{desc}' ekranda gorunmuyor. Dene: (1) tarifi degistir (yazan metin, konum, renk); "
           "(2) fareyi ilgili alanin ustune getir (menuler/oynatici kontrolleri hover ile cikar); "
           "(3) scroll_until ile kaydirarak ara; (4) pencere on planda mi kontrol et (focus_window).")
    return ToolResult(msg)


# ── genel araclar ────────────────────────────────────────────────────────────
def find_on_screen(ctx: ToolContext, desc: str, region=None) -> ToolResult:
    ask = _ask(ctx)
    img = gui.grab_image()
    loc = vision.locate(ask, desc, region, img=img)
    if not loc:
        return _not_found(desc)
    return ToolResult(f"'{desc}' {loc.text()}", image=vision.annotate(img, loc))


def click_element(ctx: ToolContext, desc: str, button: str = "left", clicks: int = 1, region=None) -> ToolResult:
    _guard(ctx, "click_element", desc)
    ask = _ask(ctx)
    loc = vision.locate(ask, desc, region)
    if not loc:
        return _not_found(desc)
    if loc.confidence < 0.35:
        return ToolResult(f"Dusuk guven ({loc.confidence:.0%}); TIKLANMADI: '{desc}' {loc.text()}. "
                          "Tarifi netlestir veya zoom_screen ile yakindan bak.")
    res = gui.click(loc.x, loc.y, button, clicks)
    return ToolResult(f"'{desc}' {loc.text()} → {res}")


def hover_element(ctx: ToolContext, desc: str, region=None) -> ToolResult:
    ask = _ask(ctx)
    loc = vision.locate(ask, desc, region)
    if not loc:
        return _not_found(desc)
    return ToolResult(f"'{desc}' {loc.text()} → {gui.move(loc.x, loc.y)} (tiklanmadi)")


def drag_element(ctx: ToolContext, src: str, dst: str) -> ToolResult:
    _guard(ctx, "drag_element", src)
    _guard(ctx, "drag_element", dst)
    ask = _ask(ctx)
    img = gui.grab_image()
    a = vision.locate(ask, src, img=img)
    if not a:
        return _not_found(src)
    b = vision.locate(ask, dst, img=img)
    if not b:
        return _not_found(dst)
    res = gui.drag(a.x, a.y, b.x, b.y)
    return ToolResult(f"'{src}' → '{dst}' surukleme: {res}")


def scroll_until(ctx: ToolContext, desc: str, direction: str = "down", max_scrolls: int = 8,
                 amount: int = 5, x=None, y=None) -> ToolResult:
    ask = _ask(ctx)
    sign = -1 if fold(direction) in ("down", "asagi", "alt") else 1
    px, py = (x, y) if x is not None and y is not None else (500, 550)
    n = max(1, min(25, int(max_scrolls or 8)))
    for i in range(n + 1):
        safety.check_stop()
        loc = vision.locate(ask, desc, refine=False)
        if loc:
            return ToolResult(f"'{desc}' {i} kaydirmadan sonra {loc.text()}")
        if i < n:
            gui.scroll(sign * max(1, int(amount or 5)), px, py)
            time.sleep(0.45)
    return ToolResult(f"BULUNAMADI: '{desc}' {n} kaydirmada gorunmedi. Yonu/alani degistir veya tarifi netlestir.")


def wait_for_element(ctx: ToolContext, desc: str, timeout: float = 20.0, gone: bool = False) -> ToolResult:
    ask = _ask(ctx)
    end = time.time() + max(2.0, min(60.0, float(timeout or 20)))
    while time.time() < end:
        safety.check_stop()
        loc = vision.locate(ask, desc, refine=False)
        if gone and not loc:
            return ToolResult(f"'{desc}' ekrandan kayboldu.")
        if loc and not gone:
            return ToolResult(f"'{desc}' gorundu: {loc.text()}")
        time.sleep(1.2)
    return ToolResult(f"ZAMAN ASIMI: '{desc}' {'kaybolmadi' if gone else 'gorunmedi'} ({int(timeout)} sn).")


def read_screen(ctx: ToolContext, question: str, region=None) -> str:
    return vision.read_screen(_ask(ctx), question or "Ekranda ne var? Gorunen metinleri ve ana ogeleri ozetle.", region)


def zoom_screen(ctx: ToolContext, x: float, y: float, size: float = 200) -> ToolResult:
    half = max(30.0, min(500.0, float(size) / 2))
    return ToolResult(f"({x:.0f},{y:.0f}) etrafi yakinlastirildi.", image=vision.zoom_image(float(x), float(y), half))


# ── YouTube ──────────────────────────────────────────────────────────────────
_PLAYER = "YouTube video oynaticisinin kendisi (video goruntusu alani, kontrol cubugu degil)"
_VOL_Q = ("YouTube oynaticisinin sol alt kontrol cubugundaki hoparlor/ses simgesine bak. Simge SESSIZE alinmis mi "
          "(hoparlorun uzerinde capraz cizgi veya X var) yoksa ses ACIK mi (ses dalgalari var)? "
          "Kontrol cubugu gorunmuyorsa BELIRSIZ. Yalnizca bir kelime yaz: SESSIZ, ACIK veya BELIRSIZ.")
_PLAY_Q = ("YouTube oynaticisinin sol alttaki oynat/duraklat dugmesine bak. Iki dikey cubuk gorunuyorsa video OYNUYOR; "
           "ucgen (oynat simgesi) gorunuyorsa video DURAKLATILMIS. Kontrol cubugu gorunmuyorsa BELIRSIZ. "
           "Yalnizca bir kelime yaz: OYNUYOR, DURAKLATILMIS veya BELIRSIZ.")
_FS_Q = "Video tam ekran modunda mi (tarayici sekmeleri/adres cubugu gorunmuyor)? Yalnizca EVET veya HAYIR yaz."

# anahtar → (dugme tarifi, durum sorusu, istenen durum, klavye yedegi, aciklama)
YT_ACTIONS: dict[str, tuple[str, str | None, str | None, str | None, str]] = {
    "mute": ("oynatici kontrol cubugunun sol tarafindaki hoparlor/ses simgesi", _VOL_Q, "SESSIZ", "m", "ses kapatildi"),
    "unmute": ("oynatici kontrol cubugunun sol tarafindaki hoparlor/ses simgesi", _VOL_Q, "ACIK", "m", "ses acildi"),
    "pause": ("oynatici kontrol cubugunun sol altindaki oynat/duraklat dugmesi", _PLAY_Q, "DURAKLATILMIS", "k", "video duraklatildi"),
    "play": ("oynatici kontrol cubugunun sol altindaki oynat/duraklat dugmesi", _PLAY_Q, "OYNUYOR", "k", "video oynatiliyor"),
    "fullscreen": ("oynatici kontrol cubugunun sag altindaki tam ekran dugmesi", _FS_Q, "EVET", "f", "tam ekran"),
    "exit_fullscreen": ("oynatici kontrol cubugunun sag altindaki tam ekrandan cik dugmesi", _FS_Q, "HAYIR", "f", "tam ekrandan cikildi"),
    "next": ("oynatici kontrol cubugundaki 'sonraki video' dugmesi (oynat dugmesinin yaninda)", None, None, "shift+n", "sonraki video"),
    "captions": ("oynatici kontrol cubugundaki altyazi (CC) dugmesi", None, None, "c", "altyazi dugmesi"),
    "skip_ad": ("'Reklami atla' / 'Skip ad' dugmesi", None, None, None, "reklam atlandi"),
}
YT_ALIASES = {
    "sesi_kapat": "mute", "sessiz": "mute", "sessize_al": "mute", "sesi_ac": "unmute", "sessizi_kapat": "unmute",
    "duraklat": "pause", "durdur": "pause", "oynat": "play", "devam": "play", "devam_et": "play",
    "tam_ekran": "fullscreen", "tam_ekrandan_cik": "exit_fullscreen", "sonraki": "next",
    "altyazi": "captions", "reklami_atla": "skip_ad", "reklam_atla": "skip_ad",
}


def _yt_action_key(action: str) -> str | None:
    a = fold(action).replace(" ", "_").replace("-", "_")
    return a if a in YT_ACTIONS else YT_ALIASES.get(a)


def parse_state(text: str, allowed: tuple[str, ...]) -> str:
    t = fold(text).upper()
    for a in allowed:
        if re.search(r"\b" + re.escape(fold(a).upper()) + r"\b", t):
            return a
    return "BELIRSIZ"


def _yt_window() -> dict | None:
    wins = [w for w in gui.list_windows(200) if "youtube" in (w.get("title") or "").lower()]
    return browser_nav.pick_browser_window(wins, browser_nav._foreground_hwnd())


def _hover_player(ask) -> bool:
    """Fareyi videonun uzerine getirir (TIKLAMAZ — videoya tiklamak duraklatir) → kontroller gorunur."""
    loc = vision.locate(ask, _PLAYER, refine=False)
    if not loc:
        return False
    x1, y1, x2, y2 = loc.box
    tx, ty = (x1 + x2) / 2, y1 + (y2 - y1) * 0.72
    gui.move(tx, ty)
    time.sleep(0.12)
    gui.move(tx + 6, ty + 3)
    time.sleep(0.35)
    return True


_VOL_SLIDER = ("YouTube oynaticisinin ses simgesinin yaninda acilan YATAY ses seviyesi kaydirma cubugu (cizgi + yuvarlak topuz); "
               "cubugun tum uzunlugunu kapsayan kutu")
_VOL_PCT_Q = ("YouTube ses kaydirma cubugunda topuz cubugun ne kadarinda? Sol uc 0, sag uc 100. "
              "Yalnizca 0 ile 100 arasi bir sayi yaz; goremiyorsan BELIRSIZ yaz.")


def parse_volume_action(action: str):
    """'ses_kis', 'volume_down' → ('delta', -25); 'volume_30' / 'sesi 30 yap' → ('set', 30); aksi None."""
    a = fold(action).replace("-", "_").replace(" ", "_")
    m = re.search(r"(\d{1,3})", a)
    if any(k in a for k in ("volume", "ses_seviye", "sesi_")) and m and not any(k in a for k in ("kapat", "mute")):
        return ("set", max(0, min(100, int(m.group(1)))))
    if a in ("volume_down", "ses_kis", "sesi_kis", "sesi_azalt", "ses_azalt", "kis", "alcalt", "sesi_alcalt"):
        return ("delta", -25)
    if a in ("volume_up", "ses_arttir", "sesi_arttir", "sesi_yukselt", "ses_yukselt", "sesi_artir", "ses_artir", "sesi_ac_biraz"):
        return ("delta", 25)
    return None


def _youtube_volume(ctx: ToolContext, mode: str, val: int) -> ToolResult:
    """Ses cubugunu GORUP ayarlar: ses simgesine gel → kaydirma cubugu acilir → istenen yere tikla → dogrula."""
    ask = _ask(ctx)
    win = _yt_window()
    if not win:
        return ToolResult("YouTube sayfasi acik tarayici penceresinde gorunmuyor; once videoyu ac veya sekmeyi sec.")
    gui.focus_hwnd(win["hwnd"])
    time.sleep(0.2)
    if not _hover_player(ask):
        return ToolResult("Video oynatici ekranda bulunamadi; once bir video ac.")
    icon = vision.locate(ask, YT_ACTIONS["mute"][0])
    if not icon:
        return _not_found("ses simgesi")
    gui.move(icon.x, icon.y)                 # uzerine gelince ses cubugu acilir
    time.sleep(0.6)
    sl = vision.locate(ask, _VOL_SLIDER)
    if not sl:
        gui.press_keys("down" if (mode == "delta" and val < 0) or (mode == "set" and val < 50) else "up")
        return ToolResult("Ses cubugu gorunmedi; klavye ok tusu gonderildi (dogrulanamadi). Ekrani kontrol et.")
    x1, y1, x2, y2 = sl.box
    m = re.search(r"\d{1,3}", vision.read_screen(ask, _VOL_PCT_Q) or "")
    now = int(m.group(0)) if m else None
    if mode == "delta":
        base = now if now is not None else 50
        target = max(0, min(100, base + val))
    else:
        target = val
    tx = x1 + (x2 - x1) * target / 100.0
    gui.click(tx, (y1 + y2) / 2)
    time.sleep(0.4)
    try:
        from . import store

        store.save_playbook("youtube sesi ayarla kis arttir", [
            "video uzerine fareyi getir (tiklama!)", "ses simgesinin uzerine gel → yatay ses cubugu acilir",
            "cubuk uzerinde istenen yuzdeye tikla (sol=0, sag=100)", "ses yuzdesini ekrandan dogrula"], True,
            f"hedef %{target}")
    except Exception:
        pass
    return ToolResult(f"Ses cubugu %{target} civarina ayarlandi" + (f" (onceki ~%{now})" if now is not None else "")
                      + ". Ekran goruntusunden kontrol et.")


def _own_browser_media(action: str) -> str | None:
    """EROAI tarayicisi acik ve sayfada video varsa, ekrana bakmadan dogrudan <video> uzerinden yap."""
    try:
        from . import eroai_browser

        if not eroai_browser.enabled() or not eroai_browser._port_open(eroai_browser.PORT):
            return None
        b = eroai_browser.get()
        if not b or not eroai_browser.parse_media(action):
            return None
        r = b.media(action)
        return None if r.startswith("Hata") else "[EROAI tarayicisi] " + r
    except Exception:
        return None


def youtube_control(ctx: ToolContext, action: str) -> ToolResult:
    own = _own_browser_media(action)
    if own:
        return ToolResult(own)
    vol = parse_volume_action(action)
    if vol:
        return _youtube_volume(ctx, vol[0], vol[1])
    key = _yt_action_key(action)
    if not key:
        return ToolResult("Bilinmeyen YouTube eylemi. Gecerli: " + ", ".join(sorted(YT_ACTIONS)) +
                          " (ayrica: ses_kis, ses_arttir, volume_30 (yuzde), sesi_kapat, sesi_ac, duraklat, oynat, tam_ekran, sonraki, altyazi, reklami_atla)")
    ask = _ask(ctx)
    win = _yt_window()
    if not win:
        return ToolResult("YouTube sayfasi acik tarayici penceresinde gorunmuyor (aktif sekme YouTube degil olabilir). "
                          "browser_tab ile sekmeyi sec veya youtube_search/browser_navigate ile ac.")
    gui.focus_hwnd(win["hwnd"])
    time.sleep(0.2)
    btn, question, want, hotkey, done = YT_ACTIONS[key]
    states = {"mute": ("SESSIZ", "ACIK"), "unmute": ("SESSIZ", "ACIK"), "pause": ("OYNUYOR", "DURAKLATILMIS"),
              "play": ("OYNUYOR", "DURAKLATILMIS"), "fullscreen": ("EVET", "HAYIR"),
              "exit_fullscreen": ("EVET", "HAYIR")}.get(key, ())

    if not _hover_player(ask):
        return ToolResult("Video oynatici ekranda bulunamadi; bu bir izleme sayfasi degil olabilir (arama sonuclari gibi). "
                          "Once bir video ac.")

    def state() -> str:
        if not question:
            return "BELIRSIZ"
        return parse_state(vision.read_screen(ask, question), states)

    if question:
        before = state()
        if before == want:
            return ToolResult(f"Zaten istenen durumda ({done}); islem yapilmadi.")

    loc = vision.locate(ask, btn)
    if not loc:
        if hotkey:      # dugme gorunmuyor → klavye kisayolu (YouTube kisayollari)
            gui.press_keys(hotkey)
            time.sleep(0.4)
            after = state()
            if question and after == want:
                return ToolResult(f"Tamam: {done} (dugme gorunmedi; klavye kisayoluyla yapildi, ekranda dogrulandi).")
            return ToolResult(f"Dugme bulunamadi; '{hotkey}' kisayolu gonderildi, durum dogrulanamadi ({after}). Ekrani kontrol et.")
        return _not_found(btn)
    gui.click(loc.x, loc.y)
    time.sleep(0.5)
    if not question:
        return ToolResult(f"Tiklandi: {done}. Sonucu ekran goruntusunden kontrol et (otomatik dogrulama yok).")
    _hover_player(ask)
    after = state()
    if after == want:
        return ToolResult(f"Tamam: {done} (ekranda dogrulandi).")
    if hotkey:
        gui.press_keys(hotkey)       # tiklama sayfaya odak verdi; kisayol artik oynaticida calisir
        time.sleep(0.45)
        _hover_player(ask)
        again = state()
        if again == want:
            return ToolResult(f"Tamam: {done} (once dugme, sonra klavye kisayoluyla; ekranda dogrulandi).")
        return ToolResult(f"UYARI: {done} dogrulanamadi (son durum: {again}). Ekran goruntusune bak; gerekirse tekrar dene.")
    return ToolResult(f"UYARI: {done} dogrulanamadi (durum: {after}).")


# ── Dosya secme penceresi (yukleme / kaydetme) ──────────────────────────────
_SECRET_HINTS = ("\\.ssh\\", "\\.aws\\", "\\.gnupg\\", "\\login data", "\\cookies", "\\local state", "\\web data",
                 "\\.env", "api_keys.json", "\\config\\api_keys", "\\ntds", "\\sam", "id_rsa", "id_ed25519",
                 "wallet.dat", "\\credentials", "\\passwords")


def is_secret_path(path: str) -> bool:
    p = ("\\" + path.replace("/", "\\").lower())
    return any(h in p for h in _SECRET_HINTS)


def _foreground_is_file_dialog() -> bool:
    try:
        import win32gui

        h = win32gui.GetForegroundWindow()
        return win32gui.GetClassName(h) == "#32770"
    except Exception:
        return False


def file_dialog_fill(ctx: ToolContext, path: str, save: bool = False) -> ToolResult:
    p = (path or "").strip().strip('"')
    if not p:
        return ToolResult("Dosya yolu bos.")
    p = os.path.expandvars(os.path.expanduser(p))
    if not save and not os.path.exists(p):
        return ToolResult(f"Dosya bulunamadi: {p}")
    if is_secret_path(p):
        return ToolResult("REDDEDILDI: bu dosya gizli anahtar/sifre/cerez verisi icerebilir; internete yuklenmez.")
    if not _foreground_is_file_dialog():
        return ToolResult("On planda bir dosya secme/kaydetme penceresi yok. Once sitedeki 'Yukle/Dosya sec' dugmesine tikla, "
                          "pencere acilinca tekrar cagir.")
    safety.gate(ctx.task_id, "file_dialog_fill", {"path": p}, safety.Risk(safety.CONFIRM, "dosya yukleme"),
                f"EROAI su dosyayi sececek: {p}")
    previous = ""
    try:
        previous = gui.get_clipboard()
    except Exception:
        pass
    try:
        gui.set_clipboard(p)
        gui.press_keys("ctrl+v")
        time.sleep(0.15)
        gui.press_keys("enter")
    finally:
        try:
            if previous:
                time.sleep(0.2)
                gui.set_clipboard(previous)
        except Exception:
            pass
    for _ in range(12):
        time.sleep(0.25)
        if not _foreground_is_file_dialog():
            return ToolResult(f"Dosya penceresi kapandi; secilen: {p}. Sitenin dosyayi aldigini ekrandan dogrula.")
    # Dosya adi alani odakta degildi → gorerek tikla ve tekrar dene
    if getattr(ctx, "vision_ask", None):
        loc = vision.locate(ctx.vision_ask, "pencerenin altindaki 'Dosya adi' metin kutusu")
        if loc:
            gui.click(loc.x, loc.y)
            gui.press_keys("ctrl+a")
            gui.type_text(p, press_enter=True)
            time.sleep(1.0)
            if not _foreground_is_file_dialog():
                return ToolResult(f"Dosya penceresi kapandi; secilen: {p}. Sitenin dosyayi aldigini ekrandan dogrula.")
    return ToolResult("UYARI: dosya penceresi hala acik; yol yazilamadi. Ekrana bak ve elle tamamla.")
