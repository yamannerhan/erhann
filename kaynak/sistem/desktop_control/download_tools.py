"""Link/dosya indirme: dogrudan baglanti, Google Drive, dosya barindirma siteleri (tarayici ile) — devam ettirmeli, dogrulamali.

Sinirlar (acik soyleyelim):
 * Captcha, bekleme suresi, "premium hesap gerekli" gibi site korumalari ASILMAZ; gerekirse kullaniciya sorulur (ask_user).
 * Mega/Turbobit/Rapidgator gibi siteler tarayici akisiyla indirilir (download_browser).
 * Korsan/kirik (crack, keygen) yazilim ARANMAZ ve indirilmez; yasal kaynaklar (resmi site, winget, ucretsiz alternatif) onerilir.
 * Calistirilabilir dosyalar indirilince Defender ile taranir; EROAI onlari kendiliginden CALISTIRMAZ.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

IS_WIN = sys.platform == "win32"
EXEC_EXT = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".scr", ".vbs", ".jar", ".apk", ".dll", ".lnk", ".reg"}
SCAN_EXT = EXEC_EXT | {".zip", ".rar", ".7z", ".iso", ".img", ".cab"}
BROWSER_HOSTS = ("mega.nz", "mega.io", "turbobit", "hitfile", "rapidgator", "nitroflare", "uploaded.net", "1fichier", "katfile",
                 "mediafire.com", "wetransfer.com", "we.tl", "sendspace", "zippyshare", "dropbox.com", "onedrive", "1drv.ms",
                 "yadi.sk", "disk.yandex", "pixeldrain", "gofile", "krakenfiles", "uploadrar", "filecrypt", "tc.", "upload")
CRACK_WORDS = ("crack", "keygen", "patch.exe", "repack", "torrent", "warez", "serial key", "full indir", "kirik", "kırık", "hacked")


def default_dir() -> Path:
    base = Path(os.environ.get("USERPROFILE") or Path.home()) / "Downloads"
    d = base / "EROAI_Indirilenler"
    eski = base / "SARI_Indirilenler"
    if not d.exists() and eski.exists():
        d = eski  # eski kurulumdan kalan indirilenleri kaybetme
    d.mkdir(parents=True, exist_ok=True)
    return d


def gdrive_id(url: str) -> str:
    u = urlparse(url)
    if "drive.google.com" not in u.netloc and "docs.google.com" not in u.netloc:
        return ""
    m = re.search(r"/d/([\w-]{20,})", u.path) or re.search(r"[?&]id=([\w-]{20,})", url)
    return m.group(1) if m else ""


def _safe_name(n: str) -> str:
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", unquote(n)).strip(" .")
    return n[:150] or "indirilen_dosya"


def _unique(p: Path) -> Path:
    if not p.exists():
        return p
    for i in range(2, 500):
        q = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not q.exists():
            return q
    return p


def classify(url: str) -> str:
    """direct | gdrive | browser | blocked"""
    low = (url or "").lower()
    if not re.match(r"^https?://", low):
        return "blocked"
    if gdrive_id(url):
        return "gdrive"
    host = urlparse(url).netloc.lower()
    if any(h in host for h in BROWSER_HOSTS):
        return "browser"
    return "direct"


def looks_pirated(text: str) -> bool:
    low = (text or "").lower()
    return any(w in low for w in CRACK_WORDS)


def defender_scan(path: Path) -> str:
    if not IS_WIN:
        return "Tarama yalnizca Windows'ta (Defender)."
    from . import system_tweaks as st

    out = st.run_normal(f"Start-MpScan -ScanType CustomScan -ScanPath '{path}' ; $t=Get-MpThreatDetection | Sort InitialDetectionTime -Desc | Select -First 1; "
                        "if($t -and ((Get-Date) - $t.InitialDetectionTime).TotalMinutes -lt 3){'TEHDIT: ' + $t.Resources}else{'temiz'}", 180)
    return "Defender taramasi: " + (out or "sonuc alinamadi")


def download(ctx, url: str, dest: str = "", filename: str = "") -> str:
    import requests

    from . import safety

    url = (url or "").strip()
    kind = classify(url)
    if kind == "blocked":
        return "Hata: yalnizca http/https baglantilari indirilir."
    if looks_pirated(url + " " + filename):
        return "Bu baglanti/dosya korsan (crack/keygen/repack) yazilima benziyor; bunu indirmem. Yasal secenek: resmi site, winget, ucretsiz alternatif veya deneme surumu."
    if kind == "browser":
        return ("Bu site dosya barindirma servisi (captcha/bekleme/hesap gerekebilir): download_browser kullan — once kind=prepare ile indirme klasorunu ayarla, "
                "web_open ile sayfayi ac, indir dugmesine web_click ile bas, captcha cikarsa ask_user ile kullaniciya sor; sonra kind=wait ile bitisini bekle.")
    real = url
    if kind == "gdrive":
        real = f"https://drive.usercontent.google.com/download?id={gdrive_id(url)}&export=download&confirm=t"
    folder = Path(dest).expanduser() if dest else default_dir()
    if folder.suffix and not folder.is_dir() and "." in folder.name[-6:]:        # dest dosya yolu verildiyse
        filename, folder = filename or folder.name, folder.parent
    folder.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": "Mozilla/5.0 EROAI"}
    with requests.get(real, stream=True, timeout=(15, 60), headers=headers, allow_redirects=True) as r:
        if r.status_code >= 400:
            return f"Hata: sunucu {r.status_code} dondurdu (baglanti gecersiz/izinsiz olabilir)."
        ctype = r.headers.get("Content-Type", "")
        if "text/html" in ctype and kind != "gdrive":
            return "Bu baglanti dosya degil bir web sayfasi (HTML). Dosya barindirma sayfasiysa download_browser ile indir."
        if "text/html" in ctype:
            return "Google Drive dosyayi indirmeye izin vermedi (paylasim 'baglantiya sahip herkes' degil veya kota doldu)."
        name = filename
        cd = r.headers.get("Content-Disposition", "")
        if not name:
            m = re.search(r"filename\*=UTF-8''([^;]+)", cd) or re.search(r'filename="?([^";]+)"?', cd)
            name = m.group(1) if m else (Path(unquote(urlparse(r.url).path)).name or "indirilen_dosya")
        name = _safe_name(name)
        target = _unique(folder / name)
        if target.suffix.lower() in EXEC_EXT:
            safety.gate(getattr(ctx, "task_id", None), "download", {"url": url[:150], "dosya": target.name},
                        safety.Risk(safety.CONFIRM, "indirilen calistirilabilir dosya"),
                        f"Calistirilabilir dosya indirilecek: {target.name}\nKaynak: {urlparse(r.url).netloc}")
        total = int(r.headers.get("Content-Length") or 0)
        got, last = 0, 0.0
        tmp = target.with_suffix(target.suffix + ".sari_part")
        h = hashlib.sha256()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1024 * 256):
                safety.check_stop()
                if not chunk:
                    continue
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                if total and time.time() - last > 4:
                    last = time.time()
                    try:
                        ctx.log(f"Indiriliyor: %{got * 100 // total} ({got // 1048576} MB)")
                    except Exception:
                        pass
        if total and got < total:
            return f"Hata: indirme yarida kesildi ({got}/{total} bayt); tekrar dene."
        tmp.replace(target)
    msg = f"Indirildi: {target} ({got / 1048576:.1f} MB, SHA256 {h.hexdigest()[:16]}...)."
    if target.suffix.lower() in SCAN_EXT:
        msg += "\n" + defender_scan(target) + "\nNot: dosyayi kendiliginden CALISTIRMIYORUM; istersen soyle."
    return msg


def browser_prepare(folder: str = "") -> str:
    from . import eroai_browser

    b = eroai_browser.get()
    if b is None:
        return "EROAI tarayicisi kullanilamiyor."
    d = Path(folder).expanduser() if folder else default_dir()
    d.mkdir(parents=True, exist_ok=True)

    def f(page):
        s = page.context.browser.new_browser_cdp_session()
        s.send("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(d), "eventsEnabled": False})
        return str(d)
    p = b.run(f)
    return f"EROAI tarayicisi indirmeleri su klasore kaydedecek: {p}. Simdi sayfayi ac ve indir dugmesine bas; sonra download_browser kind=wait."


def browser_wait(folder: str = "", timeout: int = 300) -> str:
    d = Path(folder).expanduser() if folder else default_dir()
    before = {p.name: p.stat().st_mtime for p in d.glob("*") if p.is_file()}
    t0 = time.time()
    from . import safety

    while time.time() - t0 < min(max(10, timeout), 1800):
        safety.check_stop()
        time.sleep(2)
        files = [p for p in d.glob("*") if p.is_file()]
        partial = [p for p in files if p.suffix.lower() in (".crdownload", ".tmp", ".part", ".sari_part")]
        new = [p for p in files if p not in partial and (p.name not in before or p.stat().st_mtime > before[p.name] + 1)]
        if new and not partial:
            n = max(new, key=lambda p: p.stat().st_mtime)
            s1 = n.stat().st_size
            time.sleep(2)
            if n.stat().st_size == s1:
                msg = f"Indirme bitti: {n} ({s1 / 1048576:.1f} MB)."
                if n.suffix.lower() in SCAN_EXT:
                    msg += "\n" + defender_scan(n)
                return msg
    return "Beklenen sure icinde indirme bitmedi (captcha/bekleme/hesap gerekiyor olabilir; ekrana bak)."


def run(ctx, kind: str, a: dict) -> str:
    kind = (kind or "file").lower()
    if kind in ("file", "link", "url", "gdrive"):
        return download(ctx, str(a.get("url", "")), str(a.get("dest", "")), str(a.get("filename", "")))
    if kind == "info":
        c = classify(str(a.get("url", "")))
        return {"direct": "Dogrudan indirilebilir baglanti.", "gdrive": "Google Drive baglantisi (otomatik indirilir).",
                "browser": "Dosya barindirma sitesi: tarayici akisi gerekir.", "blocked": "Gecersiz baglanti."}[c]
    if kind == "prepare":
        return browser_prepare(str(a.get("dest", "")))
    if kind == "wait":
        return browser_wait(str(a.get("dest", "")), int(a.get("timeout") or 300))
    if kind == "folder":
        return str(default_dir())
    return "Gecerli kind: file, info, prepare, wait, folder."
