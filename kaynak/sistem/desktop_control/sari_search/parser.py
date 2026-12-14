"""AKILLI AYIKLAYICI
Tek kutuya yazılan serbest metni arama kriterlerine ayırır.

  "kocaeli çayırova gebze şekerpınar 2+1 yada 1+1 10 bin ile 20 bin arası kiralık ev"
     -> kategori=Emlak, islem=Kiralık, odalar=[1+1, 2+1], fiyat 10000-20000,
        il=[Kocaeli], ilceler=[Çayırova, Gebze], mahalleler=[Şekerpınar]

Önce kural tabanlı ayıklayıcı çalışır (anında, internetsiz). Gemini anahtarı varsa
Gemini de çalışır; iki sonuç birleştirilir ve konumlar sözlükle doğrulanır.
"""
import re
from .models import SearchQuery, KATEGORILER
from .textutil import fold, parse_number, tr_lower, tr_title
from . import locations, gemini

# --- kategori anahtar kelimeleri (katlanmış) ---
KATEGORI_KELIME = [
    ("Emlak", ["ev", "daire", "kiralik", "satilik", "rezidans", "villa", "mustakil", "apart",
               "studyo", "konut", "arsa", "dukkan", "ofis", "emlak", "oda"]),
    ("Otomobil ve motosiklet", ["araba", "otomobil", "arac", "motosiklet", "motor", "suv", "sedan",
                                "hatchback", "renault", "fiat", "toyota", "volkswagen", "vw", "bmw",
                                "mercedes", "audi", "ford", "opel", "hyundai", "honda", "peugeot",
                                "dacia", "skoda", "togg", "clio", "egea", "corolla", "passat", "golf"]),
    ("Telefon ve tablet", ["iphone", "telefon", "samsung galaxy", "galaxy", "xiaomi", "redmi",
                           "huawei", "oppo", "tablet", "ipad", "poco", "pixel", "realme"]),
    ("Bilgisayar ve donanım", ["laptop", "bilgisayar", "notebook", "macbook", "rtx", "ekran karti",
                               "islemci", "ryzen", "intel", "anakart", "ssd", "ram", "monitor",
                               "oyun bilgisayari", "pc", "kasa"]),
    ("Televizyon ve elektronik", ["televizyon", "tv", "oled", "qled", "kulaklik", "airpods",
                                  "playstation", "ps5", "xbox", "kamera", "saat", "watch", "hoparlor"]),
    ("Beyaz eşya", ["buzdolabi", "camasir makinesi", "bulasik makinesi", "kurutma makinesi",
                    "derin dondurucu", "firin", "ocak", "klima", "beyaz esya"]),
    ("Mobilya ve ev eşyası", ["koltuk", "koltuk takimi", "kanepe", "masa", "sandalye", "yatak",
                              "baza", "dolap", "gardirop", "mobilya", "hali", "berjer", "sehpa"]),
    ("Mutfak aletleri", ["airfryer", "kahve makinesi", "blender", "mikser", "tost makinesi",
                         "cay makinesi", "robot supurge", "supurge", "mikrodalga"]),
    ("Giyim ve aksesuar", ["mont", "ayakkabi", "elbise", "ceket", "canta", "pantolon", "gomlek",
                           "sneaker", "bot", "kazak"]),
    ("Spor ve oyun", ["bisiklet", "kosu bandi", "dambil", "oyun", "konsol", "scooter", "kamp"]),
]

MARKALAR = ["apple", "iphone", "samsung", "xiaomi", "huawei", "oppo", "realme", "lenovo", "asus",
            "acer", "hp", "dell", "msi", "monster", "casper", "arcelik", "beko", "vestel", "bosch",
            "siemens", "profilo", "lg", "sony", "philips", "dyson", "tefal", "renault", "fiat",
            "toyota", "volkswagen", "bmw", "mercedes", "audi", "ford", "opel", "hyundai", "honda",
            "peugeot", "dacia", "skoda", "togg", "ikea", "nike", "adidas"]

