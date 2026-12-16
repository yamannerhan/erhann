"""
GitHub eklenti (acik kaynak yazilim) kesfi: arama, indirme, kurulum, devre
disi birakma/etkinlestirme, kaldirma+geri yukleme, "Uygulamalar" panelinde
listeleme ve (onayla) calistirma.

Guvenlik ilkesi (projedeki genel kuralla ayni): internetten gelen kod
SESSIZCE derlenip calistirilmaz. Her kurulum ve her calistirma
safety.gate(CONFIRM) ile kullaniciya sorulur; "indirilen"/"calistirilabilir"
kelimeleri ALWAYS_ASK_WORDS listesinde oldugu icin "Tam Yetki" acik olsa
bile bu adim HER ZAMAN sorulur (indirilen .exe'lerle ayni kural).

Guvenlik taramasi (_heuristic_scan) BEST-EFFORT bir desen eslestirmesidir;
gercek bir zararli-yazilim analizi DEGILDIR — Defender imza taramasina ek
olarak kullaniciya goruntuyu daha net vermek icindir, kesin bir garanti
sayilmamalidir (bu dogrudan kurulum onayi mesajinda da belirtilir).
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

_SUSPECT_PATTERNS = [
    (r"pynput\.keyboard|GetAsyncKeyState|SetWindowsHookEx", "klavye dinleme (keylogger benzeri) API'si"),
    (r"webhook|discord\.com/api/webhooks", "disari veri gonderen webhook baglantisi"),
    (r"base64\.b64decode\(.{0,40}\)\s*\)|exec\(\s*base64", "gizlenmis (base64 ile sarilmis) kod calistirma"),
    (r"\bos\.system\(.*curl.*\|\s*(bash|sh)\b", "internetten indirip dogrudan calistiran komut"),
    (r"shell=True.{0,80}(powershell|cmd\.exe)", "gizli kabuk komutu calistirma"),
    (r"\\AppData\\Roaming.{0,40}(Login Data|Cookies|Local State)", "tarayici sifre/cerez dosyalarina erisim"),
    (r"winreg\..*Run\b|CurrentVersion\\\\Run", "Windows baslangicina kendini ekleme"),
    (r"getpass\(|input\(.{0,30}(sifre|password|parola)", "kullanicidan gizlice sifre isteme"),
]


def _heuristic_scan(folder: Path) -> list[str]:
    """Kaynak dosyalarinda supheli desen ararsa bulgulari dondurur (metin, bos liste = temiz)."""
    hits: set[str] = set()
    try:
        for p in folder.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in (".py", ".js", ".ts", ".ps1", ".bat", ".cmd", ".vbs", ".sh"):
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for pat, why in _SUSPECT_PATTERNS:
                if re.search(pat, txt, re.I):
                    hits.add(why)
    except Exception:
        pass
    return sorted(hits)


def _ext_root() -> Path:
    from app_paths import data_path

    return data_path("eklentiler", ".keep").parent


def _backup_root() -> Path:
    from app_paths import data_path

    return data_path("eklentiler", "_yedekler", ".keep").parent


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


def _find_slug(reg: dict, name: str) -> str:
    low = (name or "").strip().lower()
    if not low:
        return ""
    for slug, e in reg.items():
        if low in (slug, str(e.get("name", "")).lower()):
            return slug
    for slug, e in reg.items():
        if low in str(e.get("name", "")).lower():
            return slug
    return ""


def _make_backup(slug: str, folder: Path) -> str:
    """Klasoru _yedekler/<slug>.zip'e yedekler (bir onceki yedegin uzerine yazar). Yolu dondurur."""
    if not folder.is_dir():
        return ""
    broot = _backup_root()
    bpath = broot / f"{slug}.zip"
    try:
        with zipfile.ZipFile(bpath, "w", zipfile.ZIP_DEFLATED) as z:
            for p in folder.rglob("*"):
                if p.is_file():
                    z.write(p, p.relative_to(folder))
        return str(bpath)
    except Exception:
        return ""


