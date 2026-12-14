"""Sohbetten CIKTI uretimi: gorsel (Gemini), belge (Word/PDF), ses (Gemini TTS). Dosya sohbette karta konur, INDIR dugmesi olur ve
Belgelerim\\SARI_Cikti altina kaydedilir."""
from __future__ import annotations

import re
import time
import wave
from pathlib import Path

from .context import ToolResult


def out_dir(sub: str) -> Path:
    d = Path.home() / "Documents" / "SARI_Cikti" / sub
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe(name: str, ext: str) -> str:
    base = re.sub(r"[^\w\- ]+", "", str(name or "").translate(str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU"))).strip().replace(" ", "_")[:60] or "dosya"
    return f"{base}_{time.strftime('%H%M%S')}{ext}"


def _show(ctx, path: Path, caption: str) -> None:
    ui = getattr(ctx, "ui", None)
    if ui is not None and hasattr(ui, "show_file"):
        try:
            ui.show_file(str(path), caption)
        except Exception:  # noqa: BLE001
            pass


# ---------------- gorsel ----------------
def _pollinations(prompt: str) -> tuple[bytes | None, str]:
    """Ucretsiz, anahtarsiz yedek servis (image.pollinations.ai). Sinir: IP basina ~15-45 sn'de 1 gorsel, ~768 px, kucuk logo olabilir."""
    import urllib.error
    import urllib.parse
    import urllib.request

    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt[:900]) + f"?width=768&height=768&nologo=true&seed={int(time.time()) % 100000}"
    last = ""
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SARI/1.0"})
            with urllib.request.urlopen(req, timeout=100) as r:
                data = r.read()
                if data[:3] == b"\xff\xd8\xff" or data[:4] == b"\x89PNG":
                    return data, "pollinations"
                last = "görsel dönmedi"
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code in (402, 429) and attempt == 0:
                try:
                    wait = min(50, max(5, int(e.headers.get("Retry-After", "20"))))
                except Exception:  # noqa: BLE001
                    wait = 20
                time.sleep(wait)
                continue
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}"
        break
    return None, last


def make_image(ctx, prompt: str, name: str = "") -> ToolResult:
    """Build -59: SAGLAYICI YONLENDIRMELI gorsel uretim. Ana beyin ChatGPT ise ONCE ChatGPT/DALL-E
    dener (kullanicinin GERCEK baglantisi ve plani kullanilir); basarisiz olursa veya ana beyin
    Gemini/Otomatik ise Gemini, o da olmazsa ucretsiz yedek servis (Pollinations) denenir. Hangi
    kaynaktan geldigi HER ZAMAN sohbette acikca belirtilir (gizlenmez)."""
    prompt = (prompt or "").strip()
    if len(prompt) < 8:
        return ToolResult("Hata: görsel için ayrıntılı bir tarif (prompt) gerekli; kullanıcıdan ne istediğini sor.")
    from .design_tools import _gemini_image

    ui = getattr(ctx, "ui", None)
    if ui is not None and hasattr(ui, "write_log"):
        try:
            ui.write_log("SARI: Görsel oluşturuluyor…")
        except Exception:  # noqa: BLE001
            pass

    try:
        from . import settings
        ana_beyin = str(settings.get("ai_provider_mode") or "otomatik").strip().lower()
    except Exception:  # noqa: BLE001
        ana_beyin = "otomatik"

    data = None
    src = ""
    errs: list[str] = []

    if ana_beyin == "chatgpt":
        try:
            from . import chatgpt_oauth
            data, info = chatgpt_oauth.make_image(prompt)
        except Exception as e:  # noqa: BLE001
            data, info = None, f"{type(e).__name__}: {e}"
        if data:
            src = "ChatGPT"
        else:
            errs.append(f"ChatGPT: {str(info)[:160]}")

    if not data:
        data, info = _gemini_image(prompt)
        if data:
            src = "Gemini"
        else:
            errs.append(f"Gemini: {str(info)[:160]}")

    if not data:
        data, info2 = _pollinations(prompt)
        if data:
            src = "ücretsiz yedek servis (Pollinations)"
        else:
            errs.append(f"Yedek servis: {info2}")
            return ToolResult("Görsel üretilemedi. " + " | ".join(errs) + ". Kullanıcıya nedenini kısaca söyle.")

    ext = ".jpg" if data[:3] == b"\xff\xd8\xff" else ".png"
    f = out_dir("Gorseller") / _safe(name or prompt[:30], ext)
    f.write_bytes(data)
    _show(ctx, f, f"Görsel hazır ({src}). İndir düğmesiyle kaydedebilirsin; değişiklik istersen söyle.")
    return ToolResult(f"Görsel sohbette gösterildi, indirilebilir: {f} (kaynak: {src}). Kullanıcıya tek cümleyle söyle; istemediği bir şey varsa düzeltme iste.")


