"""Build -55 (Build -73'te EROAI, ChatGPT 'ana beyin' yolu kaldirildi): AI SAGLAYICI YONLENDIRME
(Intelligent Task Router).

Kullanicinin "otomatik" modda yazdigi METIN komutu, hangi AI saglayicinin (Gemini/Ollama)
kullanilacagina GERCEKTEN karar verir. Bu, sadece Gemini Live (SESLI, tam ozellikli:
bilgisayar kontrolu + arac cagrilari) HENUZ BAGLANMAMISSA/ULASILAMIYORSA devreye girer —
Gemini Live zaten bagliysa butun metin/ses oraya gider (o path DEGISMEDI, daha az yetenekli
bir yedege kaymasi icin teknik bir sebep yok).

DURUSTLUK SINIRI: Gemini Live surekli acik bir WebSocket oturumu oldugu icin, bir turun TAM
ORTASINDA basarisiz oldugunu senkron olarak yakalayip "otomatik" o an baska bir saglayiciya
GECEMEYIZ (boyle bir API yok) — bu modul SADECE oturum hic KURULAMAMISSA/henuz BAGLANMAMISSA
devreye girer. Boyle bir orta-turda-kayma OZELLIGI VAR gibi gosterilmez.

Saglayici secimi HER ZAMAN seffaftir: kullaniciya hangi saglayicinin cevap verdigi
(write_log'daki "(yerel/Ollama modu...)" etiketiyle) HER ZAMAN gosterilir — gizlenmez
(kullanicinin kendi tercihi, Build -55 ask).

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


def _gemini_available() -> bool:
    try:
        from app_config import has_gemini_api_key
        if has_gemini_api_key():
            return True
    except Exception:
        pass
    try:
        from . import env_loader
        return bool(env_loader.env_api_key())
    except Exception:
        return False


def _ollama_available() -> bool:
    try:
        from . import ollama_tools
        return bool(ollama_tools.installed() and ollama_tools.running() and ollama_tools.installed_models())
    except Exception:
        return False


def decide_fallback_chain() -> list[tuple[str, bool]]:
    """Gemini Live (sesli) HENUZ baglanmamisken/ulasilamazken, METIN sohbeti icin denenecek
    gercek SIRA: Ollama (hazirsa). Kullanilamazsa cagiran taraf (main.py) mevcut 'gecici yerel'
    yoluna (ollama_tools.quick_chat) duser.
    Donus: [(saglayici_adi, kullanilabilir_mi), ...] — SIRALI, TAHMIN degil gercek durum sorgusu."""
    chain = [("ollama", _ollama_available())]
    return chain


def route_text(text: str, *, live_connected: bool) -> dict:
    """'otomatik' moddaki bir METIN komutu icin karar verir. Donus:
    {"intent": str, "intent_note": str|None, "provider": "gemini_live"|"ollama"|None,
     "reason": str}
    provider=None ise hicbir saglayici kullanilamiyor demektir (cagiran taraf dogru hatayi verir).
    Bu fonksiyon HICBIR saglayiciyi kendisi CAGIRMAZ (yan etkisi yok) — sadece KARAR verir,
    cagiran main.py gercek istegi yapar."""
    intent = classify_intent(text)
    if live_connected:
        return {**intent, "provider": "gemini_live", "reason": "Gemini Live oturumu bagli (tam ozellikli: ses + bilgisayar kontrolu)."}
    for name, ok in decide_fallback_chain():
        if ok:
            return {**intent, "provider": name,
                     "reason": "Gemini Live su an bagli degil; Ollama (yerel) kullanilabilir oldugu icin metin oraya yonlendirildi "
                                "(bilgisayar kontrolu/ses bu modda YOK)."}
    return {**intent, "provider": None, "reason": "Gemini Live bagli degil ve Ollama kullanilabilir durumda degil."}
