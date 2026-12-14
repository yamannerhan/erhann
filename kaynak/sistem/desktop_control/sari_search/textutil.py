"""Türkçe metin yardımcıları: küçük harf, Türkçe karakter katlama, sayı çözme."""
import re

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
                       "â": "a", "î": "i", "û": "u"})


def tr_lower(s: str) -> str:
    return (s or "").translate(_TR_LOWER).lower()


def fold(s: str) -> str:
    """'Şekerpınar' -> 'sekerpinar'. Kullanıcı Türkçe karakter kullanmasa da eşleşir."""
    return tr_lower(s).translate(_FOLD)


def tr_title(s: str) -> str:
    out = []
    for w in (s or "").split():
        if not w:
            continue
        first = w[0]
        first = "İ" if first == "i" else ("I" if first == "ı" else first.upper())
        out.append(first + tr_lower(w[1:]))
    return " ".join(out)


def parse_number(num: str, mult: str | None = None) -> float | None:
    """'10.000' -> 10000, '1,5' + 'milyon' -> 1500000, '20' + 'bin' -> 20000."""
    if not num:
        return None
    num = num.strip()
    m = (mult or "").strip().lower()
    factor = 1
    if m in ("bin", "k"):
        factor = 1_000
    elif m in ("milyon", "mn", "milyar"):
        factor = 1_000_000_000 if m == "milyar" else 1_000_000
    # Ondalık mı binlik ayırıcı mı?
    parts = re.split(r"[.,]", num)
    if len(parts) == 2 and len(parts[1]) in (1, 2) and factor > 1:
        val = float(parts[0] + "." + parts[1])
    elif len(parts) == 2 and len(parts[1]) in (1, 2) and "," in num:
        val = float(parts[0] + "." + parts[1])  # 1.234,50 gibi değil, 12,5
    else:
        digits = re.sub(r"[.,\s]", "", num)
        if not digits.isdigit():
            return None
        val = float(digits)
    return val * factor


PRICE_IN_TEXT = re.compile(
    r"(?<![\d+])(\d{1,3}(?:[.\s]\d{3})+|\d{3,9})(?:,\d{1,2})?\s*(?:TL|₺|TRY)\b"
    r"|(?:₺|TL)\s*(\d{1,3}(?:[.\s]\d{3})+|\d{3,9})",
    re.IGNORECASE,
)


def find_prices(text: str) -> list[float]:
    vals = []
    for m in PRICE_IN_TEXT.finditer(text or ""):
        raw = m.group(1) or m.group(2)
        v = parse_number(re.sub(r"\s", "", raw))
        if v and v >= 50:
            vals.append(v)
    return vals


def fmt_tl(v: float | None) -> str:
    if v is None:
        return "—"
    s = f"{v:,.0f}".replace(",", ".")
    return f"{s} TL"
