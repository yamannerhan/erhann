"""
Yerel Windows girdisi (SendInput): pyautogui'den cok daha hizli ve akici.

- Fare hareketi: saniyede 144 kare (varsayilan) ile yumusak (ease-out) yol.
- Tiklama / basili tutma / tekerlek: tek SendInput cagrisi.
- Klavye: kisayollar tek cagrida; metin Unicode olarak (Turkce karakterler dahil) toplu yazilir,
  pano kullanilmaz.
Windows disinda import edilebilir (saf fonksiyonlar test edilir); girdi cagrilari yalnizca Windows'ta calisir.
"""

from __future__ import annotations

import sys
import time

IS_WIN = sys.platform == "win32"

DEFAULT_FPS = 144
MAX_GLIDE_SECONDS = 0.22
MIN_GLIDE_SECONDS = 0.05


# ── Saf fonksiyonlar (test edilebilir) ───────────────────────────────────────
def glide_duration(dist: float) -> float:
    """Mesafeye gore sure: kisa mesafe cok hizli, uzun mesafe en fazla ~0.22 sn."""
    return max(MIN_GLIDE_SECONDS, min(MAX_GLIDE_SECONDS, 0.05 + dist / 9000.0))


def glide_points(x0: float, y0: float, x1: float, y1: float, duration: float, fps: int = DEFAULT_FPS) -> list[tuple[int, int]]:
    """(x0,y0)'dan (x1,y1)'e yumusak (ease-out kubik) yol; kare sayisi = sure*fps. Son nokta TAM hedeftir."""
    n = max(1, int(round(duration * max(1, fps))))
    pts: list[tuple[int, int]] = []
    for i in range(1, n + 1):
        t = i / n
        e = 1 - (1 - t) ** 3
        pts.append((int(round(x0 + (x1 - x0) * e)), int(round(y0 + (y1 - y0) * e))))
    pts[-1] = (int(round(x1)), int(round(y1)))
    return pts


_VK = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "esc": 0x1B, "tab": 0x09,
    "space": 0x20, "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "capslock": 0x14, "printscreen": 0x2C, "apps": 0x5D, "volumemute": 0xAD, "volumedown": 0xAE,
    "volumeup": 0xAF, "nexttrack": 0xB0, "prevtrack": 0xB1, "stop": 0xB2, "playpause": 0xB3,
    "numlock": 0x90, "scrolllock": 0x91, "pause": 0x13,
}
for _i in range(1, 25):
    _VK[f"f{_i}"] = 0x6F + _i
_EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B, 0x5D, 0x2C, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3}


def vk_for(name: str) -> int | None:
    n = (name or "").lower()
    if n in _VK:
        return _VK[n]
    if len(n) == 1 and IS_WIN:
        import ctypes

        r = ctypes.windll.user32.VkKeyScanW(ord(n))
        return None if r == -1 else (r & 0xFF)
    if len(n) == 1 and n.isalnum():          # Windows disi: harf/rakam VK = buyuk harf kodu
        return ord(n.upper())
    return None


