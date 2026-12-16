"""Build -75 (kullanici istegiyle Ollama 'ana beyin' yolu da kaldirildi; Build -73'te ChatGPT
kaldirilmisti): AI SAGLAYICI YONLENDIRME (Intelligent Task Router).

ARTIK TEK saglayici var: Gemini. Bu modul, Gemini Live (SESLI, tam ozellikli: bilgisayar
kontrolu + arac cagrilari) HENUZ BAGLANMAMISSA/ULASILAMIYORSA METIN sohbetinin ne olacagina
karar verir — ve kullanicinin acik istegiyle ARTIK Ollama'ya (ya da baska bir saglayiciya)
OTOMATIK KAYMAZ: Gemini Live baglanana kadar durust bir "henuz hazir degil" mesaji doner.
Gemini Live zaten bagliysa butun metin/ses oraya gider (bu kisim degismedi).

DURUSTLUK SINIRI: Gemini Live surekli acik bir WebSocket oturumu oldugu icin, bir turun TAM
ORTASINDA basarisiz oldugunu senkron olarak yakalayip "otomatik" o an baska bir saglayiciya
GECEMEYIZ (boyle bir API yok) — bu modul SADECE oturum hic KURULAMAMISSA/henuz BAGLANMAMISSA
devreye girer. Boyle bir orta-turda-kayma OZELLIGI VAR gibi gosterilmez.

Saglayici secimi HER ZAMAN seffaftir: Gemini Live henuz bagli degilken metin komutunun
neden cevaplanamadigi write_log'da acikca gosterilir — gizlenmez.

Niyet siniflandirmasi (classify_intent) basit bir ANAHTAR KELIME eslestiricisidir, gercek bir
NLU/intent-modeli DEGILDIR — yanlis siniflandirabilir, bu acikca soylenir.
"""
from __future__ import annotations

_IMAGE_NOUNS = ("gorsel", "görsel", "resim", "image")
_MAKE_VERBS = ("olustur", "oluştur", "uret", "üret", "generate", "ciz", "çiz")
_CODE_NOUNS = ("kod", "kodu", "proje", "projeyi", "test", "testleri", "script")
_RUN_VERBS = ("calistir", "çalıştır")


def classify_intent(text: str) -> dict:
    """Basit anahtar-kelime siniflandirici (kelimelerin AYRI AYRI gectigine bakar, katı bir
    ifade kalibina DEGIL) — gercek bir NLU/intent-modeli DEGILDIR, yanlis siniflandirabilir.
    Donus: {"intent": ..., "note": str|None}. note doluysa, bu niyet icin SARI'da HENUZ gercek
    bir ozel motor YOK demektir (durustce belirtilir, sahte bir "yapiliyor" verilmez)."""
    t = (text or "").strip().lower()
    if any(n in t for n in _IMAGE_NOUNS) and any(v in t for v in _MAKE_VERBS):
        # Build -59: GORSEL URETIM artik SAGLAYICI YONLENDIRMELI calisir (Gemini + ucretsiz yedek)
        # — bu intent ARTIK "HENUZ YOK" DEGIL, cagiran taraf (main.py) media_out.make_image'i
        # GERCEKTEN cagirir.
        return {"intent": "gorsel", "note": None}
    if any(n in t for n in _CODE_NOUNS) and any(v in t for v in _RUN_VERBS):
        return {"intent": "kod_calistir", "note": "AI'nin uretecegi kodu izole bir klasorde otomatik "
                                                     "calistirip test etme ozelligi bu EROAI surumunde "
                                                     "HENUZ YOK (ayri bir build'de planlaniyor); kod "
                                                     "metin olarak uretilebilir ama OTOMATIK CALISTIRILMAZ."}
    return {"intent": "sohbet", "note": None}


def decide_fallback_chain() -> list[tuple[str, bool]]:
    """Build -75: kullanici istegiyle ARTIK otomatik bir yedek saglayici YOK — ana beyin TEK
    basina Gemini'dir. Bos liste doner (fonksiyon geriye-donuk uyumluluk icin birakildi).
    Donus: [(saglayici_adi, kullanilabilir_mi), ...] — her zaman bos."""
    return []


def route_text(text: str, *, live_connected: bool) -> dict:
    """'otomatik' moddaki bir METIN komutu icin karar verir. Donus:
    {"intent": str, "intent_note": str|None, "provider": "gemini_live"|None, "reason": str}
    provider=None ise Gemini Live henuz bagli degil demektir (cagiran taraf dogru/durust
    hatayi verir) — Build -75'ten itibaren baska bir saglayiciya OTOMATIK KAYMA yok.
    Bu fonksiyon HICBIR saglayiciyi kendisi CAGIRMAZ (yan etkisi yok) — sadece KARAR verir,
    cagiran main.py gercek istegi yapar."""
    intent = classify_intent(text)
    if live_connected:
        return {**intent, "provider": "gemini_live", "reason": "Gemini Live oturumu bagli (tam ozellikli: ses + bilgisayar kontrolu)."}
    return {**intent, "provider": None,
            "reason": "Gemini Live su an bagli degil; ana beyin TEK basina Gemini oldugu icin "
                      "baska bir saglayiciya otomatik gecilmiyor, baglanti kurulana kadar bekleniyor."}
