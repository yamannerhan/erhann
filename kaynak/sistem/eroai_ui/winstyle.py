"""SARI penceresinin Windows baslik cubugunu koyu/altin yapar (kirmizi sistem vurgusu yerine).

DWM ozellikleri Windows 11 (build 22000+) icin; eski surumde sessizce atlanir.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

IS_WIN = sys.platform == "win32"

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36

CAPTION = (11, 10, 8)          # #0b0a08
BORDER = (255, 194, 26)        # altin
TEXT = (255, 216, 77)


def colorref(rgb: tuple[int, int, int]) -> int:
    r, g, b = rgb
    return (b << 16) | (g << 8) | r


def style_hwnd(hwnd: int, icon: str | None = None) -> bool:
    """Tek pencereyi boyar. Basari donmeyi garanti etmez (eski Windows)."""
    if not IS_WIN or not hwnd:
        return False
    import ctypes
    from ctypes import byref, c_int, sizeof

    dwm = ctypes.windll.dwmapi
    ok = False
    for attr, val in ((DWMWA_USE_IMMERSIVE_DARK_MODE, 1), (DWMWA_CAPTION_COLOR, colorref(CAPTION)),
                      (DWMWA_TEXT_COLOR, colorref(TEXT)), (DWMWA_BORDER_COLOR, colorref(BORDER))):
        try:
            v = c_int(val)
            ok = dwm.DwmSetWindowAttribute(int(hwnd), attr, byref(v), sizeof(v)) == 0 or ok
        except Exception:
            pass
    if icon and Path(icon).exists():
        try:
            u = ctypes.windll.user32
            for size, which in ((32, 1), (16, 0)):          # ICON_BIG=1, ICON_SMALL=0
                h = u.LoadImageW(0, str(icon), 1, size, size, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
                if h:
                    u.SendMessageW(int(hwnd), 0x80, which, h)          # WM_SETICON
        except Exception:
            pass
    return ok


def style_when_ready(find_hwnds, icon: str | None = None, timeout: float = 25.0) -> threading.Thread:
    """Pencere acilinca (bir kac sn icinde) boyar; ilk basaridan sonra bir kez daha tekrarlar."""
    def run():
        end = time.time() + timeout
        done = 0
        while time.time() < end and done < 2:
            try:
                hs = find_hwnds()
            except Exception:
                hs = []
            if hs and all(style_hwnd(h, icon) or True for h in hs):
                done += 1
                time.sleep(2.0)
            else:
                time.sleep(0.5)

    t = threading.Thread(target=run, daemon=True, name="sari-winstyle")
    t.start()
    return t
