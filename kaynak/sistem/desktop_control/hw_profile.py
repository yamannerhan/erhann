"""Bilgisayarin gucunu olc, buna gore yerel (Ollama) model onerisi ver. Zayif PC'de bulut (Gemini) kullanilir; hicbir sey zorla kurulmaz."""
from __future__ import annotations

import subprocess
import sys


def detect() -> dict:
    import psutil

    ram = round(psutil.virtual_memory().total / 2**30, 1)
    gpu, vram = "", 0.0
    if sys.platform == "win32":
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM | ConvertTo-Json -Compress"],
                                 capture_output=True, text=True, timeout=15, creationflags=0x08000000).stdout
            import json

            j = json.loads(out or "[]")
            for g in (j if isinstance(j, list) else [j]):
                v = float(g.get("AdapterRAM") or 0) / 2**30
                if v >= vram:
                    gpu, vram = str(g.get("Name", "")), round(v, 1)
        except Exception:  # noqa: BLE001
            pass
    return {"ram_gb": ram, "gpu": gpu, "vram_gb": vram, "cpu": psutil.cpu_count(logical=True)}


def recommend(hw: dict | None = None) -> dict:
    """Yerel modeller: bilgi (sohbet), kod, gorsel. AdapterRAM 4GB'ta sinirlanabilir; RAM esas alinir."""
    hw = hw or detect()
    ram, vram = hw["ram_gb"], hw["vram_gb"]
    if ram < 8:
        return {"seviye": "zayif", "ollama": False, "bilgi": None, "kod": None, "gorsel": "bulut",
                "not": "RAM 8 GB altı: yerel model kurulmaz, Gemini kullanılır."}
    if ram < 16:
        return {"seviye": "orta", "ollama": True, "bilgi": "llama3.2:3b", "kod": "qwen2.5-coder:3b", "gorsel": "bulut",
                "not": "Küçük yerel modeller; görsel üretimi bulutta."}
    if ram < 32 or vram < 6:
        return {"seviye": "iyi", "ollama": True, "bilgi": "llama3.1:8b", "kod": "qwen2.5-coder:7b", "gorsel": "bulut",
                "not": "8B modeller; yerel görsel için güçlü ekran kartı gerekir."}
    return {"seviye": "guclu", "ollama": True, "bilgi": "qwen2.5:14b", "kod": "qwen2.5-coder:14b", "gorsel": "yerel-opsiyonel",
            "not": "Güçlü bilgisayar: 14B modeller; yerel görsel üretimi denenebilir."}
