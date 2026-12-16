"""
Gercek klavye/fare, ekran yakalama, pano, pencere yonetimi ve UI Automation.

Tum agir bagimliliklar (pyautogui, pywin32, pywinauto) ILK KULLANIMDA yuklenir.
Koordinatlar modele 0-1000 arasi NORMALIZE verilir/alinir (sol-ust = 0,0);
gercek piksele burada cevrilir. Boylece ekran cozunurlugu/DPI fark etmez.
"""

from __future__ import annotations

import io
import sys
import threading
import time

from . import safety, winput

IS_WIN = sys.platform == "win32"

# Paralel gorevlerde fare/klavye ayni anda tek gorev tarafindan kullanilir (tek fiziksel girdi)
INPUT_LOCK = threading.RLock()
_pg = None
_native_ok = True      # yerel SendInput (144 Hz) calismazsa pyautogui'ye duser
_last_point: tuple[int, int] | None = None   # son tiklanan gercek piksel (ekranda isaretlenir)
MODEL_MAX_WIDTH = 1280


class GuiUnavailable(RuntimeError):
    pass


def _ensure_dpi() -> None:
    if not IS_WIN:
        return
    try:
        import ctypes

        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
            return
        except Exception:
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            return
        except Exception:
            pass
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def pg():
    """pyautogui'yi guvenli ayarlarla dondurur."""
    global _pg
    if _pg is None:
        _ensure_dpi()
        try:
            import pyautogui
        except Exception as e:  # ImportError veya ekran yok (headless)
            raise GuiUnavailable(
                f"pyautogui kullanilamiyor ({e}). 'pip install pyautogui' gerekli."
            )
        pyautogui.FAILSAFE = True      # fareyi sol-ust koseye goturmek gorevi keser
        pyautogui.PAUSE = 0.01         # adimlar arasi bekleme (hizli)
        pyautogui.MINIMUM_DURATION = 0.0
        pyautogui.MINIMUM_SLEEP = 0.0
        _pg = pyautogui
    return _pg


def _native() -> bool:
    return IS_WIN and _native_ok


def _native_fail(e: Exception) -> None:
    global _native_ok
    _native_ok = False
    print(f"[EROAI] Yerel girdi kapandi, pyautogui'ye donuldu: {e}")


_cap_rect: tuple[int, int, int, int] | None = None     # son ekran goruntusunun gercek konumu (sol, ust, genislik, yukseklik)
_cap_at = 0.0


def primary_size() -> tuple[int, int]:
    if _native():
        try:
            _ensure_dpi()
            return winput.screen_size()
        except Exception as e:  # noqa: BLE001
            _native_fail(e)
    w, h = pg().size()
    return int(w), int(h)


def monitors() -> list[tuple[int, int, int, int]]:
    """Tum monitorlerin (sol, ust, genislik, yukseklik) gercek piksel dikdortgenleri."""
    try:
        _ensure_dpi()
        import mss

        with mss.mss() as sct:
            return [(m["left"], m["top"], m["width"], m["height"]) for m in sct.monitors[1:]] or [(0, 0, *primary_size())]
    except Exception:
        return [(0, 0, *primary_size())]


def _point_monitor(x: int, y: int, mons) -> tuple[int, int, int, int]:
    for m in mons:
        if m[0] <= x < m[0] + m[2] and m[1] <= y < m[1] + m[3]:
            return m
    return mons[0]