# ---------------- kod/belge klasorunu ZIP olarak sohbette teslim et ----------------
def deliver_zip(ctx, source: str, name: str = "") -> ToolResult:
    """Bir dosyayi/klasoru (orn. yazilan bir kod projesi) ZIP'leyip SOHBETTE indirilebilir kart olarak verir
    (dosyayi sessizce diske yazip birakmaz — kullanici 'Indir' ile hemen alabilir)."""
    import zipfile

    s = ctx.resolve(source)
    if not s.exists():
        return ToolResult(f"Kaynak yok: {s}")
    f = out_dir("Kod_ve_Belgeler") / _safe(name or s.stem or "proje", ".zip")
    try:
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            if s.is_dir():
                n = 0
                for p in s.rglob("*"):
                    if any(x in p.parts for x in (".git", "__pycache__", "node_modules", ".venv")):
                        continue
                    if p.is_file():
                        z.write(p, p.relative_to(s.parent))
                        n += 1
                if n == 0:
                    return ToolResult(f"'{s}' klasörü boş; ZIP oluşturulmadı.")
            else:
                z.write(s, s.name)
    except Exception as e:  # noqa: BLE001
        return ToolResult(f"ZIP oluşturulamadı: {type(e).__name__}: {str(e)[:160]}")
    ctx.mark_created(f)
    _show(ctx, f, f"'{s.name}' hazır (ZIP). İndir düğmesiyle alabilirsin.")
    return ToolResult(f"ZIP sohbette gösterildi, indirilebilir: {f} ({f.stat().st_size} bayt).")


# ---------------- belge ----------------
_INL = re.compile(r"\*\*(.+?)\*\*")


def _blocks(body: str):
    lines = body.replace("\r", "").split("\n")
    i = 0
    while i < len(lines):
        ln = lines[i].rstrip()
        if not ln.strip():
            i += 1
            continue
        if ln.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            yield ("table", rows)
            continue
        m = re.match(r"(#{1,3})\s+(.*)", ln)
        if m:
            yield ("h" + str(len(m.group(1))), m.group(2))
        elif re.match(r"\s*[-*•]\s+", ln):
            yield ("li", re.sub(r"^\s*[-*•]\s+", "", ln))
        elif re.match(r"\s*\d+[.)]\s+", ln):
            yield ("ol", ln.strip())
        else:
            yield ("p", ln.strip())
        i += 1


