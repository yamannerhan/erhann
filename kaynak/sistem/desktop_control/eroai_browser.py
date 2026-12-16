"""SARI'nin KENDI tarayicisi: kendi profilli Edge/Chrome penceresi + sayfayi DOM ile dogrudan kontrol (CDP/Playwright).

Neden: ekran goruntusune bakip tiklamak yavas ve hataya aciktir. Burada sayfanin kendisi okunur:
dugmeler/baglantilar numaralanir, tiklama/yazma/kaydirma aninda ve dogrulanarak yapilir; videolar dogrudan
<video> uzerinden (ses, durdur, tam ekran, ileri sar) kontrol edilir. Kendi profili vardir (oturumlar kalici),
kullanicinin gunluk tarayicisina dokunmaz.

Tum Playwright cagrilari TEK bir calisan thread'de yapilir (sync API thread-guvenli degildir).
"""
from __future__ import annotations

import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote_plus

IS_WIN = sys.platform == "win32"
PORT = 9333
_NOWIN = 0x08000000 if IS_WIN else 0

SNAPSHOT_JS = r"""
() => {
  const sel = 'a[href],button,input,textarea,select,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=switch],[onclick],video,[contenteditable=true]';
  const out = []; let n = 0;
  const all = [];
  const walk = root => {                      // acik shadow DOM'lari da tara (chrome://extensions gibi sayfalar)
    root.querySelectorAll('[data-sari-id]').forEach(e => e.removeAttribute('data-sari-id'));
    root.querySelectorAll(sel).forEach(e => all.push(e));
    root.querySelectorAll('*').forEach(e => { if (e.shadowRoot) walk(e.shadowRoot); });
  };
  walk(document);
  const vh = innerHeight, vw = innerWidth;
  for (const el of all) {
    const r = el.getBoundingClientRect();
    if (r.width < 4 || r.height < 4 || r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity === 0) continue;
    const tag = el.tagName.toLowerCase();
    let label = (el.getAttribute('aria-label') || el.innerText || el.value || el.placeholder || el.title || el.alt || '').trim().replace(/\s+/g, ' ').slice(0, 70);
    if (!label && tag === 'video') label = 'video';
    if (!label && tag === 'input') label = el.name || el.type || '';
    if (!label && !el.getAttribute('href')) continue;
    el.setAttribute('data-sari-id', ++n);
    out.push({id: n, tag, type: el.type || el.getAttribute('role') || '', label, href: (el.getAttribute('href') || '').slice(0, 80)});
    if (n >= 90) break;
  }
  return out;
}
"""

LISTING_JS = r"""
() => {
  const priceRe = /(\d[\d.,]{2,})\s?(TL|₺)/i;
  const roomRe = /\d\s?\+\s?\d/;
  const out = [];
  document.querySelectorAll('a[href]').forEach(a => {
    const t = (a.innerText || '').trim().replace(/\s+/g, ' ');
    if (!t || t.length < 6 || t.length > 260) return;
    if (!(priceRe.test(t) || roomRe.test(t))) return;
    out.push({href: a.href, text: t.slice(0, 220)});
  });
  return out.slice(0, 300);
}
"""

CWS_JS = r"""
() => {
  const out = [];
  const seen = new Set();
  document.querySelectorAll('a[href*="/detail/"]').forEach(a => {
    const href = a.href;
    if (seen.has(href) || out.length >= 20) return;
    seen.add(href);
    const img = a.querySelector('img');
    const lines = (a.innerText || '').trim().split('\n').map(s => s.trim()).filter(Boolean);
    if (!lines.length) return;
    out.push({url: href, name: lines[0].slice(0, 120), desc: lines.slice(1).join(' ').slice(0, 200),
              icon: img ? img.src : ''});
  });
  return out;
}
"""