def pick_capture_rect() -> tuple[int, int, int, int]:
    """Hangi ekrani gorecegiz? 'active' (varsayilan): uzerinde calisilan pencerenin monitoru; 'all': hepsi; 'primary'."""
    mons = monitors()
    try:
        from . import settings

        scope = str(settings.get("screen_scope") or "active")
    except Exception:
        scope = "active"
    if scope == "primary" or len(mons) == 1:
        return mons[0]
    if scope == "all":
        l = min(m[0] for m in mons)
        t = min(m[1] for m in mons)
        r = max(m[0] + m[2] for m in mons)
        b = max(m[1] + m[3] for m in mons)
        return (l, t, r - l, b - t)
    try:
        import win32gui

        hw = win32gui.GetForegroundWindow()
        title = win32gui.GetWindowText(hw) or ""
        if hw and title.strip() and "EROAI" not in title.upper():
            l, t, r, b = win32gui.GetWindowRect(hw)
            return _point_monitor((l + r) // 2, (t + b) // 2, mons)
    except Exception:
        pass
    try:
        if _native():
            cx, cy = winput.cursor_pos()
            return _point_monitor(cx, cy, mons)
    except Exception:
        pass
    return mons[0]


def screen_size() -> tuple[int, int]:
    """Son goruntulenen ekranin boyutu (yoksa birincil ekran)."""
    if _cap_rect and time.time() - _cap_at < 120:
        return _cap_rect[2], _cap_rect[3]
    return primary_size()


def _origin() -> tuple[int, int]:
    return (_cap_rect[0], _cap_rect[1]) if _cap_rect and time.time() - _cap_at < 120 else (0, 0)


def to_real(x: float, y: float) -> tuple[int, int]:
    """0-1000 normalize koordinati gercek piksele cevirir (son goruntulenen ekranin icinde tutar)."""
    w, h = screen_size()
    ox, oy = _origin()
    rx = int(round(max(0.0, min(1000.0, float(x))) / 1000.0 * (w - 1)))
    ry = int(round(max(0.0, min(1000.0, float(y))) / 1000.0 * (h - 1)))
    rx, ry = max(3, min(w - 4, rx)), max(3, min(h - 4, ry))      # kose (failsafe) tetiklenmesin
    return ox + rx, oy + ry


def to_norm(px: int, py: int) -> tuple[int, int]:
    w, h = screen_size()
    ox, oy = _origin()
    return int(round((px - ox) / max(1, w - 1) * 1000)), int(round((py - oy) / max(1, h - 1) * 1000))


# ── Ekran goruntusu ─────────────────────────────────────────────────────────
def _grab():
    """Calisilan ekranin (veya tum ekranlarin) goruntusu (PIL RGB). Konumu to_real icin saklanir."""
    global _cap_rect, _cap_at
    try:                                    # surekli izleme acikken son kare milisaniyede hazir
        from . import screen_watch

        sw = screen_watch.get()
        sw.ensure_started()
        hit = sw.latest(0.12)
        if hit:
            img, rect = hit
            _cap_rect, _cap_at = rect, time.time()
            return img
    except Exception:
        pass
    rect = pick_capture_rect()
    try:
        import mss
        from PIL import Image

        with mss.mss() as sct:
            raw = sct.grab({"left": rect[0], "top": rect[1], "width": rect[2], "height": rect[3]})
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    except Exception:
        img = pg().screenshot().convert("RGB")
        rect = (0, 0, img.width, img.height)
    _cap_rect, _cap_at = rect, time.time()
    return img


def screenshot_jpeg(mark_last_point: bool = True, quality: int = 60) -> bytes:
    """Modele gonderilecek kucultulmus JPEG ekran goruntusu."""
    safety.check_stop()
    img = _grab()
    if mark_last_point and _last_point:
        try:
            from PIL import ImageDraw

            d = ImageDraw.Draw(img)
            ox, oy = _origin()
            x, y = _last_point[0] - ox, _last_point[1] - oy
            r = 14
            d.ellipse((x - r, y - r, x + r, y + r), outline=(255, 40, 40), width=3)
        except Exception:
            pass
    if img.width > MODEL_MAX_WIDTH:
        ratio = MODEL_MAX_WIDTH / img.width
        img = img.resize((MODEL_MAX_WIDTH, int(img.height * ratio)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def grab_image():
    """Birincil ekranin tam cozunurluklu PIL goruntusu (gorsel analiz icin)."""
    safety.check_stop()
    return _grab()


def jpeg_bytes(img, max_width: int = 1600, quality: int = 70) -> bytes:
    if img.width > max_width:
        img = img.resize((max_width, int(img.height * max_width / img.width)))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


# ── Fare ────────────────────────────────────────────────────────────────────
def _button(name: str) -> str:
    n = (name or "left").lower()
    return n if n in ("left", "right", "middle") else "left"


def _glide(rx: int, ry: int) -> None:
    """Fareyi hedefe saniyede 144 kare ile akici tasir (yerel); olmazsa pyautogui."""
    if _native():
        try:
            _ensure_dpi()
            from . import settings

            winput.glide(rx, ry, fps=int(settings.get("mouse_fps") or 144), check=safety.check_stop)
            return
        except safety.TaskStopped:
            raise
        except Exception as e:  # noqa: BLE001
            _native_fail(e)
    cx, cy = pg().position()
    dist = ((rx - cx) ** 2 + (ry - cy) ** 2) ** 0.5
    pg().moveTo(rx, ry, duration=min(0.25, max(0.05, dist / 6000.0)), tween=pg_tween())


def pg_tween():
    import pyautogui

    return pyautogui.easeOutQuad


def move(x: float, y: float) -> str:
    safety.check_stop()
    rx, ry = to_real(x, y)
    _glide(rx, ry)
    return f"Fare ({rx},{ry}) konumuna tasindi."


def click(x: float, y: float, button: str = "left", clicks: int = 1) -> str:
    global _last_point
    safety.check_stop()
    rx, ry = to_real(x, y)
    clicks = max(1, min(3, int(clicks or 1)))
    _glide(rx, ry)
    if _native():
        try:
            winput.click(_button(button), clicks)
            _last_point = (rx, ry)
            return f"{_button(button)} tik x{clicks} → ({rx},{ry})"
        except Exception as e:  # noqa: BLE001
            _native_fail(e)
    pg().click(rx, ry, clicks=clicks, interval=0.08, button=_button(button))
    _last_point = (rx, ry)
    return f"{_button(button)} tik x{clicks} → ({rx},{ry})"


def _btn_down(button: str) -> None:
    if _native():
        try:
            winput.button_down(_button(button))
            return
        except Exception as e:  # noqa: BLE001
            _native_fail(e)
    pg().mouseDown(button=_button(button))


def _btn_up(button: str) -> None:
    if _native():
        try:
            winput.button_up(_button(button))
            return
        except Exception as e:  # noqa: BLE001
            _native_fail(e)
    pg().mouseUp(button=_button(button))


def mouse_down(x: float | None = None, y: float | None = None, button: str = "left") -> str:
    safety.check_stop()
    if x is not None and y is not None:
        rx, ry = to_real(x, y)
        _glide(rx, ry)
    _btn_down(button)
    return "Fare tusu basili tutuluyor."


def mouse_up(x: float | None = None, y: float | None = None, button: str = "left") -> str:
    safety.check_stop()
    if x is not None and y is not None:
        rx, ry = to_real(x, y)
        _glide(rx, ry)
    _btn_up(button)
    return "Fare tusu birakildi."


def drag(x1: float, y1: float, x2: float, y2: float, button: str = "left") -> str:
    global _last_point
    safety.check_stop()
    ax, ay = to_real(x1, y1)
    bx, by = to_real(x2, y2)
    _glide(ax, ay)
    time.sleep(0.04)
    _btn_down(button)
    try:
        time.sleep(0.03)
        if _native():
            try:
                dist = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
                winput.glide(bx, by, duration=max(0.12, min(0.5, dist / 3000.0)), check=safety.check_stop)
            except safety.TaskStopped:
                raise
            except Exception as e:  # noqa: BLE001
                _native_fail(e)
                pg().moveTo(bx, by, duration=0.2)
        else:
            steps = 12
            for i in range(1, steps + 1):
                pg().moveTo(ax + (bx - ax) * i / steps, ay + (by - ay) * i / steps, duration=0.02)
        time.sleep(0.04)
    finally:
        _btn_up(button)
    _last_point = (bx, by)
    return f"Surukleme ({ax},{ay}) → ({bx},{by})"


def scroll(amount: int, x: float | None = None, y: float | None = None) -> str:
    """amount > 0 yukari, < 0 asagi (tekerlek adimi)."""
    safety.check_stop()
    if x is not None and y is not None:
        rx, ry = to_real(x, y)
        _glide(rx, ry)
    n = int(amount)
    if _native():
        try:
            step = 1 if n > 0 else -1
            for _ in range(min(abs(n), 40)):
                winput.wheel(step)
                time.sleep(0.008)
            return f"Kaydirildi: {amount}"
        except Exception as e:  # noqa: BLE001
            _native_fail(e)
    pg().scroll(n * 100 if abs(n) < 20 else n)
    return f"Kaydirildi: {amount}"


# ── Pano ────────────────────────────────────────────────────────────────────
def get_clipboard() -> str:
    if IS_WIN:
        import win32clipboard

        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                return str(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT))
            return ""
        finally:
            win32clipboard.CloseClipboard()
    return ""


def set_clipboard(text: str) -> None:
    if not IS_WIN:
        raise GuiUnavailable("Pano yalnizca Windows'ta destekleniyor.")
    import win32clipboard

    for attempt in range(5):
        try:
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
            finally:
                win32clipboard.CloseClipboard()
            return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("Pano acilamadi.")


# ── Klavye ──────────────────────────────────────────────────────────────────
def foreground_title() -> str:
    if not IS_WIN:
        return ""
    try:
        import win32gui

        return win32gui.GetWindowText(win32gui.GetForegroundWindow()) or ""
    except Exception:
        return ""


def type_text(text: str, press_enter: bool = False) -> str:
    """
    ASCII metni dogrudan yazar. Turkce/Unicode karakter veya uzun metin varsa
    panoya koyup Ctrl+V ile yapistirir (pyautogui.write ASCII disi karakteri
    yazamaz). Eski pano icerigi geri yuklenir.
    """
    safety.check_stop()
    text = str(text)
    if _native() and len(text) <= 1500:
        try:
            winput.type_unicode(text)
            if press_enter:
                winput.press_combo(["enter"])
            return f"{len(text)} karakter yazildi" + (" ve Enter'a basildi." if press_enter else ".")
        except Exception as e:  # noqa: BLE001
            _native_fail(e)
    if text.isascii() and len(text) <= 200 and "\n" not in text:
        pg().write(text, interval=0.0)
    else:
        previous = ""
        try:
            previous = get_clipboard()
        except Exception:
            pass
        set_clipboard(text)
        time.sleep(0.03)
        pg().hotkey("ctrl", "v")
        time.sleep(0.12)
        try:
            if previous:
                set_clipboard(previous)
        except Exception:
            pass
    if press_enter:
        pg().press("enter")
    return f"{len(text)} karakter yazildi" + (" ve Enter'a basildi." if press_enter else ".")


_KEY_ALIASES = {
    "windows": "win", "super": "win", "cmd": "win", "control": "ctrl", "return": "enter",
    "esc": "esc", "escape": "esc", "del": "delete", "page_up": "pageup",
    "page_down": "pagedown", "arrowup": "up", "arrowdown": "down",
    "arrowleft": "left", "arrowright": "right", "spacebar": "space", "bksp": "backspace",
}


def _normalize_keys(keys) -> list[str]:
    if isinstance(keys, str):
        parts = [p for p in keys.replace(" ", "").split("+") if p]
    else:
        parts = [str(k) for k in (keys or [])]
    return [_KEY_ALIASES.get(p.lower(), p.lower()) for p in parts]


def press_keys(keys, repeat: int = 1) -> str:
    """'ctrl+c', 'win+r', ['alt','tab'], 'enter' ..."""
    safety.check_stop()
    seq = _normalize_keys(keys)
    if not seq:
        return "Tus belirtilmedi."
    repeat = max(1, min(20, int(repeat or 1)))
    if _native():
        try:
            if all(winput.vk_for(k) is not None for k in seq):
                for _ in range(repeat):
                    winput.press_combo(seq)
                    time.sleep(0.015)
                return f"Tus: {'+'.join(seq)} x{repeat}"
        except Exception as e:  # noqa: BLE001
            _native_fail(e)
    for _ in range(repeat):
        if len(seq) == 1:
            pg().press(seq[0])
        else:
            pg().hotkey(*seq)
        time.sleep(0.03)
    return f"Tus: {'+'.join(seq)} x{repeat}"


# ── Pencere yonetimi (Windows) ─────────────────────────────────────────────
def _require_win():
    if not IS_WIN:
        raise GuiUnavailable("Pencere yonetimi yalnizca Windows'ta calisir.")


def list_windows(limit: int = 40) -> list[dict]:
    _require_win()
    import win32gui
    import win32process

    out: list[dict] = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if not title.strip():
            return
        try:
            l, t, r, b = win32gui.GetWindowRect(hwnd)
        except Exception:
            return
        if r - l < 40 or b - t < 40:
            return
        proc = ""
        try:
            import psutil

            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            proc = psutil.Process(pid).name()
        except Exception:
            pass
        out.append({
            "hwnd": int(hwnd), "title": title, "process": proc,
            "rect": [l, t, r, b],
            "minimized": bool(win32gui.IsIconic(hwnd)),
        })

    win32gui.EnumWindows(cb, None)
    return out[: max(1, int(limit))]


_ERR_RE = None


def _self_is_admin() -> bool:
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def hwnd_is_elevated(hwnd: int) -> bool:
    """Pencerenin sureci yonetici yetkisiyle mi calisiyor? (Yetkisiz EROAI bu pencereye tiklayamaz/yazamaz — UIPI.)"""
    if not IS_WIN:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        import win32process

        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        k32, adv = ctypes.windll.kernel32, ctypes.windll.advapi32
        k32.OpenProcess.restype = wintypes.HANDLE
        ph = k32.OpenProcess(0x1000, False, pid)
        if not ph:
            return True           # acilamiyorsa buyuk olasilikla yukseltilmis surectir
        try:
            th = wintypes.HANDLE()
            if not adv.OpenProcessToken(ph, 8, ctypes.byref(th)):
                return True
            try:
                elev = wintypes.DWORD()
                size = wintypes.DWORD()
                adv.GetTokenInformation(th, 20, ctypes.byref(elev), ctypes.sizeof(elev), ctypes.byref(size))
                return bool(elev.value)
            finally:
                k32.CloseHandle(th)
        finally:
            k32.CloseHandle(ph)
    except Exception:
        return False


def _is_alert(title: str, cls: str) -> bool:
    global _ERR_RE
    import re

    if _ERR_RE is None:
        _ERR_RE = re.compile(r"(hata|error|uyar[ıi]|warning|exception|crash|yan[ıi]t vermiyor|not responding|failed|ba[sş]ar[ıi]s[ıi]z|"
                             r"g[uü]venlik|security|izin|permission|update|g[uü]ncelle|confirm|onay|kaydet|save changes)", re.I)
    return cls == "#32770" or bool(_ERR_RE.search(title or ""))


def windows_overview(limit: int = 25) -> str:
    """Tum acik pencereler: hangi program, hangi monitorde, on planda mi, simge durumunda mi, uyari/hata penceresi mi."""
    if not IS_WIN:
        return ""
    try:
        import win32gui

        mons = monitors()
        fg = win32gui.GetForegroundWindow()
        self_admin = _self_is_admin()
        rows, alerts = [], []
        for w in list_windows(80):
            l, t, r, b = w["rect"]
            mi = 0
            for i, m in enumerate(mons):
                if m[0] <= (l + r) // 2 < m[0] + m[2] and m[1] <= (t + b) // 2 < m[1] + m[3]:
                    mi = i + 1
                    break
            try:
                cls = win32gui.GetClassName(w["hwnd"])
            except Exception:
                cls = ""
            hung = False
            try:
                import ctypes

                hung = bool(ctypes.windll.user32.IsHungAppWindow(w["hwnd"]))
            except Exception:
                pass
            flags = []
            if w["hwnd"] == fg:
                flags.append("ON PLANDA")
            if w["minimized"]:
                flags.append("simge durumunda")
            if hung:
                flags.append("YANIT VERMIYOR")
            if not self_admin and hwnd_is_elevated(w["hwnd"]):
                flags.append("YONETICI YETKISINDE: EROAI normal calisiyor, tik/yazi ENGELLENIR → EROAI'yi yonetici olarak yeniden baslat")
            alert = _is_alert(w["title"], cls)
            if alert and not w["minimized"]:
                flags.append("UYARI/HATA/ONAY PENCERESI")
                alerts.append(w["title"])
            rows.append(f"- [{w['process'] or '?'}] {w['title'][:70]} — monitor {mi or '?'}" + (f" ({', '.join(flags)})" if flags else ""))
            if len(rows) >= limit:
                break
        head = f"ACIK PENCERELER ({len(mons)} monitor; ekran goruntusu monitor " + \
               (str(1 + mons.index(_cap_rect)) if _cap_rect in mons else "tum ekranlar") + "):\n"
        tail = ("\nDIKKAT: uyari/hata penceresi var → once onu oku: " + " | ".join(alerts[:4])) if alerts else ""
        return head + "\n".join(rows) + tail
    except Exception:
        return ""


def capture_window(hwnd: int):
    """Pencereyi DOGRUDAN yakalar (baska pencerelerle ortulu olsa da; WPF/Visual Studio/DirectX uygulamalari dahil). (img, kara_mi)"""
    _require_win()
    import ctypes

    import win32gui
    import win32ui
    from PIL import Image

    l, t, r, b = win32gui.GetWindowRect(hwnd)
    w, h = max(1, r - l), max(1, b - t)
    hdc = win32gui.GetWindowDC(hwnd)
    mfc = win32ui.CreateDCFromHandle(hdc)
    save = mfc.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(mfc, w, h)
    save.SelectObject(bmp)
    try:
        ctypes.windll.user32.PrintWindow(hwnd, save.GetSafeHdc(), 2)     # PW_RENDERFULLCONTENT
        bits = bmp.GetBitmapBits(True)
        img = Image.frombuffer("RGB", (w, h), bits, "raw", "BGRX", 0, 1)
    finally:
        win32gui.DeleteObject(bmp.GetHandle())
        save.DeleteDC()
        mfc.DeleteDC()
        win32gui.ReleaseDC(hwnd, hdc)
    black = img.convert("L").getextrema()[1] < 8
    return img, black


def grab_all_screens():
    """Butun monitorlerin tek goruntusu."""
    global _cap_rect, _cap_at
    mons = monitors()
    l = min(m[0] for m in mons); t = min(m[1] for m in mons)
    r = max(m[0] + m[2] for m in mons); b = max(m[1] + m[3] for m in mons)
    import mss
    from PIL import Image

    with mss.mss() as sct:
        raw = sct.grab({"left": l, "top": t, "width": r - l, "height": b - t})
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    _cap_rect, _cap_at = (l, t, r - l, b - t), time.time()
    return img


def _find_hwnd(title_part: str) -> int:
    needle = (title_part or "").lower().strip()
    if not needle:
        raise ValueError("Pencere basligi belirtilmedi.")
    wins = list_windows(200)
    for w in wins:
        if needle in w["title"].lower() or needle in w["process"].lower():
            return w["hwnd"]
    raise LookupError(f"'{title_part}' ile eslesen acik pencere bulunamadi.")


def focus_hwnd(hwnd: int) -> str:
    """Verilen pencereyi one getirir (simgedeyse geri yukler)."""
    _require_win()
    import win32con
    import win32gui

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    try:
        # Windows on plana getirmeyi kisitlar; Alt tusu bu kisitlamayi asar.
        pg().press("alt")
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.BringWindowToTop(hwnd)
    time.sleep(0.25)
    return f"Odak: {win32gui.GetWindowText(hwnd)}"


def focus_window(title_part: str) -> str:
    _require_win()
    return focus_hwnd(_find_hwnd(title_part))


def window_action(title_part: str, action: str, x: int | None = None, y: int | None = None,
                  width: int | None = None, height: int | None = None) -> str:
    """action: minimize | maximize | restore | close | move | resize"""
    _require_win()
    import win32con
    import win32gui

    safety.check_stop()
    hwnd = _find_hwnd(title_part)
    title = win32gui.GetWindowText(hwnd)
    a = (action or "").lower()
    if a == "minimize":
        win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
    elif a == "maximize":
        win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
    elif a == "restore":
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    elif a == "close":
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)   # nazik kapatma
        import time as _t
        for _ in range(12):                                   # gercekten kapandi mi? (en fazla ~3 sn)
            _t.sleep(0.25)
            if not win32gui.IsWindow(hwnd) or not win32gui.IsWindowVisible(hwnd):
                return f"'{title}' KAPANDI (dogrulandi: pencere artik yok)."
        return (f"'{title}' kapanmadi: pencere hala acik (kaydet/onay penceresi bekliyor olabilir). "
                "Ekrana bak; gerekirse kullaniciya sor. KAPATILDI DEME.")
    elif a in ("move", "resize"):
        l, t, r, b = win32gui.GetWindowRect(hwnd)
        nx = int(x) if x is not None else l
        ny = int(y) if y is not None else t
        nw = int(width) if width is not None else r - l
        nh = int(height) if height is not None else b - t
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.MoveWindow(hwnd, nx, ny, nw, nh, True)
    else:
        return f"Bilinmeyen pencere eylemi: {action}"
    return f"'{title}' → {a}"


# ── UI Automation (pywinauto) ───────────────────────────────────────────────
def _uia_window(title_part: str):
    from pywinauto import Desktop

    needle = (title_part or "").lower().strip()
    desk = Desktop(backend="uia")
    for w in desk.windows():
        try:
            if not needle or needle in (w.window_text() or "").lower():
                return w
        except Exception:
            continue
    raise LookupError(f"UIA penceresi bulunamadi: {title_part}")


def list_ui_elements(window_title: str = "", max_items: int = 80, time_budget: float = 5.0) -> list[dict]:
    """
    Pencerenin gorunur kontrollerini (ad, tur, otomasyon kimligi, merkez
    koordinati) listeler. Ekran goruntusunden daha guvenilir tiklama saglar.
    """
    _require_win()
    safety.check_stop()
    win = _uia_window(window_title or foreground_title())
    deadline = time.time() + time_budget
    out: list[dict] = []
    interesting = {"Button", "Edit", "MenuItem", "ListItem", "TabItem", "CheckBox",
                   "RadioButton", "ComboBox", "Hyperlink", "TreeItem", "Text",
                   "DataItem", "SplitButton", "Document"}

    def walk(el, depth):
        if len(out) >= max_items or time.time() > deadline or depth > 12:
            return
        try:
            children = el.children()
        except Exception:
            return
        for ch in children:
            if len(out) >= max_items or time.time() > deadline:
                return
            try:
                info = ch.element_info
                ctype = info.control_type
                name = (info.name or "").strip()
                if ctype in interesting and (name or ctype in ("Edit", "Document")):
                    r = ch.rectangle()
                    if r.width() > 2 and r.height() > 2:
                        cx, cy = to_norm((r.left + r.right) // 2, (r.top + r.bottom) // 2)
                        out.append({
                            "name": name[:80], "type": ctype,
                            "auto_id": (info.automation_id or "")[:60],
                            "x": cx, "y": cy,
                        })
            except Exception:
                pass
            walk(ch, depth + 1)

    walk(win, 0)
    return out


def click_ui_element(window_title: str, name: str = "", control_type: str = "",
                     auto_id: str = "") -> str:
    _require_win()
    safety.check_stop()
    win = _uia_window(window_title or foreground_title())
    kwargs = {}
    if name:
        kwargs["title"] = name
    if control_type:
        kwargs["control_type"] = control_type
    if auto_id:
        kwargs["auto_id"] = auto_id
    if not kwargs:
        raise ValueError("name, control_type veya auto_id'den en az biri gerekli.")
    el = win.child_window(**kwargs).wrapper_object()
    try:
        el.invoke()
    except Exception:
        el.click_input()
    return f"UIA tiklandi: {name or auto_id or control_type}"
