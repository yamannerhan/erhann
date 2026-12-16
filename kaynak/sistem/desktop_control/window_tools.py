"""Pencere tam ekran / on plana alma: birden cok yontem dener, HER ADIMDA gercek pencere olculerini okuyup dogrular.

Sira (mode=full): (1) buyut (SW_MAXIMIZE)  (2) F11  (3) Alt+Enter  (4) kenarliksiz tam ekran (cerceve stilini kaldirip monitoru kaplar; geri alinabilir).
mode=maximize: yalniz (1). Sonuc 'DOGRULANDI' yazmiyorsa yapildi denmez.
"""
from __future__ import annotations

import time

_saved_styles: dict[int, tuple[int, tuple[int, int, int, int]]] = {}


def _api():
    import win32api
    import win32con
    import win32gui

    return win32api, win32con, win32gui


def monitor_rect(hwnd: int) -> tuple[int, int, int, int]:
    win32api, win32con, _ = _api()
    mon = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
    return tuple(win32api.GetMonitorInfo(mon)["Monitor"])


def covers_monitor(hwnd: int, tol: int = 3) -> bool:
    _, _, g = _api()
    return covers(g.GetWindowRect(hwnd), monitor_rect(hwnd), tol)


def covers(win: tuple, mon: tuple, tol: int = 3) -> bool:
    """Pencere dikdortgeni monitoru (olasi 8px golge payi disinda) tamamen kapliyor mu?"""
    return win[0] <= mon[0] + tol and win[1] <= mon[1] + tol and win[2] >= mon[2] - tol and win[3] >= mon[3] - tol


def foreground(hwnd: int) -> None:
    from . import gui

    gui.focus_hwnd(hwnd)


def raise_by_hint(hint: str) -> str:
    """Basliga/surece gore pencereyi ON PLANA alir (simgedeyse geri yukler)."""
    from . import gui

    try:
        hw = gui._find_hwnd(hint)
        return gui.focus_hwnd(hw)
    except Exception as e:      # noqa: BLE001
        return f"On plana alinamadi: {e}"


def _borderless(hwnd: int) -> None:
    win32api, win32con, g = _api()
    style = g.GetWindowLong(hwnd, win32con.GWL_STYLE)
    _saved_styles[hwnd] = (style, g.GetWindowRect(hwnd))
    g.SetWindowLong(hwnd, win32con.GWL_STYLE, style & ~(win32con.WS_CAPTION | win32con.WS_THICKFRAME))
    l, t, r, b = monitor_rect(hwnd)
    g.SetWindowPos(hwnd, win32con.HWND_TOP, l, t, r - l, b - t, win32con.SWP_FRAMECHANGED | win32con.SWP_SHOWWINDOW)


def restore_borderless(hwnd: int) -> bool:
    if hwnd not in _saved_styles:
        return False
    _, win32con, g = _api()
    style, rect = _saved_styles.pop(hwnd)
    g.SetWindowLong(hwnd, win32con.GWL_STYLE, style)
    g.SetWindowPos(hwnd, win32con.HWND_TOP, rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1], win32con.SWP_FRAMECHANGED)
    return True


def fullscreen(hint: str = "", mode: str = "full") -> str:
    from . import gui

    try:
        _, win32con, g = _api()
    except Exception:
        return "Pencere kontrolu yalnizca Windows'ta calisir."
    try:
        hwnd = gui._find_hwnd(hint) if hint else g.GetForegroundWindow()
    except Exception as e:      # noqa: BLE001
        return f"Pencere bulunamadi: {e}"
    title = g.GetWindowText(hwnd)[:60]
    tried = []
    if g.IsIconic(hwnd):
        g.ShowWindow(hwnd, win32con.SW_RESTORE)
    foreground(hwnd)
    g.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    time.sleep(0.3)
    tried.append("buyut")
    if mode == "maximize":
        ok = bool(g.IsZoomed(hwnd))
        return (f"DOGRULANDI: '{title}' buyutuldu." if ok else f"Buyutme komutu verildi ama '{title}' buyumedi (pencere buyutmeyi desteklemiyor olabilir).")
    if covers_monitor(hwnd) and not _has_taskbar_gap(hwnd):
        return f"DOGRULANDI: '{title}' tam ekran (yontem: buyut)."
    for label, keys in (("F11", "f11"), ("Alt+Enter", "alt+enter")):
        foreground(hwnd)
        gui.press_keys(keys)
        time.sleep(0.8)
        tried.append(label)
        if covers_monitor(hwnd) and not _has_taskbar_gap(hwnd):
            return f"DOGRULANDI: '{title}' tam ekran (yontem: {label})."
        gui.press_keys(keys)         # ise yaramadiysa geri al (iki kez basinca eski hale doner)
        time.sleep(0.5)
    foreground(hwnd)
    try:
        _borderless(hwnd)
        time.sleep(0.4)
        tried.append("kenarliksiz")
        if covers_monitor(hwnd):
            return f"DOGRULANDI: '{title}' kenarliksiz tam ekran yapildi (yontem: kenarliksiz; geri almak icin 'tam ekrandan cik')."
    except Exception as e:      # noqa: BLE001
        tried.append(f"kenarliksiz hata {type(e).__name__}")
    return f"Tam ekran DOGRULANAMADI ('{title}'). Denenen: {', '.join(tried)}."


