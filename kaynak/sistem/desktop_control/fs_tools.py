"""Dosya ve arsiv islemleri. Yikici islemler onay ister; silme Geri Donusum Kutusu'na gider."""

from __future__ import annotations

import fnmatch
import os
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

from . import safety
from .context import ToolContext

IS_WIN = sys.platform == "win32"
MAX_READ = 24000


def _backup(ctx: ToolContext, p: Path) -> str:
    """Uzerine yazilacak/degistirilecek dosyanin yedegini alir (geri alma icin)."""
    try:
        from app_paths import data_path

        root = data_path("backups", time.strftime("%Y%m%d"))
    except Exception:
        root = ctx.workspace / ".erhan_backups"
    try:
        root.mkdir(parents=True, exist_ok=True)
        dst = root / f"{time.strftime('%H%M%S')}_{p.name}"
        if p.is_file():
            shutil.copy2(p, dst)
            return str(dst)
    except Exception:
        pass
    return ""


def _check_write(ctx: ToolContext, tool: str, args: dict, p: Path, verb: str) -> None:
    exists = p.exists()
    risk = safety.classify_path_write(str(p), exists, ctx.is_created(p))
    safety.gate(ctx.task_id, tool, args, risk, f"{verb}: {p}")
    if risk.level == safety.CONFIRM:
        ctx.approved.add(str(p).lower())


def list_dir(ctx: ToolContext, path: str = ".", limit: int = 200) -> str:
    p = ctx.resolve(path)
    if not p.exists():
        return f"Yol yok: {p}"
    if p.is_file():
        return f"{p} (dosya, {p.stat().st_size} bayt)"
    rows = []
    for i, child in enumerate(sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower()))):
        if i >= limit:
            rows.append(f"... (+ daha fazla, limit {limit})")
            break
        try:
            if child.is_dir():
                rows.append(f"[KLASOR] {child.name}")
            else:
                rows.append(f"{child.name}  ({child.stat().st_size} bayt)")
        except OSError:
            rows.append(child.name)
    return f"{p}\n" + ("\n".join(rows) if rows else "(bos)")


def read_file(ctx: ToolContext, path: str, max_chars: int = MAX_READ, start_line: int = 0) -> str:
    p = ctx.resolve(path)
    if not p.is_file():
        return f"Dosya yok: {p}"
    data = p.read_bytes()
    if b"\x00" in data[:2048]:
        return f"Ikili dosya ({len(data)} bayt), metin olarak okunamaz."
    text = data.decode("utf-8", errors="replace")
    if start_line:
        text = "\n".join(text.splitlines()[int(start_line):])
    cut = max(500, min(int(max_chars or MAX_READ), MAX_READ))
    if len(text) > cut:
        return text[:cut] + f"\n... (kisaltildi, toplam {len(data)} bayt)"
    return text


def write_file(ctx: ToolContext, path: str, content: str, mode: str = "overwrite") -> str:
    """mode: overwrite | append | create (varsa hata)."""
    p = ctx.resolve(path)
    args = {"path": str(p), "mode": mode, "chars": len(content or "")}
    if mode == "create" and p.exists():
        return f"Hata: dosya zaten var: {p}"
    _check_write(ctx, "write_file", args, p, "Dosya yazilacak/uzerine yazilacak")
    p.parent.mkdir(parents=True, exist_ok=True)
    backup = ""
    if p.exists() and mode != "append":
        backup = _backup(ctx, p)
    existed = p.exists()
    with open(p, "a" if mode == "append" else "w", encoding="utf-8", newline="") as f:
        f.write(content or "")
    if not existed:
        ctx.mark_created(p)
    if not p.exists():
        return f"Hata: dosya yazilamadi: {p}"
    return f"Yazildi: {p} ({p.stat().st_size} bayt)" + (f" | yedek: {backup}" if backup else "")