def _docx(path: Path, title: str, body: str, images: list[str]) -> None:
    from docx import Document
    from docx.shared import Cm, Pt

    d = Document()
    for s in d.sections:
        s.left_margin = s.right_margin = Cm(2.5)
        s.top_margin = s.bottom_margin = Cm(2.2)
    st = d.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(11.5)
    if title:
        d.add_heading(title, 0)

    def runs(par, text):
        pos = 0
        for m in _INL.finditer(text):
            par.add_run(text[pos:m.start()])
            par.add_run(m.group(1)).bold = True
            pos = m.end()
        par.add_run(text[pos:])

    for kind, v in _blocks(body):
        if kind in ("h1", "h2", "h3"):
            d.add_heading(v, int(kind[1]))
        elif kind == "li":
            runs(d.add_paragraph(style="List Bullet"), v)
        elif kind == "ol":
            runs(d.add_paragraph(style="List Number"), re.sub(r"^\d+[.)]\s*", "", v))
        elif kind == "table" and v:
            t = d.add_table(rows=len(v), cols=max(len(r) for r in v))
            t.style = "Table Grid"
            for ri, r in enumerate(v):
                for ci, c in enumerate(r):
                    cell = t.cell(ri, ci)
                    cell.text = c
                    if ri == 0:
                        for rn in cell.paragraphs[0].runs:
                            rn.bold = True
        else:
            runs(d.add_paragraph(), v)
    for im in images:
        try:
            d.add_picture(im, width=Cm(14))
        except Exception:  # noqa: BLE001
            pass
    d.save(str(path))


def _pdf_font() -> tuple[str, str]:
    import os

    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    cands = [(r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"), (r"C:\Windows\Fonts\calibri.ttf", r"C:\Windows\Fonts\calibrib.ttf"),
             ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]
    for reg, bold in cands:
        if os.path.isfile(reg):
            pdfmetrics.registerFont(TTFont("SARI", reg))
            pdfmetrics.registerFont(TTFont("SARI-B", bold if os.path.isfile(bold) else reg))
            return "SARI", "SARI-B"
    return "Helvetica", "Helvetica-Bold"


def _pdf(path: Path, title: str, body: str, images: list[str]) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    f, fb = _pdf_font()
    base = ParagraphStyle("b", fontName=f, fontSize=11, leading=15)
    hs = {1: ParagraphStyle("h1", parent=base, fontName=fb, fontSize=16, leading=20, spaceBefore=10, spaceAfter=6),
          2: ParagraphStyle("h2", parent=base, fontName=fb, fontSize=13.5, leading=18, spaceBefore=8, spaceAfter=4),
          3: ParagraphStyle("h3", parent=base, fontName=fb, fontSize=12, leading=16, spaceBefore=6, spaceAfter=3)}
    ts = ParagraphStyle("t", parent=base, fontName=fb, fontSize=20, leading=26, spaceAfter=12)

    def mk(t):
        return _INL.sub(lambda m: "<b>" + m.group(1) + "</b>", escape(t))

    story = [Paragraph(escape(title), ts)] if title else []
    bullets: list = []

    def flush():
        nonlocal bullets
        if bullets:
            story.append(ListFlowable([ListItem(Paragraph(mk(b), base)) for b in bullets], bulletType="bullet", leftIndent=14))
            bullets = []

    for kind, v in _blocks(body):
        if kind != "li":
            flush()
        if kind in ("h1", "h2", "h3"):
            story.append(Paragraph(mk(v), hs[int(kind[1])]))
        elif kind == "li":
            bullets.append(v)
        elif kind == "table" and v:
            n = max(len(r) for r in v)
            data = [[Paragraph(mk(c), base) for c in r + [""] * (n - len(r))] for r in v]
            t = Table(data, repeatRows=1)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story += [t, Spacer(1, 8)]
        else:
            story += [Paragraph(mk(v), base), Spacer(1, 4)]
    flush()
    for im in images:
        try:
            story.append(Image(im, width=14 * cm, height=10 * cm, kind="proportional"))
        except Exception:  # noqa: BLE001
            pass
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2.3 * cm, rightMargin=2.3 * cm, topMargin=2 * cm, bottomMargin=2 * cm, title=title or "SARI").build(story)


def _txt(path: Path, title: str, body: str, images: list[str]) -> None:
    """Duz metin (txt) belgesi: markdown isaretlerini (#, **, -) temizleyip okunur duz yazi yazar."""
    lines: list[str] = []
    if title:
        lines.append(title)
        lines.append("=" * max(3, len(title)))
        lines.append("")

    def plain(t: str) -> str:
        return _INL.sub(lambda m: m.group(1), t)

    for kind, v in _blocks(body):
        if kind in ("h1", "h2", "h3"):
            txt = plain(v)
            lines.append(txt)
            lines.append("-" * max(3, len(txt)))
        elif kind == "li":
            lines.append("- " + plain(v))
        elif kind == "ol":
            lines.append(plain(v))
        elif kind == "table" and v:
            for row in v:
                lines.append(" | ".join(plain(c) for c in row))
        else:
            lines.append(plain(v))
        lines.append("")
    path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