def _has_taskbar_gap(hwnd: int) -> bool:
    """Buyutulmus ama gorev cubugu altinda kalmis (gercek tam ekran degil) mi?"""
    _, _, g = _api()
    import win32api
    import win32con

    mon = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
    info = win32api.GetMonitorInfo(mon)
    work, full = info["Work"], info["Monitor"]
    r = g.GetWindowRect(hwnd)
    # pencere calisma alanindan buyuk degilse (gorev cubugu ortada) tam ekran sayilmaz
    return work != full and r[3] <= work[3] + 1 and r[2] <= work[2] + 1


def exit_fullscreen(hint: str = "") -> str:
    from . import gui

    try:
        _, win32con, g = _api()
        hwnd = gui._find_hwnd(hint) if hint else g.GetForegroundWindow()
    except Exception as e:      # noqa: BLE001
        return f"Pencere bulunamadi: {e}"
    if restore_borderless(hwnd):
        return "Kenarliksiz tam ekran geri alindi."
    foreground(hwnd)
    gui.press_keys("f11")
    return "F11 gonderildi (tam ekrandan cikis)."


_BROWSER_HINTS = ("chrome", "msedge", "firefox", "opera", "brave")


def run(kind_or_mode: str, hint: str = "") -> str:
    """Arac girisi: mode = full | maximize | exit; hint = pencere basligi/surec adi (bos = aktif pencere; 'tarayici' = Chrome/Edge/...)."""
    mode = (kind_or_mode or "full").lower()
    h = (hint or "").strip().lower()
    if mode in ("close", "kapat"):
        return close("" if h == "" else h)
    if mode in ("exit", "cik", "restore"):
        return exit_fullscreen("" if h in ("", "tarayici") else h)
    mode = "maximize" if mode in ("maximize", "buyut") else "full"
    if h == "youtube":
        try:        # once videonun kendi tam ekrani (sayfadan dogrulanir)
            from . import eroai_browser

            if eroai_browser._inst is not None:
                r = eroai_browser._inst.media("fullscreen")
                if "tam ekran" in r.lower() and "degil" not in r.lower():
                    return "DOGRULANDI: YouTube videosu tam ekran. " + r
        except Exception:
            pass
    if h in ("tarayici", "browser", "internet"):
        last = ""
        for b in _BROWSER_HINTS:
            r = fullscreen(b, mode)
            if not r.startswith("Pencere bulunamadi"):
                return r
            last = r
        return last
    return fullscreen(h, mode)


BROWSER_PROCS = ("chrome", "msedge", "firefox", "opera", "brave")


def _hwnds_for(hints) -> list:
    api = _api()
    gui, con = api[2], api[1]
    out = []

    def cb(h, _):
        try:
            if gui.IsWindowVisible(h) and gui.GetWindowText(h):
                import win32process
                import psutil
                pid = win32process.GetWindowThreadProcessId(h)[1]
                name = psutil.Process(pid).name().lower()
                title = gui.GetWindowText(h).lower()
                if "sari" in title:          # SARI'nin kendi arayuz penceresini asla kapatma
                    return True
                if any(x in name or x in title for x in hints):
                    out.append(h)
        except Exception:
            pass
        return True
    gui.EnumWindows(cb, None)
    return out


def close(hint: str = "") -> str:
    """Pencere(ler)i kapatir ve GERCEKTEN kapandigini dogrular. 'tarayici' = tum tarayicilar."""
    try:
        api = _api()
        gui, con = api[2], api[1]
    except Exception as e:  # noqa: BLE001
        return f"Hata: pencere kutuphanesi yok ({e})."
    h = (hint or "").lower().strip()
    hints = BROWSER_PROCS if h in ("tarayici", "browser", "") else (h,)
    wins = _hwnds_for(hints)
    if not wins:
        return "Kapatilacak acik pencere bulunamadi (zaten kapali)."
    for w in wins:
        try:
            gui.PostMessage(w, con.WM_CLOSE, 0, 0)
        except Exception:
            pass
    for _ in range(16):
        time.sleep(0.25)
        left = [w for w in wins if gui.IsWindow(w) and gui.IsWindowVisible(w)]
        if not left:
            return f"DOGRULANDI: {len(wins)} pencere kapandi."
    names = ", ".join(gui.GetWindowText(w)[:40] for w in left[:3])
    return f"{len(left)} pencere hala acik ({names}); kaydet/onay bekliyor olabilir. KAPATILDI DEME, kullaniciya sor."
