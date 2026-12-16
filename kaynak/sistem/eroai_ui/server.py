"""
EroaiUI: JarvisUI (Tk) ile ayni yuzeyi sunan, web tabanli EROAI v3.0 PRO arayuzu.

  * Yerel sunucu 127.0.0.1 uzerinde calisir; rastgele belirtec (cerez) + Host/Origin kontrolu
    ile baska sitelerin/sureclerin API'yi cagirmasi engellenir.
  * Arayuz bir Edge/Chrome "uygulama penceresi" (--app) icinde acilir; pencere kapaninca EROAI kapanir.
  * Olaylar SSE ile (/events), komutlar POST /api/<ad> ile gider.
"""

from __future__ import annotations

import collections
import json
import mimetypes
import os
import queue
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, parse_qs, urlparse

from . import api as api_mod
from . import customize
from . import sysinfo

WEB_DIR = Path(__file__).resolve().parent / "web"
IS_WIN = sys.platform == "win32"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_BODY = 2 * 1024 * 1024


# ═════════════════════════ olay yolu ═════════════════════════
class Bus:
    def __init__(self):
        self._clients: list[queue.Queue] = []
        self._lock = threading.Lock()
        self.ever_connected = False
        self.empty_since: float | None = None

    def add(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=400)
        with self._lock:
            self._clients.append(q)
            self.ever_connected = True
            self.empty_since = None
        return q

    def remove(self, q):
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)
            if not self._clients:
                self.empty_since = time.time()

    def count(self) -> int:
        with self._lock:
            return len(self._clients)

    def publish(self, t: str, d=None):
        msg = json.dumps({"t": t, "d": d}, ensure_ascii=False)
        with self._lock:
            for q in list(self._clients):
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    pass


class _RootShim:
    """main.py / manager.py'nin Tk 'root' ile yaptigi cagrilar icin ince katman."""

    def __init__(self, ui: "EroaiUI"):
        self._ui = ui

    def mainloop(self):
        self._ui._quit.wait()

    def after(self, ms, fn=None, *a):
        if fn is None:
            return None

        def run():
            try:
                fn(*a)
            except Exception:
                pass

        t = threading.Timer(max(0, ms) / 1000.0, run)
        t.daemon = True
        t.start()
        return t

    def iconify(self):
        self._ui.window_action("min")

    def deiconify(self):
        self._ui.window_action("restore")

    def withdraw(self):
        self._ui.window_action("hide")

    def lift(self):
        self._ui.window_action("front")

    def attributes(self, *a, **k):
        return None

    def update(self):
        return None


