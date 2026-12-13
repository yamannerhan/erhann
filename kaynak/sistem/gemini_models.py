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
    env_model = os.environ.get("SARI_AGENT_MODEL", "").strip() or os.environ.get("ERHAN_AGENT_MODEL", "").strip()
    if kind == "agent" and env_model:
        ranked = [env_model] + [m for m in ranked if m != env_model]
    with _lock:
        _cache[key] = (now, ranked)
    return list(ranked)


def is_model_missing(exc: Exception) -> bool:
    """404 / emekli / desteklenmeyen model hatasi mi? (Bu durumda siradaki model denenir.)"""
    msg = str(exc).lower()
    code = getattr(exc, "code", None)
    return (code == 404 or "not_found" in msg or "no longer available" in msg
            or "is not found" in msg or "not supported for generatecontent" in msg
            or "permission_denied" in msg and "model" in msg)


def find_live_model(client, current: str = "") -> str:
    """Sesli (Live) oturum icin erisilebilen native-audio modelini bulur (model emekli olduysa)."""
    try:
        cands = []
        for m in client.models.list():
            name = str(m.name)
            actions = getattr(m, "supported_actions", None) or []
            if "native-audio" in name and ("bidiGenerateContent" in actions or not actions):
                cands.append(name)
        cands.sort(key=lambda n: (0 if n.endswith("-latest") else 1, "preview" in n, n))
        for c in cands:
            if c != current and f"models/{c.replace('models/', '')}" != current:
                return c if c.startswith("models/") else f"models/{c}"
    except Exception:
        pass
    return ""