def edit_file(ctx: ToolContext, path: str, old: str, new: str, replace_all: bool = False) -> str:
    """Dosyada tam eslesen metni degistirir (kod duzenleme icin)."""
    p = ctx.resolve(path)
    if not p.is_file():
        return f"Dosya yok: {p}"
    args = {"path": str(p), "old": (old or "")[:120]}
    _check_write(ctx, "edit_file", args, p, "Dosya duzenlenecek")
    text = p.read_text(encoding="utf-8", errors="replace")
    n = text.count(old)
    if not old:
        return "Hata: 'old' bos olamaz."
    if n == 0:
        return "Hata: 'old' metni dosyada bulunamadi (bosluk/girinti birebir ayni olmali)."
    if n > 1 and not replace_all:
        return f"Hata: 'old' metni {n} yerde geciyor; daha uzun bir parca ver veya replace_all=true kullan."
    backup = _backup(ctx, p)
    p.write_text(text.replace(old, new) if replace_all else text.replace(old, new, 1),
                 encoding="utf-8", newline="")
    return f"Duzenlendi: {p} ({n if replace_all else 1} degisiklik)" + (f" | yedek: {backup}" if backup else "")


def make_dir(ctx: ToolContext, path: str) -> str:
    p = ctx.resolve(path)
    p.mkdir(parents=True, exist_ok=True)
    ctx.mark_created(p)
    return f"Klasor hazir: {p}"


def copy_path(ctx: ToolContext, src: str, dst: str) -> str:
    s, d = ctx.resolve(src), ctx.resolve(dst)
    if not s.exists():
        return f"Kaynak yok: {s}"
    if d.is_dir():
        d = d / s.name
    _check_write(ctx, "copy_path", {"src": str(s), "dst": str(d)}, d, f"Kopyalanacak: {s} → {d}")
    d.parent.mkdir(parents=True, exist_ok=True)
    if s.is_dir():
        shutil.copytree(s, d, dirs_exist_ok=True)
    else:
        shutil.copy2(s, d)
    ctx.mark_created(d)
    return f"Kopyalandi: {s} → {d}" if d.exists() else f"Hata: kopyalanamadi: {d}"


def move_path(ctx: ToolContext, src: str, dst: str) -> str:
    """Tasima ve yeniden adlandirma."""
    s, d = ctx.resolve(src), ctx.resolve(dst)
    if not s.exists():
        return f"Kaynak yok: {s}"
    if d.is_dir():
        d = d / s.name
    # Kaynak da hedef de degisiyor: ikisi icin de risk degerlendir.
    _check_write(ctx, "move_path", {"src": str(s), "dst": str(d)}, d, f"Tasinacak/yeniden adlandirilacak: {s} → {d}")
    if not ctx.is_created(s):
        safety.gate(ctx.task_id, "move_path", {"src": str(s)},
                    safety.classify_path_write(str(s), True, False),
                    f"Kaynak tasinacak: {s}")
    d.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(s), str(d))
    ctx.mark_created(d)
    return f"Tasindi: {s} → {d}" if d.exists() else f"Hata: tasinamadi: {d}"


def _recycle(p: Path) -> str:
    """Windows'ta Geri Donusum Kutusu'na, degilse yerel cop klasorune tasir."""
    if IS_WIN:
        try:
            from win32com.shell import shell, shellcon

            flags = (shellcon.FOF_ALLOWUNDO | shellcon.FOF_NOCONFIRMATION
                     | shellcon.FOF_NOERRORUI | shellcon.FOF_SILENT)
            code, aborted = shell.SHFileOperation((0, shellcon.FO_DELETE, str(p) + "\0", None, flags, None, None))
            if code == 0 and not aborted and not p.exists():
                return "Geri Donusum Kutusu'na tasindi"
        except Exception:
            pass
    try:
        from app_paths import data_path

        trash = data_path("trash", time.strftime("%Y%m%d_%H%M%S"))
    except Exception:
        trash = p.parent / ".erhan_trash"
    trash.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), str(trash / p.name))
    return f"EROAI cop klasorune tasindi ({trash})"


def delete_path(ctx: ToolContext, path: str) -> str:
    """Silme HER ZAMAN onay ister (ajanin kendi olusturdugu dosyalar dahil degil)."""
    p = ctx.resolve(path)
    if not p.exists():
        return f"Yol yok: {p}"
    if p == ctx.workspace or p.parent == p:
        return "Hata: calisma klasorunun kendisi veya bir surucu koku silinemez."
    args = {"path": str(p)}
    detail = f"SILINECEK: {p}"
    if p.is_dir():
        try:
            count = sum(1 for _ in p.rglob("*"))
        except Exception:
            count = -1
        detail += f"\n(klasor, ~{count} oge icerir)"
    risk = (safety.classify_path_write(str(p), True, ctx.is_created(p))
            if ctx.is_created(p) else safety.Risk(safety.CONFIRM, "silme"))
    if risk.level != safety.CONFIRM:
        risk = safety.Risk(safety.CONFIRM, "silme")
    safety.gate(ctx.task_id, "delete_path", args, risk, detail)
    where = _recycle(p)
    return f"Silindi: {p} — {where}" if not p.exists() else f"Hata: silinemedi: {p}"


