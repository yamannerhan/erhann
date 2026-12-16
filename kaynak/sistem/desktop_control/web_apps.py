"""Uygulama / site katalogu: "sahibinden'i ac", "Spotify'i kur", "Gmail kisayolu" gibi isteklerin tek akisi.

Sira: (1) bilgisayarda kurulu uygulama varsa DOGRUDAN ac -> (2) resmi winget paketi varsa (onayla) kur ve ac ->
(3) yalniz web sitesi ise uygulama penceresi olarak ac (Chrome/Edge --app) ve masaustune kisayol birak.
Yalnizca resmi winget kimlikleri ve resmi site adresleri; baska kaynaktan indirme yok.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

IS_WIN = sys.platform == "win32"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# anahtar: (gorunen ad, site, winget kimligi veya "", takma adlar)
CATALOG: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "sahibinden": ("sahibinden.com", "https://www.sahibinden.com", "", ("sahibinden",)),
    "letgo": ("letgo", "https://www.letgo.com", "", ("letgo",)),
    "dolap": ("Dolap", "https://dolap.com", "", ("dolap",)),
    "trendyol": ("Trendyol", "https://www.trendyol.com", "", ("trendyol",)),
    "hepsiburada": ("Hepsiburada", "https://www.hepsiburada.com", "", ("hepsiburada",)),
    "n11": ("n11", "https://www.n11.com", "", ("n11",)),
    "ciceksepeti": ("Ciceksepeti", "https://www.ciceksepeti.com", "", ("ciceksepeti", "cicek sepeti")),
    "amazon": ("Amazon TR", "https://www.amazon.com.tr", "", ("amazon",)),
    "getir": ("Getir", "https://getir.com", "", ("getir",)),
    "yemeksepeti": ("Yemeksepeti", "https://www.yemeksepeti.com", "", ("yemeksepeti", "yemek sepeti")),
    "youtube": ("YouTube", "https://www.youtube.com", "", ("youtube", "yt")),
    "gmail": ("Gmail", "https://mail.google.com", "", ("gmail", "g mail", "google mail")),
    "drive": ("Google Drive", "https://drive.google.com", "", ("drive", "google drive", "gdrive")),
    "takvim": ("Google Takvim", "https://calendar.google.com", "", ("takvim", "google takvim", "calendar")),
    "harita": ("Google Haritalar", "https://maps.google.com", "", ("harita", "haritalar", "google maps", "maps")),
    "whatsapp": ("WhatsApp", "https://web.whatsapp.com", "9NKSQGP7F2NH", ("whatsapp", "wp", "vatsap")),
    "instagram": ("Instagram", "https://www." + "instagram" + ".com", "", ("instagram", "insta")),
    "x": ("X (Twitter)", "https://x.com", "", ("twitter", "x")),
    "facebook": ("Facebook", "https://www.facebook.com", "", ("facebook", "face")),
    "linkedin": ("LinkedIn", "https://www.linkedin.com", "", ("linkedin",)),
    "github": ("GitHub", "https://github.com", "GitHub.GitHubDesktop", ("github", "git hub")),
    "netflix": ("Netflix", "https://www.netflix.com", "", ("netflix",)),
    "spotify": ("Spotify", "https://open.spotify.com", "Spotify.Spotify", ("spotify",)),
    "telegram": ("Telegram", "https://web.telegram.org", "Telegram.TelegramDesktop", ("telegram",)),
    "discord": ("Discord", "https://discord.com/app", "Discord.Discord", ("discord",)),
    "steam": ("Steam", "https://store.steampowered.com", "Valve.Steam", ("steam",)),
    "zoom": ("Zoom", "https://zoom.us", "Zoom.Zoom", ("zoom",)),
    "teams": ("Microsoft Teams", "https://teams.microsoft.com", "Microsoft.Teams", ("teams",)),
    "vscode": ("Visual Studio Code", "", "Microsoft.VisualStudioCode", ("vscode", "vs code", "visual studio code")),
    "chrome": ("Google Chrome", "", "Google.Chrome", ("chrome", "google chrome")),
    "vlc": ("VLC", "", "VideoLAN.VLC", ("vlc",)),
    "7zip": ("7-Zip", "", "7zip.7zip", ("7zip", "7-zip")),
    "obs": ("OBS Studio", "", "OBSProject.OBSStudio", ("obs",)),
}


def _fold(s: str) -> str:
    from .fast_intents import fold

    return fold(s)


def find(name: str):
    n = _fold(name)
    for key, (title, url, wid, aliases) in CATALOG.items():
        if n == key or n in [_fold(a) for a in aliases]:
            return key, title, url, wid
    for key, (title, url, wid, aliases) in CATALOG.items():       # kismi eslesme
        if any(len(_fold(a)) >= 3 and len(n) >= 3 and (_fold(a) in n or n in _fold(a)) for a in (key,) + aliases):
            return key, title, url, wid
    return None


def _browser_exe() -> str | None:
    from . import browser_boost, eroai_browser

    return browser_boost.chrome_path() or eroai_browser.find_browser()


def open_site_as_app(url: str) -> str:
    exe = _browser_exe()
    if not exe:
        import webbrowser

        webbrowser.open(url)
        return "Varsayilan tarayicida acildi."
    subprocess.Popen([exe, f"--app={url}"], creationflags=_NOWIN)
    return "Uygulama penceresinde acildi."


def make_shortcut(title: str, url: str) -> str:
    """Masaustune <ad>.lnk birakir (Chrome/Edge --app ile uygulama gibi acilir)."""
    exe = _browser_exe()
    if not IS_WIN or not exe:
        return "Kisayol yalnizca Windows'ta ve tarayici varsa olusturulur."
    safe = re.sub(r"[^\w .-]", "", title)[:40] or "Site"
    ps = ("$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut(\"$d\\" + safe + ".lnk\"); "
          f"$s.TargetPath='{exe}'; $s.Arguments='--app={url}'; $s.IconLocation='{exe},0'; $s.Save()")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       capture_output=True, text=True, creationflags=_NOWIN, timeout=30)
    return f"Masaustune '{safe}' kisayolu eklendi." if r.returncode == 0 else "Kisayol olusturulamadi."


def launch(ctx, name: str, install: bool = True, shortcut: bool = True) -> str:
    from . import safety

    if name.strip().lower() in ("liste", "list", "katalog"):
        return "Bilinen uygulama/siteler: " + ", ".join(v[0] for v in CATALOG.values())
    hit = find(name)
    from actions.open_app import open_app

    # 1) kurulu uygulama varsa dogrudan ac
    res = str(open_app(hit[1] if hit else name) or "")
    bad = any(k in res.lower() for k in ("bulunamad", "acilamad", "açılamad", "hata", "belirtilmedi"))
    if not bad:
        return f"Kurulu uygulama bulundu ve acildi: {res[:120]}"
    if not hit:
        return f"'{name}' kurulu degil ve katalogda yok. web_search ile resmi sitesini bulup web_open ile acabilirsin."
    key, title, url, wid = hit
    # 2) resmi winget paketi
    if wid and install and IS_WIN:
        safety.gate(getattr(ctx, "task_id", None), "app_launch", {"app": title, "winget": wid},
                    safety.Risk(safety.CONFIRM, "program kurulumu (winget)"), f"{title} RESMI winget kaynagindan kurulacak ({wid}).")
        src = ["--source", "msstore"] if re.fullmatch(r"9[A-Z0-9]{11}", wid) else []
        r = subprocess.run(["winget", "install", "--id", wid, "-e", "--silent", "--accept-package-agreements",
                            "--accept-source-agreements"] + src, capture_output=True, text=True, timeout=900,
                           creationflags=_NOWIN, errors="replace")
        if r.returncode == 0 or "already installed" in (r.stdout or "").lower() or "zaten" in (r.stdout or "").lower():
            res2 = str(open_app(title) or "")
            if not any(k in res2.lower() for k in ("bulunamad", "acilamad", "hata")):
                return f"{title} kuruldu ve acildi."
            return f"{title} kuruldu; acilamadi, elle ac veya siteyi kullan ({url})." if not url else \
                f"{title} kuruldu. Otomatik acilamadi; site olarak aciyorum: " + open_site_as_app(url)
    # 3) site
    if url:
        msg = open_site_as_app(url)
        sc = make_shortcut(title, url) if shortcut else ""
        return f"{title}: uygulamasi bu bilgisayarda yok; {msg} {sc}".strip()
    return f"{title} kurulamadi ve site adresi yok."