MEDIA_JS = r"""
(args) => {
  const v = document.querySelector('video') || document.querySelector('audio');
  if (!v) return {error: 'sayfada video/ses yok'};
  const a = args.action, val = args.value;
  const clamp = x => Math.max(0, Math.min(1, x));
  if (a === 'mute') v.muted = true;
  else if (a === 'unmute') { v.muted = false; if (v.volume === 0) v.volume = 0.5; }
  else if (a === 'pause') v.pause();
  else if (a === 'play') v.play();
  else if (a === 'volume_down') { v.muted = false; v.volume = clamp(v.volume - 0.25); }
  else if (a === 'volume_up') { v.muted = false; v.volume = clamp(v.volume + 0.25); }
  else if (a === 'volume') { v.muted = false; v.volume = clamp((+val) / 100); }
  else if (a === 'seek') v.currentTime = Math.max(0, v.currentTime + (+val));
  else if (a === 'seek_to') v.currentTime = +val;
  else if (a === 'speed') v.playbackRate = +val;
  else if (a === 'fullscreen') { (v.closest('#movie_player') || v).requestFullscreen && (v.closest('#movie_player') || v).requestFullscreen(); }
  else if (a === 'exit_fullscreen') { document.exitFullscreen && document.exitFullscreen(); }
  else if (a === 'skip_ad') { const b = document.querySelector('.ytp-skip-ad-button,.ytp-ad-skip-button,.ytp-ad-skip-button-modern'); if (b) b.click(); else return {error: 'reklam atla dugmesi yok'}; }
  else return {error: 'bilinmeyen medya eylemi: ' + a};
  return {paused: v.paused, muted: v.muted, volume: Math.round(v.volume * 100), time: Math.round(v.currentTime), duration: Math.round(v.duration || 0), speed: v.playbackRate, fullscreen: !!document.fullscreenElement};
}
"""

MEDIA_ACTIONS = ("mute", "unmute", "pause", "play", "volume_down", "volume_up", "volume", "seek", "seek_to", "speed",
                 "fullscreen", "exit_fullscreen", "skip_ad")