_DOC_WRITERS = {"docx": _docx, "pdf": _pdf, "txt": _txt}


def make_document(ctx, fmt: str, title: str, body: str, name: str = "", images: str = "") -> ToolResult:
    fmt = (fmt or "docx").lower().strip(".")
    if fmt in ("txt", "metin", "düz metin", "duz metin"):
        fmt = "txt"
    if fmt not in _DOC_WRITERS:
        return ToolResult("Hata: biçim docx, pdf veya txt olmalı.")
    if len((body or "").strip()) < 30:
        return ToolResult("Hata: belge içeriği (body) boş/çok kısa. Önce kullanıcıdan gerekli bilgileri sor (kim, ne zaman, nerede, taraflar...), sonra tam metni yaz.")
    imgs = [p.strip() for p in str(images or "").split(",") if p.strip() and Path(p.strip()).is_file()]
    f = out_dir("Belgeler") / _safe(name or title or "belge", "." + fmt)
    ui = getattr(ctx, "ui", None)
    if ui is not None and hasattr(ui, "write_log"):
        try:
            ui.write_log("SARI: Belge oluşturuluyor…")
        except Exception:  # noqa: BLE001
            pass
    try:
        _DOC_WRITERS[fmt](f, title, body, imgs)
    except ImportError as e:
        return ToolResult(f"Belge paketi yüklü değil ({e.name}). Güncellemeden sonra SARI'yı yeniden başlat; yine olmazsa pip ile python-docx / reportlab kurulmalı.")
    except Exception as e:  # noqa: BLE001
        return ToolResult(f"Belge oluşturulamadı: {type(e).__name__}: {str(e)[:160]}")
    _show(ctx, f, f"{(title or 'Belge')} hazır ({fmt.upper()}). İndir düğmesiyle kaydedebilirsin.")
    return ToolResult(f"Belge sohbette gösterildi, indirilebilir: {f}. Kullanıcıya kısaca söyle ve düzeltme isteyip istemediğini sor.")


# ---------------- ses ----------------
def make_audio(ctx, text: str, name: str = "") -> ToolResult:
    text = (text or "").strip()
    if not text:
        return ToolResult("Hata: seslendirilecek metin yok.")
    from sari_ui import api

    ui0 = getattr(ctx, "ui", None)
    if ui0 is not None and hasattr(ui0, "write_log"):
        try:
            ui0.write_log("SARI: Ses oluşturuluyor…")
        except Exception:  # noqa: BLE001
            pass

    chunks, cur = [], ""
    for s in re.split(r"(?<=[.!?])\s+", text):
        if len(cur) + len(s) > 480 and cur:
            chunks.append(cur)
            cur = ""
        cur += (" " if cur else "") + s
    if cur:
        chunks.append(cur)
    ui = getattr(ctx, "ui", None)
    files = []
    for c in chunks[:12]:
        r = api.tts(ui, {"text": c})
        if not r.get("ok"):
            return ToolResult("Ses üretilemedi: " + str(r.get("error", "")))
        files.append(Path(ui._media[r["url"].rsplit("/", 1)[1]]))
    f = out_dir("Sesler") / _safe(name or text[:24], ".wav")
    with wave.open(str(f), "wb") as out:
        for i, p in enumerate(files):
            with wave.open(str(p), "rb") as w:
                if i == 0:
                    out.setparams(w.getparams())
                out.writeframes(w.readframes(w.getnframes()))
    _show(ctx, f, "Ses hazır. Oynat ya da İndir.")
    return ToolResult(f"Ses sohbette gösterildi, indirilebilir: {f}.")
