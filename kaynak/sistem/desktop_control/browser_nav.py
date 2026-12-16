"""
Tarayicida gezinme: ACIK sekmeyi yeniden kullanir (her adreste yeni pencere/sekme acmaz).

Yontem (insan gibi): tarayici penceresini one getir → Ctrl+L → adresi yapistir → Enter.
Yeni sekme YALNIZCA new_tab=True ise (Ctrl+T) acilir. Acik tarayici yoksa baslatilir.
Sonuc dogrulanir: pencere basligi degismediyse bunu acikca soyler.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time

from . import gui, safety

IS_WIN = sys.platform == "win32"

BROWSER_PROCS = ("chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe")
PREFERRED = ("chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe")

# Tarayici kisayollari (hepsi Chrome/Edge/Firefox'ta ortak)
TAB_SHORTCUTS = {
    "yeni_sekme": "ctrl+t", "sekmeyi_kapat": "ctrl+w", "kapatilani_ac": "ctrl+shift+t",
    "sonraki_sekme": "ctrl+tab", "onceki_sekme": "ctrl+shift+tab",
    "geri": "alt+left", "ileri": "alt+right", "yenile": "f5", "sert_yenile": "ctrl+shift+r",
    "indirilenler": "ctrl+j", "gecmis": "ctrl+h", "yer_imleri": "ctrl+shift+o",
    "sayfada_ara": "ctrl+f", "yakinlastir": "ctrl+=", "uzaklastir": "ctrl+-",
    "yakin_sifirla": "ctrl+0", "tam_ekran": "f11", "gizli_pencere": "ctrl+shift+n",
    "adres_cubugu": "ctrl+l", "sayfa_basi": "home", "sayfa_sonu": "end",
    "yeni_pencere": "ctrl+n", "yazdir": "ctrl+p", "kaydet": "ctrl+s",
}


def normalize_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if re.match(r"^[a-z][a-z0-9+.-]*://", u, re.I):
        return u
    if " " in u or "." not in u:          # arama ifadesi
        from urllib.parse import quote_plus

        return "https://www.google.com/search?q=" + quote_plus(u)
    return "https://" + u


def is_own_window(title: str) -> bool:
    t = (title or "").strip()
    return t == "EROAI" or t.startswith("EROAI v3") or t.startswith("EROAI —") or t.startswith("EROAI -")


def pick_browser_window(wins: list[dict], foreground_hwnd: int | None = None,
                        prefer: str = "") -> dict | None:
    """Pencere listesinden (z-sirasi: en ustteki once) kullanilacak tarayici penceresini secer."""
    cands = [w for w in wins
             if (w.get("process") or "").lower() in BROWSER_PROCS and not is_own_window(w.get("title", ""))]
    if not cands:
        return None
    if foreground_hwnd:
        for w in cands:
            if w["hwnd"] == foreground_hwnd:
                return w
    pref = (prefer or "").lower()
    if pref:
        pref = pref if pref.endswith(".exe") else pref + ".exe"
        for w in cands:
            if (w.get("process") or "").lower() == pref:
                return w
    for name in PREFERRED:
        for w in cands:
            if (w.get("process") or "").lower() == name:
                return w
    return cands[0]


def _foreground_hwnd() -> int | None:
    if not IS_WIN:
        return None
    try:
        import win32gui

        return int(win32gui.GetForegroundWindow())
    except Exception:
        return None


def _title_of(hwnd: int) -> str:
    try:
        import win32gui

        return win32gui.GetWindowText(hwnd) or ""
    except Exception:
        return ""


def find_window(prefer: str = "") -> dict | None:
    if not IS_WIN:
        return None
    return pick_browser_window(gui.list_windows(200), _foreground_hwnd(), prefer)


def _launch(url: str) -> str:
    """Hic tarayici penceresi yoksa Chrome'u (yoksa varsayilan tarayiciyi) adresle baslatir."""
    from . import power_tools

    chrome = power_tools.find_chrome()
    if chrome:
        subprocess.Popen([chrome, url])
        return "Chrome baslatildi"
    try:
        from actions.platform_utils import open_path

        ok, msg = open_path(url)
        return "Varsayilan tarayici baslatildi" if ok else f"Tarayici acilamadi: {msg}"
    except Exception as e:  # noqa: BLE001
        return f"Tarayici acilamadi: {e}"


