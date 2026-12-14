"""İLAN AYIKLAYICI: ham arama sonuçlarından başlık, fiyat, oda, konum, durum, kargo çıkarır.

1) Kural tabanlı çıkarım her sonuç için çalışır.
2) Gemini varsa sonuçlar toplu halde Gemini'ye verilir; Gemini SADECE metinde yazanı
   doldurur. Metinde olmayan fiyat asla uydurulmaz (doğrulama: fiyat metinde geçmeli).
"""
import re
from .models import Listing, SearchQuery
from .textutil import fold, find_prices, parse_number
from .providers import domain_of
from . import locations, gemini

ROOM_RE = re.compile(r"(?<!\d)([1-9])\s*\+\s*([0-9])(?!\d)")

LISTE_SAYFASI = re.compile(r"ilanlar[ıi]|ilan[ıi]? (?:bul|ara)|fiyatlar[ıi]|modelleri|"
                           r"en ucuz .* fiyat|kategori|\d+\s*(?:ilan|ürün|sonuç)", re.I)
ILAN_URL = re.compile(r"/ilan/|/detay|/p-\d|-p-\d|/dp/|/urun/|\d{6,}|-hb[a-z0-9]{6,}|/product", re.I)


def _is_listing(title: str, url: str, content: str) -> bool:
    d = domain_of(url)
    path = url.split(d, 1)[-1]
    if d in ("akakce.com", "cimri.com", "epey.com"):
        return bool(re.search(r"/en-ucuz-|\d{5,}|,\d+\.html", path))
    if ILAN_URL.search(path):
        return True
    if LISTE_SAYFASI.search(title or ""):
        return False
    return path.count("/") >= 2 and len(path) > 25


def _condition(text_f: str) -> str:
    if re.search(r"ikinci el|2\.\s*el|kullanilmis|yenilenmis|teshir", text_f):
        return "İkinci el"
    if re.search(r"\bsifir\b|kapali kutu|\byeni\b|garantili", text_f):
        return "Sıfır"
    return "Bilinmiyor"


def _shipping(text_f: str) -> str:
    if re.search(r"ucretsiz kargo|kargo bedava|bedava kargo|kargo ucretsiz", text_f):
        return "Ücretsiz"
    m = re.search(r"kargo[^0-9]{0,15}(\d{1,3}(?:[.,]\d{2})?)\s*tl", text_f)
    if m:
        return f"{m.group(1)} TL"
    return "Bilinmiyor"


def rule_extract(r: dict, grup: str, q: SearchQuery) -> Listing:
    title = (r.get("title") or "").strip()
    url = r.get("url") or ""
    content = (r.get("content") or "") + " " + (r.get("raw_content") or "")[:3000]
    full = f"{title} {content}"
    tf = fold(full)
    prices = find_prices(full)
    fiyat = None
    if prices:
        fiyat = prices[0]  # ilk geçen fiyat genelde ana fiyattır (Gemini varsa düzeltir)
    oda = ""
    m = ROOM_RE.search(full)
    if m:
        oda = f"{m.group(1)}+{m.group(2)}"
    iller, ilceler, mahalleler, _ = locations.detect_locations(f"{title} {content} {url.replace('-', ' ')}")
    durum = _condition(tf) if q.kategori != "Emlak" else ("—")
    garanti = "Var" if re.search(r"garantili|\d+\s*yil garanti|resmi distributor|turkiye garantili", tf) else "Bilinmiyor"
    return Listing(
        baslik=title[:160] or url, url=url, kaynak=domain_of(url), fiyat=fiyat,
        kargo=_shipping(tf) if q.kategori != "Emlak" else "—",
        satici=domain_of(url), il=iller[0] if iller else "", ilce=ilceler[0] if ilceler else "",
        mahalle=mahalleler[0] if mahalleler else "", oda=oda, durum=durum, garanti=garanti,
        ozet=re.sub(r"\s+", " ", r.get("content") or "")[:260],
        ilan_mi=_is_listing(title, url, content), yayin_tarihi=r.get("published_date") or "",
        grup=grup,
    )


