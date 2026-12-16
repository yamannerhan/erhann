"""Surekli ekran izleme: arka planda ekrani yuksek hizda yakalar, hangi pencerenin acildigini/kapandigini kaydeder.

 * Son kare bellekte hazirdir → ajanin screenshot'i milisaniyeler icinde doner (yeniden yakalama gerekmez).
 * Pencere olaylari (acildi / kapandi / one gecti) tarih-saatle tutulur → "ne actim?" sorusu cevaplanir.
 * Hiz ayari: screen_watch_fps (0 = alabildigi en yuksek, varsayilan 60). screen_watch=false ile kapatilir.
 * Hicbir kare diske yazilmaz, internete gonderilmez; yalnizca model gorev icin ekran istediginde o kare kullanilir.
"""
from __future__ import annotations

import collections
import sys
import threading
import time

IS_WIN = sys.platform == "win32"


class ScreenWatch:
    def __init__(self):
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._frame = None            # (mss raw, rect, time)
        self.events: collections.deque = collections.deque(maxlen=300)
        self._known: dict = {}
        self._fg = None
        self.fps = 0.0
        self.frames = 0
        self.grab_ms = 0.0
        self.error = ""
        self._lock = threading.Lock()

    # ---- dis API ----
    def ensure_started(self) -> bool:
        try:
            from . import settings

            if not settings.get("screen_watch"):
                return False
        except Exception:
            pass
        if self._thread and self._thread.is_alive():
            return True
        if not IS_WIN:
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="sari-screen-watch")
        self._thread.start()
        threading.Thread(target=self._windows_loop, daemon=True, name="sari-window-watch").start()
        return True

    def stop(self):
        self._stop.set()

    def latest(self, max_age: float = 0.15):
        """(PIL RGB goruntu, rect) — kare tazeyse; degilse None."""
        with self._lock:
            fr = self._frame
        if not fr or time.time() - fr[2] > max_age:
            return None
        try:
            from PIL import Image

            raw, rect, _ = fr
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX"), rect
        except Exception:
            return None

    def recent(self, n: int = 20) -> list:
        return list(self.events)[-n:]

    def summary(self, n: int = 10) -> str:
        ev = self.recent(n)
        if not ev:
            return ""
        return "SON ETKINLIK (kullanicinin actigi/kapattigi pencereler):\n" + "\n".join(f"  {t} {m}" for t, m in ev)

    def stats(self) -> str:
        run = bool(self._thread and self._thread.is_alive())
        return (f"Ekran izleme: {'ACIK' if run else 'kapali'}; yakalama hizi ~{self.fps:.0f} kare/sn "
                f"(kare basina ~{self.grab_ms:.0f} ms); izlenen pencere sayisi {len(self._known)}." + (f" Hata: {self.error}" if self.error else ""))

    # ---- ic ----
    def _add(self, msg: str):
        self.events.append((time.strftime("%H:%M:%S"), msg))

    def _run(self):
        try:
            import mss

            from . import gui, settings
        except Exception as e:
            self.error = str(e)
            return
        rect = None
        rect_t = 0.0
        n, t0 = 0, time.time()
        try:
            sct = mss.mss()
        except Exception as e:
            self.error = str(e)
            return
        while not self._stop.is_set():
            t1 = time.perf_counter()
            try:
                if rect is None or time.time() - rect_t > 0.5:
                    rect, rect_t = gui.pick_capture_rect(), time.time()
                raw = sct.grab({"left": rect[0], "top": rect[1], "width": rect[2], "height": rect[3]})
                with self._lock:
                    self._frame = (raw, rect, time.time())
                n += 1
            except Exception as e:
                self.error = str(e)[:80]
                time.sleep(0.5)
                try:
                    sct = mss.mss()
                except Exception:
                    pass
                continue
            dt = time.perf_counter() - t1
            self.grab_ms = self.grab_ms * 0.9 + dt * 1000 * 0.1
            now = time.time()
            if now - t0 >= 1.0:
                self.fps, self.frames, n, t0 = n / (now - t0), self.frames + n, 0, now
            try:
                cap = int(settings.get("screen_watch_fps") or 0)
            except Exception:
                cap = 60
            if cap > 0:
                time.sleep(max(0.0, 1.0 / cap - dt))
            else:
                time.sleep(0.001)

    def _windows_loop(self):
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        try:
            dwm = ctypes.windll.dwmapi
        except Exception:
            dwm = None
        buf = ctypes.create_unicode_buffer(256)
        EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def snapshot():
            found = {}

            def cb(h, _):
                try:
                    if not u.IsWindowVisible(h):
                        return True
                    n = u.GetWindowTextW(h, buf, 255)
                    if n <= 0:
                        return True
                    if dwm is not None:
                        c = ctypes.c_int(0)
                        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(c), 4)
                        if c.value:
                            return True
                    if u.GetWindow(h, 4):            # sahipli (popup/arac) pencereleri atla
                        return True
                    found[int(h)] = buf.value[:90]
                except Exception:
                    pass
                return True
            u.EnumWindows(EnumProc(cb), 0)
            return found
        first = True
        while not self._stop.is_set():
            try:
                cur = snapshot()
                if first:
                    self._known, first = cur, False
                else:
                    for h, t in cur.items():
                        if h not in self._known:
                            self._add(f"acildi: {t}")
                    for h, t in self._known.items():
                        if h not in cur:
                            self._add(f"kapandi: {t}")
                    self._known = cur
                fg = int(u.GetForegroundWindow() or 0)
                if fg != self._fg:
                    self._fg = fg
                    if fg and u.GetWindowTextW(fg, buf, 255) > 0 and "EROAI" != buf.value.strip():
                        self._add(f"on plana gecti: {buf.value[:90]}")
            except Exception:
                pass
            time.sleep(0.25)


_watch = ScreenWatch()


def get() -> ScreenWatch:
    return _watch
