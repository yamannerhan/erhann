"""
Internet: arama, sayfa okuma, dosya indirme ve Playwright tarayici otomasyonu.

Playwright'in senkron API'si olustugu thread'e baglidir; bu yuzden tarayici
cagrilari TEK bir ayri is parcacigindan (executor) yapilir.
"""

from __future__ import annotations

import html
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse, parse_qs

from . import safety
from .context import ToolContext, ToolResult

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


# ── Duz HTTP ────────────────────────────────────────────────────────────────
class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "template"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in ("br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip() + " ")


def html_to_text(raw: str) -> str:
    p = _TextExtractor()
    try:
        p.feed(raw)
    except Exception:
        pass
    text = "".join(p.parts)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def web_fetch(ctx: ToolContext, url: str, max_chars: int = 8000) -> str:
    import requests

    safety.check_stop()
    u = (url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        u = "https://" + u
    r = requests.get(u, headers={"User-Agent": UA}, timeout=25)
    ctype = r.headers.get("content-type", "")
    if "html" in ctype or "xml" in ctype or not ctype:
        text = html_to_text(r.text)
    else:
        text = r.text if "text" in ctype or "json" in ctype else f"(icerik turu {ctype}, {len(r.content)} bayt)"
    cut = max(500, min(int(max_chars or 8000), 20000))
    return f"[HTTP {r.status_code}] {r.url}\n" + (text[:cut] + ("\n... (kisaltildi)" if len(text) > cut else ""))


def web_search(ctx: ToolContext, query: str, limit: int = 8) -> str:
    """DuckDuckGo HTML sonuclari (API anahtari gerektirmez)."""
    import requests

    safety.check_stop()
    r = requests.post("https://html.duckduckgo.com/html/", data={"q": query},
                      headers={"User-Agent": UA}, timeout=25)
    items = re.findall(
        r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
        r'(?:<a[^>]+class="result__snippet"[^>]*>(.*?)</a>)?', r.text, flags=re.S)
    out = []
    for href, title, snippet in items[: max(1, int(limit))]:
        if "uddg=" in href:
            href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
        clean = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()
        out.append(f"- {clean(title)}\n  {href}\n  {clean(snippet)[:200]}")
    if not out:
        return ("Sonuc ayristirilamadi. browser_open ile "
                f"https://www.google.com/search?q={quote_plus(query)} adresini dene.")
    return "\n".join(out)


def download_file(ctx: ToolContext, url: str, dest: str = "") -> str:
    """Dosya indirir. Calistirilabilir dosyalar icin onay ister; sunucu adini gosterir."""
    import requests

    u = (url or "").strip()
    if not u.lower().startswith(("http://", "https://")):
        return "Hata: gecerli bir http(s) adresi ver."
    host = urlparse(u).netloc
    name = Path(urlparse(u).path).name or "indirilen_dosya"
    target = ctx.resolve(dest) if dest else ctx.workspace / "indirilenler" / name
    if target.is_dir():
        target = target / name
    risk = safety.Risk(safety.OK)
    if safety.is_executable_name(target.name) or safety.is_executable_name(name):
        risk = safety.Risk(safety.CONFIRM, "calistirilabilir dosya indirme")
    elif target.exists() and not ctx.is_created(target):
        risk = safety.Risk(safety.CONFIRM, "mevcut dosyanin uzerine yazma")
    elif not u.lower().startswith("https://"):
        risk = safety.Risk(safety.CONFIRM, "sifrelenmemis (http) indirme")
    safety.gate(ctx.task_id, "download_file", {"url": u, "dest": str(target)}, risk,
                f"Indirilecek:\n{u}\n(sunucu: {host})\nHedef: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    size = 0
    last_pct = -1
    # Build -65 DUZELTME (kullanici bildirimi: buyuk dosya indirirken "cok bekletiyor",
    # hicbir ilerleme gorunmuyordu): bilinen toplam boyut (Content-Length) varsa her %5'te
    # bir ctx.step ile GERCEK indirme yuzdesi sohbete yazilir; boyut bilinmiyorsa (sunucu
    # vermiyorsa) en azindan "indiriliyor" adim karti gosterilir, sahte bir yuzde UYDURULMAZ.
    with requests.get(u, headers={"User-Agent": UA}, stream=True, timeout=60) as r:
        r.raise_for_status()
        try:
            total = int(r.headers.get("Content-Length") or 0)
        except ValueError:
            total = 0
        ctx.step(f"{name} indiriliyor", "calisiyor", 0 if total else None)
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                safety.check_stop()
                f.write(chunk)
                size += len(chunk)
                if total:
                    pct = min(99, int(size / total * 100))
                    if pct != last_pct and pct % 5 == 0:
                        ctx.step(f"{name} indiriliyor", "calisiyor", pct)
                        last_pct = pct
                if size > 2_000_000_000:
                    f.close()
                    tmp.unlink(missing_ok=True)
                    ctx.step(f"{name} indirme iptal edildi (2 GB siniri)", "hata", None)
                    return "Hata: dosya 2 GB'tan buyuk, indirme iptal edildi."
    os.replace(tmp, target)
    ctx.mark_created(target)
    ctx.step(f"{name} indirildi", "tamam", 100)
    return f"Indirildi: {target} ({size} bayt) kaynak: {host}"


# ── Playwright tarayici ─────────────────────────────────────────────────────
_executor: ThreadPoolExecutor | None = None
_state: dict = {"pw": None, "ctx": None, "page": None}
_lock = threading.Lock()


def _run(fn, *a, **kw):
    global _executor
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="erhan-browser")
    return _executor.submit(lambda: fn(*a, **kw)).result(timeout=120)


def _page():
    """(Browser thread'inde) acik sayfayi dondurur; yoksa tarayiciyi baslatir."""
    if _state["page"] is not None:
        try:
            _state["page"].title()
            return _state["page"]
        except Exception:
            _state.update(pw=_state["pw"], ctx=None, page=None)
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        raise RuntimeError("Playwright kurulu degil: 'pip install playwright' gerekli.")
    if _state["pw"] is None:
        _state["pw"] = sync_playwright().start()
    try:
        from app_paths import data_path

        profile = str(data_path("browser_profile", ".keep").parent)
    except Exception:
        profile = str(Path.home() / ".erhan_browser_profile")
    last = None
    # Once kullanicinin kurulu Chrome/Edge'i (indirme gerekmez), sonra Playwright Chromium
    for channel in ("chrome", "msedge", None):
        try:
            kwargs = dict(user_data_dir=profile, headless=False, accept_downloads=True,
                          viewport=None, args=["--start-maximized"])
            if channel:
                kwargs["channel"] = channel
            _state["ctx"] = _state["pw"].chromium.launch_persistent_context(**kwargs)
            break
        except Exception as e:
            last = e
    if _state["ctx"] is None:
        raise RuntimeError(
            f"Tarayici acilamadi ({last}). Chrome/Edge kurulu degilse "
            "'python -m playwright install chromium' calistir.")
    ctx = _state["ctx"]
    _state["page"] = ctx.pages[0] if ctx.pages else ctx.new_page()
    _state["page"].set_default_timeout(15000)
    return _state["page"]


def browser_open(ctx: ToolContext, url: str) -> str:
    u = (url or "").strip()
    if not u.lower().startswith(("http://", "https://", "about:", "file:")):
        u = "https://" + u

    def go():
        pg = _page()
        pg.goto(u, wait_until="domcontentloaded")
        try:
            pg.wait_for_load_state("networkidle", timeout=6000)
        except Exception:
            pass
        return f"Acildi: {pg.title()} — {pg.url}"

    return _run(go)


_ELEMENTS_JS = """
() => {
  const out = [];
  const sel = 'a[href], button, input, textarea, select, [role=button], [role=link], [role=tab], [onclick]';
  const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                     return r.width > 2 && r.height > 2 && s.visibility !== 'hidden' && s.display !== 'none'; };
  let i = 0;
  for (const e of document.querySelectorAll(sel)) {
    if (!vis(e)) continue;
    const tag = e.tagName.toLowerCase();
    const text = (e.innerText || e.value || e.getAttribute('aria-label') || e.placeholder || e.title || '').trim().replace(/\\s+/g,' ').slice(0,70);
    out.push({n: i++, tag, type: e.type || '', text, id: e.id || '', name: e.name || '',
              href: tag === 'a' ? (e.getAttribute('href')||'').slice(0,90) : ''});
    if (out.length >= 80) break;
  }
  return out;
}
"""


def browser_state(ctx: ToolContext, with_text: bool = True) -> str:
    def go():
        pg = _page()
        els = pg.evaluate(_ELEMENTS_JS)
        lines = [f"Sayfa: {pg.title()} — {pg.url}", "Etkilesimli ogeler (tag | metin | id/name/href):"]
        for e in els:
            meta = " ".join(x for x in (f"id={e['id']}" if e['id'] else "", f"name={e['name']}" if e['name'] else "",
                                        f"type={e['type']}" if e['type'] else "", e['href']) if x)
            lines.append(f"  [{e['n']}] {e['tag']} | {e['text']} | {meta}")
        if with_text:
            body = pg.inner_text("body")
            lines.append("--- sayfa metni ---")
            lines.append(re.sub(r"\n\s*\n+", "\n", body)[:5000])
        return "\n".join(lines)

    return _run(go)


def _locator(pg, by: str, target: str):
    by = (by or "css").lower()
    if by == "text":
        return pg.get_by_text(target, exact=False).first
    if by == "label":
        return pg.get_by_label(target).first
    if by == "placeholder":
        return pg.get_by_placeholder(target).first
    if by == "role":
        # "button:Giris" bicimi
        role, _, name = target.partition(":")
        return pg.get_by_role(role.strip(), name=name.strip() or None).first
    return pg.locator(target).first


def browser_click(ctx: ToolContext, target: str, by: str = "css") -> str:
    def go():
        pg = _page()
        loc = _locator(pg, by, target)
        loc.click()
        try:
            pg.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass
        return f"Tiklandi ({by}={target}). Simdi: {pg.title()} — {pg.url}"

    return _run(go)


def browser_fill(ctx: ToolContext, target: str, value: str, by: str = "css", submit: bool = False) -> str:
    def probe():
        pg = _page()
        loc = _locator(pg, by, target)
        info = loc.evaluate("e => ({type:(e.type||'').toLowerCase(), ac:(e.autocomplete||'').toLowerCase(), "
                            "name:(e.name||'')+' '+(e.id||'')})")
        return info

    info = _run(probe)
    blob = f"{info.get('type')} {info.get('ac')} {info.get('name')}".lower()
    if info.get("type") == "password" or any(k in blob for k in ("cc-", "card", "cvv", "cvc", "iban", "otp")):
        safety.gate(ctx.task_id, "browser_fill", {"target": target, "field": blob[:60]},
                    safety.Risk(safety.CONFIRM, "sifre/odeme/dogrulama alani"),
                    f"Hassas bir alana ({blob.strip()[:40]}) yazilacak. Deger kullanicidan geldiyse onayla.")

    def go():
        pg = _page()
        loc = _locator(pg, by, target)
        loc.fill(value)
        if submit:
            loc.press("Enter")
            try:
                pg.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
        return f"Dolduruldu ({by}={target})" + (" ve gonderildi." if submit else ".")

    return _run(go)


def browser_press(ctx: ToolContext, key: str) -> str:
    def go():
        _page().keyboard.press(key)
        return f"Tus: {key}"

    return _run(go)


def browser_screenshot(ctx: ToolContext) -> ToolResult:
    def go():
        pg = _page()
        return pg.screenshot(type="jpeg", quality=65, full_page=False), pg.title(), pg.url

    data, title, url = _run(go)
    return ToolResult(f"Tarayici ekran goruntusu: {title} — {url}", image=data)


def browser_close(ctx: ToolContext) -> str:
    def go():
        try:
            if _state["ctx"]:
                _state["ctx"].close()
            if _state["pw"]:
                _state["pw"].stop()
        finally:
            _state.update(pw=None, ctx=None, page=None)
        return "Tarayici kapatildi."

    return _run(go) if _state["pw"] else "Tarayici zaten kapali."