GEMINI_EXTRACT = """Aşağıdaki web arama sonuçlarından ilan/ürün bilgisi çıkar.
Kullanıcı şunu arıyor: {aranan}
KURALLAR: Sadece metinde AÇIKÇA yazanı yaz. Fiyat metinde yoksa null yaz, ASLA tahmin etme.
ilan_mi: tek bir ilan/ürün sayfasıysa true; kategori/liste/arama sayfasıysa false.
alakali: kullanıcının aradığı şeyle ilgiliyse true (ör. kılıf, aksesuar, farklı model ise false).
Sadece JSON dizi döndür:
[{{"i":0,"baslik":"kısa temiz başlık","fiyat":sayı|null,"oda":"2+1"|"","il":"","ilce":"","mahalle":"",
"durum":"Sıfır"|"İkinci el"|"Bilinmiyor","garanti":"Var"|"Yok"|"Bilinmiyor","kargo":"Ücretsiz"|"xx TL"|"Bilinmiyor",
"satici":"mağaza/satıcı adı veya ''","ilan_mi":true,"alakali":true}}]
SONUÇLAR:
{sonuclar}"""


def _aranan(q: SearchQuery) -> str:
    parts = [q.islem if q.islem != "—" else "", ", ".join(q.odalar), q.urun,
             ", ".join(q.mahalleler + q.ilceler + q.iller)]
    return " ".join(p for p in parts if p)


def gemini_enrich(listings: list[Listing], raws: list[dict], q: SearchQuery, batch: int = 20):
    """Gemini ile alanları düzeltir/tamamlar. Doğrulama: fiyat ham metinde geçmeli."""
    if not gemini.available():
        return
    for start in range(0, len(listings), batch):
        part = list(range(start, min(start + batch, len(listings))))
        items = []
        for i in part:
            r = raws[i]
            items.append(f"[{i}] URL: {r.get('url')}\nBAŞLIK: {r.get('title')}\n"
                         f"METİN: {(r.get('content') or '')[:700]}")
        try:
            out = gemini.ask_json(GEMINI_EXTRACT.format(aranan=_aranan(q), sonuclar="\n\n".join(items)))
        except Exception:
            continue
        if not isinstance(out, list):
            continue
        for o in out:
            try:
                i = int(o.get("i"))
            except (TypeError, ValueError):
                continue
            if i not in part:
                continue
            L, raw = listings[i], raws[i]
            raw_text = f"{raw.get('title', '')} {raw.get('content', '')} {raw.get('raw_content') or ''}"
            if o.get("alakali") is False:
                L.notlar.append("alakasız")
            if isinstance(o.get("ilan_mi"), bool):
                L.ilan_mi = o["ilan_mi"]
            f = o.get("fiyat")
            if isinstance(f, (int, float)) and f > 0 and _price_in_text(f, raw_text):
                L.fiyat = float(f)
            if o.get("baslik"):
                L.baslik = str(o["baslik"])[:160]
            for k in ("oda", "il", "ilce", "mahalle", "satici"):
                if o.get(k):
                    setattr(L, k, str(o[k]))
            for k in ("durum", "garanti", "kargo"):
                if o.get(k) and o[k] != "Bilinmiyor":
                    setattr(L, k, str(o[k]))


def _price_in_text(value: float, text: str) -> bool:
    """Gemini'nin verdiği fiyat gerçekten metinde geçiyor mu? (uydurma fiyat engeli)"""
    for p in find_prices(text):
        if abs(p - value) < 1:
            return True
    ival = int(value)
    variants = {f"{ival:,}".replace(",", "."), str(ival), f"{ival:,}"}
    if ival % 1000 == 0:
        variants.add(f"{ival // 1000} bin")
    t = text.lower()
    return any(v in t for v in variants)
