"""EROAI tarayicisini guzel/hizli yapar: Chrome kurulumu, hazir eklentiler (reklam engelleme, YouTube HD), pencere kontrolu.

* Reklam engelleme: uBlock Origin Lite — RESMI GitHub surumunden (uBlockOrigin/uBOL-home) indirilir.
* YouTube HD + reklam atlama: EROAI'nin kendi eklentisi (browser_ext/sari_boost) — projeyle gelir, internetten indirilmez.
* Eklentiler EROAI'nin KENDI tarayici profilinde yuklenir; kullanicinin normal Chrome/Edge'ine dokunulmaz.
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

IS_WIN = sys.platform == "win32"
UBOL_API = "https://api.github.com/repos/uBlockOrigin/uBOL-home/releases/latest"


def _ext_root() -> Path:
    from app_paths import data_path

    return data_path("browser_ext", ".keep").parent


def bundled_boost() -> Path | None:
    from app_paths import resource_dir

    for base in (Path(resource_dir()), Path(__file__).resolve().parent.parent):
        p = base / "browser_ext" / "sari_boost"
        if (p / "manifest.json").is_file():
            return p
    return None


def ubol_dir() -> Path:
    return _ext_root() / "ubol"


def extension_paths() -> list[str]:
    out = []
    b = bundled_boost()
    if b:
        out.append(str(b))
    u = ubol_dir()
    if (u / "manifest.json").is_file():
        out.append(str(u))
    return out


def download_ubol(timeout: int = 40) -> str:
    """uBlock Origin Lite'i resmi GitHub surumunden indirip acar. Mesaj dondurur."""
    import requests

    try:
        rel = requests.get(UBOL_API, timeout=timeout, headers={"Accept": "application/vnd.github+json"}).json()
        asset = next((a for a in rel.get("assets", []) if a["name"].lower().endswith(".zip") and "chromium" in a["name"].lower()), None)
        if not asset:
            return "uBlock Origin Lite surumu bulunamadi (GitHub)."
        data = requests.get(asset["browser_download_url"], timeout=120).content
        z = zipfile.ZipFile(io.BytesIO(data))
        if not any(n.endswith("manifest.json") for n in z.namelist()):
            return "Indirilen paket gecersiz (manifest yok)."
        dest = ubol_dir()
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)
        for m in z.infolist():
            target = (dest / m.filename).resolve()
            if dest.resolve() not in target.parents and target != dest.resolve():
                continue                                    # yol kacisi (zip-slip) engeli
            if m.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(m))
        ver = json.loads((dest / "manifest.json").read_text(encoding="utf-8")).get("version", "?")
        return f"uBlock Origin Lite {ver} indirildi (resmi GitHub)."
    except Exception as e:      # noqa: BLE001
        return f"uBlock Origin Lite indirilemedi: {type(e).__name__} (internet/GitHub erisimi?)"


def chrome_path() -> str | None:
    if not IS_WIN:
        return shutil.which("google-chrome") or shutil.which("chromium")
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        b = os.environ.get(env)
        if b:
            p = Path(b) / "Google" / "Chrome" / "Application" / "chrome.exe"
            if p.exists():
                return str(p)
    return None


def install_chrome(ctx) -> str:
    from . import safety

    if chrome_path():
        return "Chrome zaten kurulu: " + chrome_path()
    if not IS_WIN:
        return "Chrome kurulumu yalnizca Windows'ta."
    safety.gate(getattr(ctx, "task_id", None), "browser_setup", {"kind": "install_chrome"},
                safety.Risk(safety.CONFIRM, "program kurulumu (winget Google.Chrome)"),
                "Google Chrome RESMI winget kaynagindan kurulacak; EROAI tarayicisi Edge yerine Chrome ile calisacak.")
    r = subprocess.run(["winget", "install", "--id", "Google.Chrome", "-e", "--silent", "--accept-package-agreements",
                        "--accept-source-agreements"], capture_output=True, text=True, timeout=900,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), errors="replace")
    ok = bool(chrome_path())
    return "Chrome kuruldu. EROAI tarayicisi artik Chrome ile acilir." if ok else \
        f"Chrome kurulamadi (winget kod {r.returncode}): {(r.stdout or r.stderr)[-300:]}"


