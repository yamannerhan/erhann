"""Kaynak yönlendirici: kategori + durum -> hangi sitelerde aranacak, sorgu metinleri."""
from .models import SearchQuery
from .textutil import fmt_tl

EMLAK = ["sahibinden.com", "hepsiemlak.com", "emlakjet.com", "remax.com.tr"]
SIFIR_GENEL = ["akakce.com", "cimri.com", "hepsiburada.com", "trendyol.com", "n11.com",
               "amazon.com.tr", "pttavm.com"]
ELEKTRONIK = ["mediamarkt.com.tr", "teknosa.com", "vatanbilgisayar.com", "epey.com", "itopya.com",
              "incehesap.com"]
BEYAZ = ["arcelik.com.tr", "beko.com.tr", "vestel.com.tr", "bosch-home.com.tr", "koctas.com.tr"]
MOBILYA = ["ikea.com.tr", "koctas.com.tr", "bellona.com.tr", "istikbal.com.tr", "vivense.com"]
GIYIM = ["trendyol.com", "boyner.com.tr", "hepsiburada.com", "modanisa.com"]
IKINCI_EL = ["sahibinden.com", "letgo.com", "dolap.com"]
IKINCI_EL_GIYIM = ["dolap.com", "gardrops.com", "letgo.com"]
ARAC = ["arabam.com", "sahibinden.com", "letgo.com"]

# Bu sitelere sayfa çekme (Firecrawl) isteği GÖNDERİLMEZ; yalnızca arama sonucu kullanılır.
NO_SCRAPE = {"sahibinden.com", "letgo.com", "dolap.com", "arabam.com"}

# Satıcı/kaynak güven puanı (0-1)
GUVEN = {
    "apple.com": .95, "hepsiburada.com": .88, "amazon.com.tr": .9, "trendyol.com": .85,
    "n11.com": .8, "pttavm.com": .75, "mediamarkt.com.tr": .92, "teknosa.com": .9,
    "vatanbilgisayar.com": .9, "itopya.com": .85, "incehesap.com": .85, "arcelik.com.tr": .93,
    "beko.com.tr": .92, "vestel.com.tr": .92, "bosch-home.com.tr": .93, "koctas.com.tr": .88,
    "ikea.com.tr": .9, "akakce.com": .75, "cimri.com": .75, "epey.com": .7,
    "sahibinden.com": .7, "hepsiemlak.com": .75, "emlakjet.com": .75, "remax.com.tr": .8,
    "arabam.com": .75, "letgo.com": .5, "dolap.com": .55, "gardrops.com": .5,
}


def domain_groups(q: SearchQuery) -> list[tuple[str, list[str]]]:
    """[(grup_adi, alan_adlari)]"""
    k, d = q.kategori, q.durum
    if k == "Emlak":
        return [("Emlak", EMLAK)]
    if k == "Otomobil ve motosiklet":
        return [("İkinci el", ARAC)] if d != "Sıfır" else [("Sıfır", ["arabam.com"] + SIFIR_GENEL[:2])]
    sifir = list(SIFIR_GENEL)
    if k in ("Telefon ve tablet", "Bilgisayar ve donanım", "Televizyon ve elektronik"):
        sifir = ELEKTRONIK + sifir
    elif k in ("Beyaz eşya", "Mutfak aletleri"):
        sifir = BEYAZ + sifir
    elif k == "Mobilya ve ev eşyası":
        sifir = MOBILYA + sifir
    elif k == "Giyim ve aksesuar":
        sifir = GIYIM + sifir
    ikinci = IKINCI_EL_GIYIM if k == "Giyim ve aksesuar" else IKINCI_EL
    groups = []
    if d in ("Hepsi", "Sıfır"):
        groups.append(("Sıfır", list(dict.fromkeys(sifir))[:12]))
    if d in ("Hepsi", "İkinci el"):
        groups.append(("İkinci el", ikinci))
    return groups


def _fiyat_ipucu(q: SearchQuery) -> str:
    if q.fiyat_min and q.fiyat_max:
        return f"{fmt_tl(q.fiyat_min)} - {fmt_tl(q.fiyat_max)}"
    if q.fiyat_max:
        return f"{fmt_tl(q.fiyat_max)} altı"
    return ""


def build_queries(q: SearchQuery) -> list[dict]:
    """Paralel çalıştırılacak arama görevleri. Her görev: {grup, sorgu, domains}"""
    tasks = []
    ipucu = _fiyat_ipucu(q)
    if q.kategori == "Emlak":
        islem = (q.islem if q.islem != "—" else "kiralık").lower()
        odalar = q.odalar or [""]
        hedefler = q.mahalleler + q.ilceler
        for oda in odalar:
            grup = oda or "Tümü"
            # 1. tur: il geneli (kullanıcının istediği huni: önce ildeki tüm X+Y)
            for il in (q.iller or ["Türkiye"]):
                tasks.append({"grup": grup, "domains": EMLAK,
                              "sorgu": f"{il} {islem} {oda} {q.urun} {ipucu}".strip()})
            # 2. tur: ilçe / mahalle bazında daralt
            for h in hedefler:
                il = q.iller[0] if q.iller else ""
                tasks.append({"grup": grup, "domains": EMLAK,
                              "sorgu": f"{h} {il} {islem} {oda} {q.urun} {ipucu}".strip()})
        return tasks[:16]

    urun = q.urun or " ".join(x for x in (q.marka, q.model) if x) or q.ham_metin
    for grup, domains in domain_groups(q):
        if grup == "İkinci el":
            konumlar = q.mahalleler + q.ilceler + q.iller or [""]
            for k in konumlar[:6]:
                tasks.append({"grup": grup, "domains": domains,
                              "sorgu": f"{urun} ikinci el {k} {ipucu}".strip()})
        else:
            tasks.append({"grup": grup, "domains": domains, "sorgu": f"{urun} fiyat {ipucu}".strip()})
            tasks.append({"grup": grup, "domains": domains, "sorgu": f"en ucuz {urun} satın al"})
    return tasks
