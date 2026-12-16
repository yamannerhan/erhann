"""Ayarlar: API anahtarları .env dosyasından bir kez okunur, bellekte tutulur.

Dosya yazımı atomiktir (geçici dosya + değiştir) ve kilitlidir; böylece aynı anda
çalışan aramalar dosyayı yarım okuyup "anahtar eksik" sanmaz.
"""
import os
import threading
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = APP_DIR / ".env"
_eski_data_dir = Path.home() / ".sari_search"
_varsayilan_data_dir = Path.home() / ".eroai_search"
if not _varsayilan_data_dir.exists() and _eski_data_dir.exists():
    _varsayilan_data_dir = _eski_data_dir  # eski kurulumdan kalan onbellegi kaybetme
DATA_DIR = Path(os.environ.get("EROAI_SEARCH_DATA", os.environ.get("SARI_SEARCH_DATA", str(_varsayilan_data_dir))))
DATA_DIR.mkdir(parents=True, exist_ok=True)

KEYS = ["GEMINI_API_KEY", "GEMINI_MODEL", "TAVILY_API_KEY", "FIRECRAWL_API_KEY", "CACHE_SAAT"]
DEFAULTS = {"GEMINI_MODEL": "gemini-flash-latest", "CACHE_SAAT": "6"}

_lock = threading.RLock()
_values: dict | None = None


def load_env(path: Path = ENV_PATH) -> dict:
    vals = {}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return vals
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip('"').strip("'").strip()
    return vals


def _cache() -> dict:
    global _values
    with _lock:
        if _values is None:
            _values = load_env()
        return _values


_EROAI_KEY_MAP = {  # EROAI'nin KENDI kayitli anahtarlari (app_config/api_keys.json) — ayri .env girisi istenmesin
    "GEMINI_API_KEY": "gemini_api_key",
    "TAVILY_API_KEY": "tavily_api_key",
    "FIRECRAWL_API_KEY": "firecrawl_api_key",
}


def _eroai_key(key: str) -> str:
    """EROAI'nin kendi Ayarlar'ina girilmis anahtarlardan oku (varsa). Bu modulun kendi .env'i
    ARTIK YALNIZCA GEMINI_MODEL/CACHE_SAAT gibi anahtar-olmayan degerler icin kullanilir."""
    eroai_name = _EROAI_KEY_MAP.get(key)
    if not eroai_name:
        return ""
    try:
        from app_config import get_app_config_value

        return str(get_app_config_value(eroai_name, "") or "").strip()
    except Exception:
        return ""


def get(key: str) -> str:
    """EROAI icine entegre edildiginde: once EROAI'nin KENDI Ayarlar'ina girilmis anahtar (ayri
    girmeye gerek yok). Bulunamazsa bu paketin kendi .env'i, sonra ortam degiskeni, sonra varsayilan."""
    v = _eroai_key(key)
    if v:
        return v
    v = _cache().get(key, "")
    if not v:
        v = os.environ.get(key, "")
    if not v and key == "GEMINI_API_KEY":
        v = os.environ.get("GOOGLE_API_KEY", "")
    return (v or DEFAULTS.get(key, "")).strip()


def save_env(values: dict, path: Path = ENV_PATH):
    global _values
    with _lock:
        cur = load_env(path) if path.exists() else {}
        cur.update(_cache())
        for k, v in values.items():
            if v is None:
                continue
            cur[k] = str(v).strip()
        lines = ["# EROAI Smart Search ayarları"] + [f"{k}={cur[k]}" for k in cur]
        tmp = path.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        _values = cur


def reload():
    global _values
    with _lock:
        _values = None
    return _cache()