def _wait_title_change(hwnd: int, before: str, timeout: float = 7.0) -> str:
    end = time.time() + timeout
    cur = before
    while time.time() < end:
        safety.check_stop()
        cur = _title_of(hwnd)
        if cur and cur != before:
            time.sleep(0.4)
            return _title_of(hwnd) or cur
        time.sleep(0.25)
    return cur


def navigate(url: str, new_tab: bool = False, prefer: str = "") -> str:
    """Adresi ACIK tarayici sekmesinde acar. new_tab=True ise yeni sekmede.
    Varsayilan: EROAI'nin kendi tarayicisi (hizli, DOM ile kontrol); kullanilamazsa gunluk tarayici + klavye yontemi."""
    if not prefer:
        try:
            from . import eroai_browser

            if eroai_browser.enabled():
                b = eroai_browser.get()
                if b:
                    return "[EROAI tarayicisi] " + b.open(url, new_tab)
        except Exception:
            pass
    with gui.INPUT_LOCK:            # baska gorev ayni anda fare/klavye kullanmasin
        return _navigate(url, new_tab, prefer)


def _navigate(url: str, new_tab: bool = False, prefer: str = "") -> str:
    safety.check_stop()
    u = normalize_url(url)
    if not u:
        return "URL bos."
    from . import settings

    if not IS_WIN or settings.get("keyboard") is False:
        from actions.platform_utils import open_path

        ok, msg = open_path(u)
        note = "" if IS_WIN else " (Windows disi)"
        if IS_WIN:
            note = " (klavye kapali oldugu icin varsayilan yontemle; yeni sekme acilabilir)"
        return (f"Acildi: {u}{note}") if ok else f"Acilamadi: {msg}"

    win = find_window(prefer)
    if win is None:
        how = _launch(u)
        end = time.time() + 10
        w2 = None
        while time.time() < end and w2 is None:
            safety.check_stop()
            time.sleep(0.4)
            w2 = find_window(prefer)
        if w2:
            time.sleep(1.0)
            return f"{how}; adres acildi: {u} | pencere: {_title_of(w2['hwnd'])[:80]}"
        return f"{how}; adres: {u} (pencere henuz gorunmuyor, ekrani kontrol et)"

    hwnd = win["hwnd"]
    before = _title_of(hwnd)
    gui.focus_hwnd(hwnd)
    previous = ""
    try:
        previous = gui.get_clipboard()
    except Exception:
        pass
    try:
        if new_tab:
            gui.press_keys("ctrl+t")
            time.sleep(0.35)
        else:
            gui.press_keys("ctrl+l")
            time.sleep(0.15)
        gui.set_clipboard(u)
        time.sleep(0.04)
        gui.press_keys("ctrl+v")
        time.sleep(0.08)
        gui.press_keys("delete")              # adres cubugunun otomatik tamamlama ekini sil
        gui.press_keys("enter")
    finally:
        try:
            if previous:
                time.sleep(0.1)
                gui.set_clipboard(previous)
        except Exception:
            pass
    title = _wait_title_change(hwnd, before)
    where = "yeni sekmede" if new_tab else "acik sekmede"
    if title and title != before:
        return f"{where} acildi: {u} | sayfa: {title[:90]}"
    return (f"Adres {where} gonderildi: {u} — pencere basligi degismedi ({before[:60]}); "
            "sayfa yukleniyor olabilir, ekrani kontrol et.")


def tab_action(action: str, prefer: str = "") -> str:
    """Tarayici kisayolu: yeni_sekme, sekmeyi_kapat, geri, yenile, indirilenler ..."""
    key = TAB_SHORTCUTS.get((action or "").strip().lower())
    if not key:
        return "Bilinmeyen tarayici eylemi. Gecerli: " + ", ".join(sorted(TAB_SHORTCUTS))
    if not IS_WIN:
        return "Tarayici kisayollari yalnizca Windows'ta calisir."
    with gui.INPUT_LOCK:
        win = find_window(prefer)
        if win is None:
            return "Acik tarayici penceresi yok."
        gui.focus_hwnd(win["hwnd"])
        gui.press_keys(key)
    return f"Tarayici: {action} ({key})"
