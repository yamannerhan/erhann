"""
GitHub eklenti (acik kaynak yazilim) kesfi: arama, indirme, "Uygulamalar"
panelinde listeleme ve (onayla) calistirma.

Guvenlik ilkesi (projedeki genel kuralla ayni): internetten gelen kod
SESSIZCE derlenip calistirilmaz. Her kurulum ve her calistirma
safety.gate(CONFIRM) ile kullaniciya sorulur; "indirilen"/"calistirilabilir"
kelimeleri ALWAYS_ASK_WORDS listesinde oldugu icin "Tam Yetki" acik olsa
bile bu adim HER ZAMAN sorulur (indirilen .exe'lerle ayni kural).
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

IS_WIN = sys.platform == "win32"


def _ext_root() -> Path:
    from app_paths import data_path

    return data_path("eklentiler", ".keep").parent


def _registry_path() -> Path:
    return _ext_root() / "eklentiler.json"


def _load_registry() -> dict:
    p = _registry_path()
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_registry(reg: dict) -> None:
    _registry_path().write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", (name or "eklenti").strip().lower()).strip("-")
    return s or "eklenti"


# ── Arama ────────────────────────────────────────────────────────────────
def search(query: str, limit: int = 8) -> str:
    """GitHub'da genel arama (herkese acik GitHub API, anahtar gerekmez)."""
    import requests

    q = (query or "").strip()
    if not q:
        return "Hata: ne aranacagini soylemedin."
    try:
        r = requests.get(
            "https://api.github.com/search/repositories",
            params={"q": q, "sort": "stars", "order": "desc", "per_page": max(1, min(int(limit or 8), 10))},
            headers={"Accept": "application/vnd.github+json"},
            timeout=20,
        )
    except Exception as e:
        return f"GitHub'a ulasilamadi: {e}"
    if r.status_code == 403:
        return "GitHub arama limiti doldu (anonim kota), birkac dakika sonra tekrar dene."
    if r.status_code != 200:
        return f"GitHub arama hatasi ({r.status_code})."
    items = (r.json() or {}).get("items") or []
    if not items:
        return f"'{q}' icin acik kaynak sonuc bulunamadi."
    lines = [f"'{q}' icin bulunan acik kaynak projeler (kurmak icin tam adini soyle, ornek '{items[0].get('full_name')} kur'):"]
    for it in items:
        lines.append(
            f"- {it.get('full_name')}  ★{it.get('stargazers_count', 0)}  [{it.get('language') or '?'}]  "
            f"— {(it.get('description') or '').strip()[:140]}"
        )
    return "\n".join(lines)


# ── Kurulum (indirme, calistirmadan) ────────────────────────────────────
def _repo_from_input(text: str) -> str:
    """'owner/repo' veya https://github.com/owner/repo(.git) -> 'owner/repo'."""
    t = (text or "").strip().rstrip("/")
    m = re.search(r"github\.com[:/]+([^/]+)/([^/]+?)(?:\.git)?$", t)
    if m:
        return f"{m.group(1)}/{m.group(2)}"
    if re.match(r"^[\w.-]+/[\w.-]+$", t):
        return t
    return ""


def _detect_run_hint(folder: Path) -> str:
    if (folder / "requirements.txt").is_file() and (folder / "main.py").is_file():
        return "python main.py (once: pip install -r requirements.txt)"
    for cand in ("main.py", "run.py", "app.py"):
        if (folder / cand).is_file():
            return f"python {cand}"
    if (folder / "package.json").is_file():
        return "npm install && npm start"
    exes = list(folder.rglob("*.exe"))
    if exes:
        return str(exes[0])
    return ""