# ═════════════════════════ HTTP ═════════════════════════
class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    ui: "EroaiUI" = None  # type: ignore

    def log_message(self, *a):  # sessiz
        return

    # -- yetki --
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{self.ui.port}", f"localhost:{self.ui.port}")

    def _cookie_ok(self) -> bool:
        if self.ui.dev:
            return True
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "eroai_k" and secrets.compare_digest(v, self.ui.token):
                return True
        return False

    def _origin_ok(self) -> bool:
        o = self.headers.get("Origin")
        return o is None or o in (f"http://127.0.0.1:{self.ui.port}", f"http://localhost:{self.ui.port}")

    def _send(self, code, body: bytes, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    # -- yollar --
    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        u = urlparse(self.path)
        path = u.path
        if path == "/events":
            return self._sse()
        if path in ("/", "/index.html"):
            qk = (parse_qs(u.query).get("k") or [""])[0]
            extra = {}
            if not self.ui.dev:
                if qk and secrets.compare_digest(qk, self.ui.token):
                    extra["Set-Cookie"] = f"eroai_k={self.ui.token}; Path=/; HttpOnly; SameSite=Strict"
                elif not self._cookie_ok():
                    return self._send(403, "EROAI: yetkisiz erişim.".encode("utf-8"), "text/plain; charset=utf-8")
            html = (customize.overlay_file("index.html") or (WEB_DIR / "index.html")).read_bytes()
            return self._send(200, html, "text/html; charset=utf-8", extra)
        if path.startswith("/api/"):
            return self._send(405, b'{"ok":false}')
        if path.startswith("/media/"):
            if not self.ui.dev and not self._cookie_ok():
                return self._send(403, b"forbidden", "text/plain")
            mp = self.ui._media.get(path[7:])
            if not mp or not Path(mp).is_file():
                return self._send(404, b"not found", "text/plain")
            ex = {"Content-Disposition": 'attachment; filename*=UTF-8\'\'' + quote(Path(mp).name)} if "dl=1" in (u.query or "") else None
            return self._send(200, Path(mp).read_bytes(), mimetypes.guess_type(str(mp))[0] or "application/octet-stream", ex)
        rel = path.lstrip("/")
        ov = customize.overlay_file(rel) if rel in customize.ALLOWED else None
        f = ov.resolve() if ov else (WEB_DIR / rel).resolve()
        if ov:
            self._overlay_served = True
        try:
            if not ov:
                f.relative_to(WEB_DIR.resolve())
        except ValueError:
            return self._send(404, b"not found", "text/plain")
        if not f.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if f.suffix == ".js":
            ctype = "text/javascript; charset=utf-8"
        elif f.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif f.suffix == ".svg":
            ctype = "image/svg+xml"
        self._send(200, f.read_bytes(), ctype)

    def do_POST(self):
        if not (self._host_ok() and self._origin_ok() and self._cookie_ok()):
            return self._send(403, b'{"ok":false,"error":"yetkisiz"}')
        path = urlparse(self.path).path
        if not path.startswith("/api/"):
            return self._send(404, b'{"ok":false}')
        name = path[5:]
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                return self._send(413, b'{"ok":false,"error":"cok buyuk"}')
            data = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, b'{"ok":false,"error":"gecersiz istek"}')
        if name == "answer":
            self.ui._resolve(str(data.get("id")), data.get("value"))
            return self._send(200, b'{"ok":true}')
        fn = api_mod.HANDLERS.get(name)
        if not fn:
            return self._send(404, b'{"ok":false,"error":"bilinmeyen uc nokta"}')
        try:
            res = fn(self.ui, data if isinstance(data, dict) else {})
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        self._send(200, json.dumps(res, ensure_ascii=False, default=str).encode("utf-8"))

    def _sse(self):
        if not self._cookie_ok():
            return self._send(403, b"forbidden", "text/plain")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = self.ui.bus.add()
        try:
            self.wfile.write(self.ui._hello().encode("utf-8"))
            self.wfile.flush()
            while not self.ui._quit.is_set():
                try:
                    msg = q.get(timeout=4)
                    self.wfile.write(b"data: " + msg.encode("utf-8") + b"\n\n")
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.ui.bus.remove(q)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 128          # cok istek/yenileme aninda baglanti reddedilmesin


# ═════════════════════════ EroaiUI ═════════════════════════
_WX_TR = {
    "113": "Açık", "116": "Parçalı bulutlu", "119": "Bulutlu", "122": "Kapalı", "143": "Puslu", "248": "Sisli", "260": "Yoğun sis",
    "176": "Yer yer yağmur", "263": "Çisenti", "266": "Çisenti", "293": "Hafif yağmur", "296": "Hafif yağmur", "299": "Yağmurlu",
    "302": "Yağmurlu", "305": "Kuvvetli yağmur", "308": "Şiddetli yağmur", "353": "Hafif sağanak", "356": "Sağanak", "359": "Şiddetli sağanak",
    "179": "Yer yer kar", "227": "Kar yağışlı", "230": "Kar fırtınası", "323": "Hafif kar", "326": "Hafif kar", "329": "Karlı", "332": "Karlı",
    "335": "Yoğun kar", "338": "Yoğun kar", "368": "Kar sağanağı", "371": "Kar sağanağı", "182": "Karla karışık yağmur", "185": "Donan çisenti",
    "281": "Donan çisenti", "284": "Donan çisenti", "311": "Donan yağmur", "314": "Donan yağmur", "317": "Karla karışık yağmur",
    "320": "Karla karışık yağmur", "350": "Dolu", "374": "Dolu", "377": "Dolu", "386": "Gök gürültülü sağanak", "389": "Gök gürültülü fırtına",
    "392": "Gök gürültülü kar", "395": "Gök gürültülü kar", "200": "Gök gürültülü",
}