DOLGU = set("""en ucuz uygun fiyatli fiyat fiyatlar fiyati bul bulur musun bana benim icin ara arastir
listele getir goster ve veya ya da yada ile ila arasi arasinda arasindaki tl lira odali ev evler
evleri turkiye genelinde genel ilan ilanlari ilanlar ikinci 2. el sifir yeni kiralik satilik
altinda alti altindaki ustu ustunde uzeri olan tane adet iyi en guzel karsilastir alternatif
alternatifleri tum butun hepsi bir lazim istiyorum ariyorum bak bakar mi civari civarinda kadar
dan den bin milyon k maksimum minimum en az fazla butceli butce ve-ya sahibinden letgo dolap""".split())

ROOM_RE = re.compile(r"(?<!\d)([1-9])\s*\+\s*([0-9])(?!\d)")
NUM = r"(\d+(?:[.,]\d+)*)"
MULT = r"\s*(bin|k|milyon|mn|milyar)?"
CUR = r"\s*(?:tl|try|lira|₺)?"


def _price_ranges(tf: str):
    """Katlanmış metinden fiyat aralığını çözer. Dönüş: (min, max, spans)."""
    mn = mx = None
    spans = []

    # 1) Aralık: "10 bin ile 20 bin arası", "10-20 bin", "10.000 - 20.000 tl"
    rng = re.compile(NUM + MULT + CUR + r"\s*(?:-|–|ile|ila|ve)\s*" + NUM + MULT + CUR +
                     r"(?:\s*(?:arasi(?:nda)?(?:ki)?|arası))?")
    for m in rng.finditer(tf):
        a, ma, b, mb = m.group(1), m.group(2), m.group(3), m.group(4)
        seg = m.group(0)
        has_ctx = bool(ma or mb or re.search(r"tl|lira|₺|arasi", seg))
        if not has_ctx:
            continue
        ma = ma or mb
        va, vb = parse_number(a, ma), parse_number(b, mb)
        if va and vb and vb >= va:
            mn, mx = va, vb
            spans.append(m.span())
            break

    def free(m):
        return not any(s <= m.start() < e for s, e in spans)

    # 2) Üst sınır: "20 bin altı", "en fazla 20 bin", "50 binden ucuz"
    if mx is None:
        for pat in [r"(?:en fazla|maksimum|en cok)\s*" + NUM + MULT + CUR,
                    NUM + MULT + CUR + r"\s*'?(?:den|dan|e|a)?\s*(?:altindaki|altinda|alti|ucuz|kadar|asagi)"]:
            m = re.search(pat, tf)
            if m and free(m):
                mx = parse_number(m.group(1), m.group(2))
                spans.append(m.span())
                break
    # 3) Alt sınır
    if mn is None:
        for pat in [r"(?:en az|minimum|min)\s*" + NUM + MULT + CUR,
                    NUM + MULT + CUR + r"\s*'?(?:den|dan)?\s*(?:ustundeki|ustunde|ustu|uzerindeki|uzeri|fazla|pahali)"]:
            m = re.search(pat, tf)
            if m and free(m):
                mn = parse_number(m.group(1), m.group(2))
                spans.append(m.span())
                break
    # 4) Tek fiyat "20 bin tl" -> üst sınır kabul edilir
    if mn is None and mx is None:
        m = re.search(NUM + r"\s*(bin|k|milyon|mn)\b" + CUR + r"|" + NUM + r"\s*(?:tl|lira|₺)\b", tf)
        if m:
            if m.group(1):
                mx = parse_number(m.group(1), m.group(2))
            else:
                mx = parse_number(m.group(3))
            spans.append(m.span())
    return mn, mx, spans


_EKLER = ["larini", "lerini", "lari", "leri", "lar", "ler"]
_IYELIK = ["sini", "ini", "unu"]   # makinesini -> makinesi, takımını -> takımı


def _stem(w: str) -> str:
    """Basit ek temizleme: 'telefonları'->'telefon', 'makinesini'->'makinesi', "türkiye'deki"->'türkiye'."""
    w = w.split("'")[0].split("’")[0]
    f = fold(w)
    if f in MARKALAR:
        return f
    if len(w) > 5 and len(f) == len(w) and not re.search(r"\d", w):
        for ek in _EKLER:
            if f.endswith(ek) and len(w) - len(ek) >= 3:
                return w[: -len(ek)]
        for ek in _IYELIK:
            if f.endswith(ek):
                return w[:-2]
    return w


