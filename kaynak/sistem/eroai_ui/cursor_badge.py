"""Fare imlecine bagli kucuk mavi 'E' rozeti.

EROAI acik oldukca imlecle birlikte gezer: kullanici EROAI'nin fareyi gordugunu/kontrol
ettigini anlar. Rozet EKRAN GORUNTUSUNDE de gorunur; boylece model imlecin nerede
oldugunu (rozetin sol-ust kosesi = imlec ucu) gorur, tiklama ve takip iyilesir.

 * Tk ile kendi thread'inde cizilir; tiklamayi GECIRIR (click-through), odak calmaz.
 * Gorev calisirken halka atar (busy).
 * Windows disinda / Tk yoksa sessizce devre disi kalir.
"""
from __future__ import annotations

import sys
import threading
import time

IS_WIN = sys.platform == "win32"
TRANSPARENT_KEY = "#010203"
OFFSET = (14, 16)          # imlecin sag-alt tarafi (rozetin sol-ustu = imlec ucu)
SIZE = 30


def should_show(state: str = "", task_running: bool = False, speaking: bool = False) -> bool:
    """EROAI acik oldukca rozet gorunur (ayar kapatmadiysa)."""
    return True


def is_busy(state: str, task_running: bool) -> bool:
    return bool(task_running) or state in ("THINKING", "SPEAKING")


class CursorBadge:
    def __init__(self):
        self.enabled = True
        self._want = False
        self._until = 0.0
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.ok = False
        self._busy = False

    # ---- dis API ----
    def start(self):
        if not IS_WIN or self._thread:
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="eroai-cursor-badge")
        self._thread.start()

    def set_active(self, on: bool):
        self._want = bool(on)

    def set_busy(self, on: bool):
        self._busy = bool(on)

    def pulse(self, sec: float = 4.0):
        self._until = time.time() + float(sec)

    def set_enabled(self, on: bool):
        self.enabled = bool(on)

    def stop(self):
        self._stop.set()

    # ---- Tk dongusu ----
    def _run(self):
        try:
            import ctypes
            import tkinter as tk
            from ctypes import wintypes
        except Exception as e:           # Tk yok
            print("[EROAI] Imlec rozeti kapali:", e)
            return
        try:
            u = ctypes.windll.user32
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.configure(bg=TRANSPARENT_KEY)
            root.attributes("-transparentcolor", TRANSPARENT_KEY)
            cv = tk.Canvas(root, width=SIZE, height=SIZE, bg=TRANSPARENT_KEY, highlightthickness=0)
            cv.pack()
            ring = cv.create_oval(1, 1, SIZE - 1, SIZE - 1, outline="#9fd2ff", width=1)
            body = cv.create_oval(4, 4, SIZE - 4, SIZE - 4, fill="#4aa3ff", outline="#cfe8ff", width=1)
            cv.create_text(SIZE // 2, SIZE // 2, text="E", fill="#051a33", font=("Segoe UI", 11, "bold"))
            root.geometry(f"{SIZE}x{SIZE}+-4000+-4000")      # ilk anda ekranin sol ustunde GORUNME
            root.withdraw()
            root.update_idletasks()
            GWL_EXSTYLE = -20

            def style():
                hw = u.GetParent(root.winfo_id()) or root.winfo_id()
                ex = u.GetWindowLongW(hw, GWL_EXSTYLE)
                u.SetWindowLongW(hw, GWL_EXSTYLE, ex | 0x80000 | 0x20 | 0x80 | 0x8000000)  # LAYERED|TRANSPARENT|TOOLWINDOW|NOACTIVATE
                return hw
            hwnd = style()
            pt = wintypes.POINT()
            shown = False
            self.ok = True
            tick = 0
            while not self._stop.is_set():
                want = (self._want or time.time() < self._until) and self.enabled
                if want:
                    u.GetCursorPos(ctypes.byref(pt))
                    x, y = pt.x + OFFSET[0], pt.y + OFFSET[1]
                    if not shown:
                        root.geometry(f"{SIZE}x{SIZE}+{x}+{y}")
                        root.deiconify()
                        root.update_idletasks()
                        hwnd = style()
                        shown = True
                    else:
                        root.geometry(f"+{x}+{y}")
                    # her zaman en ustte (NOSIZE|NOMOVE|NOACTIVATE|SHOWWINDOW)
                    u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40)
                    tick += 1
                    if tick % 8 == 0:
                        try:
                            if self._busy:
                                cv.itemconfigure(ring, width=1 + (tick // 8) % 4, outline="#ffd84d")
                            else:
                                cv.itemconfigure(ring, width=1, outline="#ffe27a")
                        except Exception:
                            pass
                    time.sleep(0.008)                        # ~125 Hz
                else:
                    if shown:
                        root.withdraw()
                        shown = False
                    time.sleep(0.05)
                try:
                    root.update()
                except Exception:
                    break
            try:
                root.destroy()
            except Exception:
                pass
        except Exception as e:
            print("[EROAI] Imlec rozeti calismadi:", e)
