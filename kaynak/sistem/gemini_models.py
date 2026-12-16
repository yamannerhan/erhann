"""
Gemini model secici.

Google eski modelleri emekliye ayirdiginda ("404 NOT_FOUND ... is no longer
available") sabit model adlari kirilir. Bu modul, API anahtarinin GERCEKTEN
erisebildigi modelleri canli olarak listeler ve en uygununu siralar; boylece
model adi degisse bile uygulama kendini onarir.
"""

from __future__ import annotations

import os
import re
import threading
import time

# Liste alinamazsa kullanilacak "-latest" takma adlari (Google bunlari guncel tutar)
STATIC_FALLBACK = ("gemini-flash-latest", "gemini-pro-latest", "gemini-flash-lite-latest")

_EXCLUDE = ("tts", "image", "audio", "live", "embedding", "aqa", "imagen", "veo", "robotics",
            "computer-use", "gemma", "learnlm", "native", "dialog", "exp-", "banana", "lyria")

_cache: dict[str, tuple[float, list[str]]] = {}
_lock = threading.Lock()
TTL = 3600.0


def _version(name: str) -> float:
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(m.group(1)) if m else 0.0


def _rank_key(name: str):
    n = name.lower()
    tier = 2 if "lite" in n else (0 if "flash" in n else 1)       # flash < pro < lite
    alias = 0 if n.endswith("-latest") else 1
    preview = 1 if ("preview" in n or re.search(r"-\d{2}-\d{2,4}$", n)) else 0
    return (tier, alias, preview, -_version(n), n)


def rank_models(names: list[str], kind: str = "agent") -> list[str]:
    """kind='agent' → hizli flash once; kind='vision' → flash/lite once (ucuz+hizli)."""
    cleaned = []
    for raw in names:
        n = str(raw).replace("models/", "")
        low = n.lower()
        if not low.startswith("gemini-") or any(x in low for x in _EXCLUDE):
            continue
        cleaned.append(n)
    cleaned = sorted(set(cleaned), key=_rank_key)
    if kind == "vision":                       # lite/flash ucuzdur ve gorsel icin yeterli
        cleaned.sort(key=lambda n: (0 if "flash" in n.lower() else 1, _rank_key(n)))
    return cleaned


def list_usable(client, kind: str = "agent", force: bool = False) -> list[str]:
    """Anahtarin erisebildigi generateContent modelleri, en iyiden en aza."""
    key = f"{id(client)}:{kind}"
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and not force and now - hit[0] < TTL:
            return list(hit[1])
    try:
        names = []
        for m in client.models.list():
            actions = getattr(m, "supported_actions", None) or []
            if not actions or "generateContent" in actions:
                names.append(str(m.name))
        ranked = rank_models(names, kind)
    except Exception:
        ranked = []
    if not ranked:
        ranked = list(STATIC_FALLBACK)
    env_model = (os.environ.get("EROAI_AGENT_MODEL", "").strip() or os.environ.get("SARI_AGENT_MODEL", "").strip()
                 or os.environ.get("ERHAN_AGENT_MODEL", "").strip())
    if kind == "agent" and env_model:
        ranked = [env_model] + [m for m in ranked if m != env_model]
    with _lock:
        _cache[key] = (now, ranked)
    return list(ranked)


def is_model_missing(exc: Exception) -> bool:
    """404 / emekli / desteklenmeyen model hatasi mi? (Bu durumda siradaki model denenir.)
    Live API (WebSocket) hatalari HTTP 404 yerine 1007/1008 kapanis koduyla gelebilir; bu
    yuzden sadece HTTP kodu/duz '404' metnine degil, Google'in tipik model-bulunamadi
    ifadelerine (bidiGenerateContent/generateContent icin desteklenmiyor, kapali/izin verilmemis
    model vb.) de bakiyoruz."""
    msg = str(exc).lower()
    code = getattr(exc, "code", None)
    return (code == 404 or code == 1008 or "not_found" in msg or "no longer available" in msg
            or "is not found" in msg or "not supported for generatecontent" in msg
            or "not supported for bidigeneratecontent" in msg
            or ("1008" in msg and ("model" in msg or "allowlist" in msg or "access" in msg))
            or ("permission_denied" in msg and "model" in msg))


def is_billing_required(exc: Exception) -> bool:
    """Google'in projeye ozel 'bu Google Cloud projesi icin Gemini Live ucretsiz katman acik
    degil, faturalandirma gerekiyor' hatasi mi? Bu, model adiyla/seciliyle ILGILI DEGIL — proje
    seviyesinde bir kisitlama; baska bir Live modeli denemek bunu COZMEZ (hepsi ayni projeye
    bagli). is_model_missing()'den AYRI tutulur ki cagiran taraf bos yere model degistirip
    durmak yerine kullaniciya DOGRU/durust mesaji gosterebilsin (faturalandirmayi actirmasi ya
    da ucretsiz katimi destekleyen baska bir API anahtari/proje kullanmasi gerektigini)."""
    msg = str(exc).lower()
    return (("free tier" in msg and "not available" in msg)
            or ("set up billing" in msg)
            or ("please set up billing" in msg)
            or ("billing" in msg and "upgrade" in msg))


def find_live_model(client, current: str = "") -> str:
    """Sesli (Live) oturum icin erisilebilen bir modeli bulur (model emekli olduysa ya da hic
    hedef alinmadiysa). Google Live API'de model adlandirmasi zamanla degisiyor (ornegin
    eskiden hep 'native-audio' gecerken, sonraki nesillerde sadece '-live' gecebiliyor); bu
    yuzden sabit bir ad parcasina guvenmek yerine ANCAK gercekten bidiGenerateContent
    destekleyen modelleri API'den CANLI sorgulayip en iyisini seciyoruz."""
    try:
        cands = []
        for m in client.models.list():
            name = str(m.name)
            low = name.replace("models/", "").lower()
            if not low.startswith("gemini-"):
                continue
            if any(x in low for x in ("tts", "image", "embedding", "aqa", "imagen", "veo",
                                       "robotics", "computer-use", "gemma", "learnlm", "banana", "lyria")):
                continue
            actions = getattr(m, "supported_actions", None) or []
            is_live = "bidiGenerateContent" in actions or (
                not actions and ("native-audio" in low or "-live" in low or low.endswith("live") or "dialog" in low))
            if is_live:
                cands.append(name)

        def _k(n: str):
            nl = n.lower()
            audio_kind = 0 if "native-audio" in nl else (1 if ("-live" in nl or nl.endswith("live")) else 2)
            dated = 1 if re.search(r"-\d{2}-\d{4}$", nl) else 0
            preview = 1 if "preview" in nl else 0
            return (audio_kind, dated, preview, -_version(nl), nl)

        cands.sort(key=_k)
        for c in cands:
            cc = c if c.startswith("models/") else f"models/{c}"
            if cc != current and c != current:
                return cc
        # Tek aday varsa ve zaten 'current' ile ayniysa yine de onu dondur (en azindan
        # GERCEKTEN erisilebilir oldugu dogrulanmis olur; sonsuz 'bulunamadi' dongusunden iyidir).
        if cands:
            c = cands[0]
            return c if c.startswith("models/") else f"models/{c}"
    except Exception:
        pass
    return ""
