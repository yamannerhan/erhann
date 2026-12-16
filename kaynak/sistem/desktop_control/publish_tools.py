"""Proje teslimi: masaustune ZIP birakma ve GitHub'a yukleme."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from . import safety
from .context import ToolContext

IS_WIN = sys.platform == "win32"
SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", ".idea", ".vscode", "dist", "build",
             ".next", ".pytest_cache", "$Recycle.Bin"}
SKIP_FILES = {".env", ".env.local", "api_keys.json", "Thumbs.db", ".DS_Store"}
_SECRET_PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{35}"), "Google/Gemini API anahtari"),
    (re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}"), "GitHub token"),
    (re.compile(r"sk-[A-Za-z0-9]{32,}"), "API anahtari (sk-...)"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "ozel anahtar"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS erisim anahtari"),
]
_TEXT_EXT = {".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".env", ".txt", ".md", ".html", ".css", ".yml",
             ".yaml", ".toml", ".ini", ".cfg", ".java", ".kt", ".cs", ".cpp", ".c", ".h", ".go", ".rs",
             ".php", ".sql", ".sh", ".ps1", ".bat", ".xml", ".dart", ".swift"}


def desktop_dir() -> Path:
    """Gercek Masaustu klasoru (OneDrive'a tasinmis olabilir)."""
    if IS_WIN:
        try:
            out = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            p = Path(out.stdout.strip())
            if out.stdout.strip() and p.is_dir():
                return p
        except Exception:
            pass
    for cand in (Path.home() / "Desktop", Path.home() / "OneDrive" / "Desktop",
                 Path.home() / "OneDrive" / "Masaüstü", Path.home() / "Masaüstü"):
        if cand.is_dir():
            return cand
    d = Path.home() / "Desktop"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*]+', "_", (name or "").strip()).strip(" .")
    return name or "proje"


def scan_secrets(root: Path, limit: int = 2000) -> list[str]:
    """Gizli anahtar iceren dosyalari bulur (yayinlamadan once)."""
    found: list[str] = []
    n = 0
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for f in fn:
            n += 1
            if n > limit:
                return found
            p = Path(dp) / f
            if f in SKIP_FILES or p.suffix.lower() not in _TEXT_EXT:
                continue
            try:
                if p.stat().st_size > 1_000_000:
                    continue
                text = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for rx, label in _SECRET_PATTERNS:
                if rx.search(text):
                    found.append(f"{p.relative_to(root)} ({label})")
                    break
    return found


def deliver_to_desktop(ctx: ToolContext, source: str, name: str = "") -> str:
    """Proje klasorunu temizleyip ZIP yapar ve MASAUSTUNE birakir (hazir teslim)."""
    src = ctx.resolve(source)
    if not src.exists():
        return f"Kaynak yok: {src}"
    base = _safe_name(name or src.stem if src.is_file() else name or src.name)
    dest = desktop_dir() / f"{base}.zip"
    i = 2
    while dest.exists():                       # eski teslimin uzerine yazma
        dest = desktop_dir() / f"{base} ({i}).zip"
        i += 1
    count = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        if src.is_dir():
            for dp, dn, fn in os.walk(src):
                dn[:] = [d for d in dn if d not in SKIP_DIRS]
                for f in fn:
                    if f in SKIP_FILES or f.endswith((".pyc", ".part")):
                        continue
                    full = Path(dp) / f
                    z.write(full, Path(base) / full.relative_to(src))
                    count += 1
        else:
            z.write(src, src.name)
            count = 1
    ctx.mark_created(dest)
    return f"Masaustune birakildi: {dest} ({count} dosya, {dest.stat().st_size // 1024} KB)"


# ── GitHub ──────────────────────────────────────────────────────────────────
def _run(args: list[str], cwd: Path, timeout: int = 180) -> tuple[int, str]:
    p = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0)
    return p.returncode, (p.stdout + p.stderr).strip()


def github_status(ctx: ToolContext) -> str:
    notes = []
    if not shutil.which("git"):
        notes.append("git KURULU DEGIL (winget install Git.Git)")
    if not shutil.which("gh"):
        notes.append("GitHub CLI KURULU DEGIL (winget install GitHub.cli)")
    else:
        code, out = _run(["gh", "auth", "status"], ctx.workspace, 30)
        notes.append("GitHub girisi VAR" if code == 0 else
                     "GitHub girisi YOK — kullanici bir kez 'gh auth login' calistirmali (tarayicidan giris)")
    return "\n".join(notes) or "Hazir."


