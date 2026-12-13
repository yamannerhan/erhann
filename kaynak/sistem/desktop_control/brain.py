"""SARI'nin ortak beyni: TEKRARSIZ bilgi deposu.
- Ortak beyin: sistem/beyin/*.json (GitHub'daki ana kopya; guncellemeyle gelir, kullanici dosyalarini ezmez).
- Yerel beyin: config/beyin_yerel.json (SARI'nin sende ogrendikleri). Sifre/kisisel veri HICBIR zaman kaydedilmez ya da paylasilmaz.
Ayni bilgi iki kez eklenmez: ayni kimlik/cok benzer icerik varsa birlestirilir; celiski varsa 'celisti' doner (sessizce ezilmez)."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path

_LOCK = threading.RLock()
SHARED_DIR = Path(__file__).resolve().parent.parent / "beyin"
_SECRET = re.compile(r"(sifre|şifre|parola|password|passwd|token|api[_ -]?key|anahtar\s*[:=]|iban|kart\s*no|\b\d{16}\b|\b\d{11}\b)", re.I)
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", str(s).translate(_TR).lower()).strip()


def _toks(s: str) -> set[str]:
    return {w for w in _norm(s).split() if len(w) > 2}


def _local_file() -> Path:
    from app_paths import data_path

    return data_path("config", "beyin_yerel.json")


def _read(p: Path) -> list[dict]:
    try:
        v = json.loads(p.read_text(encoding="utf-8"))
        return v if isinstance(v, list) else []
    except Exception:  # noqa: BLE001
        return []


def _shared() -> list[dict]:
    out: list[dict] = []
    if SHARED_DIR.is_dir():
        for f in sorted(SHARED_DIR.glob("*.json")):
            for e in _read(f):
                e["kaynak"] = e.get("kaynak") or "ortak"
                out.append(e)
    return out


def _entry_id(konu: str) -> str:
    return hashlib.sha1(_norm(konu).encode()).hexdigest()[:12]


def _sim(a: str, b: str) -> float:
    ta, tb = _toks(a), _toks(b)
    return len(ta & tb) / max(1, len(ta | tb))


def is_secret(text: str) -> bool:
    return bool(_SECRET.search(text or ""))


def learn(konu: str, icerik: str, anahtar: list[str] | None = None, kaynak: str = "ogrenilen") -> tuple[str, str]:
    """-> (durum, aciklama). durum: yeni | birlesti | ayni | celisti | reddedildi."""
    konu, icerik = (konu or "").strip(), (icerik or "").strip()
    if not konu or not icerik:
        return "reddedildi", "Konu ve içerik gerekli."
    if is_secret(konu + " " + icerik):
        return "reddedildi", "Şifre/kişisel veri benzeri içerik beyne yazılmaz."
    with _LOCK:
        loc = _read(_local_file())
        allv = _shared() + loc
        eid = _entry_id(konu)
        for e in allv:
            same_id = e.get("id") == eid or _sim(e.get("konu", ""), konu) >= 0.8
            if not same_id:
                continue
            old = e.get("icerik", "")
            s = _sim(old, icerik)
            if _norm(old) == _norm(icerik) or s >= 0.9 or _norm(icerik) in _norm(old):
                return "ayni", f"Bu bilgi zaten var: {e.get('konu')}"
            if s >= 0.4 and e in loc:
                e["icerik"] = old.rstrip() + "\n" + icerik
                e["anahtar"] = sorted(set(e.get("anahtar", [])) | set(anahtar or []))
                e["guncelleme"] = int(time.time())
                _write(loc)
                return "birlesti", f"Mevcut bilgiye eklendi: {e.get('konu')}"
            return "celisti", f"'{e.get('konu')}' için kayıtlı bilgiyle çelişiyor/ayrışıyor; kullanıcıya sor, sessizce ezme."
        # konu farkli ama icerik neredeyse ayni olabilir
        for e in allv:
            if _sim(e.get("icerik", ""), icerik) >= 0.85:
                return "ayni", f"Aynı içerik başka konuda var: {e.get('konu')}"
        loc.append({"id": eid, "konu": konu, "anahtar": sorted(set(anahtar or [])), "icerik": icerik, "kaynak": kaynak, "eklendi": int(time.time())})
        _write(loc)
        return "yeni", "Beyne eklendi."


def _write(loc: list[dict]) -> None:
    p = _local_file()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(loc, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def recall(query: str, n: int = 3) -> list[dict]:
    q = _toks(query)
    if not q:
        return []
    scored = []
    with _LOCK:
        for e in _shared() + _read(_local_file()):
            keys = set()
            for k in e.get("anahtar", []):
                keys |= _toks(k)
            hay = _toks(e.get("konu", "")) | keys
            body = _toks(e.get("icerik", ""))
            s = 3 * len(q & hay) + len(q & body)
            if s:
                scored.append((s, e))
    scored.sort(key=lambda x: -x[0])
    return [e for _, e in scored[:n]]


def forget(konu: str) -> int:
    with _LOCK:
        loc = _read(_local_file())
        eid = _entry_id(konu)
        keep = [e for e in loc if e.get("id") != eid and _sim(e.get("konu", ""), konu) < 0.8]
        _write(keep)
        return len(loc) - len(keep)


def stats() -> dict:
    sh, lo = _shared(), _read(_local_file())
    return {"ortak": len(sh), "yerel": len(lo)}


def run(kind: str, a: dict) -> str:
    if kind == "recall":
        rs = recall(str(a.get("query", "")), int(a.get("n") or 3))
        return "\n\n".join(f"[{e['konu']}] {e['icerik']}" for e in rs) or "Beyinde bu konuda kayıt yok; araştırıp öğrenebilirsin (brain learn)."
    if kind == "learn":
        st, msg = learn(str(a.get("topic", "")), str(a.get("content", "")), [x.strip() for x in str(a.get("keywords", "")).split(",") if x.strip()])
        return f"{st}: {msg}"
    if kind == "forget":
        return f"{forget(str(a.get('topic', '')))} kayıt silindi."
    if kind == "stats":
        s = stats()
        return f"Beyin: {s['ortak']} ortak + {s['yerel']} yerel bilgi."
    return "kind = recall | learn | forget | stats"