# ── Arama ────────────────────────────────────────────────────────────────
def search_items_ex(query: str, limit: int = 8) -> tuple[list[dict], str]:
    """search_items'in HATAYI DA AYIRT EDEN hali: (sonuclar, hata_mesaji). Hata bossa sonuc gercekten yok
    demektir; doluysa UI/ses katmani bunu SESSIZCE bos liste gibi gostermemeli, nedenini soylemeli."""
    import requests

    q = (query or "").strip()
    if not q:
        return [], "Ne aranacagini soylemedin."
    try:
        r = requests.get(
            "https://api.github.com/search/repositories",
            params={"q": q, "sort": "stars", "order": "desc", "per_page": max(1, min(int(limit or 8), 10))},
            headers={"Accept": "application/vnd.github+json"},
            timeout=20,
        )
    except Exception as e:  # noqa: BLE001
        return [], f"GitHub'a ulasilamadi (internet baglantisi yok veya engellendi): {type(e).__name__}: {e}"
    if r.status_code == 403:
        return [], "GitHub API istek siniri (rate-limit) doldu; birkac dakika sonra tekrar dene."
    if r.status_code != 200:
        return [], f"GitHub hatasi (kod {r.status_code})."
    out = []
    for it in (r.json() or {}).get("items") or []:
        owner = it.get("owner") or {}
        out.append({
            "full_name": it.get("full_name"), "stars": it.get("stargazers_count", 0),
            "language": it.get("language") or "?", "desc": (it.get("description") or "").strip()[:160],
            "url": it.get("html_url") or "", "avatar_url": owner.get("avatar_url") or "",
            "license": ((it.get("license") or {}) or {}).get("spdx_id") or "",
            "updated_at": it.get("pushed_at") or it.get("updated_at") or "",
        })
    if not out:
        return [], f"'{q}' icin acik kaynak sonuc bulunamadi."
    return out, ""


def search_items(query: str, limit: int = 8) -> list[dict]:
    """Geriye-uyumlu basit siniri: hatayi ayirt etmez, sadece listeyi dondurur (voice/metin ozeti icin)."""
    items, _err = search_items_ex(query, limit)
    return items


def search(query: str, limit: int = 8) -> str:
    """GitHub'da genel arama (herkese acik GitHub API, anahtar gerekmez)."""
    q = (query or "").strip()
    if not q:
        return "Hata: ne aranacagini soylemedin."
    items = search_items(q, limit)
    if not items:
        return f"'{q}' icin acik kaynak sonuc bulunamadi (veya GitHub arama kotasi doldu, birkac dk sonra dene)."
    lines = [f"'{q}' icin bulunan acik kaynak projeler (kurmak icin tam adini soyle, ornek '{items[0]['full_name']} kur'):"]
    for it in items:
        lines.append(f"- {it['full_name']}  ★{it['stars']}  [{it['language']}]  — {it['desc']}")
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


_INSTALL_TYPE_LABELS = {
    "adaptor_gerekli": "Adaptor gerekiyor (SARI, bulunan calistirma komutuyla ayri bir surec olarak baslatir)",
    "chrome_uzantisi": "Chrome uzantisi (SARI'ye degil Chrome'a kurulur; asistan icinden calistirilamaz)",
    "ayri_uygulama": "Ayri uygulama (kurulum dosyasi/derlenmis program; SARI icine gomulemez)",
    "uyumsuz": "Uyumsuz (calistirma yontemi tespit edilemedi)",
}