def github_publish(ctx: ToolContext, path: str, repo_name: str = "", private: bool = True,
                   description: str = "", remote_url: str = "") -> str:
    """Projeyi GitHub'a yukler. Varsayilan OZEL depo; genel depo ayrica uyarilir. Her zaman onay ister."""
    root = ctx.resolve(path)
    if not root.is_dir():
        return f"Klasor yok: {root}"
    if not shutil.which("git"):
        return "Hata: git kurulu degil. 'winget install Git.Git' (onay gerektirir) ile kurulabilir."
    name = _safe_name(repo_name or root.name).replace(" ", "-")

    secrets = scan_secrets(root)
    if secrets:
        return ("DURDURULDU: Gizli bilgi iceren dosyalar bulundu, GitHub'a yuklenmedi:\n- " + "\n- ".join(secrets[:10]) +
                "\nBu degerleri .env dosyasina tasi, kodda okut ve tekrar dene.")

    use_gh = not remote_url
    if use_gh:
        if not shutil.which("gh"):
            return ("Hata: GitHub CLI (gh) kurulu degil. 'winget install GitHub.cli' kur, sonra bir kez "
                    "'gh auth login' calistir. Ya da remote_url ver (git kimlik bilgin kayitliysa).")
        code, out = _run(["gh", "auth", "status"], root, 30)
        if code != 0:
            return "GitHub girisi yok: kullanici bir kez 'gh auth login' calistirip tarayicidan giris yapmali."

    vis = "OZEL (private)" if private else "GENEL (public) — herkes gorebilir"
    risk = safety.Risk(safety.CONFIRM, "kod internete yuklenecek" + ("" if private else " ve herkese acik olacak"))
    safety.gate(ctx.task_id, "github_publish", {"path": str(root), "repo": name, "private": private}, risk,
                f"GitHub'a yuklenecek:\nKlasor: {root}\nDepo: {name}\nGorunurluk: {vis}")

    log: list[str] = []
    gi = root / ".gitignore"
    if not gi.exists():
        gi.write_text(".env\n__pycache__/\nnode_modules/\n.venv/\nvenv/\n*.pyc\ndist/\nbuild/\n", encoding="utf-8")
    elif ".env" not in gi.read_text(encoding="utf-8", errors="ignore"):
        with open(gi, "a", encoding="utf-8") as f:
            f.write("\n.env\n")
    if not (root / ".git").exists():
        _run(["git", "init", "-b", "main"], root)
    if _run(["git", "config", "user.name"], root)[0] != 0 or not _run(["git", "config", "user.name"], root)[1]:
        _run(["git", "config", "user.name", "EROAI"], root)
        _run(["git", "config", "user.email", "sari@users.noreply.github.com"], root)
    _run(["git", "add", "-A"], root)
    code, out = _run(["git", "commit", "-m", "EROAI: proje yuklendi"], root)
    log.append(out.splitlines()[0] if out else "")
    if code != 0 and "nothing to commit" not in out.lower():
        return f"Hata: commit basarisiz:\n{out[-400:]}"

    if use_gh:
        flag = "--private" if private else "--public"
        args = ["gh", "repo", "create", name, flag, "--source", ".", "--remote", "origin", "--push"]
        if description:
            args += ["--description", description[:300]]
        code, out = _run(args, root, 240)
        if code != 0 and "already exists" in out.lower():
            code, out = _run(["git", "push", "-u", "origin", "HEAD"], root, 240)
    else:
        _run(["git", "remote", "remove", "origin"], root)
        _run(["git", "remote", "add", "origin", remote_url], root)
        code, out = _run(["git", "push", "-u", "origin", "HEAD"], root, 240)
    if code != 0:
        return f"Hata: GitHub'a yuklenemedi:\n{out[-500:]}"
    m = re.search(r"https://github\.com/\S+", out)
    return "GitHub'a yuklendi" + (f": {m.group(0)}" if m else f".\n{out[-200:]}")