def install(ctx, repo: str) -> str:
    from . import safety

    full_name = _repo_from_input(repo)
    if not full_name:
        return "Hata: gecerli bir GitHub deposu degil (ornek 'owner/repo' veya baglanti)."

    import requests

    try:
        meta = requests.get(f"https://api.github.com/repos/{full_name}", timeout=20,
                             headers={"Accept": "application/vnd.github+json"})
    except Exception as e:
        return f"GitHub'a ulasilamadi: {e}"
    if meta.status_code == 404:
        return f"'{full_name}' bulunamadi."
    if meta.status_code != 200:
        return f"GitHub hatasi ({meta.status_code})."
    info = meta.json()
    desc = (info.get("description") or "").strip()
    default_branch = info.get("default_branch") or "main"

    safety.gate(
        getattr(ctx, "task_id", None), "github_extension",
        {"kind": "kur", "repo": full_name},
        safety.Risk(safety.CONFIRM, "internetten indirilen calistirilabilir kod (GitHub acik kaynak eklenti)"),
        f"GitHub'dan acik kaynak bir proje indirilecek: {full_name}\n({desc[:200]})\n\n"
        "Sadece dosyalar indirilir, HENUZ calistirilmaz/derlenmez. Kodu incelemeden guvenilir oldugunu "
        "garanti edemem (herkese acik bir depo). 'Eklentiler' klasorune konulacak."
    )

    slug = _slug(full_name.split("/")[-1])
    dest = _ext_root() / slug
    try:
        data = requests.get(f"https://api.github.com/repos/{full_name}/zipball/{default_branch}", timeout=120).content
        z = zipfile.ZipFile(io.BytesIO(data))
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)
        names = z.namelist()
        root_prefix = names[0].split("/")[0] + "/" if names else ""
        for m in z.infolist():
            rel = m.filename[len(root_prefix):] if m.filename.startswith(root_prefix) else m.filename
            if not rel:
                continue
            target = (dest / rel).resolve()
            if dest.resolve() not in target.parents and target != dest.resolve():
                continue  # zip-slip engeli
            if m.is_dir() or m.filename.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(m))
    except Exception as e:
        return f"Indirme/acma hatasi: {e}"

    run_hint = _detect_run_hint(dest)
    deps = "requirements.txt" if (dest / "requirements.txt").is_file() else "package.json" if (dest / "package.json").is_file() else ""

    scan_note = ""
    exes = list(dest.rglob("*.exe")) + list(dest.rglob("*.dll"))
    if exes and IS_WIN:
        from . import download_tools

        scan_note = "\n" + download_tools.defender_scan(exes[0])

    entry = {
        "name": info.get("name") or slug,
        "full_name": full_name,
        "desc": desc,
        "path": str(dest),
        "url": info.get("html_url") or f"https://github.com/{full_name}",
        "run_hint": run_hint,
        "license": ((info.get("license") or {}) or {}).get("spdx_id") or "bilinmiyor",
        "dependencies": deps,
        "permissions": "yalnizca kendi klasoru (Eklentiler/" + slug + ") icinde dosya okuma/yazma",
        "version": info.get("pushed_at") or "",
        "installed_at": time.time(),
        "icon": (info.get("name") or slug)[:1].upper(),
    }
    reg = _load_registry()
    reg[slug] = entry
    _save_registry(reg)
    try:
        (dest / "manifest.json").write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

    run_part = (f" Calistirma yontemi tahmin edildi: {run_hint}. "
                f"Calistirmak icin '{reg[slug]['name']} eklentisini calistir' de (her calistirmada onay istenir)."
                if run_hint else " Otomatik bir calistirma yontemi bulamadim; dosyalara Eklentiler klasorunden bakabilirsin.")
    return (f"'{info.get('name') or slug}' indirildi ve Uygulamalar panelinde gorunecek.{run_part}{scan_note}")


# ── Liste ────────────────────────────────────────────────────────────────
def list_installed() -> list[dict]:
    reg = _load_registry()
    out = []
    for slug, e in reg.items():
        out.append({"slug": slug, "name": e.get("name", slug), "desc": e.get("desc", ""),
                     "icon": e.get("icon", "E"), "runnable": bool(e.get("run_hint")), "url": e.get("url", "")})
    return sorted(out, key=lambda x: x["name"].lower())