def _kategori(tf: str) -> str:
    best, score = "Genel", 0
    for kat, words in KATEGORI_KELIME:
        s = sum(2 if " " in w else 1 for w in words
                if re.search(r"(?<![a-z])" + re.escape(w) + r"[a-z]{0,6}(?![a-z])", tf))
        if s > score:
            best, score = kat, s
    return best


def parse_rules(text: str) -> SearchQuery:
    q = SearchQuery(ham_metin=text, ayiklayan="Kural")
    raw = re.sub(r"(?<!\d)[,/]|[,/](?!\d)", lambda m: f" {m.group(0)} ", text)
    raw = re.sub(r"[.!?;:]+(?=\s|$)", " ", raw)
    raw = re.sub(r"(?i)pro\s*max|promax", "pro max", raw)
    tf = fold(raw)
    remove = []

    # Odalar
    for m in ROOM_RE.finditer(tf):
        oda = f"{m.group(1)}+{m.group(2)}"
        if oda not in q.odalar:
            q.odalar.append(oda)
        remove.append(m.span())
    if re.search(r"\bstudyo\b|\bstudio\b", tf) and "1+0" not in q.odalar:
        q.odalar.append("1+0")
    q.odalar.sort()

    for m in re.finditer(r"\b2\.?\s*el\b|ikinci el", tf):
        remove.append(m.span())
    # Fiyat (oda ifadelerini sayı sanmasın diye maskeli metinde)
    masked = list(tf)
    for s, e in remove:
        for i in range(s, e):
            masked[i] = " "
    masked = "".join(masked)
    q.fiyat_min, q.fiyat_max, pspans = _price_ranges(masked)
    remove += pspans

    # Adet: "en ucuz 10 ...", "10 tane"
    m = re.search(r"en (?:ucuz|iyi|uygun)\s+(\d{1,3})\b(?!\s*(?:bin|k|tl|\+))", masked) or \
        re.search(r"\b(\d{1,3})\s*(?:tane|adet)\b", masked)
    if m:
        q.adet = max(1, min(100, int(m.group(1))))
        remove.append(m.span(1))

    # Konum
    q.iller, q.ilceler, q.mahalleler, lspans = locations.detect_locations(raw)
    remove += lspans

    # İşlem / durum
    if re.search(r"\bkiralik\b|\bkirada\b|\bkira\b", tf):
        q.islem = "Kiralık"
    elif re.search(r"\bsatilik\b", tf):
        q.islem = "Satılık"
    if re.search(r"ikinci el|\b2\.?\s*el\b|kullanilmis|\bel\s*den\b", tf):
        q.durum = "İkinci el"
    elif re.search(r"\bsifir\b|\byeni\b|kapali kutu", tf):
        q.durum = "Sıfır"

    q.kategori = _kategori(tf)
    if q.odalar and q.kategori == "Genel":
        q.kategori = "Emlak"

    # Ürün/başlık: kalan anlamlı kelimeler
    low = tr_lower(raw)
    keep = list(low if len(low) == len(tf) else tf)
    for s, e in remove:
        for i in range(max(0, s), min(len(keep), e)):
            keep[i] = " "
    words = [w for w in re.split(r"[\s,/]+", "".join(keep)) if w]
    urun = [_stem(w) for w in words]
    urun = [w for w in urun if w and fold(w) not in DOLGU and not re.fullmatch(r"[\W_]+", w)]
    if q.kategori == "Emlak":
        tip = next((w for w in urun if w in ("daire", "villa", "rezidans", "mustakil", "arsa",
                                              "dukkan", "ofis", "apart", "studyo")), "daire")
        q.urun = {"mustakil": "müstakil ev", "dukkan": "dükkan", "studyo": "stüdyo"}.get(tip, tip)
    else:
        q.urun = " ".join(urun).strip()
        for mk in MARKALAR:
            if re.search(r"\b" + mk + r"\b", fold(q.urun)):
                q.marka = "Apple" if mk == "iphone" else tr_title(mk)
                break
        mm = re.search(r"\b(\d{1,4}\s*(?:pro max|pro|plus|ultra|max|mini|fe|lite)?)\b", fold(q.urun))
        if mm and q.marka:
            q.model = mm.group(1).strip()
    return q


