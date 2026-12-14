"""Veri modelleri."""
from dataclasses import dataclass, field, asdict
from datetime import datetime

KATEGORILER = [
    "Emlak", "Telefon ve tablet", "Bilgisayar ve donanım", "Televizyon ve elektronik",
    "Beyaz eşya", "Mobilya ve ev eşyası", "Mutfak aletleri", "Otomobil ve motosiklet",
    "Giyim ve aksesuar", "Spor ve oyun", "Genel",
]
DURUMLAR = ["Hepsi", "Sıfır", "İkinci el"]
ISLEMLER = ["—", "Kiralık", "Satılık"]
SIRALAMALAR = ["Ucuzdan pahalıya", "Pahalıdan ucuza", "Fiyat/performans"]


@dataclass
class SearchQuery:
    ham_metin: str = ""
    kategori: str = "Genel"
    urun: str = ""                 # aranacak başlık: "iphone 17 pro max", "daire"
    marka: str = ""
    model: str = ""
    islem: str = "—"               # Kiralık / Satılık (emlak, araç)
    odalar: list = field(default_factory=list)       # ["1+1", "2+1"]
    fiyat_min: float | None = None
    fiyat_max: float | None = None
    iller: list = field(default_factory=list)
    ilceler: list = field(default_factory=list)
    mahalleler: list = field(default_factory=list)
    durum: str = "Hepsi"           # Hepsi / Sıfır / İkinci el
    adet: int = 30
    siralama: str = "Ucuzdan pahalıya"
    ayiklayan: str = "Kural"       # Kural / Gemini

    def to_dict(self):
        return asdict(self)

    def cache_key(self) -> str:
        d = self.to_dict()
        d.pop("ham_metin", None)
        d.pop("ayiklayan", None)
        return repr(sorted(d.items()))


@dataclass
class Listing:
    baslik: str
    url: str
    kaynak: str                    # alan adı: hepsiemlak.com
    fiyat: float | None = None
    kargo: str = "Bilinmiyor"      # "Ücretsiz", "49,90 TL", "Bilinmiyor"
    satici: str = ""
    il: str = ""
    ilce: str = ""
    mahalle: str = ""
    oda: str = ""
    durum: str = "Bilinmiyor"      # Sıfır / İkinci el / Bilinmiyor
    garanti: str = "Bilinmiyor"
    foto: str = ""
    ozet: str = ""
    ilan_mi: bool = True           # tek ilan/ürün sayfası mı, liste sayfası mı
    yayin_tarihi: str = ""
    bulunma: str = field(default_factory=lambda: datetime.now().strftime("%d.%m.%Y %H:%M"))
    grup: str = ""                 # arayüzde gruplama: "1+1", "Sıfır" ...
    puan: float = 0.0              # fiyat/performans puanı 0-100
    ortalama_fark: float | None = None   # piyasa ortalamasına göre % fark
    notlar: list = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


@dataclass
class SearchResult:
    sorgu: SearchQuery
    ilanlar: list = field(default_factory=list)
    en_ucuz: Listing | None = None
    en_iyi: Listing | None = None
    ortalama: float | None = None
    medyan: float | None = None
    huni: list = field(default_factory=list)      # ayıklama adımlarının kaydı
    liste_sayfalari: list = field(default_factory=list)  # tek ilan olmayan ama faydalı bağlantılar
    hatalar: list = field(default_factory=list)
    onbellekten: bool = False