def list_text() -> str:
    items = list_installed()
    if not items:
        return "Kurulu eklenti yok. 'github'dan [konu] icin eklenti bul' diyerek arayabilirsin."
    return "Kurulu eklentiler:\n" + "\n".join(f"- {i['name']}" + ("" if i["runnable"] else " (calistirilamiyor)") for i in items)


# ── Calistirma (her seferinde onay) ─────────────────────────────────────
def run_extension(ctx, name: str) -> str:
    from . import safety

    reg = _load_registry()
    target_slug, target = "", None
    low = (name or "").strip().lower()
    for slug, e in reg.items():
        if low in (slug, str(e.get("name", "")).lower()):
            target_slug, target = slug, e
            break
    if target is None:
        for slug, e in reg.items():
            if low and low in str(e.get("name", "")).lower():
                target_slug, target = slug, e
                break
    if target is None:
        return f"'{name}' adinda kurulu bir eklenti bulamadim. Kurulu olanlar icin 'eklentileri listele' de."

    hint = target.get("run_hint", "")
    path = Path(target.get("path", ""))
    if not hint or not path.exists():
        return f"'{target.get('name')}' icin otomatik calistirma yontemi yok."

    safety.gate(
        getattr(ctx, "task_id", None), "github_extension",
        {"kind": "calistir", "name": target.get("name")},
        safety.Risk(safety.CONFIRM, "internetten indirilen calistirilabilir kod (GitHub acik kaynak eklenti)"),
        f"'{target.get('name')}' eklentisi calistirilacak ({hint}). Bu, GitHub'dan indirilmis uclu-taraf kod; "
        "calismasini garanti edemem. Devam edilsin mi?"
    )

    try:
        if hint.startswith("python"):
            req = path / "requirements.txt"
            if req.is_file():
                subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "-r", str(req)],
                                cwd=str(path), timeout=300, capture_output=True)
            script = hint.split("(")[0].replace("python", "", 1).strip() or "main.py"
            subprocess.Popen([sys.executable, script], cwd=str(path),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0)
        elif hint.startswith("npm"):
            subprocess.run(["npm", "install"], cwd=str(path), timeout=300, capture_output=True, shell=IS_WIN)
            subprocess.Popen(["npm", "start"], cwd=str(path), shell=IS_WIN)
        elif hint.lower().endswith(".exe"):
            subprocess.Popen([hint], cwd=str(path))
        else:
            return f"Bilinmeyen calistirma yontemi: {hint}"
    except Exception as e:
        return f"Calistirma hatasi: {e}"
    return f"'{target.get('name')}' baslatildi."


def remove(ctx, name: str) -> str:
    from . import safety

    reg = _load_registry()
    low = (name or "").strip().lower()
    slug = next((s for s, e in reg.items() if low in (s, str(e.get("name", "")).lower())), "")
    if not slug:
        return f"'{name}' adinda kurulu bir eklenti bulamadim."
    e = reg[slug]
    safety.gate(getattr(ctx, "task_id", None), "github_extension", {"kind": "kaldir", "name": e.get("name")},
                safety.Risk(safety.CONFIRM, "silme"),
                f"'{e.get('name')}' eklentisi ve dosyalari silinecek. Onayliyor musun?")
    shutil.rmtree(e.get("path", ""), ignore_errors=True)
    del reg[slug]
    _save_registry(reg)
    return f"'{e.get('name')}' kaldirildi."


def run(ctx, kind: str, a: dict) -> str:
    kind = (kind or "ara").strip().lower()
    if kind in ("ara", "search", "bul"):
        return search(str(a.get("query", "")), int(a.get("limit") or 8))
    if kind in ("kur", "install", "yukle"):
        return install(ctx, str(a.get("repo", "")))
    if kind in ("liste", "list"):
        return list_text()
    if kind in ("calistir", "run"):
        return run_extension(ctx, str(a.get("name", "")))
    if kind in ("kaldir", "remove", "sil"):
        return remove(ctx, str(a.get("name", "")))
    return "Hata: kind = ara|kur|liste|calistir|kaldir olmali."