def _classify_install_type(dest: Path, run_hint: str) -> str:
    """DURUST siniflandirma: EROAI'nin eklentiler icin resmi bir arayuz/API'si YOK, bu yuzden hicbir repo
    'dogrudan entegre' SAYILMAZ — ya ayri bir surec olarak calistirilir (adaptor_gerekli) ya da hic calistirilamaz."""
    mf = dest / "manifest.json"
    if mf.is_file():
        try:
            d = json.loads(mf.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(d, dict) and "manifest_version" in d:
                return "chrome_uzantisi"
        except Exception:
            pass
    if run_hint:
        return "adaptor_gerekli"
    if list(dest.rglob("*.exe")) or list(dest.rglob("*.msi")):
        return "ayri_uygulama"
    return "uyumsuz"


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
    slug = _slug(full_name.split("/")[-1])
    dest = _ext_root() / slug
    updating = dest.is_dir()

    # SABIT SURUM TERCIHI: kontrolsuz "en guncel main dal" yerine, varsa son RESMI release etiketi kullanilir
    # (daha ongorulebilir/denetlenebilir). Release yoksa ana dala duser, bunu ACIKCA soyler.
    release_tag = ""
    try:
        rel = requests.get(f"https://api.github.com/repos/{full_name}/releases/latest", timeout=15,
                            headers={"Accept": "application/vnd.github+json"})
        if rel.status_code == 200:
            release_tag = (rel.json() or {}).get("tag_name") or ""
    except Exception:
        release_tag = ""
    ref = release_tag or default_branch
    surum_notu = (f"Sabit surum (release) kullanilacak: {release_tag}" if release_tag
                  else f"Bu depoda resmi bir 'release' yok; ana dalin ({default_branch}) GUNCEL durumu indirilecek (daha az ongorulebilir).")

    safety.gate(
        getattr(ctx, "task_id", None), "github_extension",
        {"kind": "kur", "repo": full_name},
        safety.Risk(safety.CONFIRM, "internetten indirilen calistirilabilir kod (GitHub acik kaynak eklenti)"),
        (f"GitHub'dan acik kaynak bir proje {'GUNCELLENECEK' if updating else 'indirilecek'}: {full_name}\n({desc[:200]})\n\n{surum_notu}\n\n"
         "Sadece dosyalar indirilir, HENUZ calistirilmaz/derlenmez. Kodu tam inceleyip guvenilir oldugunu "
         "GARANTI EDEMEM (herkese acik bir depo; otomatik taramam yalniz bariz supheli desenleri yakalayan "
         "basit bir on-kontroldur, kesin degildir). 'Eklentiler' klasorune konulacak."
         + (f"\n\nMevcut surumun yedegi alinacak (sorun cikarsa 'geri yukle' ile donulebilir)." if updating else ""))
    )

    if updating:
        _make_backup(slug, dest)

    try:
        data = requests.get(f"https://api.github.com/repos/{full_name}/zipball/{ref}", timeout=120).content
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
    warnings = _heuristic_scan(dest)
    install_type = _classify_install_type(dest, run_hint)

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
        "permissions": "yalnizca kendi klasoru (Eklentiler/" + slug + ") icinde dosya okuma/yazma" + (" + calistirilabilir dosya" if run_hint else ""),
        "version": info.get("pushed_at") or "",
        "release_tag": release_tag,
        "installed_at": time.time(),
        "icon": (info.get("name") or slug)[:1].upper(),
        "status": "enabled",
        "warnings": warnings,
        "install_type": install_type,
        "install_type_label": _INSTALL_TYPE_LABELS.get(install_type, install_type),
    }
    reg = _load_registry()
    reg[slug] = entry
    _save_registry(reg)
    try:
        # DIKKAT: "manifest.json" DEGIL — repo'nun kendi manifest.json'u olabilir (orn. gercek bir Chrome
        # uzantisiysa calismasi icin GEREKLIDIR), ustune yazmak onu bozar. Kendi kayit dosyamizi ayri adla tutariz.
        (dest / "_eroai_eklenti.json").write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

    warn_part = f"\n\nDIKKAT — on-taramada supheli desen(ler) bulundu: {', '.join(warnings)}. Kurulumu yine de kullaniciya sordum; calistirmadan once dosyalari incelemeni oneririm." if warnings else ""
    if install_type == "chrome_uzantisi":
        run_part = " BU BIR CHROME UZANTISI (manifest.json'u var) — SARI icinden calistirilamaz; asistan icine gomulmez, sadece dosyalari indirildi. Chrome'a kurmak icin Chrome'un kendi 'Uzantilari Yukle' (gelistirici modu) ekranini kullanman gerekir."
    elif install_type == "ayri_uygulama":
        run_part = " Bu AYRI BIR UYGULAMA (kurulum/derlenmis program) — SARI icine gomulemez, dosyalar Eklentiler klasorunde duruyor, elle kurman/calistirman gerekir."
    elif install_type == "uyumsuz":
        run_part = " UYUMSUZ: otomatik bir calistirma yontemi bulamadim (python/npm giris dosyasi veya .exe yok); dosyalara Eklentiler klasorunden bakabilirsin."
    else:
        run_part = (f" Calistirma yontemi tahmin edildi: {run_hint}. "
                    f"Calistirmak icin '{reg[slug]['name']} eklentisini calistir' de (her calistirmada onay istenir).")
    verb = "guncellendi" if updating else "indirildi"
    return f"'{info.get('name') or slug}' {verb} ve Uygulamalar panelinde gorunecek.{run_part}{scan_note}{warn_part}"


