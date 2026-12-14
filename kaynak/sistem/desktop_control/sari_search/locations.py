"""Türkiye konum sözlüğü: 81 il, büyük illerin ilçeleri ve sık kullanılan mahalleler.

Genişletmek için ILCELER veya MAHALLELER sözlüğüne ekleme yapman yeterli.
"""
import re
from .textutil import fold

ILLER = [
    "Adana", "Adıyaman", "Afyonkarahisar", "Ağrı", "Amasya", "Ankara", "Antalya", "Artvin",
    "Aydın", "Balıkesir", "Bilecik", "Bingöl", "Bitlis", "Bolu", "Burdur", "Bursa", "Çanakkale",
    "Çankırı", "Çorum", "Denizli", "Diyarbakır", "Edirne", "Elazığ", "Erzincan", "Erzurum",
    "Eskişehir", "Gaziantep", "Giresun", "Gümüşhane", "Hakkari", "Hatay", "Isparta", "Mersin",
    "İstanbul", "İzmir", "Kars", "Kastamonu", "Kayseri", "Kırklareli", "Kırşehir", "Kocaeli",
    "Konya", "Kütahya", "Malatya", "Manisa", "Kahramanmaraş", "Mardin", "Muğla", "Muş",
    "Nevşehir", "Niğde", "Ordu", "Rize", "Sakarya", "Samsun", "Siirt", "Sinop", "Sivas",
    "Tekirdağ", "Tokat", "Trabzon", "Tunceli", "Şanlıurfa", "Uşak", "Van", "Yozgat",
    "Zonguldak", "Aksaray", "Bayburt", "Karaman", "Kırıkkale", "Batman", "Şırnak", "Bartın",
    "Ardahan", "Iğdır", "Yalova", "Karabük", "Kilis", "Osmaniye", "Düzce",
]

IL_TAKMA = {"izmit": "Kocaeli", "antep": "Gaziantep", "urfa": "Şanlıurfa", "maras": "Kahramanmaraş",
            "afyon": "Afyonkarahisar", "icel": "Mersin", "ist": "İstanbul"}

ILCELER = {
    "Kocaeli": ["İzmit", "Gebze", "Darıca", "Çayırova", "Dilovası", "Körfez", "Derince", "Gölcük",
                "Karamürsel", "Kandıra", "Kartepe", "Başiskele"],
    "İstanbul": ["Adalar", "Arnavutköy", "Ataşehir", "Avcılar", "Bağcılar", "Bahçelievler", "Bakırköy",
                 "Başakşehir", "Bayrampaşa", "Beşiktaş", "Beykoz", "Beylikdüzü", "Beyoğlu", "Büyükçekmece",
                 "Çatalca", "Çekmeköy", "Esenler", "Esenyurt", "Eyüpsultan", "Fatih", "Gaziosmanpaşa",
                 "Güngören", "Kadıköy", "Kağıthane", "Kartal", "Küçükçekmece", "Maltepe", "Pendik",
                 "Sancaktepe", "Sarıyer", "Silivri", "Sultanbeyli", "Sultangazi", "Şile", "Şişli",
                 "Tuzla", "Ümraniye", "Üsküdar", "Zeytinburnu"],
    "Ankara": ["Altındağ", "Çankaya", "Etimesgut", "Keçiören", "Mamak", "Sincan", "Yenimahalle",
               "Pursaklar", "Gölbaşı", "Polatlı", "Kahramankazan", "Elmadağ", "Beypazarı"],
    "İzmir": ["Bayraklı", "Bornova", "Buca", "Çiğli", "Gaziemir", "Karabağlar", "Karşıyaka", "Konak",
              "Narlıdere", "Balçova", "Menemen", "Torbalı", "Urla", "Çeşme", "Seferihisar", "Menderes"],
    "Bursa": ["Osmangazi", "Nilüfer", "Yıldırım", "Gemlik", "İnegöl", "Mudanya", "Gürsu", "Kestel"],
    "Antalya": ["Muratpaşa", "Konyaaltı", "Kepez", "Alanya", "Manavgat", "Serik", "Kemer", "Aksu",
                "Döşemealtı", "Kaş"],
    "Sakarya": ["Adapazarı", "Serdivan", "Erenler", "Arifiye", "Sapanca", "Hendek", "Akyazı", "Karasu"],
    "Tekirdağ": ["Süleymanpaşa", "Çorlu", "Çerkezköy", "Kapaklı", "Ergene", "Ergene", "Marmaraereğlisi"],
    "Yalova": ["Çiftlikköy", "Çınarcık", "Altınova", "Termal", "Armutlu"],
}

