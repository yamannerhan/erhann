"""AI PROVIDERS durumu: Gemini (ana) + Ollama (yerel yedek) — sohbetten/sesli sorulabilir, ayri panel gerekmez."""
from __future__ import annotations

import time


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
            lines.append(f"Son hata ({age} sn once): {err['detail'][:200]}")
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
