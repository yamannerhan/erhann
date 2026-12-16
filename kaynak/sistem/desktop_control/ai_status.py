"""AI PROVIDERS durumu: TEK ana beyin Gemini (Build -75: Ollama ana-beyin secimi kullanici
istegiyle kaldirildi) — sohbetten/sesli sorulabilir, ayri panel gerekmez."""
from __future__ import annotations

import time


def _classify_error(detail: str) -> str:
    """Hata metnindeki (SDK'nin dondurdugu) kelimelere bakarak kaba bir KATEGORI verir — kota/yetki/baglanti
    ayirt etmek icin. Gercek bir API-bazli kota sorgusu YOKTUR (Gemini bunu sunmuyor); bu sadece hata
    metninden TAHMIN, kesin rakam degildir — bunu kullaniciya net anlat, uydurma sayi verme."""
    t = (detail or "").lower()
    if any(k in t for k in ("429", "quota", "resource_exhausted", "rate limit")):
        return "KOTA/HIZ SINIRI"
    if any(k in t for k in ("401", "403", "permission", "unauthorized", "api key not valid", "invalid api key")):
        return "YETKILENDIRME (API anahtari)"
    if any(k in t for k in ("timeout", "timed out", "connection", "dns", "network", "unreachable")):
        return "BAGLANTI"
    if any(k in t for k in ("404", "not found", "model")):
        return "MODEL"
    return "BILINMEYEN"


def report() -> str:
    lines = ["— Gemini (ana) —"]
    try:
        from . import agent, env_loader
        from app_config import get_app_config_value
        from google import genai
        from google.genai import types as _t
        import gemini_models

        key = str(get_app_config_value("gemini_api_key", "") or "") or env_loader.env_api_key()
        if not key:
            lines.append("API anahtari girilmemis.")
        else:
            try:
                client = genai.Client(api_key=key, http_options=_t.HttpOptions(timeout=15_000))
            except Exception:
                client = genai.Client(api_key=key)
            try:
                models = gemini_models.list_usable(client, "agent")
                lines.append("Kullanilabilir modeller (ilk 5): " + ", ".join(models[:5] or ["(API'den liste gelmedi, '-latest' takma adlari kullanilacak)"]))
            except Exception as e:  # noqa: BLE001
                lines.append(f"Model listesi alinamadi: {type(e).__name__}: {e}")
        err = agent.LAST_GEMINI_ERROR
        if err.get("detail"):
            age = int(time.time() - err["ts"])
            lines.append(f"Son hata ({age} sn once) [{_classify_error(err['detail'])}]: {err['detail'][:200]}")
        else:
            lines.append("Son hata yok.")
    except Exception as e:  # noqa: BLE001
        lines.append(f"Durum alinamadi: {type(e).__name__}: {e}")

    lines.append("")
    lines.append("— Ollama (artik ana beyin DEGIL; kullanici istegiyle kaldirildi, sadece bilgi amacli) —")
    try:
        from . import ollama_tools
        lines.append(ollama_tools.status())
    except Exception as e:  # noqa: BLE001
        lines.append(f"Durum alinamadi: {type(e).__name__}: {e}")
    return "\n".join(lines)


def switch(mode: str) -> tuple[bool, str]:
    """Metin sohbetinin hangi saglayiciya gidecegini GERCEKTEN degistirir (kozmetik degil).
    Basarili olursa settings.ai_provider_mode'u gunceller ve dogrulanmis onay mesajini dondurur;
    basarisiz olursa ayari HIC degistirmez, onceki saglayici kullanilmaya devam eder.
    SES her zaman Gemini Live uzerinden gider; bu sadece METIN sohbetini yonlendirir.
    Build -75: kullanici istegiyle Ollama'ya GECIS artik KAPALI -- ana beyin TEK basina
    Gemini'dir (otomatik moddaki Ollama'ya otomatik yedek-kayma da kaldirildi, bkz. ai_router.py).
    Ollama modulu SILINMEDI (baska yerlerde/elle kullanilabilir olarak kalabilir), sadece
    "ana beyin" secimi olarak sunulmuyor."""
    from . import settings

    m = str(mode or "otomatik").strip().lower()
    if m not in ("otomatik", "gemini", "ollama", "yerel"):
        return False, "Gecersiz mod. (otomatik / gemini)"

    if m in ("ollama", "yerel"):
        return False, ("Ollama'ya gecis artik desteklenmiyor; kullanici istegiyle ana beyin TEK "
                        "basina Gemini oldu. Onceki saglayici (Gemini) kullanilmaya devam ediyor.")

    if m == "gemini":
        try:
            from app_config import has_gemini_api_key
            ok = has_gemini_api_key()
        except Exception:
            ok = False
        if not ok:
            try:
                from . import env_loader
                ok = bool(env_loader.env_api_key())
            except Exception:
                ok = False
        if not ok:
            return False, ("Gecis yapilamadi; Gemini API anahtari kayitli degil (Ayarlar > API Anahtari). "
                           "Onceki saglayici kullanilmaya devam ediyor.")
        settings.set_value("ai_provider_mode", "gemini")
        return True, "Gemini gecisi yapildi."

    settings.set_value("ai_provider_mode", "otomatik")
    return True, "Otomatik moda gecildi (ana beyin TEK basina Gemini)."