def find_files(ctx: ToolContext, root: str = ".", pattern: str = "*", limit: int = 100,
               contains: str = "") -> str:
    base = ctx.resolve(root)
    if not base.exists():
        return f"Yol yok: {base}"
    hits: list[str] = []
    skip = {"node_modules", ".git", "__pycache__", ".venv", "venv", "$Recycle.Bin"}
    deadline = time.time() + 20
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for fn in filenames:
            if fnmatch.fnmatch(fn.lower(), pattern.lower()):
                full = Path(dirpath) / fn
                if contains:
                    try:
                        if contains.lower() not in full.read_text(encoding="utf-8", errors="ignore").lower():
                            continue
                    except Exception:
                        continue
                hits.append(str(full))
                if len(hits) >= limit:
                    return "\n".join(hits) + f"\n... (limit {limit})"
        if time.time() > deadline:
            hits.append("... (sure siniri, arama kesildi)")
            break
    return "\n".join(hits) if hits else "Eslesme yok."


def zip_create(ctx: ToolContext, source: str, dest: str) -> str:
    s, d = ctx.resolve(source), ctx.resolve(dest)
    if not s.exists():
        return f"Kaynak yok: {s}"
    if d.suffix.lower() != ".zip":
        d = d.with_suffix(".zip")
    _check_write(ctx, "zip_create", {"source": str(s), "dest": str(d)}, d, f"ZIP olusturulacak: {d}")
    d.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(d, "w", zipfile.ZIP_DEFLATED) as z:
        if s.is_dir():
            for f in s.rglob("*"):
                if f.is_file() and f != d:
                    z.write(f, f.relative_to(s.parent))
        else:
            z.write(s, s.name)
    ctx.mark_created(d)
    return f"ZIP olusturuldu: {d} ({d.stat().st_size} bayt)"


def _safe_member(dest: Path, name: str) -> bool:
    target = (dest / name).resolve()
    return str(target).startswith(str(dest.resolve()))


def archive_extract(ctx: ToolContext, archive: str, dest: str = "") -> str:
    a = ctx.resolve(archive)
    if not a.is_file():
        return f"Arsiv yok: {a}"
    d = ctx.resolve(dest) if dest else a.with_suffix("")
    _check_write(ctx, "archive_extract", {"archive": str(a), "dest": str(d)}, d, f"Arsiv acilacak: {a} → {d}")
    d.mkdir(parents=True, exist_ok=True)
    low = a.name.lower()
    if low.endswith(".zip"):
        with zipfile.ZipFile(a) as z:
            for m in z.namelist():
                if not _safe_member(d, m):
                    return f"Guvenlik: arsiv disina yazmaya calisan oge engellendi ({m})."
            z.extractall(d)
    elif low.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        with tarfile.open(a) as t:
            for m in t.getnames():
                if not _safe_member(d, m):
                    return f"Guvenlik: arsiv disina yazmaya calisan oge engellendi ({m})."
            t.extractall(d)
    else:
        # RAR / 7z: sistemde 7-Zip veya UnRAR varsa onu kullan
        exe = (shutil.which("7z") or shutil.which("7za") or
               (r"C:\Program Files\7-Zip\7z.exe" if os.path.exists(r"C:\Program Files\7-Zip\7z.exe") else None))
        if exe:
            proc = subprocess.run([exe, "x", str(a), f"-o{d}", "-y"], capture_output=True, text=True, timeout=300)
        elif shutil.which("unrar"):
            proc = subprocess.run(["unrar", "x", "-y", str(a), str(d) + os.sep], capture_output=True, text=True, timeout=300)
        else:
            return ("Hata: RAR/7z icin 7-Zip gerekli. Kurmak icin 'winget install 7zip.7zip' "
                    "(onay gerektirir) calistirilabilir.")
        if proc.returncode != 0:
            return f"Hata: arsiv acilamadi: {(proc.stdout + proc.stderr)[-400:]}"
    ctx.mark_created(d)
    return f"Arsiv acildi: {d}"