# ── Liste ────────────────────────────────────────────────────────────────
def list_installed(status: str = "") -> list[dict]:
    reg = _load_registry()
    out = []
    for slug, e in reg.items():
        st = e.get("status", "enabled")
        if status and st != status:
            continue
        if not status and st == "removed":
            continue
        itype = e.get("install_type", "")
        out.append({"slug": slug, "name": e.get("name", slug), "desc": e.get("desc", ""),
                     "icon": e.get("icon", "E"),
                     "runnable": bool(e.get("run_hint")) and st == "enabled" and itype not in ("chrome_uzantisi", "ayri_uygulama", "uyumsuz"),
                     "url": e.get("url", ""), "status": st, "license": e.get("license", ""),
                     "permissions": e.get("permissions", ""), "warnings": e.get("warnings") or [],
                     "install_type": itype, "install_type_label": e.get("install_type_label", ""),
                     "has_backup": (_backup_root() / f"{slug}.zip").is_file()})
    return sorted(out, key=lambda x: x["name"].lower())


def list_text(status: str = "") -> str:
    items = list_installed(status)
    if not items:
        return "Devre disi eklenti yok." if status == "disabled" else "Kurulu eklenti yok. 'github'dan [konu] icin eklenti bul' diyerek arayabilirsin."
    def _tag(i):
        if i["status"] == "disabled":
            return " (devre disi)"
        return "" if i["runnable"] else " (calistirilamiyor)"
    return "Eklentiler:\n" + "\n".join(f"- {i['name']}" + _tag(i) for i in items)


def check_updates() -> str:
    """Kurulu eklentilerin GitHub'daki guncel surumunu kayitli surumle karsilastirir."""
    import requests

    reg = _load_registry()
    lines = []
    for slug, e in reg.items():
        if e.get("status") == "removed":
            continue
        fn = e.get("full_name", "")
        if not fn:
            continue
        try:
            r = requests.get(f"https://api.github.com/repos/{fn}", timeout=15, headers={"Accept": "application/vnd.github+json"})
            if r.status_code != 200:
                continue
            live = (r.json() or {}).get("pushed_at") or ""
            if live and live != e.get("version", ""):
                lines.append(f"- {e.get('name')}: yeni surum var (guncellemek icin '{e.get('name')} eklentisini guncelle' de)")
        except Exception:
            continue
    return "\n".join(lines) if lines else "Tum eklentiler guncel."


# ── Calistirma (her seferinde onay) ─────────────────────────────────────
def run_extension(ctx, name: str) -> str:
    from . import safety

    reg = _load_registry()
    slug = _find_slug(reg, name)
    if not slug:
        return f"'{name}' adinda kurulu bir eklenti bulamadim. Kurulu olanlar icin 'eklentileri listele' de."
    target = reg[slug]
    if target.get("status") == "disabled":
        return f"'{target.get('name')}' devre disi. Once '{target.get('name')} eklentisini etkinlestir' de."
    if target.get("status") == "removed":
        return f"'{target.get('name')}' kaldirilmis. Geri yuklemek icin '{target.get('name')} eklentisini geri yukle' de."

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


def disable(ctx, name: str) -> str:
    reg = _load_registry()
    slug = _find_slug(reg, name)
    if not slug:
        return f"'{name}' adinda kurulu bir eklenti bulamadim."
    if reg[slug].get("status") == "removed":
        return f"'{reg[slug].get('name')}' zaten kaldirilmis."
    reg[slug]["status"] = "disabled"
    _save_registry(reg)
    return f"'{reg[slug].get('name')}' devre disi birakildi (dosyalari duruyor, calisma/baglanti durduruldu). Tekrar acmak icin 'etkinlestir' de."


