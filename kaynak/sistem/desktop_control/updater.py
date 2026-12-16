"""GitHub'dan guncelleme: son surum (Releases) var mi bak, SARI_update.zip'i indir, SHA256 ile dogrula, uzerine kur, yeniden baslat.
Kullanici verisi (ayarlar, sifreler, profil, tarayici profili, .venv) HIC DOKUNULMAZ; degisen dosyalar _yedekler\\guncelleme_<eski surum> altina yedeklenir.
Kendiliginden kurmaz: yeni surum bulununca kullaniciya sorar (geri donmesi zor sistem degisikligi)."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import requests

ASSET = "EROAI_update.zip"
_ESKI_ASSET = "SARI_update.zip"  # eski surumlerin yayinladigi ad (yalniz geriye donuk aranirsa diye)
APP_DIR = Path(__file__).resolve().parent.parent          # .../sistem
ROOT = APP_DIR.parent
KEEP_DIRS = {".venv", "browser_profile", "ui_profile", "ui_custom", "_yedekler", "tts_cache", "__pycache__", ".git"}
KEEP_FILES = {"eroai_gizli.json", "eroai_profil.json", "eroai_zamanli.json", "eroai_anahtar.bin", "eroai_settings.json",
              "sari_gizli.json", "sari_profil.json", "sari_zamanli.json", "sari_anahtar.bin", "sari_settings.json",
              "erhan_desktop.db", "api_keys.json", ".env", "beyin_yerel.json"}
_state = {"latest": None, "checked": 0.0, "busy": False}


def parse_build(s: str):
    m = re.search(r"(\d{4})\.(\d{1,2})\.(\d{1,2})-(\d+)", s or "")
    return tuple(int(x) for x in m.groups()) if m else None


def current_build() -> str:
    from version import BUILD

    return BUILD


def _headers() -> dict:
    from . import secrets_store

    h = {"User-Agent": "EROAI-updater", "Accept": "application/vnd.github+json"}
    t = secrets_store.get("github_token")
    if t:
        h["Authorization"] = "Bearer " + t
    return h


def valid_repo(repo: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,40}/[A-Za-z0-9_.-]{1,100}", repo or ""))


def _check_release(repo: str) -> dict:
    """{ok, newer, tag, build, notes, asset_url, sha_url} veya {ok False, error}."""
    if not valid_repo(repo):
        return {"ok": False, "error": "GitHub deposu 'kullanici/depo' biçiminde girilmeli."}
    try:
        r = requests.get(f"https://api.github.com/repos/{repo}/releases/latest", timeout=15, headers=_headers())
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"GitHub'a ulaşılamadı ({type(e).__name__})."}
    if r.status_code == 404:
        return {"ok": False, "error": "Depoda yayınlanmış sürüm (Release) yok ya da depo özel (token gerekir)."}
    if r.status_code != 200:
        return {"ok": False, "error": f"GitHub {r.status_code} döndürdü."}
    j = r.json()
    tag = str(j.get("tag_name", ""))
    latest, cur = parse_build(tag) or parse_build(j.get("name", "")), parse_build(current_build())
    assets = {a.get("name"): a.get("url") for a in j.get("assets", [])}
    asset_name = ASSET if ASSET in assets else (_ESKI_ASSET if _ESKI_ASSET in assets else None)
    if not asset_name:
        return {"ok": False, "error": f"Sürümde {ASSET} dosyası yok."}
    out = {"ok": True, "tag": tag, "build": ".".join(map(str, latest[:3])) + f"-{latest[3]}" if latest else tag, "notes": str(j.get("body", ""))[:400],
           "newer": bool(latest and cur and latest > cur), "asset_url": assets[asset_name], "sha_url": assets.get(asset_name + ".sha256")}
    _state.update(latest=out, checked=time.time())
    return out


def _check_repo_files(repo: str) -> dict:
    """Depodaki update/latest.json + update/EROAI_update.zip (+ .sha256) dosyalari (Release gerektirmez)."""
    for br in ("main", "master"):
        base = f"https://raw.githubusercontent.com/{repo}/{br}/update/"
        try:
            r = requests.get(base + "latest.json", timeout=15, headers={"User-Agent": "EROAI-updater"})
        except Exception:  # noqa: BLE001
            return {"ok": False, "error": "GitHub'a ulaşılamadı."}
        if r.status_code != 200:
            continue
        try:
            j = r.json()
        except Exception:  # noqa: BLE001
            continue
        latest, cur = parse_build(str(j.get("build", ""))), parse_build(current_build())
        if not latest:
            continue
        return {"ok": True, "tag": str(j.get("build")), "build": ".".join(map(str, latest[:3])) + f"-{latest[3]}", "notes": str(j.get("notes", ""))[:400],
                "newer": bool(cur and latest > cur), "asset_url": base + ASSET, "sha_url": base + ASSET + ".sha256"}
    return {"ok": False, "error": "Depoda update/latest.json yok."}


def check(repo: str) -> dict:
    """Release ve depo dosyasindan en yeni surumu secer."""
    if not valid_repo(repo):
        return {"ok": False, "error": "GitHub deposu 'kullanici/depo' biçiminde girilmeli."}
    a, b = _check_release(repo), _check_repo_files(repo)
    ok = [x for x in (a, b) if x.get("ok")]
    if not ok:
        return a if a.get("error") else b
    best = max(ok, key=lambda x: parse_build(x["build"]) or (0, 0, 0, 0))
    _state.update(latest=best, checked=time.time())
    return best


def _download(url: str, dest: Path) -> None:
    h = _headers()
    h["Accept"] = "application/octet-stream"
    with requests.get(url, headers=h, stream=True, timeout=(15, 60), allow_redirects=True) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for c in r.iter_content(1 << 18):
                f.write(c)


def _safe_members(z: zipfile.ZipFile, dest: Path):
    base = dest.resolve()
    for m in z.infolist():
        tgt = (dest / m.filename).resolve()
        if base != tgt and base not in tgt.parents:
            raise ValueError("Güvensiz zip girdisi: " + m.filename)
        yield m


def apply(info: dict, log=lambda s: None) -> tuple[bool, str]:
    """info = check() sonucu. Dosyalari indirir, dogrular, uygular. Yeniden baslatmayi CAGIRAN yapar."""
    if _state["busy"]:
        return False, "Güncelleme zaten sürüyor."
    _state["busy"] = True
    work = Path(tempfile.mkdtemp(prefix="sari_upd_"))
    try:
        zp = work / ASSET
        log("Güncelleme indiriliyor...")
        _download(info["asset_url"], zp)
        if not info.get("sha_url"):
            return False, f"{ASSET}.sha256 dosyası yok; doğrulanamayan güncelleme kurulmaz."
        shp = work / "sha.txt"
        _download(info["sha_url"], shp)
        want = re.search(r"[0-9a-fA-F]{64}", shp.read_text(errors="ignore"))
        got = hashlib.sha256(zp.read_bytes()).hexdigest()
        if not want or want.group(0).lower() != got:
            return False, "SHA256 doğrulaması BAŞARISIZ; dosya bozuk ya da değiştirilmiş. Kurulmadı."
        ex = work / "x"
        with zipfile.ZipFile(zp) as z:
            list(_safe_members(z, ex))
            z.extractall(ex)
        if not (ex / "sistem" / "main.py").is_file() or not (ex / "sistem" / "version.py").is_file():
            return False, "Güncelleme paketi geçersiz (sistem/main.py yok)."
        old_req = (APP_DIR / "requirements.txt").read_bytes() if (APP_DIR / "requirements.txt").is_file() else b""
        bak = ROOT / "_yedekler" / f"guncelleme_{current_build()}"
        n = 0
        copied: list[Path] = []     # bu guncellemede UZERINE YAZILAN dosyalar (basarisizlikta geri alinir)
        try:
            for src in ex.rglob("*"):
                if not src.is_file():
                    continue
                rel = src.relative_to(ex)
                if rel.name in KEEP_FILES or any(p in KEEP_DIRS for p in rel.parts):
                    continue
                dst = ROOT / rel
                if dst.is_file():
                    (bak / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dst, bak / rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                copied.append(rel)
                n += 1
        except Exception as e:  # noqa: BLE001
            log("Guncelleme sirasinda hata; eski surume GERI ALINIYOR...")
            for rel in copied:
                bfile = bak / rel
                try:
                    if bfile.is_file():
                        shutil.copy2(bfile, ROOT / rel)
                except Exception:
                    pass
            return False, (f"Guncelleme basarisiz oldu ve {len(copied)} dosya eski surume GERI ALINDI "
                           f"({type(e).__name__}: {str(e)[:120]}).")
        new_req = (APP_DIR / "requirements.txt").read_bytes() if (APP_DIR / "requirements.txt").is_file() else b""
        extra = ""
        if new_req != old_req:
            log("Yeni paketler kuruluyor...")
            try:
                r = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(APP_DIR / "requirements.txt"), "--prefer-binary",
                                    "--disable-pip-version-check", "--no-input", "-q"], capture_output=True, text=True, timeout=600,
                                   creationflags=0x08000000 if sys.platform == "win32" else 0)
                extra = " Paketler güncellendi." if r.returncode == 0 else " (Bazı paketler kurulamadı; internet/pip kontrol edilmeli.)"
            except Exception:
                extra = " (Paket kurulumu çalışmadı.)"
        return True, f"{n} dosya güncellendi ({info.get('build')}).{extra} Eski dosyalar _yedekler\\guncelleme_{current_build()} içinde."
    except Exception as e:  # noqa: BLE001
        return False, f"Güncelleme başarısız: {type(e).__name__}: {str(e)[:120]}"
    finally:
        _state["busy"] = False
        shutil.rmtree(work, ignore_errors=True)


def update_status() -> dict:
    """Gorev Merkezi panelinde gostermek icin: guncelleme su an suruyor mu, en son bakilan surum ne."""
    latest = _state.get("latest") or {}
    return {"busy": bool(_state.get("busy")), "checked": _state.get("checked") or 0,
            "newer_available": bool(latest.get("newer")), "latest_build": latest.get("build") or ""}


def restart() -> None:
    """Yeni kodla yeniden baslat (3 sn sonra), mevcut sureci kapat."""
    py = sys.executable
    pyw = py.replace("python.exe", "pythonw.exe")
    if os.path.isfile(pyw):
        py = pyw
    main = str(APP_DIR / "main.py")
    if sys.platform == "win32":
        subprocess.Popen(f'cmd /c timeout /t 3 /nobreak >nul & start "" "{py}" "{main}"', cwd=str(APP_DIR), shell=True,
                         creationflags=0x08000000)
    else:
        subprocess.Popen([py, main], cwd=str(APP_DIR))
    threading.Timer(1.0, lambda: os._exit(0)).start()


def start_background(notify) -> None:
    """Acilista ve 30 dakikada bir yeni surum var mi bak; varsa notify(metin, surum, info) cagrilir.
    Bu fonksiyon KENDI BASINA KURMAZ — info (check() sonucu, apply() icin hazir) cagirana verilir;
    kurup kurmamaya (ve Tam Yetki acik oldugunda sormadan kurmaya) notify cagiran karar verir."""
    def loop():
        time.sleep(20)
        while True:
            try:
                from . import settings

                repo = str(settings.get("update_repo") or "").strip()
                if repo and settings.get("update_auto") is not False:
                    r = check(repo)
                    if r.get("ok") and r.get("newer"):
                        notify(f"Yeni EROAI sürümü var: {r['build']}.", r["build"], r)
            except Exception:
                pass
            time.sleep(30 * 60)
    threading.Thread(target=loop, daemon=True, name="sari-updater").start()