def window_state(page, action: str) -> str:
    """Tarayici penceresini DOGRUDAN tarayicidan (CDP) ayarlar ve sonucu geri okuyup dogrular."""
    want = {"maximize": "maximized", "maximized": "maximized", "fullscreen": "fullscreen", "full": "fullscreen",
            "minimize": "minimized", "restore": "normal", "normal": "normal"}.get((action or "").lower())
    if not want:
        return "Gecersiz eylem: maximize | fullscreen | minimize | restore."
    s = page.context.new_cdp_session(page)
    try:
        wid = s.send("Browser.getWindowForTarget")["windowId"]
        s.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": "normal"}}) if want in ("maximized", "fullscreen") else None
        s.send("Browser.setWindowBounds", {"windowId": wid, "bounds": {"windowState": want}})
        import time

        time.sleep(0.35)
        got = s.send("Browser.getWindowBounds", {"windowId": wid})["bounds"]
        if want in ("maximized", "fullscreen"):
            try:
                page.bring_to_front()
            except Exception:
                pass
    finally:
        try:
            s.detach()
        except Exception:
            pass
    st = got.get("windowState")
    return (f"DOGRULANDI: pencere durumu '{st}' ({got.get('width')}x{got.get('height')})." if st == want
            else f"Komut verildi ama pencere durumu '{st}' gorunuyor (istenen '{want}').")


def status() -> str:
    b = bundled_boost()
    return "\n".join([
        f"Chrome: {chrome_path() or 'kurulu degil (Edge kullanilir)'}",
        f"EROAI Hizlandirici (YouTube HD + reklam atlama): {'hazir' if b else 'bulunamadi'}",
        f"uBlock Origin Lite (reklam engelleme): {'kurulu' if (ubol_dir() / 'manifest.json').is_file() else 'indirilmedi'}",
    ])


def setup(ctx, kind: str) -> str:
    kind = (kind or "status").lower()
    if kind == "status":
        return status()
    if kind == "install_chrome":
        return install_chrome(ctx)
    if kind in ("install_extensions", "extensions"):
        msg = download_ubol() if not (ubol_dir() / "manifest.json").is_file() else "uBlock Origin Lite zaten indirilmis."
        from . import eroai_browser

        eroai_browser.restart()
        return msg + "\nEROAI Hizlandirici hazir. Tarayici yeniden baslatilacak; eklentiler bir sonraki acilista yuklenir.\n" + status()
    if kind == "all":
        return "\n".join([install_chrome(ctx), setup(ctx, "install_extensions")])
    if kind in ("use_chrome", "use_edge"):
        from . import settings, eroai_browser

        choice = "chrome" if kind == "use_chrome" else "edge"
        settings.set_value("browser_choice", choice)
        exe = eroai_browser.find_browser()
        ad = "Chrome" if choice == "chrome" else "Edge"
        if exe and (("msedge" in exe.lower()) == (choice == "edge")):
            return f"EROAI'nin kendi tarayicisi artik {ad} ile acilacak (Windows'un varsayilan tarayicisi DEGISMEDI). Bulunan: {exe}"
        return (f"Tercih {ad} olarak kaydedildi ama bilgisayarda {ad} bulunamadi "
                f"({'kurmak icin kind=install_chrome' if choice == 'chrome' else 'Microsoft Store uzerinden kurulabilir'}); "
                f"bulununcaya kadar {'Edge' if choice == 'chrome' else 'Chrome'} kullanilmaya devam edilecek (varsa).")
    return "Gecerli kind: status, install_chrome, install_extensions, all, use_chrome, use_edge."
