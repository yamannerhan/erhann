"""Tasarim-once is akisi: plan -> gorsel taslak -> kullanici onayi -> birebir uretim.

Yapay zekanin dogrudan kod yazip kotu arayuz uretmesini onler. Taslak bir HTML dosyasidir
(her dilde/cercevede uretilecek arayuzun 'gercegi'); onay gelince uretim bu taslagi birebir izler.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from .context import ToolContext, ToolResult


def _slug(s: str) -> str:
    s = (s or "proje").strip().translate(str.maketrans("ığüşöçİĞÜŞÖÇ", "igusociGUSOC"))
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")[:60] or "proje"


def _proj(ctx: ToolContext, project: str) -> Path:
    p = Path(str(project or ""))
    base = ctx.resolve(str(p)) if (p.is_absolute() or str(p).startswith("~")) else ctx.workspace / _slug(project)
    return base


def design_preview(ctx: ToolContext, project: str, html: str, title: str = "", notes: str = "") -> ToolResult:
    """Taslagi yazar, EROAI tarayicisinda acar, PNG goruntusunu kaydeder."""
    if not html or len(html) < 80 or "<" not in html:
        return ToolResult("Hata: 'html' tam bir HTML sayfasi olmali (<html>...</html>, satir ici CSS).")
    root = _proj(ctx, project)
    d = root / "tasarim"
    d.mkdir(parents=True, exist_ok=True)
    n = 1 + len(list(d.glob("taslak_v*.html")))
    f = d / f"taslak_v{n}.html"
    f.write_text(html, encoding="utf-8")
    ctx.mark_created(f)
    if notes:
        (d / f"taslak_v{n}_notlar.txt").write_text(notes, encoding="utf-8")
    png = d / f"taslak_v{n}.png"
    shot = ""
    try:
        from . import eroai_browser

        b = eroai_browser.get()
        if b is not None:
            uri = f.resolve().as_uri()

            def go(page):
                page.goto(uri, wait_until="load", timeout=30000)
                time.sleep(0.6)
                page.screenshot(path=str(png), full_page=True)
                return page.title()
            b.run(go)
            shot = f" Goruntu: {png}"
        else:
            import os

            os.startfile(str(f))          # type: ignore[attr-defined]
    except Exception as e:
        shot = f" (onizleme acilamadi: {e}; dosyayi elle ac)"
    return ToolResult(
        f"Taslak v{n} hazir: {f}.{shot}\n"
        "SIMDI: kullaniciya taslagi anlat (renkler, yerlesim, bolumler, onerilerin) ve ask_user ile sor: "
        "'Onayliyor musun, degistirelim mi?'. Degisiklik isterse design_preview'u yeniden cagir (v2...). "
        "ONAY GELMEDEN uygulama kodu YAZMA.")


def design_approve(ctx: ToolContext, project: str, version: int = 0, note: str = "") -> ToolResult:
    root = _proj(ctx, project)
    d = root / "tasarim"
    img = latest_image(ctx, project)
    if img:
        (d / "ONAYLI.txt").write_text(f"{Path(img).name}\nonay: {time.strftime('%Y-%m-%d %H:%M')}\n{note}\n", encoding="utf-8")
        return ToolResult(f"Onaylanan tasarim gorseli: {img}\nUretim kurali: view_image ile gorseli ac ve BIREBIR uygula: yerlesim, bolum sirasi, renk kodlari "
                          "(gorselden oku), yazi boyutlari, bosluklar, kose yuvarlakligi, ikonlar. Hedef dil/cerceve fark etmez. Bitince calistir, ekran goruntusu al, "
                          "gorselle karsilastir ve farklari duzelt." + (f"\nEk istek: {note}" if note else ""))
    files = sorted(d.glob("taslak_v*.html"), key=lambda p: int(re.findall(r"v(\d+)", p.stem)[0])) if d.exists() else []
    if not files:
        return ToolResult("Hata: once design_image (veya design_preview) ile taslak olustur.")
    pick = files[-1]
    if version:
        c = d / f"taslak_v{version}.html"
        pick = c if c.exists() else pick
    (d / "ONAYLI.txt").write_text(f"{pick.name}\nonay: {time.strftime('%Y-%m-%d %H:%M')}\n{note}\n", encoding="utf-8")
    return ToolResult(f"Onaylanan tasarim: {pick}\nUretim kurali: bu dosyayi oku (read_file); renk kodlari, yazi tipleri, bosluklar, yerlesim ve "
                      "bolum sirasini BIREBIR hedef dilde/cercevede uygula. Bitince calistir, goruntusunu al ve taslakla karsilastir; farki duzelt.")


def project_list(ctx: ToolContext) -> ToolResult:
    base = ctx.workspace
    base.mkdir(parents=True, exist_ok=True)
    rows = []
    for p in sorted([x for x in base.iterdir() if x.is_dir()], key=lambda x: x.stat().st_mtime, reverse=True)[:40]:
        ok = (p / "tasarim" / "ONAYLI.txt").exists()
        rows.append(f"{p.name} | {p} | degisti: {time.strftime('%Y-%m-%d %H:%M', time.localtime(p.stat().st_mtime))}"
                    + (" | tasarim onayli" if ok else ""))
    return ToolResult(f"Proje klasoru: {base}\n" + ("\n".join(rows) if rows else "Henuz proje yok."))


def project_show(ctx: ToolContext, project: str, open_folder: bool = True) -> ToolResult:
    root = _proj(ctx, project)
    if not root.exists():
        return ToolResult(f"Proje bulunamadi: {root}")
    tree = []
    for p in sorted(root.rglob("*")):
        if any(x in p.parts for x in (".git", "node_modules", ".venv", "__pycache__", "bin", "obj")):
            continue
        tree.append(str(p.relative_to(root)) + ("/" if p.is_dir() else ""))
        if len(tree) >= 80:
            tree.append("...")
            break
    if open_folder:
        try:
            import os

            os.startfile(str(root))       # type: ignore[attr-defined]
        except Exception:
            pass
    return ToolResult(f"Proje yolu: {root}\n" + "\n".join(tree))


# ───────────────────────── Gemini ile gorsel tasarim ─────────────────────────
IMAGE_MODELS = ("gemini-2.5-flash-image", "gemini-2.5-flash-image-preview", "gemini-2.0-flash-preview-image-generation")
STYLE = ("High-fidelity UI design mockup, flat front-on screenshot of the finished application window, modern professional look, "
         "clean grid layout with generous spacing, consistent 3-4 color palette, rounded corners, crisp legible text with a clear type hierarchy, "
         "real-looking content (no lorem ipsum), consistent icons, no device frame, no watermark. ")


def _api_key() -> str:
    try:
        from app_config import load_app_config

        return str(load_app_config().get("gemini_api_key", "") or "").strip()
    except Exception:
        return ""


_img_cache: dict = {}


def _image_models(key: str) -> list[str]:
    """Hesabinda gercekten olan gorsel modelleri ListModels ile bul (model adlari degisir); bilinenler yedek."""
    import json
    import urllib.request

    if key in _img_cache:
        return _img_cache[key]
    found: list[str] = []
    try:
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200", headers={"x-goog-api-key": key})
        with urllib.request.urlopen(req, timeout=15) as r:
            for m in json.loads(r.read().decode("utf-8", "replace")).get("models", []):
                n = str(m.get("name", "")).split("/")[-1]
                if "image" in n and "generateContent" in (m.get("supportedGenerationMethods") or []) and "vision" not in n:
                    found.append(n)
    except Exception:  # noqa: BLE001
        pass
    found.sort(key=lambda n: (0 if "flash" in n else 1, "preview" in n, n))
    out = found + [m for m in IMAGE_MODELS if m not in found]
    if found:
        _img_cache[key] = out
    return out


def _gemini_image(prompt: str, base_png: bytes | None = None) -> tuple[bytes | None, str]:
    """Gemini REST ile gorsel uretir. (png_bytes, hata/aciklama)"""
    import base64
    import json
    import urllib.error
    import urllib.request

    key = _api_key()
    if not key:
        return None, "Gemini API anahtari yok (Ayarlar > Gemini API)."
    parts: list = []
    if base_png:
        parts.append({"inlineData": {"mimeType": "image/png", "data": base64.b64encode(base_png).decode()}})
    parts.append({"text": prompt})
    body = json.dumps({"contents": [{"parts": parts}], "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}).encode()
    last = ""
    for model in _image_models(key):
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            last = f"{model}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:200]}"
            if e.code in (400, 401, 403) and "API key" in last:
                return None, "API anahtari gecersiz/yetkisiz: " + last
            continue
        except Exception as e:
            last = f"{model}: {e}"
            continue
        for c in data.get("candidates", []):
            for pt in (c.get("content") or {}).get("parts", []):
                inl = pt.get("inlineData") or pt.get("inline_data")
                if inl and inl.get("data"):
                    return base64.b64decode(inl["data"]), model
        last = f"{model}: gorsel donmedi ({str(data)[:160]})"
    return None, last or "gorsel uretilemedi"


def design_image(ctx: ToolContext, project: str, prompt: str, revise_of: str = "") -> ToolResult:
    if not prompt or len(prompt) < 20:
        return ToolResult("Hata: 'prompt' ayrintili olmali (ekranlar, bolumler, renkler, icerik).")
    root = _proj(ctx, project)
    d = root / "tasarim"
    d.mkdir(parents=True, exist_ok=True)
    base = None
    if revise_of:
        rp = ctx.resolve(revise_of) if not Path(revise_of).is_absolute() else Path(revise_of)
        if rp.exists():
            base = rp.read_bytes()
    full = (("Edit this existing UI mockup as instructed, keep everything else identical. Instructions: " if base else STYLE + "Design: ") + prompt)
    if ctx.ui is not None and hasattr(ctx.ui, "write_log"):
        try:
            ctx.ui.write_log("EROAI: Görsel oluşturuluyor…")
        except Exception:  # noqa: BLE001
            pass
    png, info = _gemini_image(full, base)
    if not png:
        return ToolResult(f"Gorsel uretilemedi: {info}. Yedek yol: design_preview ile HTML taslak uret (EROAI tarayicisinda gosterilir).")
    n = 1 + len(list(d.glob("gorsel_v*.png")))
    f = d / f"gorsel_v{n}.png"
    f.write_bytes(png)
    (d / f"gorsel_v{n}_prompt.txt").write_text(prompt, encoding="utf-8")
    ctx.mark_created(f)
    try:
        if ctx.ui is not None and hasattr(ctx.ui, "show_image"):
            ctx.ui.show_image(str(f), f"Tasarım taslağı v{n} — {project}. Beğendiysen “uygula” de; değişiklik istersen söyle.")
    except Exception:
        pass
    return ToolResult(
        f"Tasarim gorseli v{n} sohbette gosterildi: {f}\nSIMDI task_complete cagir: ozet = 'Tasarim hazir, onay bekliyor' ve tasarim kararlarini/onerilerini kisaca yaz. "
        "Kullanici 'uygula' deyince design_approve + uretim; degisiklik isterse design_image(revise_of=bu dosya). ONAYDAN ONCE kod yazma.",
        image=_jpeg(png), mime="image/jpeg")


def _jpeg(png: bytes, maxside: int = 1400) -> bytes:
    try:
        import io

        from PIL import Image

        im = Image.open(io.BytesIO(png)).convert("RGB")
        im.thumbnail((maxside, maxside))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=85)
        return b.getvalue()
    except Exception:
        return png


def view_image(ctx: ToolContext, path: str) -> ToolResult:
    p = ctx.resolve(path)
    if not p.is_file():
        return ToolResult(f"Dosya yok: {p}")
    return ToolResult(f"Gorsel: {p}", image=_jpeg(p.read_bytes()), mime="image/jpeg")


def latest_image(ctx: ToolContext, project: str) -> str:
    d = _proj(ctx, project) / "tasarim"
    fs = sorted(d.glob("gorsel_v*.png"), key=lambda x: int(re.findall(r"v(\d+)", x.stem)[0])) if d.exists() else []
    return str(fs[-1]) if fs else ""
