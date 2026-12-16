"""Kullanici profili: kimin bilgisayari oldugu (ad, soyad, yas ...). Yerel dosyada tutulur; EROAI hitap icin kullanir."""
from __future__ import annotations

import json

FIELDS = {"ad": "Ad", "soyad": "Soyad", "yas": "Yaş", "hitap": "Hitap", "sehir": "Şehir", "meslek": "Meslek", "not": "Not"}


def _file():
    from app_paths import data_path

    p = data_path("config", "eroai_profil.json")
    if not p.exists():
        eski = data_path("config", "sari_profil.json")
        if eski.exists():
            try:
                p.write_bytes(eski.read_bytes())  # eski kurulumdan kalan profili kaybetme
            except Exception:
                pass
    return p


def load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return {k: str(d[k]) for k in FIELDS if k in d and str(d[k]).strip()}
    except Exception:
        return {}


def save(data: dict) -> dict:
    cur = load()
    for k in FIELDS:
        if k in data:
            v = str(data[k] or "").strip()[:80]
            if v:
                cur[k] = v
            else:
                cur.pop(k, None)
    _file().write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
    try:
        from memory.memory_manager import update_memory

        full = " ".join(x for x in (cur.get("ad"), cur.get("soyad")) if x)
        if full:
            update_memory({"identity": {"name": {"value": full}}})
    except Exception:
        pass
    return cur


def complete() -> bool:
    return bool(load().get("ad"))


def summary() -> str:
    p = load()
    if not p:
        return "Profil bos; kullanicinin adini ogrenince 'profile' araciyla kaydet."
    full = " ".join(x for x in (p.get("ad"), p.get("soyad")) if x)
    parts = [f"Bilgisayarin sahibi: {full or '?'}"]
    if p.get("yas"):
        parts.append(f"yas {p['yas']}")
    for k in ("sehir", "meslek", "hitap", "not"):
        if p.get(k):
            parts.append(f"{FIELDS[k].lower()}: {p[k]}")
    return ", ".join(parts)