def find_browser(preferred: str = "") -> str | None:
    """SARI'nin KENDI otomasyon tarayicisi icin .exe yolunu bulur.
    ESKI DAVRANIS BIR HATAYDI: klasor sirasina (x86, sonra normal, sonra LOCALAPPDATA) gore TEK LISTE
    halinde ariyordu; Edge Windows'ta genelde '(x86)' klasorune, Chrome ise duz 'Program Files' altina
    kurulur — bu yuzden Chrome kurulu olsa bile Edge'in (x86) yolu ONCE denendigi icin COGU ZAMAN
    Edge donuyordu. Artik tercih edilen tarayicinin TUM adaylarina (butun klasorlerde) Once bakilir,
    ancak sonra oteki tarayiciya DUSMEYE devam eder (Edge destegi tamamen kaldirilmadi)."""
    if not preferred:
        try:
            from . import settings
            preferred = settings.get("browser_choice") or "chrome"
        except Exception:
            preferred = "chrome"
    preferred = (preferred or "chrome").strip().lower()
    if IS_WIN:
        chrome_cands, edge_cands = [], []
        for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            b = os.environ.get(env)
            if b:
                chrome_cands.append(Path(b) / "Google" / "Chrome" / "Application" / "chrome.exe")
                edge_cands.append(Path(b) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
        first, second = (edge_cands, chrome_cands) if preferred == "edge" else (chrome_cands, edge_cands)
        for grp in (first, second):
            for c in grp:
                if c.exists():
                    return str(c)
        return (shutil.which("msedge") or shutil.which("chrome")) if preferred == "edge" else (shutil.which("chrome") or shutil.which("msedge"))
    return os.environ.get("EROAI_BROWSER_EXE") or os.environ.get("SARI_BROWSER_EXE") or shutil.which("chromium") or shutil.which("google-chrome") or shutil.which("microsoft-edge")


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def parse_media(action: str):
    """'ses_kis' → ('volume_down', None); 'volume_30' → ('volume', 30); 'ileri_10' → ('seek', 10)."""
    a = re.sub(r"[\s\-]+", "_", (action or "").strip().lower())
    tr = {"sesi_kapat": "mute", "sessiz": "mute", "sesi_ac": "unmute", "duraklat": "pause", "durdur": "pause", "oynat": "play",
          "devam": "play", "devam_et": "play", "ses_kis": "volume_down", "sesi_kis": "volume_down", "sesi_azalt": "volume_down",
          "ses_arttir": "volume_up", "sesi_arttir": "volume_up", "sesi_artir": "volume_up", "tam_ekran": "fullscreen",
          "tam_ekrandan_cik": "exit_fullscreen", "reklami_atla": "skip_ad", "reklam_atla": "skip_ad"}
    a = tr.get(a, a)
    if a in MEDIA_ACTIONS:
        return a, None
    m = re.match(r"^(?:volume|ses|sesi)_?(\d{1,3})$", a)
    if m:
        return "volume", min(100, int(m.group(1)))
    m = re.match(r"^(?:seek|ileri|geri)_?(-?\d{1,4})$", a)
    if m:
        n = int(m.group(1))
        return "seek", (-abs(n) if a.startswith("geri") else n)
    m = re.match(r"^(?:speed|hiz)_?(\d+(?:\.\d+)?)$", a)
    if m:
        return "speed", float(m.group(1))
    return None


FOREGROUND_HOSTS = ("youtube.com", "youtu.be", "music.youtube.com", "netflix.com", "twitch.tv", "spotify.com", "vimeo.com",
                    "dailymotion.com", "disneyplus.com", "primevideo.com", "blutv.com", "exxen.com", "tabii.com")


def _wants_front(url: str) -> bool:
    return any(h in (url or "").lower() for h in FOREGROUND_HOSTS)


def _front(page) -> None:
    """Sekmeyi ve pencereyi GERCEKTEN on plana getirir (video/muzik sitelerinde kullanici izleyecegi icin)."""
    try:
        page.bring_to_front()
    except Exception:
        pass
    try:
        from . import window_tools

        window_tools.raise_by_hint((page.title() or "")[:25] or "chrome")
    except Exception:
        pass


class SariBrowser:
    def __init__(self, exe: str | None = None, profile: str | None = None, port: int = PORT, headless: bool = False):
        self.exe = exe or find_browser()
        self.port = port
        self.headless = headless
        self.profile = profile
        self._proc: subprocess.Popen | None = None
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._pw = None
        self._browser = None
        self._page = None
        self._lock = threading.Lock()
        self.error = ""

    # ---------- is parcacigi ----------
    def _call(self, fn, timeout: float = 40.0):
        self._ensure_thread()
        done = threading.Event()
        box: dict = {}
        self._q.put((fn, box, done))
        if not done.wait(timeout):
            raise TimeoutError("tarayici yanit vermedi")
        if "err" in box:
            raise box["err"]
        return box.get("res")

    def _ensure_thread(self):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._loop, daemon=True, name="sari-browser")
            self._thread.start()

    def _loop(self):
        while True:
            item = self._q.get()
            if item is None:
                return
            fn, box, done = item
            try:
                box["res"] = fn()
            except BaseException as e:      # noqa: BLE001
                box["err"] = e
            finally:
                done.set()

    # ---------- baglanti ----------
    def available(self) -> bool:
        try:
            import playwright.sync_api  # noqa: F401
        except Exception:
            self.error = "playwright kurulu degil"
            return False
        if not self.exe:
            try:
                from . import settings
                pref = settings.get("browser_choice") or "chrome"
            except Exception:
                pref = "chrome"
            self.error = (
                "Chrome bulunamadi (Edge de yok). 'Chrome'u kur' dersen resmi winget kaynagindan (onay ister) "
                "kurulur; elle kurmak icin https://www.google.com/chrome/ adresinden indirilebilir. SARI "
                "sessizce bir sey indirip kurmaz."
                if pref == "chrome" else
                "Edge bulunamadi (Chrome de yok). Windows'un kendi Microsoft Store'undan kurulabilir, ya da "
                "'Chrome'u kur' diyerek Chrome'a gecilebilir."
            )
            return False
        return True

    def _launch_proc(self):
        if _port_open(self.port):
            return
        from app_paths import data_path

        prof = self.profile or str(data_path("browser_profile", ".keep").parent)
        args = [self.exe, f"--remote-debugging-port={self.port}", "--remote-allow-origins=*", f"--user-data-dir={prof}",
                "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required",
                "--disable-features=Translate,IntensiveWakeUpThrottling,TabFreeze,DisableLoadExtensionCommandLineSwitch",
                "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--window-size=1280,800",
                # performans modu
                "--enable-gpu-rasterization", "--enable-zero-copy", "--ignore-gpu-blocklist", "--enable-quic",
                "--disk-cache-size=536870912", "--no-pings", "--disable-sync", "--disable-component-update"]
        try:        # hazir eklentiler (reklam engelleme + YouTube HD) — yalniz SARI'nin kendi profilinde
            from . import browser_boost

            exts = browser_boost.extension_paths()
            if exts and not self.headless:
                args.append("--load-extension=" + ",".join(exts))
        except Exception:
            pass
        args += os.environ.get("EROAI_BROWSER_ARGS", os.environ.get("SARI_BROWSER_ARGS", "")).split()
        if self.headless:
            args.append("--headless=new")
        args.append("about:blank")
        kw = {}
        if sys.platform == "win32":
            try:        # pencere acilsin ama ODAGI CALMASIN (SW_SHOWNOACTIVATE)
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 4
                kw["startupinfo"] = si
            except Exception:
                pass
        self._proc = subprocess.Popen(args, creationflags=_NOWIN, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        for _ in range(60):
            if _port_open(self.port):
                return
            time.sleep(0.25)
        raise RuntimeError("tarayici acilamadi")

    def _connect(self):
        if self._browser and self._browser.is_connected():
            return
        from playwright.sync_api import sync_playwright

        self._launch_proc()
        if self._pw is None:
            self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.connect_over_cdp(f"http://127.0.0.1:{self.port}")
        self._page = None

    def _page_now(self):
        self._connect()
        ctx = self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()
        pages = [p for p in ctx.pages if not p.is_closed()]
        if self._page is not None and self._page in pages:
            return self._page
        self._page = pages[-1] if pages else ctx.new_page()
        return self._page

    def run(self, fn, timeout: float = 40.0):
        """fn(page) calistirir; baglanti koptuysa bir kez yeniden baglanir."""
        def job():
            for attempt in (0, 1):
                try:
                    return fn(self._page_now())
                except Exception as e:      # noqa: BLE001
                    if attempt == 0 and ("closed" in str(e).lower() or "disconnected" in str(e).lower()):
                        self._browser = None
                        self._page = None
                        continue
                    raise
        return self._call(job, timeout)

    # ---------- islemler ----------
    def _bg_new_page(self, page):
        """Yeni sekmeyi ODAK CALMADAN (arka planda) acar."""
        ctx = page.context
        before = set(id(p) for p in ctx.pages)
        try:
            cdp = ctx.new_cdp_session(page)
            cdp.send("Target.createTarget", {"url": "about:blank", "background": True})
            for _ in range(40):
                new = [p for p in ctx.pages if id(p) not in before and not p.is_closed()]
                if new:
                    return new[-1]
                time.sleep(0.05)
        except Exception:
            pass
        return ctx.new_page()

    def open(self, url: str, new_tab: bool = False, show: bool = False) -> str:
        from . import browser_nav

        u = browser_nav.normalize_url(url)
        if not u:
            return "Adres bos."

        def f(page):
            if new_tab:
                page = self._bg_new_page(page)
                self._page = page
            page.goto(u, wait_until="domcontentloaded", timeout=30000)
            if show or _wants_front(u):   # kullanici "goster" derse ya da video/muzik sitesiyse ON PLANA
                _front(page)
            return f"Acildi: {page.title()[:80]} ({page.url[:100]})"
        return self.run(f)

    def look(self, with_text: bool = True) -> str:
        def f(page):
            els = page.evaluate(SNAPSHOT_JS)
            lines = [f"[{e['id']}] {e['tag']}{('/' + e['type']) if e['type'] else ''}: {e['label']}" + (f"  → {e['href']}" if e['href'] and e['tag'] == 'a' else "")
                     for e in els]
            txt = ""
            if with_text:
                try:
                    txt = page.inner_text("body", timeout=3000)[:1500]
                    txt = re.sub(r"\n{3,}", "\n\n", txt)
                except Exception:
                    txt = ""
            return (f"SAYFA: {page.title()[:90]}\nADRES: {page.url[:140]}\nTIKLANABILIR OGELER (numara ile web_click):\n" + "\n".join(lines)
                    + (f"\n\nSAYFA METNI (ozet):\n{txt}" if txt else ""))
        return self.run(f)

    def _target(self, page, target):
        t = str(target).strip()
        if re.fullmatch(r"\d{1,3}", t):
            loc = page.locator(f'[data-sari-id="{t}"]')
            if loc.count():
                return loc.first
        for fn in (lambda: page.get_by_role("button", name=re.compile(re.escape(t), re.I)),
                   lambda: page.get_by_role("link", name=re.compile(re.escape(t), re.I)),
                   lambda: page.get_by_label(re.compile(re.escape(t), re.I)),
                   lambda: page.get_by_placeholder(re.compile(re.escape(t), re.I)),
                   lambda: page.get_by_text(re.compile(re.escape(t), re.I))):
            try:
                loc = fn()
                if loc.count():
                    return loc.first
            except Exception:
                continue
        return None

    def target_text(self, target) -> str:
        """Tiklanacak ogenin etiketi (guvenlik kontrolu icin)."""
        def f(page):
            loc = self._target(page, target)
            if not loc:
                return str(target)
            try:
                return (loc.get_attribute("aria-label") or loc.inner_text(timeout=1500) or str(target))[:120]
            except Exception:
                return str(target)
        try:
            return self.run(f, 15)
        except Exception:
            return str(target)

    def click(self, target, double: bool = False) -> str:
        def f(page):
            loc = self._target(page, target)
            if not loc:
                return f"BULUNAMADI: '{target}'. web_look ile guncel numaralari gor."
            before = page.url
            loc.scroll_into_view_if_needed(timeout=3000)
            loc.click(timeout=5000, click_count=2 if double else 1)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=2500)
            except Exception:
                pass
            time.sleep(0.25)
            ch = "adres degisti" if page.url != before else "ayni sayfada"
            return f"Tiklandi ({ch}). Sayfa: {page.title()[:70]} — {page.url[:100]}"
        return self.run(f)

    def type(self, target, text: str, enter: bool = False) -> str:
        def f(page):
            if target not in (None, ""):
                loc = self._target(page, target)
                if not loc:
                    return f"BULUNAMADI: '{target}'."
                try:
                    if (loc.get_attribute("type") or "").lower() == "password":
                        return "REDDEDILDI: sifre alanina SARI yazmaz; sifreyi sen kendin yaz."
                except Exception:
                    pass
                loc.click(timeout=4000)
                try:
                    loc.fill(text, timeout=4000)
                except Exception:
                    page.keyboard.type(text, delay=8)
            else:
                page.keyboard.type(text, delay=8)
            if enter:
                page.keyboard.press("Enter")
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=3000)
                except Exception:
                    pass
            return f"Yazildi{' ve Enter basildi' if enter else ''}. Sayfa: {page.title()[:70]}"
        return self.run(f)

    def collect_listings(self, max_pages: int = 3) -> list:
        """Mevcut sayfadaki ve (varsa) sonraki sayfalardaki fiyat/oda iceren linkleri toplar; VPN/VM gerekmez, gercek tarayicidaki aciik oturumu kullanir."""
        def f(page):
            seen: set = set()
            results: list = []
            for _ in range(max(1, max_pages)):
                try:
                    items = page.evaluate(LISTING_JS)
                except Exception:
                    items = []
                for it in items:
                    href = it.get("href", "")
                    if href and href not in seen:
                        seen.add(href)
                        results.append(it)
                moved = False
                for pat in ("Sonraki sayfa", "Sonraki", "İleri", "Next page", "Next", "»"):
                    try:
                        loc = page.get_by_role("link", name=re.compile(re.escape(pat), re.I))
                        if loc.count():
                            loc.first.scroll_into_view_if_needed(timeout=2000)
                            loc.first.click(timeout=4000)
                            page.wait_for_load_state("domcontentloaded", timeout=4000)
                            moved = True
                            break
                    except Exception:
                        continue
                if not moved:
                    try:
                        page.mouse.wheel(0, 2400)
                        page.wait_for_timeout(700)
                    except Exception:
                        pass
                time.sleep(0.25)
            return results
        return self.run(f, 90)

    def keys(self, combo: str) -> str:
        def f(page):
            page.keyboard.press(combo.replace(" ", "").title().replace("+", "+") if False else combo)
            return f"Tus gonderildi: {combo}"
        return self.run(f)

    def scroll(self, direction: str = "down", amount: int = 600) -> str:
        d = (direction or "down").lower()
        dy = {"down": amount, "asagi": amount, "up": -amount, "yukari": -amount, "top": -10 ** 6, "basa": -10 ** 6,
              "bottom": 10 ** 6, "sona": 10 ** 6}.get(d, amount)

        def f(page):
            page.mouse.wheel(0, dy)
            time.sleep(0.2)
            return f"Kaydirildi ({d}); konum: {page.evaluate('Math.round(scrollY)')}px"
        return self.run(f)

    def media(self, action: str) -> str:
        pm = parse_media(action)
        if not pm:
            return "Bilinmeyen medya eylemi. Gecerli: " + ", ".join(MEDIA_ACTIONS) + ", volume_30, seek_10, speed_1.5"
        a, val = pm

        def f(page):
            st = None
            for fr in [page] + list(page.frames[1:]):
                try:
                    st = fr.evaluate(MEDIA_JS, {"action": a, "value": val})
                except Exception:
                    continue
                if st and "error" not in st:
                    break
            if not st or "error" in st:
                return "Hata: " + (st or {}).get("error", "video bulunamadi")
            return (f"Tamam ({a}). Durum: {'duraklatildi' if st['paused'] else 'oynuyor'}, ses %{st['volume']}"
                    f"{' (SESSIZ)' if st['muted'] else ''}, {st['time']}/{st['duration']} sn, hiz {st['speed']}x"
                    f"{', tam ekran' if st['fullscreen'] else ''} — sayfadan dogrulandi.")
        return self.run(f)

    _PLAYED_FILE = "played_videos.json"

    def _played(self) -> dict:
        try:
            import json

            from app_paths import data_path

            d = json.loads(data_path(self._PLAYED_FILE).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _save_played(self, d: dict) -> None:
        try:
            import json

            from app_paths import data_path

            now = time.time()
            d = {k: v for k, v in d.items() if now - v < 6 * 3600}
            data_path(self._PLAYED_FILE).write_text(json.dumps(d), encoding="utf-8")
        except Exception:
            pass

    def youtube_search(self, query: str, play_first: bool = False, again: bool = False) -> str:
        """Ara; play_first ise sonuclardan DAHA ONCE ACILMAMIS ilk videoyu acar (ayni videoyu iki kez acmaz).
        again=True: kullanici ayni videoyu bilerek tekrar istiyor."""
        url = "https://www.youtube.com/results?search_query=" + quote_plus(query)
        now = time.time()
        key = f"{query.strip().lower()}|{int(bool(play_first))}"
        if now - getattr(self, "_last_yt", (0, ""))[0] < 8 and getattr(self, "_last_yt", (0, ""))[1] == key and not again:
            return "Bu arama az once zaten yapildi; tekrar acilmadi (ayni videoyu iki kez acmamak icin)."
        self._last_yt = (now, key)

        def f(page):
            if "youtube.com/watch" in page.url and not play_first:
                pass
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            _front(page)
            if not play_first:
                return f"Arama sonuclari acildi: {page.title()[:80]}"
            page.wait_for_selector("ytd-video-renderer a#video-title", timeout=9000)
            hrefs = page.eval_on_selector_all(
                "ytd-video-renderer a#video-title",
                "els => els.map(e => ({h: e.getAttribute('href') || '', t: (e.getAttribute('title') || e.innerText || '').trim()}))")
            played = {} if again else self._played()
            pick = None
            for it in hrefs:
                m = re.search(r"[?&]v=([\w-]{11})", it["h"])
                if m and m.group(1) not in played:
                    pick = (m.group(1), it["t"])
                    break
            if pick is None:
                return "Sonuclardaki videolarin hepsi yakin zamanda acilmisti; farkli bir arama kelimesi dene."
            page.goto("https://www.youtube.com/watch?v=" + pick[0], wait_until="domcontentloaded", timeout=30000)
            played[pick[0]] = time.time()
            self._save_played(played)
            time.sleep(1.0)
            _front(page)
            return f"Video acildi: {pick[1][:80] or page.title()[:80]} (daha once acilanlar atlandi)"
        return self.run(f, 60)

    def tabs(self, action: str = "list", index: int | None = None) -> str:
        def f(page):
            ctx = page.context
            pages = [p for p in ctx.pages if not p.is_closed()]
            if action == "list":
                return "\n".join(f"{i}: {p.title()[:60]} — {p.url[:80]}{'  (aktif)' if p == self._page else ''}" for i, p in enumerate(pages)) or "Sekme yok."
            if index is None or not (0 <= index < len(pages)):
                return "Gecerli bir sekme numarasi ver (once action=list)."
            if action == "switch":
                self._page = pages[index]
                return f"Aktif sekme: {pages[index].title()[:60]}"
            if action == "close":
                pages[index].close()
                self._page = None
                return "Sekme kapatildi."
            if action == "new":
                self._page = self._bg_new_page(page)
                return "Yeni sekme acildi (arka planda)."
            return "Bilinmeyen sekme eylemi."
        return self.run(f)

    def window(self, action: str) -> str:
        from . import browser_boost

        return self.run(lambda page: browser_boost.window_state(page, action))

    def chrome_store_search(self, query: str, limit: int = 8) -> list[dict]:
        """Chrome Web Store'da GORSEL arama (resmi/herkese acik bir arama API'si YOK; gercek arama
        sayfasi acilir ve sonuc kartlari DOM'dan okunur — best-effort, magazanin sayfa yapisi degisirse
        bozulabilir). HICBIR SEYI KURMAZ/TIKLAMAZ; kurulum icin install_extension kullanilir (gercek
        magaza sayfasinda, tarayicinin KENDI onay penceresiyle)."""
        q = (query or "").strip()
        if not q:
            return []

        def f(page):
            page.goto(f"https://chromewebstore.google.com/search/{q}", wait_until="domcontentloaded", timeout=20000)
            try:
                page.wait_for_timeout(1500)
            except Exception:
                pass
            try:
                items = page.evaluate(CWS_JS)
            except Exception:
                items = []
            return items[: max(1, min(int(limit or 8), 20))]
        try:
            return self.run(f, 40)
        except Exception:
            return []

    def install_extension(self, ref: str) -> str:
        """Eklenti sayfasini acar ve 'Ekle' dugmesine basar. Tarayicinin kendi onay penceresini KULLANICI onaylar."""
        r = (ref or "").strip()
        if re.fullmatch(r"[a-p]{32}", r):
            exe = (self.exe or "").lower()
            r = (f"https://microsoftedge.microsoft.com/addons/detail/{r}" if "msedge" in exe
                 else f"https://chromewebstore.google.com/detail/{r}")
        msg = self.open(r)

        def f(page):
            for name in ("Chrome'a ekle", "Add to Chrome", "Edge'e ekle", "Get", "Al", "Yükle", "Add to Edge"):
                loc = page.get_by_role("button", name=re.compile(re.escape(name), re.I))
                if loc.count():
                    loc.first.click(timeout=4000)
                    return "Ekle dugmesine basildi; tarayicinin cikardigi 'Eklentiyi ekle' onayini sen onayla."
            return "Ekle dugmesi bulunamadi; sayfayi web_look ile incele."
        try:
            return msg + "\n" + self.run(f)
        except Exception as e:      # noqa: BLE001
            return msg + f"\nEkle dugmesine basilamadi: {e}"

    def close(self):
        try:
            if self._browser:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
        self._q.put(None)


_inst: SariBrowser | None = None
_inst_lock = threading.Lock()


def restart() -> None:
    """Tarayiciyi kapatir; bir sonraki kullanimda (yeni eklentiler/Chrome ile) yeniden acilir."""
    global _inst
    with _inst_lock:
        if _inst is not None:
            try:
                _inst.close()
            except Exception:
                pass
            _inst = None
    try:        # SARI disindan baslatilmis (ayni portta) oturum varsa CDP ile kapat
        if _port_open(PORT):
            import urllib.request

            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/json/close", method="PUT"), timeout=2)
    except Exception:
        pass


def get() -> SariBrowser | None:
    """Tek ortak ornek; kurulamiyorsa None (cagiran eski yonteme duser)."""
    global _inst
    with _inst_lock:
        if _inst is None:
            b = SariBrowser()
            if not b.available():
                return None
            _inst = b
        return _inst


def enabled() -> bool:
    try:
        from . import settings

        return settings.get("own_browser") is not False
    except Exception:
        return True
