"""Araclarin paylastigi gorev baglami."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


def default_workspace() -> Path:
    """Ajanin yeni proje/dosyalari koydugu klasor (Belgelerim\\EROAI_Projeler)."""
    override = (os.environ.get("EROAI_WORKSPACE") or os.environ.get("SARI_WORKSPACE") or os.environ.get("ERHAN_WORKSPACE") or "").strip()
    if override:
        p = Path(override).expanduser()
    else:
        docs = Path.home() / "Documents"
        base = docs if docs.exists() else Path.home()
        p = base / "EROAI_Projeler"
        old = base / "SARI_Projeler"
        if not p.exists() and old.exists():
            p = old  # eski kurulumdan kalan projeleri kaybetme
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class ToolContext:
    task_id: int | None = None
    workspace: Path = field(default_factory=default_workspace)
    created: set[str] = field(default_factory=set)       # bu gorevde ajanin olusturdugu yollar
    approved: set[str] = field(default_factory=set)      # kullanicinin onayladigi yollar
    say: Callable[[str], None] = lambda text: None       # sesli/yazili bilgilendirme
    before_gui: Callable[[], None] = lambda: None        # ilk ekran islemi oncesi (arayuzu gizle)
    log: Callable[[str], None] = lambda text: None
    # Build -55: GOREV KARTI. Cok adimli bir arac (orn. Yazilim Magazasi kurulumu) her gercek
    # adimini bununla bildirir; duz log satiri DEGIL, sohbette kucuk ayri bir ilerleme kartidir.
    # state: "calisiyor" | "tamam" | "hata". Varsayilan no-op (ui yoksa veya eski bir ctx'te
    # sessizce yoksayilir) — hicbir arac bunu cagirmak ZORUNDA degil.
    # Build -65: istege bagli ucuncu parametre 'pct' (0-100) -- uzun suren islemler (surucu/
    # calisma-zamani kurulumu vb.) GERCEK yuzde ilerlemesi de bildirebilsin diye eklendi;
    # verilmezse (None) eski davranis aynen devam eder.
    step: Callable[[str, str, int | None], None] = lambda title, state="calisiyor", pct=None: None
    started_pids: list[int] = field(default_factory=list)
    # Gorsel analiz: (prompt, [jpeg bytes]) -> JSON/metin; manager Gemini baglayicisini buraya takar
    vision_ask: Callable[[str, list], str] | None = None
    ui: object | None = None          # arayuz (hava durumu/renk gibi aninda ayarlar icin)

    def resolve(self, path: str) -> Path:
        """Goreli yollari calisma klasorune gore cozer; ~ ve %ENV% acilir."""
        raw = os.path.expandvars(str(path or "").strip().strip('"'))
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = self.workspace / p
        return p.resolve()

    def mark_created(self, p: Path) -> None:
        self.created.add(str(p).lower())

    def is_created(self, p: Path) -> bool:
        s = str(p).lower()
        if s in self.created or s in self.approved:
            return True
        return any(s.startswith(c + os.sep) for c in self.created | self.approved)


class ToolResult:
    """Arac sonucu: metin + istege bagli goruntu (modele sonraki turda gonderilir)."""

    def __init__(self, text, image: bytes | None = None, mime: str = "image/jpeg"):
        self.text = text if isinstance(text, str) else str(text)
        self.image = image
        self.mime = mime

    def __str__(self) -> str:
        return self.text