GEMINI_PROMPT = """Sen bir Türkçe alışveriş/ilan arama ayıklayıcısısın. Kullanıcının yazdığı metni
arama kriterlerine ayır. SADECE metinde olanı yaz, uydurma. Sadece JSON döndür:
{{
 "kategori": one of {kategoriler},
 "urun": "aranacak ürün/ilan başlığı, sade (ör. 'iphone 17 pro max', 'çamaşır makinesi', 'daire')",
 "marka": "", "model": "",
 "islem": "Kiralık" | "Satılık" | "—",
 "odalar": ["1+1", "2+1"],
 "fiyat_min": sayı veya null, "fiyat_max": sayı veya null,   (TL, '20 bin' = 20000)
 "iller": [], "ilceler": [], "mahalleler": [],
 "durum": "Hepsi" | "Sıfır" | "İkinci el",
 "adet": sayı (varsayılan 30)
}}
Not: Şekerpınar bir mahalledir (Kocaeli/Çayırova). Gebze, Çayırova ilçedir. İl yazılmadıysa ilçeden çıkar.
Metin: \"\"\"{metin}\"\"\""""


def parse(text: str, use_gemini: bool = True) -> SearchQuery:
    """Ana ayıklama fonksiyonu."""
    q = parse_rules(text)
    if not (use_gemini and gemini.available() and text.strip()):
        return q
    try:
        g = gemini.ask_json(GEMINI_PROMPT.format(kategoriler=KATEGORILER, metin=text))
    except Exception as e:  # internet/anahtar sorunu: kural sonucu yeterli
        q.ayiklayan = "Kural (Gemini: " + " ".join(str(e).split())[:50] + ")"
        return q
    if isinstance(g, list):
        g = g[0] if g else {}
    return merge(q, g)


def merge(q: SearchQuery, g: dict) -> SearchQuery:
    """Gemini sonucunu kural sonucuyla birleştirir; konumları sözlükle doğrular."""
    if g.get("kategori") in KATEGORILER:
        q.kategori = g["kategori"]
    for k in ("urun", "marka", "model"):
        if g.get(k):
            setattr(q, k, str(g[k]).strip())
    if g.get("islem") in ("Kiralık", "Satılık"):
        q.islem = g["islem"]
    if g.get("durum") in ("Sıfır", "İkinci el"):
        q.durum = g["durum"]
    odalar = [o for o in (g.get("odalar") or []) if ROOM_RE.fullmatch(str(o).replace(" ", ""))]
    if odalar:
        q.odalar = sorted(set(q.odalar) | {o.replace(" ", "") for o in odalar})
    for k in ("fiyat_min", "fiyat_max"):
        v = g.get(k)
        if isinstance(v, (int, float)) and v > 0 and getattr(q, k) is None:
            setattr(q, k, float(v))
    for il in g.get("iller") or []:
        n = locations.normalize_il(il)
        if n and n not in q.iller:
            q.iller.append(n)
    for ilce in g.get("ilceler") or []:
        name = tr_title(str(ilce))
        if name and name not in q.ilceler and name not in q.mahalleler:
            q.ilceler.append(name)
    for mah in g.get("mahalleler") or []:
        name = tr_title(str(mah))
        if name and name not in q.mahalleler:
            if name in q.ilceler:
                q.ilceler.remove(name)
            q.mahalleler.append(name)
    if isinstance(g.get("adet"), int) and 0 < g["adet"] <= 100 and q.adet == 30:
        q.adet = g["adet"]
    if q.kategori == "Emlak" and q.urun.lower() in ("ev", "evler", "konut", "kiralık ev", "satılık ev", ""):
        q.urun = "daire"
    q.ayiklayan = "Gemini + Kural"
    return q
