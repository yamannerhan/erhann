"""
Gorsel ekran anlama: ekranda bir ogeyi TARIFLE bulma, okuma, yakinlastirma.

Gemini'nin gorsel konumlandirmasi (box_2d = [ymin, xmin, ymax, xmax], 0-1000) kullanilir.
Iki asamali bulma: once tum ekran, sonra bulunan bolgenin yuksek cozunurluklu kirpimi
(kucuk simgelerde — ornegin YouTube ses dugmesi — isabeti ciddi artirir).

Model cagrisi `ask(prompt, [jpeg_bytes]) -> str` seklinde ENJEKTE edilir (test edilebilir).
Bulunamayan ogeyi ASLA tahmin etmez: None doner.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable

from . import gui

AskFn = Callable[[str, list], str]

LOCATE_PROMPT = """Ekran goruntusunde su ogeyi bul: "{desc}"

Yalnizca tek bir JSON nesnesi dondur, baska metin yazma:
{{"found": true veya false, "box_2d": [ymin, xmin, ymax, xmax], "label": "ogenin uzerinde yazan metin veya simge adi", "confidence": 0.0-1.0}}

Kurallar:
- box_2d 0-1000 arasi normalize: sol-ust (0,0), sag-alt (1000,1000). Sira: ymin, xmin, ymax, xmax.
- Kutu YALNIZCA o ogeyi (dugme, simge, alan) siki sarsin; buyuk bolge verme.
- Birden fazla benzer oge varsa tarife EN uygun olani sec.
- Oge ekranda gercekten GORUNMUYORSA found=false yaz. Tahmin etme, uydurma."""

REFINE_PROMPT = """Bu, ekranin buyutulmus bir kirpimidir. Su ogeyi bul: "{desc}"
Yalnizca JSON dondur: {{"found": true veya false, "box_2d": [ymin, xmin, ymax, xmax], "label": "...", "confidence": 0.0-1.0}}
box_2d bu KIRPIM icinde 0-1000 normalize (sol-ust 0,0). Kutu yalnizca o ogeyi siki sarsin. Yoksa found=false."""


@dataclass
class Located:
    x: float            # merkez, tum ekrana gore 0-1000
    y: float
    box: tuple[float, float, float, float]   # xmin, ymin, xmax, ymax (0-1000, tum ekran)
    label: str = ""
    confidence: float = 0.6
    refined: bool = False

    def text(self) -> str:
        try:
            px, py = gui.to_real(self.x, self.y)
            pix = f" ~ piksel ({px},{py})"
        except Exception:
            pix = ""
        return (f"bulundu: merkez x={self.x:.0f} y={self.y:.0f} (0-1000){pix}; "
                f"etiket='{self.label}'; guven={self.confidence:.0%}"
                + (" (yakin kirpimla dogrulandi)" if self.refined else ""))


def parse_json(text: str) -> dict | None:
    """Model yanitindan ilk JSON nesnesini ayiklar (kod citi veya aciklama olsa da)."""
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I)
    try:
        v = json.loads(t)
        return v if isinstance(v, dict) else (v[0] if isinstance(v, list) and v and isinstance(v[0], dict) else None)
    except Exception:
        pass
    m = re.search(r"\{.*\}", t, re.S)
    if m:
        try:
            v = json.loads(m.group(0))
            return v if isinstance(v, dict) else None
        except Exception:
            return None
    return None


def _clamp(v: float) -> float:
    return max(0.0, min(1000.0, float(v)))


def parse_box(d: dict | None) -> tuple[tuple[float, float, float, float], str, float] | None:
    """-> ((xmin,ymin,xmax,ymax), label, confidence) veya None."""
    if not d or d.get("found") is False:
        return None
    b = d.get("box_2d") or d.get("box") or d.get("bbox")
    if not isinstance(b, (list, tuple)) or len(b) != 4:
        return None
    try:
        ymin, xmin, ymax, xmax = (_clamp(v) for v in b)
    except (TypeError, ValueError):
        return None
    if ymax < ymin:
        ymin, ymax = ymax, ymin
    if xmax < xmin:
        xmin, xmax = xmax, xmin
    if (xmax - xmin) < 1 or (ymax - ymin) < 1:
        return None
    try:
        conf = float(d.get("confidence", 0.6))
    except (TypeError, ValueError):
        conf = 0.6
    return (xmin, ymin, xmax, ymax), str(d.get("label", ""))[:80], max(0.0, min(1.0, conf))


def _region_box(region) -> tuple[float, float, float, float] | None:
    """region: [x1,y1,x2,y2] 0-1000 → gecerliyse dondurur."""
    if not region:
        return None
    try:
        x1, y1, x2, y2 = (_clamp(v) for v in region)
    except Exception:
        return None
    if x2 - x1 < 20 or y2 - y1 < 20:
        return None
    return x1, y1, x2, y2


def _crop(img, box: tuple[float, float, float, float]):
    w, h = img.size
    x1, y1, x2, y2 = box
    return img.crop((int(x1 / 1000 * w), int(y1 / 1000 * h), max(int(x2 / 1000 * w), int(x1 / 1000 * w) + 2),
                     max(int(y2 / 1000 * h), int(y1 / 1000 * h) + 2)))


def locate(ask: AskFn, desc: str, region=None, refine: bool = True, img=None) -> Located | None:
    """Ekranda tarifteki ogeyi bulur; bulamazsa None."""
    desc = (desc or "").strip()
    if not desc:
        return None
    img = img if img is not None else gui.grab_image()
    reg = _region_box(region)
    base = _crop(img, reg) if reg else img
    raw = ask(LOCATE_PROMPT.format(desc=desc), [gui.jpeg_bytes(base)])
    parsed = parse_box(parse_json(raw))
    if not parsed:
        return None
    (xmin, ymin, xmax, ymax), label, conf = parsed
    if reg:   # kirpim koordinatlarini tum ekrana cevir
        rx1, ry1, rx2, ry2 = reg
        sx, sy = (rx2 - rx1) / 1000, (ry2 - ry1) / 1000
        xmin, xmax = rx1 + xmin * sx, rx1 + xmax * sx
        ymin, ymax = ry1 + ymin * sy, ry1 + ymax * sy
    loc = Located((xmin + xmax) / 2, (ymin + ymax) / 2, (xmin, ymin, xmax, ymax), label, conf)

    # Kucuk oge → merkez etrafinda yuksek cozunurluklu ikinci bakis
    if refine and (xmax - xmin) < 110 and (ymax - ymin) < 110:
        pad_x, pad_y = 90, 90
        win = (_clamp(loc.x - pad_x), _clamp(loc.y - pad_y), _clamp(loc.x + pad_x), _clamp(loc.y + pad_y))
        try:
            crop = _crop(img, win)
            if crop.width < 1100:                   # kucuk kirpimi buyut → ince ayrinti gorunur
                k = 1100 / max(1, crop.width)
                crop = crop.resize((int(crop.width * k), int(crop.height * k)))
            raw2 = ask(REFINE_PROMPT.format(desc=desc), [gui.jpeg_bytes(crop, max_width=1400, quality=80)])
            p2 = parse_box(parse_json(raw2))
        except Exception:
            p2 = None
        if p2:
            (a1, b1, a2, b2), lab2, conf2 = p2
            sx, sy = (win[2] - win[0]) / 1000, (win[3] - win[1]) / 1000
            fx1, fx2 = win[0] + a1 * sx, win[0] + a2 * sx
            fy1, fy2 = win[1] + b1 * sy, win[1] + b2 * sy
            cx, cy = (fx1 + fx2) / 2, (fy1 + fy2) / 2
            # Ikinci sonuc ilk tahminden cok uzaksa (baska oge) guvenme
            if abs(cx - loc.x) < 80 and abs(cy - loc.y) < 80:
                loc = Located(cx, cy, (fx1, fy1, fx2, fy2), lab2 or label, max(conf, conf2), True)
    return loc


def annotate(img, loc: Located | None, last_xy: tuple[float, float] | None = None) -> bytes:
    """Bulunan ogeyi kutu + artiyla isaretleyip model icin JPEG dondurur."""
    from PIL import ImageDraw

    im = img.copy().convert("RGB")
    if loc:
        d = ImageDraw.Draw(im)
        w, h = im.size
        x1, y1, x2, y2 = loc.box
        d.rectangle((x1 / 1000 * w, y1 / 1000 * h, x2 / 1000 * w, y2 / 1000 * h), outline=(0, 220, 90), width=3)
        cx, cy = loc.x / 1000 * w, loc.y / 1000 * h
        d.line((cx - 12, cy, cx + 12, cy), fill=(255, 40, 40), width=2)
        d.line((cx, cy - 12, cx, cy + 12), fill=(255, 40, 40), width=2)
    return gui.jpeg_bytes(im, max_width=1280, quality=65)


def read_screen(ask: AskFn, question: str, region=None) -> str:
    """Ekrani oku/yorumla: metin (OCR), durum, 'sey nerede' gibi sorulara yanit verir."""
    img = gui.grab_image()
    reg = _region_box(region)
    base = _crop(img, reg) if reg else img
    prompt = ("Bu bir bilgisayar ekran goruntusu. Soruyu YALNIZCA gordugune dayanarak, kisa ve net yanitla. "
              "Gorunmeyen seyi uydurma; emin degilsen 'BELIRSIZ' de ve ne gordugunu soyle.\n\nSORU: " + question)
    return (ask(prompt, [gui.jpeg_bytes(base, max_width=1600, quality=75)]) or "").strip()


def zoom_image(cx: float, cy: float, half: float = 100.0) -> bytes:
    """(cx,cy) etrafindaki bolgenin yuksek cozunurluklu buyutulmus goruntusu."""
    img = gui.grab_image()
    win = (_clamp(cx - half), _clamp(cy - half), _clamp(cx + half), _clamp(cy + half))
    crop = _crop(img, win)
    k = max(1.0, 1100 / max(1, crop.width))
    if k > 1:
        crop = crop.resize((int(crop.width * k), int(crop.height * k)))
    return gui.jpeg_bytes(crop, max_width=1400, quality=80)
