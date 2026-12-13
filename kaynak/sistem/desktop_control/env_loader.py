"""
Kucuk .env okuyucu (python-dotenv gerektirmez).

Aranan yerler (ilk bulunan kazanmaz; hepsi okunur, zaten tanimli ortam
degiskenleri EZILMEZ):
  1. <veri klasoru>/.env
  2. <proje klasoru>/.env
  3. <proje klasorunun ustu>/.env   (BASLAT.bat'in yanindaki .env)
"""

from __future__ import annotations

import os
from pathlib import Path

_loaded = False


def _candidates() -> list[Path]:
    paths: list[Path] = []
    try:
        from app_paths import data_dir, PROJECT_DIR

        paths.append(Path(data_dir()) / ".env")
        paths.append(Path(PROJECT_DIR) / ".env")
        paths.append(Path(PROJECT_DIR).parent / ".env")
    except Exception:
        paths.append(Path.cwd() / ".env")
    seen, out = set(), []
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def parse_env_text(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].rstrip()
        if key:
            values[key] = val
    return values


def load_env(force: bool = False) -> list[Path]:
    """Bulunan .env dosyalarini ortam degiskenlerine yukler. Okunan yollari dondurur."""
    global _loaded
    if _loaded and not force:
        return []
    _loaded = True
    read: list[Path] = []
    for path in _candidates():
        try:
            if not path.is_file():
                continue
            for key, val in parse_env_text(path.read_text(encoding="utf-8-sig")).items():
                if val and key not in os.environ:
                    os.environ[key] = val
            read.append(path)
        except Exception:
            continue
    return read


def env_api_key() -> str:
    load_env()
    return (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