def weather_tr(code, fallback: str = "") -> str:
    """wttr.in hava kodunu Turkce aciklamaya cevirir (Ingilizce yedek metni gostermez)."""
    d = _WX_TR.get(str(code or ""))
    if d:
        return d
    f = str(fallback or "").strip()
    return f if f and not f.isascii() else (f.capitalize() if f else "—")


class EroaiUI:
    def __init__(self, launch: bool = True, dev: bool = False, port: int = 0):
        from app_config import has_gemini_api_key

        self.dev = dev
        self.token = secrets.token_urlsafe(24)
        self.bus = Bus()
        self.root = _RootShim(self)
        self._quit = threading.Event()
        self._chat: collections.deque = collections.deque(maxlen=300)
        self._active_conv_id: int | None = None
        try:
            self._load_or_create_active_conversation()
        except Exception:  # noqa: BLE001 — DB sorunu sohbeti BASLATMAYI engellemesin, bos/gecici bellekle devam et
            pass
        self._media: dict = {}
        self._hz = None
        self._hz_max = None
        self._pending: dict[str, tuple[threading.Event, dict]] = {}
        self._plock = threading.Lock()

        # Tk arayuzuyle ayni yuzey
        self.muted = False
        self.paused = False
        self.on_text_command = None
        self.on_pause_toggle = None
        self.on_voice_change = None
        self.on_effects_state_change = None
        self.on_webcam_toggle = None
        self.on_stop_command = None
        self.controller = None
        self._state = "THINKING"
        self.api_ok = None
        self.task_running = False
        self.online = True
        self.last_ping = None
        self._weather = None
        self._weather_evt = threading.Event()
        self._stats = None
        self._hwnds: list[int] = []
        self.api_key_ready = bool(has_gemini_api_key())

        # sunucu
        _Handler.ui = self
        self._srv = _Server(("127.0.0.1", port), _Handler)
        self.port = self._srv.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/?k={self.token}"
        threading.Thread(target=self._srv.serve_forever, daemon=True, name="sari-http").start()
        threading.Thread(target=self._stats_loop, daemon=True, name="sari-stats").start()
        threading.Thread(target=self._weather_loop, daemon=True, name="sari-weather").start()
        self.init_badge()
        try:    # acilista bilgisayarin konumunu al (Windows konum izni kapaliysa acmayi dener; olmazsa IP ile yaklasik)
            from . import geoloc as _g
            from desktop_control import settings as _s
            if _s.get("auto_location") is not False:
                _g.start_background()
        except Exception:
            pass
        try:    # telefon baglantisi daha once acildiysa tekrar baslat
            from . import remote as _r
            from desktop_control import settings as _s2
            if _s2.get("remote_enabled"):
                _r.start(self)
        except Exception:
            pass
        threading.Thread(target=self._watch_clients, daemon=True, name="sari-watch").start()
        customize.set_reload_callback(lambda: self.bus.publish("reload", {}))
        if launch:
            self._launch_window()

    # ---------- pencere ----------
    @staticmethod
    def _find_browser() -> str | None:
        if not IS_WIN:
            return shutil.which("chromium") or shutil.which("google-chrome") or shutil.which("microsoft-edge")
        cands = []
        for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            b = os.environ.get(env)
            if b:
                cands.append(Path(b) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
                cands.append(Path(b) / "Google" / "Chrome" / "Application" / "chrome.exe")
        for c in cands:
            if c.exists():
                return str(c)
        return shutil.which("msedge") or shutil.which("chrome")

    def _launch_window(self):
        from app_paths import data_path

        exe = self._find_browser()
        if not exe:
            import webbrowser

            print("[EROAI] Edge/Chrome bulunamadi; varsayilan tarayicida aciliyor:", self.url)
            webbrowser.open(self.url)
            return
        sw, sh = 1920, 1080
        if IS_WIN:
            try:
                import ctypes

                ctypes.windll.user32.SetProcessDPIAware()
                sw, sh = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
            except Exception:
                pass
        w = min(1600, sw - 60)
        h = int(w * 9 / 16) + 34
        if h > sh - 50:
            h = sh - 50
            w = int((h - 34) * 16 / 9)
        profile = data_path("ui_profile", ".keep").parent
        args = [exe, f"--app={self.url}", f"--window-size={w},{h}",
                f"--window-position={max(0, (sw - w) // 2)},{max(0, (sh - h) // 2 - 10)}",
                f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows", "--disable-features=CalculateNativeWinOcclusion,Translate,IntensiveWakeUpThrottling,TabFreeze,msSleepingTabs,SleepingTabs",
                "--overscroll-history-navigation=0", "--autoplay-policy=no-user-gesture-required",
                "--enable-gpu-rasterization", "--ignore-gpu-blocklist", "--enable-zero-copy"]       # dikey senkron ACIK: tavan = monitor Hz, takilma yok
        print(f"[EROAI] Arayuz penceresi aciliyor: {exe}")
        try:
            subprocess.Popen(args, creationflags=_NOWIN if IS_WIN else 0)
            if IS_WIN:
                try:
                    from . import winstyle
                    ico = Path(__file__).resolve().parent / "web" / "assets" / "sari.ico"
                    winstyle.style_when_ready(self._find_hwnds, str(ico))
                except Exception as e:
                    print("[EROAI] Baslik cubugu boyanamadi:", e)
        except Exception as e:
            print("[EROAI] Pencere acilamadi:", e)

    def _find_hwnds(self) -> list[int]:
        if not IS_WIN:
            return []
        try:
            from desktop_control import power_tools

            return power_tools._find_sari_windows()
        except Exception:
            return []

    def window_action(self, action: str):
        if not IS_WIN:
            return
        import ctypes

        u = ctypes.windll.user32
        for h in (self._find_hwnds() or self._hwnds):
            if action == "min":
                u.ShowWindow(h, 6)
            elif action in ("restore", "front"):
                u.ShowWindow(h, 9)
                u.SetForegroundWindow(h)
            elif action == "max":
                u.ShowWindow(h, 9 if u.IsZoomed(h) else 3)
            elif action == "maximize":
                u.ShowWindow(h, 3)
                u.SetForegroundWindow(h)
            elif action == "hide":
                u.ShowWindow(h, 0)
            self._hwnds = [h]

    def quit(self):
        self._quit.set()
        try:        # Instagram izleme worker'i calisiyorsa GUVENLE kapanmasi icin isaret birak (bekleme YAPMAZ)
            from desktop_control import ig_tasks

            ig_tasks.signal_worker_stop_nowait()
        except Exception:
            pass
        try:
            self._srv.shutdown()
        except Exception:
            pass
        threading.Timer(0.4, lambda: os._exit(0)).start()

    @staticmethod
    def _is_hidden() -> bool:
        try:
            from desktop_control import power_tools, settings

            return bool(power_tools._hidden_hwnds) or bool(settings.get("hidden_mode"))
        except Exception:
            return False

    def _watch_clients(self):
        """Pencere kapaninca (SSE baglantisi bitince) EROAI'yi kapat."""
        while not self._quit.is_set():
            time.sleep(1.0)
            b = self.bus
            if self._is_hidden():
                continue                       # gizli modda pencere gorunmez; EROAI dinlemeye devam eder
            if b.ever_connected and b.count() == 0 and b.empty_since and time.time() - b.empty_since > 12 and not self.dev:
                print("[EROAI] Arayuz penceresi kapandi; EROAI kapaniyor.")
                self.quit()
                return

    # ---------- Tk arayuzu ile ayni yuzey ----------
    def wait_for_api_key(self):
        asked = 0.0
        while not self.api_key_ready:
            if self.bus.count() and time.time() - asked > 20:
                self.bus.publish("apikey")
                asked = time.time()
            time.sleep(0.2)

    def set_state(self, state: str):
        self._state = state
        self._badge_update()
        self.bus.publish("state", {"state": state, "paused": self.paused})
        if state == "LISTENING" and self.api_ok is not True:
            self.set_api_status(True)

    def _badge_update(self):
        b = getattr(self, "badge", None)
        if b is None:
            return
        try:
            from .cursor_badge import should_show, is_busy

            st, tr = getattr(self, "_state", ""), getattr(self, "task_running", False)
            b.set_active(should_show(st, tr))
            b.set_busy(is_busy(st, tr))
        except Exception:
            pass

    def pulse_badge(self, sec: float = 4.0):
        b = getattr(self, "badge", None)
        if b is not None:
            b.pulse(sec)

    def set_badge_enabled(self, on: bool):
        b = getattr(self, "badge", None)
        if b is not None:
            b.set_enabled(on)

    def init_badge(self):
        """Fare rozetini baslatir (Windows + Tk varsa). Ayar: cursor_badge."""
        if os.environ.get("EROAI_UI", os.environ.get("SARI_UI", "")).lower() == "tk":
            return
        try:
            from desktop_control import settings
            from .cursor_badge import CursorBadge

            self.badge = CursorBadge()
            self.badge.set_enabled(bool(settings.get("cursor_badge")))
            self.badge.set_active(True)
            self.badge.start()
        except Exception as e:
            print("[EROAI] Imlec rozeti baslatilamadi:", e)

    def set_api_status(self, ok):
        self.api_ok = ok
        self.bus.publish("api", {"ok": ok})

    def set_task_running(self, running: bool):
        self.task_running = bool(running)
        self._badge_update()
        self.bus.publish("task", {"running": self.task_running})

    def set_audio_level(self, kind: str, level: float):
        now = time.time()
        last = getattr(self, "_last_audio", 0.0)
        if now - last < 0.06:
            return
        self._last_audio = now
        self.bus.publish("audio", {"mic": level if kind == "mic" else 0.0, "out": level if kind == "out" else 0.0})

    def write_log(self, text: str):
        t = str(text or "")
        low = t.lower()
        # "ADIM[durum]: metin" bicimi -> GOREV KARTI (Build -55). Gercek, cok adimli bir aracin
        # (orn. Yazilim Magazasi kurulumu) her ADIMINI ayri bir kucuk kart olarak gosterir; duz
        # metin degil, durumu (calisiyor/tamam/hata) renkle belli eden bir UI parcasidir.
        if low.startswith("adim["):
            try:
                state = t[5:t.index("]")].strip().lower()
                body = t[t.index(":", t.index("]")) + 1:].strip()
            except ValueError:
                state, body = "calisiyor", t
            # Build -65: "ADIM[durum:yuzde]: metin" bicimi -- uzun suren islemler (surucu/
            # calisma-zamani kurulumu vb.) artik sessizce beklemek yerine GERCEK yuzde ilerlemesi
            # de bildirebiliyor. Yuzde YOKSA (eski bicim) davranis TAMAMEN degismez.
            pct = None
            if ":" in state:
                state, _, pct_raw = state.partition(":")
                state = state.strip()
                try:
                    pct = max(0, min(100, int(pct_raw.strip())))
                except ValueError:
                    pct = None
            entry = {"who": "adim", "state": state if state in ("calisiyor", "tamam", "hata") else "calisiyor",
                      "text": body, "ts": time.strftime("%H:%M")}
            if pct is not None:
                entry["pct"] = pct
            self._chat.append(entry)
            self._persist_chat_entry(entry)
            self.bus.publish("log", entry)
            return
        who, body = "sys", t
        for pre, w in (("siz:", "u"), ("you:", "u"), ("eroai:", "s"), ("sari:", "s"), ("jarvis:", "s"), ("ai:", "s"), ("sys:", "sys"), ("err:", "err")):
            if low.startswith(pre):
                who, body = w, t[len(pre):].strip()
                break
        else:
            # DUZELTME (kullanici bildirimi: ChatGPT/Ollama 'ana beyin' modunda cevaplar
            # sohbet BALONU icinde degil, soluk bir sistem notu gibi gorunuyordu): etiketten
            # sonra "EROAI (ChatGPT modu — ...): cevap" gibi parantezli bir not gelince ":"
            # hemen "sari" ardindan gelmedigi icin yukaridaki TAM eslesme calismiyordu. Burada
            # ilk ":" oncesindeki basligi al, parantez kismini at, geriye kalan tek kelimeyi
            # ayni etiket haritasina bak — eslesirse GERCEK EROAI/kullanici balonu olarak goster.
            if ":" in t:
                head, _, rest = t.partition(":")
                base = head.strip().split("(")[0].strip().lower()
                label_map = {"siz": "u", "you": "u", "sari": "s", "jarvis": "s", "ai": "s", "sys": "sys", "err": "err"}
                if base in label_map and len(head) <= 80:
                    who, body = label_map[base], rest.strip()
            if who == "sys" and body == t and "error" in low:
                who = "err"
        if who == "u":
            self.set_state("THINKING")
        entry = {"who": who, "text": body, "ts": time.strftime("%H:%M")}
        self._chat.append(entry)
        self._persist_chat_entry(entry)
        self.bus.publish("log", entry)

    def show_image(self, path: str, caption: str = "", who: str = "s"):
        """Sohbette gorsel gosterir (tasarim taslaklari, uretilen gorseller, kullanicinin yukledigi gorsel vb.).
        who='u' -> kullanicinin KENDI baloncugunda (orn. kullanicinin yukledigi gorsel icin)."""
        p = Path(path)
        if not p.is_file():
            return
        mid = secrets.token_hex(6)
        self._media[mid] = str(p)
        entry = {"who": who, "text": caption or p.name, "ts": time.strftime("%H:%M"), "img": "/media/" + mid}
        self._chat.append(entry)
        self._persist_chat_entry(entry)
        self.bus.publish("log", entry)

    def show_file(self, path: str, caption: str = "", who: str = "s"):
        """Sohbette indirilebilir dosya karti (gorsel/belge/ses/zip). who='u' -> kullanicinin kendi yukledigi dosya icin."""
        p = Path(path)
        if not p.is_file():
            return
        mid = secrets.token_hex(6)
        self._media[mid] = str(p)
        ext = p.suffix.lower()
        kind = "image" if ext in (".png", ".jpg", ".jpeg", ".webp") else "audio" if ext in (".wav", ".mp3") else "doc"
        f = {"url": "/media/" + mid, "name": p.name, "kind": kind, "size": p.stat().st_size}
        entry = {"who": who, "text": caption or p.name, "ts": time.strftime("%H:%M"), "file": f}
        if kind == "image":
            entry["img"] = f["url"]
        self._chat.append(entry)
        self._persist_chat_entry(entry)
        self.bus.publish("log", entry)

    def clear_chat(self):
        """Sohbet gecmisini temizler (hem Normal hem Sade Mod ayni anda, ayni kaynaktan beslendigi icin).
        AKTIF sohbetin mesajlarini DB'den de siler (yoksa yeniden acilista eski mesajlar geri gelirdi);
        sohbetin kendisini (adini/id'sini) SILMEZ — bunun icin delete_conversation() kullanilir."""
        self._chat.clear()
        conv_id = getattr(self, "_active_conv_id", None)
        if conv_id:
            try:
                from desktop_control import store

                store.clear_conversation_messages(conv_id)
            except Exception:
                pass
        self.bus.publish("chat_cleared", {})

    # ── Coklu sohbet gecmisi (Build -63) ────────────────────────────────────
    def _persist_chat_entry(self, entry: dict) -> None:
        """Mesaji aktif sohbete KALICI olarak kaydeder. GORSEL/DOSYA kartlari (entry'de 'img'/'file'
        varsa) KAYDEDILMEZ — bunlarin adresi (/media/<id>) yalniz bu oturum icin gecerlidir, yeniden
        acilista GECERSIZ olur; boyle bozuk bir karti geri getirmek yerine sessizce atlamak tercih edildi."""
        conv_id = getattr(self, "_active_conv_id", None)
        if not conv_id or entry.get("img") or entry.get("file"):
            return
        try:
            from desktop_control import store

            extra = {k: v for k, v in entry.items() if k not in ("who", "text", "ts")}
            store.add_chat_message(conv_id, entry.get("who", ""), entry.get("text", ""),
                                   entry.get("ts", ""), extra or None)
        except Exception:
            pass

    def _load_or_create_active_conversation(self) -> None:
        from desktop_control import store

        convs = store.list_conversations(limit=1)
        cid = convs[0]["id"] if convs else store.create_conversation()
        self._active_conv_id = cid
        self._chat.clear()
        for m in store.get_chat_messages(cid, limit=300):
            self._chat.append(m)

    def list_conversations(self) -> list[dict]:
        from desktop_control import store

        rows = store.list_conversations(limit=100)
        for r in rows:
            r["active"] = (r["id"] == self._active_conv_id)
        return rows

    def new_conversation(self, title: str = "") -> int:
        from desktop_control import store

        cid = store.create_conversation(title)
        self._active_conv_id = cid
        self._chat.clear()
        self.bus.publish("chat_cleared", {})
        self.bus.publish("conversations_changed", {})
        return cid

    def switch_conversation(self, conv_id: int) -> bool:
        from desktop_control import store

        if not store.get_conversation(conv_id):
            return False
        self._active_conv_id = int(conv_id)
        self._chat.clear()
        for m in store.get_chat_messages(conv_id, limit=300):
            self._chat.append(m)
        self.bus.publish("chat_cleared", {})
        self.bus.publish("chat_reload", {"chat": list(self._chat)})
        return True

    def delete_conversation(self, conv_id: int) -> bool:
        from desktop_control import store

        ok = store.delete_conversation(conv_id)
        if ok and conv_id == self._active_conv_id:
            # aktif sohbet silindiyse: baska birine gec, hicbiri yoksa yenisini olustur
            remaining = store.list_conversations(limit=1)
            if remaining:
                self.switch_conversation(remaining[0]["id"])
            else:
                self.new_conversation()
        self.bus.publish("conversations_changed", {})
        return ok

    def rename_conversation(self, conv_id: int, title: str) -> bool:
        from desktop_control import store

        return store.rename_conversation(conv_id, title)

    def write_debug(self, text: str, level: str = "INFO"):
        print(f"[EROAI:{level}] {text}")

    def mark_user_activity(self, active: bool = True):
        return None

    def play_success_sfx(self):
        return None

    def set_webcam_active(self, active: bool):
        return None

    def update_webcam_preview(self, jpeg_bytes: bytes) -> None:
        return None

    def focus_panel(self, section: str, duration_ms: int = 4200):
        self.bus.publish("focus", {"section": section, "ms": duration_ms})

    # ---------- ayarlar ----------
    def settings_payload(self) -> dict:
        from desktop_control import settings

        s = settings.load()
        s["muted"] = self.muted
        s["paused"] = self.paused
        return s

    def push_settings(self):
        self.bus.publish("settings", self.settings_payload())

    def set_muted(self, muted: bool):
        self.muted = bool(muted)
        self.write_log("SYS: Mikrofon kapatıldı." if self.muted else "SYS: Mikrofon açık.")
        self.push_settings()

    def toggle_pause(self):
        self.paused = not self.paused
        self.set_state("PAUSED" if self.paused else "THINKING")
        self.write_log("SYS: EROAI duraklatıldı." if self.paused else "SYS: EROAI devam ediyor...")
        if self.on_pause_toggle:
            threading.Thread(target=self.on_pause_toggle, args=(self.paused,), daemon=True).start()

    # ---------- onay / soru (manager kullanir) ----------
    def _ask_client(self, kind: str, payload: dict, timeout: float):
        if not self.bus.count():
            return None
        rid = uuid.uuid4().hex
        ev, box = threading.Event(), {}
        with self._plock:
            self._pending[rid] = (ev, box)
        self.bus.publish(kind, dict(payload, id=rid))
        ev.wait(timeout)
        with self._plock:
            self._pending.pop(rid, None)
        return box.get("v")

    def _resolve(self, rid: str, value):
        with self._plock:
            item = self._pending.get(rid)
        if item:
            item[1]["v"] = value
            item[0].set()

    def ask_confirm(self, title: str, message: str, timeout: float = 180.0) -> bool:
        self.window_action("restore")
        return bool(self._ask_client("confirm", {"title": title, "message": message}, timeout))

    def ask_text(self, question: str, timeout: float = 180.0) -> str:
        self.window_action("restore")
        return str(self._ask_client("ask", {"question": question}, timeout) or "")

    # ---------- baslangic durumu ----------
    def _hello(self) -> str:
        d = {"settings": self.settings_payload(), "muted": self.muted, "paused": self.paused, "state": self._state,
             "api_ok": self.api_ok, "task_running": self.task_running, "chat": list(self._chat),
             "weather": self._weather, "stats": self._stats, "need_key": not self.api_key_ready}
        return "data: " + json.dumps({"t": "hello", "d": d}, ensure_ascii=False, default=str) + "\n\n"

    # ---------- arka plan dongüleri ----------
    def _stats_loop(self):
        try:
            import psutil
        except Exception:
            return
        gpu, net = sysinfo.GpuReader(), sysinfo.NetRate()
        self._hz, self._hz_max = sysinfo.refresh_rate()
        psutil.cpu_percent(None)
        n = 0
        while not self._quit.is_set():
            time.sleep(1.0)
            n += 1
            if n % 60 == 0:
                _c, _m = sysinfo.refresh_rate()
                self._hz, self._hz_max = (_c or self._hz), (_m or self._hz_max)
            if n % 5 == 1:
                p = sysinfo.tcp_ping(sysinfo.GEMINI_HOST, 443, 2.0)
                if p is None:
                    p2 = sysinfo.tcp_ping("1.1.1.1", 443, 2.0)
                    self.online = p2 is not None
                else:
                    self.online = True
                self.last_ping = p
            dn, up = net.read()
            try:
                disk = psutil.disk_usage(sysinfo.system_drive()).percent
            except Exception:
                disk = 0
            s = {"cpu": psutil.cpu_percent(None), "ram": psutil.virtual_memory().percent, "disk": disk,
                 "gpu": gpu.poll(), "net_dn": dn, "net_up": up, "ping": self.last_ping, "online": self.online, "hz": self._hz, "hz_max": self._hz_max}
            self._stats = s
            self.bus.publish("stats", s)

    def _weather_loop(self):
        while not self._quit.is_set():
            w = self._fetch_weather()
            if w:
                self._weather = w
                self.bus.publish("weather", w)
            self._weather_evt.clear()
            waited = 0
            while waited < (900 if w else 60):
                if self._quit.is_set():
                    return
                if self._weather_evt.wait(1.0):          # sehir degisti → hemen yenile
                    break
                waited += 1

    def refresh_weather(self):
        self._weather_evt.set()

    @staticmethod
    def _fetch_weather():
        try:
            import requests

            from actions import weather as W

            from desktop_control import settings as _st

            loc = (str(_st.get("weather_city") or "").strip()) or W.configured_location()
            query = loc
            if not loc:
                try:
                    from . import geoloc

                    c = geoloc.coords() if _st.get("auto_location") is not False else None
                    if c:
                        query = f"{c[0]:.3f},{c[1]:.3f}"      # bilgisayarin gercek konumu
                except Exception:
                    pass
            r = requests.get(f"https://wttr.in/{query}" if query else "https://wttr.in", params={"format": "j1", "lang": "tr"},
                             timeout=12, headers=W.HEADERS)
            r.raise_for_status()
            p = r.json()
            cur = (p.get("current_condition") or [{}])[0]
            desc = weather_tr(cur.get("weatherCode"),
                              ((cur.get("lang_tr") or [{}])[0]).get("value") or ((cur.get("weatherDesc") or [{}])[0]).get("value", ""))
            area = ""
            try:
                a = (p.get("nearest_area") or [{}])[0]
                area = ((a.get("areaName") or [{}])[0].get("value") or "").strip()
                region = ((a.get("region") or [{}])[0].get("value") or "").strip()
                if region and region.lower() != area.lower() and not loc:
                    area = f"{area}, {region}"          # bolge de gorunsun (ilce, il)
            except Exception:
                pass
            return {"city": loc or area or W._extract_city(p) or "Konum", "desc": desc, "temp": float(cur.get("temp_C")),
                    "feels": cur.get("FeelsLikeC"), "hum": cur.get("humidity"), "wind": cur.get("windspeedKmph")}
        except Exception:
            return None


SariUI = EroaiUI  # eski ad: geriye donuk uyumluluk (testler ve harici kod icin)