# mahalle -> (il, ilçe)
MAHALLELER = {
    "Şekerpınar": ("Kocaeli", "Çayırova"), "Akse": ("Kocaeli", "Çayırova"),
    "Tatlıkuyu": ("Kocaeli", "Gebze"), "Beylikbağı": ("Kocaeli", "Gebze"),
    "Osman Yılmaz": ("Kocaeli", "Gebze"), "Mustafapaşa": ("Kocaeli", "Gebze"),
    "Pelitli": ("Kocaeli", "Gebze"), "Güzeller": ("Kocaeli", "Gebze"),
    "Mollafenari": ("Kocaeli", "Gebze"), "Muallimköy": ("Kocaeli", "Gebze"),
    "Tavşanlı": ("Kocaeli", "Gebze"), "Bayramoğlu": ("Kocaeli", "Darıca"),
    "Yenikent": ("Kocaeli", "İzmit"), "Kuruçeşme": ("Kocaeli", "İzmit"),
    "Bostancı": ("İstanbul", "Kadıköy"), "Moda": ("İstanbul", "Kadıköy"),
    "Göztepe": ("İstanbul", "Kadıköy"), "Kurtköy": ("İstanbul", "Pendik"),
    "Kavacık": ("İstanbul", "Beykoz"), "Ataköy": ("İstanbul", "Bakırköy"),
    "Bahçeşehir": ("İstanbul", "Başakşehir"), "Mecidiyeköy": ("İstanbul", "Şişli"),
    "Kızılay": ("Ankara", "Çankaya"), "Bahçelievler (Ankara)": ("Ankara", "Çankaya"),
    "Alsancak": ("İzmir", "Konak"), "Görükle": ("Bursa", "Nilüfer"),
}

_IL_BY_FOLD = {fold(i): i for i in ILLER}
_IL_BY_FOLD.update({k: v for k, v in IL_TAKMA.items()})
_ILCE_BY_FOLD = {}
for _il, _list in ILCELER.items():
    for _ilce in _list:
        _ILCE_BY_FOLD.setdefault(fold(_ilce), (_il, _ilce))
_MAH_BY_FOLD = {fold(re.sub(r"\s*\(.*\)", "", k)): (k.split(" (")[0], v) for k, v in MAHALLELER.items()}


def _find(text_fold: str, table: dict) -> list[tuple[int, int, str]]:
    hits = []
    for key in sorted(table, key=len, reverse=True):
        for m in re.finditer(r"(?<![a-z0-9])" + re.escape(key) + r"(?:'?(?:de|da|te|ta|deki|daki|den|dan|e|a|i|in|un|nin))?(?![a-z0-9])", text_fold):
            if any(s <= m.start() < e for s, e, _ in hits):
                continue
            hits.append((m.start(), m.end(), key))
    return hits


def detect_locations(text: str):
    """Metindeki il/ilçe/mahalleleri bulur. Dönüş: (iller, ilceler, mahalleler, spans)"""
    tf = fold(text)
    iller, ilceler, mahalleler, spans = [], [], [], []

    for s, e, key in _find(tf, _MAH_BY_FOLD):
        name, (il, ilce) = _MAH_BY_FOLD[key]
        if name not in mahalleler:
            mahalleler.append(name)
        if il not in iller:
            iller.append(il)
        spans.append((s, e))
    for s, e, key in _find(tf, _ILCE_BY_FOLD):
        if any(a <= s < b for a, b in spans):
            continue
        il, ilce = _ILCE_BY_FOLD[key]
        if ilce not in ilceler:
            ilceler.append(ilce)
        if il not in iller:
            iller.append(il)
        spans.append((s, e))
    for s, e, key in _find(tf, _IL_BY_FOLD):
        if any(a <= s < b for a, b in spans):
            continue
        il = _IL_BY_FOLD[key]
        if il not in iller:
            iller.append(il)
        spans.append((s, e))
    return iller, ilceler, mahalleler, spans


def ilce_of_mahalle(mahalle: str):
    v = _MAH_BY_FOLD.get(fold(mahalle))
    return v[1] if v else None


def ilceler_of(il: str) -> list[str]:
    return ILCELER.get(il, [])


def normalize_il(name: str) -> str | None:
    return _IL_BY_FOLD.get(fold(name))