# ── Windows SendInput ────────────────────────────────────────────────────────
if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _u32 = ctypes.windll.user32
    _ULONG_PTR = ctypes.c_size_t

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR)]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", _ULONG_PTR)]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _UNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _UNION)]

    _MOVE, _LDOWN, _LUP, _RDOWN, _RUP, _MDOWN, _MUP = 0x1, 0x2, 0x4, 0x8, 0x10, 0x20, 0x40
    _WHEEL, _HWHEEL, _ABS, _VDESK = 0x800, 0x1000, 0x8000, 0x4000
    _KEYUP, _UNICODE, _EXT = 0x2, 0x4, 0x1

    def _send(events: list) -> int:
        n = len(events)
        if not n:
            return 0
        arr = (_INPUT * n)(*events)
        return int(_u32.SendInput(n, arr, ctypes.sizeof(_INPUT)))

    def _mouse_event(flags: int, dx: int = 0, dy: int = 0, data: int = 0):
        i = _INPUT(type=0)
        i.u.mi = _MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
        return i

    def _key_event(vk: int, up: bool = False, scan: int = 0, unicode: bool = False, ext: bool = False):
        i = _INPUT(type=1)
        flags = (_KEYUP if up else 0) | (_UNICODE if unicode else 0) | (_EXT if ext else 0)
        i.u.ki = _KEYBDINPUT(0 if unicode else vk, scan if unicode else _u32.MapVirtualKeyW(vk, 0), flags, 0, 0)
        return i

    def screen_size() -> tuple[int, int]:
        return int(_u32.GetSystemMetrics(0)), int(_u32.GetSystemMetrics(1))

    def cursor_pos() -> tuple[int, int]:
        p = wintypes.POINT()
        _u32.GetCursorPos(ctypes.byref(p))
        return int(p.x), int(p.y)

    def move_to(x: int, y: int) -> None:
        """Mutlak konuma tasi (SendInput; tarayicilar hover olaylarini alir)."""
        # Tum monitorleri kapsayan sanal masaustu (negatif koordinatlar dahil)
        vx, vy = int(_u32.GetSystemMetrics(76)), int(_u32.GetSystemMetrics(77))
        vw, vh = int(_u32.GetSystemMetrics(78)), int(_u32.GetSystemMetrics(79))
        if vw <= 0 or vh <= 0:
            vx, vy = 0, 0
            vw, vh = screen_size()
        ax = int((max(vx, min(vx + vw - 1, x)) - vx) * 65535 / max(1, vw - 1))
        ay = int((max(vy, min(vy + vh - 1, y)) - vy) * 65535 / max(1, vh - 1))
        _send([_mouse_event(_MOVE | _ABS | 0x4000, ax, ay)])      # 0x4000 = MOUSEEVENTF_VIRTUALDESK

    _BTN = {"left": (_LDOWN, _LUP), "right": (_RDOWN, _RUP), "middle": (_MDOWN, _MUP)}

    def button_down(button: str = "left") -> None:
        _send([_mouse_event(_BTN.get(button, _BTN["left"])[0])])

    def button_up(button: str = "left") -> None:
        _send([_mouse_event(_BTN.get(button, _BTN["left"])[1])])

    def click(button: str = "left", clicks: int = 1, interval: float = 0.04) -> None:
        d, u = _BTN.get(button, _BTN["left"])
        for i in range(max(1, clicks)):
            _send([_mouse_event(d), _mouse_event(u)])
            if i < clicks - 1:
                time.sleep(interval)

    def wheel(notches: int) -> None:
        """notches > 0 yukari, < 0 asagi (1 adim = 120)."""
        _send([_mouse_event(_WHEEL, data=int(notches) * 120)])

    def press_combo(names: list[str]) -> bool:
        """Tus/kisayol. Bilinmeyen tus varsa False doner (cagiran yedege gecer)."""
        vks = [vk_for(n) for n in names]
        if any(v is None for v in vks):
            return False
        down = [_key_event(v, False, ext=v in _EXTENDED) for v in vks]
        up = [_key_event(v, True, ext=v in _EXTENDED) for v in reversed(vks)]
        _send(down)
        time.sleep(0.006)
        _send(up)
        return True

    def type_unicode(text: str, chunk: int = 40) -> None:
        """Metni dogrudan Unicode olarak yazar (Turkce karakterler dahil), pano kullanmaz."""
        events: list = []
        sent = 0
        for ch in text:
            if ch == "\n":
                events += [_key_event(0x0D), _key_event(0x0D, True)]
            elif ch == "\t":
                events += [_key_event(0x09), _key_event(0x09, True)]
            elif ch == "\r":
                continue
            else:
                raw = ch.encode("utf-16-le")
                for k in range(0, len(raw), 2):          # yedek ciftler (emoji vb.)
                    unit = int.from_bytes(raw[k:k + 2], "little")
                    events += [_key_event(0, False, unit, True), _key_event(0, True, unit, True)]
            sent += 1
            if sent % chunk == 0:
                _send(events)
                events = []
                time.sleep(0.003)
        _send(events)

    def timer_resolution(ms: int = 1) -> None:
        try:
            ctypes.windll.winmm.timeBeginPeriod(ms)
        except Exception:
            pass
else:  # Windows disi: yer tutucular (testlerde monkeypatch edilir)
    def _na(*a, **k):
        raise RuntimeError("Yerel girdi yalnizca Windows'ta calisir.")

    screen_size = cursor_pos = move_to = button_down = button_up = click = wheel = press_combo = type_unicode = _na

    def timer_resolution(ms: int = 1) -> None:
        return None


def glide(x1: int, y1: int, duration: float | None = None, fps: int = DEFAULT_FPS, check=None) -> None:
    """Fareyi suanki konumdan (x1,y1)'e akici kaydirir (kare basina tek hareket, sabit tempo)."""
    x0, y0 = cursor_pos()
    dist = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if dist < 2:
        move_to(x1, y1)
        return
    dur = glide_duration(dist) if duration is None else duration
    pts = glide_points(x0, y0, x1, y1, dur, fps)
    frame = 1.0 / max(1, fps)
    start = time.perf_counter()
    for i, (px, py) in enumerate(pts, 1):
        if check:
            check()
        move_to(px, py)
        target = start + i * frame
        while True:                                  # son ~1.5 ms'i mesgul bekleyerek tam tempo
            left = target - time.perf_counter()
            if left <= 0:
                break
            time.sleep(left - 0.0015 if left > 0.002 else 0)