def enable(ctx, name: str) -> str:
    reg = _load_registry()
    slug = _find_slug(reg, name)
    if not slug:
        return f"'{name}' adinda kurulu bir eklenti bulamadim."
    if reg[slug].get("status") == "removed":
        return f"'{reg[slug].get('name')}' kaldirilmis; 'geri yukle' demen gerekiyor."
    reg[slug]["status"] = "enabled"
    _save_registry(reg)
    return f"'{reg[slug].get('name')}' etkinlestirildi."


def remove(ctx, name: str) -> str:
    from . import safety

    reg = _load_registry()
    slug = _find_slug(reg, name)
    if not slug:
        return f"'{name}' adinda kurulu bir eklenti bulamadim."
    e = reg[slug]
    path = Path(e.get("path", ""))
    safety.gate(getattr(ctx, "task_id", None), "github_extension", {"kind": "kaldir", "name": e.get("name")},
                safety.Risk(safety.CONFIRM, "silme"),
                f"'{e.get('name')}' eklentisi kaldirilacak. Oncesinde yedegi alinir (geri yukleme icin saklanir); "
                "SADECE bu eklentinin kendi klasorundeki dosyalar silinir, baska hicbir eklenti/asistan dosyasina dokunulmaz. Onayliyor musun?")
    _make_backup(slug, path)
    shutil.rmtree(path, ignore_errors=True)
    e["status"] = "removed"
    e["removed_at"] = time.time()
    reg[slug] = e
    _save_registry(reg)
    return f"'{e.get('name')}' kaldirildi (dosyalari silindi). Yedegi saklandi; geri almak icin '{e.get('name')} eklentisini geri yukle' de."


def restore(ctx, name: str) -> str:
    reg = _load_registry()
    slug = _find_slug(reg, name)
    if not slug:
        return f"'{name}' adinda bir eklenti kaydi bulamadim (kaldirilmis olanlar da aranir)."
    e = reg[slug]
    bpath = _backup_root() / f"{slug}.zip"
    if not bpath.is_file():
        return f"'{e.get('name')}' icin yedek bulunamadi, geri yuklenemiyor."
    dest = Path(e.get("path") or str(_ext_root() / slug))
    try:
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(bpath) as z:
            z.extractall(dest)
    except Exception as ex:
        return f"Geri yukleme hatasi: {ex}"
    e["status"] = "enabled"
    e["path"] = str(dest)
    e.pop("removed_at", None)
    reg[slug] = e
    _save_registry(reg)
    return f"'{e.get('name')}' yedekten geri yuklendi ve etkinlestirildi."


def update_by_name(ctx, name: str) -> str:
    """Kurulu bir eklentiyi adiyla (repo belirtmeden) GitHub'daki guncel surumle degistirir."""
    reg = _load_registry()
    slug = _find_slug(reg, name)
    if not slug:
        return f"'{name}' adinda kurulu bir eklenti bulamadim."
    fn = reg[slug].get("full_name", "")
    if not fn:
        return f"'{name}' icin kaynak depo bilgisi kayitli degil."
    return install(ctx, fn)


def run(ctx, kind: str, a: dict) -> str:
    kind = (kind or "ara").strip().lower()
    if kind in ("ara", "search", "bul"):
        return search(str(a.get("query", "")), int(a.get("limit") or 8))
    if kind in ("kur", "install", "yukle"):
        return install(ctx, str(a.get("repo", "")))
    if kind in ("guncelle", "update"):
        return update_by_name(ctx, str(a.get("name") or a.get("repo") or ""))
    if kind in ("liste", "list"):
        return list_text()
    if kind in ("devredisiliste", "disabled_list"):
        return list_text("disabled")
    if kind in ("calistir", "run"):
        return run_extension(ctx, str(a.get("name", "")))
    if kind in ("kaldir", "remove", "sil"):
        return remove(ctx, str(a.get("name", "")))
    if kind in ("devredisi", "disable"):
        return disable(ctx, str(a.get("name", "")))
    if kind in ("etkinlestir", "enable"):
        return enable(ctx, str(a.get("name", "")))
    if kind in ("geri_yukle", "geriyukle", "restore"):
        return restore(ctx, str(a.get("name", "")))
    if kind in ("guncellemeler", "check_updates"):
        return check_updates()
    return "Hata: kind = ara|kur|liste|calistir|kaldir|devredisi|etkinlestir|geri_yukle|guncellemeler olmali."
