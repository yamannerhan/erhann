"""AI PROVIDERS durumu: Gemini (ana) + Ollama (yerel yedek) — sohbetten/sesli sorulabilir, ayri panel gerekmez."""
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
    lines.append("— Ollama (yerel yedek, yalniz METIN/kod; ses/bilgisayar kontrolu yok) —")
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
    SES her zaman Gemini Live uzerinden gider; bu sadece METIN sohbetini yonlendirir."""
    from . import ollama_tools, settings

    m = str(mode or "otomatik").strip().lower()
    if m not in ("otomatik", "gemini", "ollama", "yerel", "chatgpt"):
        return False, "Gecersiz mod. (otomatik / gemini / ollama / chatgpt)"

    if m == "chatgpt":
        from . import chatgpt_oauth

        s = chatgpt_oauth.status()
        if not s["connected"] and not s["has_api_key"]:
            return False, ("Gecis yapilamadi; ChatGPT bagli degil (Ayarlar > Ana Beyin'den 'ChatGPT Hesabini Bagla' "
                           "veya bir API anahtari girmen gerekiyor). Onceki saglayici kullanilmaya devam ediyor.")
        settings.set_value("ai_provider_mode", "chatgpt")
        return True, ("ChatGPT gecisi yapildi (plan kullanimi)." if s["connected"] else
                      "ChatGPT gecisi yapildi (API anahtariyla, ucretli).")

    if m in ("ollama", "yerel"):
        if not ollama_tools.installed():
            return False, ("Gecis yapilamadi; Ollama bu bilgisayarda kurulu degil (once 'Ollama'yi kur' "
                           "diyebilirsin). Onceki saglayici kullanilmaya devam ediyor.")
        if not ollama_tools.running():
            return False, ("Gecis yapilamadi; Ollama kurulu ama su an calismiyor (servis baslatilmamis). "
                           "Onceki saglayici kullanilmaya devam ediyor.")
        models = ollama_tools.installed_models()
        if not models:
            return False, ("Gecis yapilamadi; Ollama'da kurulu bir model yok (kind=hazirla ile indirilebilir). "
                           "Onceki saglayici kullanilmaya devam ediyor.")
        try:
            from . import hw_profile
            rec = hw_profile.recommend().get("bilgi") or hw_profile.recommend().get("kod")
        except Exception:
            rec = None
        secilen = rec if (rec and (rec in models or any(x.split(":")[0] == rec.split(":")[0] for x in models))) else models[0]
        settings.set_value("ai_provider_mode", "ollama")
        return True, f"Ollama gecisi yapildi. Su anda {secilen} kullaniliyor."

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
    return True, "Otomatik moda gecildi (Gemini ana saglayici, Gemini'ye ulasilamazsa Ollama yedek olarak devreye girer)."
