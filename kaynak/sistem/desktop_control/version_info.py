"""SARI'nin KENDI surum/degisiklik gecmisini dogru sekilde bilmesi icin: OKU_BENI.txt'deki gercek
"Build -N" basliklariyla yazilmis degisiklik kayitlarini okur, ayristirir. Burada URETILEN hicbir
bilgi UYDURULMAZ: dogrudan projenin kendi changelog dosyasindan okunur, boylece SARI "son guncellemede
ne degisti" diye sorulunca GERCEK gecmisten cevap verir; henuz yapilmamis/tamamlanmamis bir ozelligi
calisiyormus gibi ANLATMAZ."""
from __future__ import annotations

import re
from pathlib import Path

_BUILD_RE = re.compile(r"^Build\s+(-?\d+)\s*$", re.MULTILINE)


def _oku_beni_path() -> Path | None:
    here = Path(__file__).resolve().parent.parent   # .../sistem
    for cand in (here / "OKU_BENI.txt", here.parent / "OKU_BENI.txt"):
        if cand.is_file():
            return cand
    return None


def _parse(text: str) -> list[dict]:
    """[{'build': '-46', 'lines': [...]}, ...] en yeniden en eskiye."""
    matches = list(_BUILD_RE.finditer(text))
    out: list[dict] = []
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip("\n")
        lines = [ln.strip("- ").strip() for ln in body.splitlines() if ln.strip().startswith("-")]
        out.append({"build": m.group(1), "lines": lines})
    out.reverse()   # dosyada eskiden yeniye yazilir; en yeni once gelsin
    return out


def history(limit: int = 5) -> list[dict]:
    """Son N build'in degisiklik kayitlari (en yeni once)."""
    p = _oku_beni_path()
    if not p:
        return []
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []
    return _parse(text)[: max(1, int(limit))]


def current_features_summary(limit_builds: int = 8) -> str:
    """Son surumlerin degisikliklerinden derlenen, SARI'nin su an NE YAPABILDIGINE dair ozet metin."""
    from version import STAMP

    h = history(limit_builds)
    if not h:
        return f"{STAMP}. Degisiklik kaydi (OKU_BENI.txt) bulunamadi."
    parts = [f"Guncel surum: {STAMP}.", "Son guncellemeler:"]
    for b in h:
        if not b["lines"]:
            continue
        parts.append(f"Build {b['build']}:")
        parts.extend(f"  - {ln}" for ln in b["lines"][:6])
    return "\n".join(parts)


def run(kind: str) -> str:
    """kind: ozet (mevcut ozellikler/surum) | son_guncelleme (en son build'in notlari) | tum_gecmis."""
    k = (kind or "ozet").strip().lower()
    if k in ("son_guncelleme", "son guncelleme", "ne_degisti", "ne degisti"):
        h = history(1)
        if not h or not h[0]["lines"]:
            return "Son guncellemenin kayitli degisiklik notu bulunamadi."
        b = h[0]
        return f"Build {b['build']} ile gelenler:\n" + "\n".join(f"- {ln}" for ln in b["lines"])
    if k in ("tum_gecmis", "tum gecmis", "gecmis"):
        h = history(12)
        if not h:
            return "Degisiklik gecmisi bulunamadi."
        out = []
        for b in h:
            out.append(f"Build {b['build']}:")
            out.extend(f"  - {ln}" for ln in b["lines"][:5])
        return "\n".join(out)
    return current_features_summary()
