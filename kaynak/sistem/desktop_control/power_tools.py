"""
Guc araclari: sistem temizligi, performans, kayit defteri (yedekli),
gelistirici ortami / IDE kurulumu, Chrome + YouTube dogrudan arama,
uygulama ogrenme, gizli mod.

Tum degistirici islemler safety.gate'ten gecer; Tam Kontrol acikken bile
guvenlik ayari, sifre/odeme, rastgele silme ve kapatma her zaman sorulur.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

from . import safety, store
from .context import ToolContext

IS_WIN = sys.platform == "win32"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _ps(cmd: str, timeout: int = 60) -> tuple[int, str]:
    if not IS_WIN:
        return 1, "Windows gerekli."
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                           capture_output=True, text=True, timeout=timeout, creationflags=_NOWIN,
                           encoding="utf-8", errors="replace")
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"


def _fmt(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


# ════════════════════════════════════════════════════════════════════════════
# Sistem temizligi
# ════════════════════════════════════════════════════════════════════════════
def cleanup_targets() -> dict[str, list[Path]]:
    """Silinmesi guvenli bilinen konumlar (beyaz liste). Baska hicbir yol temizlenmez."""
    env = os.environ.get
    local = Path(env("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    win = Path(env("SystemRoot", r"C:\Windows"))
    chromium = ["Google/Chrome", "Microsoft/Edge", "BraveSoftware/Brave-Browser"]
    cache_dirs: list[Path] = []
    for b in chromium:
        base = local / Path(b) / "User Data"
        if base.is_dir():
            for prof in list(base.glob("Default")) + list(base.glob("Profile *")):
                for sub in ("Cache", "Code Cache", "GPUCache", "Service Worker/CacheStorage"):
                    cache_dirs.append(prof / sub)
    ff = Path(env("APPDATA", "")) / "Mozilla" / "Firefox" / "Profiles"
    ff_cache = list((local / "Mozilla" / "Firefox" / "Profiles").glob("*/cache2")) if IS_WIN else []
    return {
        "temp": [Path(env("TEMP", str(local / "Temp"))), win / "Temp"],
        "prefetch": [win / "Prefetch"],
        "tarayici": cache_dirs + ff_cache,
        "windows_update": [win / "SoftwareDistribution" / "Download"],
        "kucuk_resim": [local / "Microsoft" / "Windows" / "Explorer"],       # thumbcache_*.db
        "hata_raporu": [local / "CrashDumps", local / "Microsoft" / "Windows" / "WER",
                        Path(env("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "WER"],
        "gunlukler": [win / "Logs" / "CBS", win / "Panther"],
    }


def _walk_files(root: Path, only_thumbs: bool = False):
    if not root.exists():
        return
    for dp, _dn, files in os.walk(root, onerror=lambda e: None):
        for f in files:
            if only_thumbs and not f.lower().startswith(("thumbcache", "iconcache")):
                continue
            yield Path(dp) / f


def scan_cleanup(categories: list[str] | None = None) -> dict[str, dict]:
    targets = cleanup_targets()
    cats = [c for c in (categories or list(targets)) if c in targets]
    out = {}
    for c in cats:
        total, count = 0, 0
        for root in targets[c]:
            for f in _walk_files(root, only_thumbs=(c == "kucuk_resim")):
                try:
                    total += f.stat().st_size
                    count += 1
                except OSError:
                    pass
        out[c] = {"bytes": total, "files": count}
    return out


def _recycle_bin_size() -> int:
    if not IS_WIN:
        return 0
    try:
        import ctypes
        from ctypes import wintypes

        class SHQUERYRBINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]

        info = SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(info)
        ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
        return int(info.i64Size)
    except Exception:
        return 0


def _empty_recycle_bin() -> bool:
    try:
        import ctypes

        # SHERB_NOCONFIRMATION | NOPROGRESSUI | NOSOUND
        return ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7) == 0
    except Exception:
        return False


def system_cleanup(ctx: ToolContext, categories: str = "", apply: bool = False, recycle_bin: bool = True) -> str:
    """
    apply=False: yalnizca tarar ve boyutlari raporlar (hicbir sey silmez).
    apply=True : beyaz listedeki konumlari temizler; kilitli dosyalari atlar; kazanilan alani raporlar.
    """
    cats = [c.strip().lower() for c in re.split(r"[,\s]+", categories or "") if c.strip()]
    if cats and "hepsi" in cats:
        cats = []
    targets = cleanup_targets()
    unknown = [c for c in cats if c not in targets and c != "geri_donusum"]
    if unknown:
        return f"Bilinmeyen kategori: {', '.join(unknown)}. Gecerli: {', '.join(targets)}, geri_donusum, hepsi"
    scan_cats = [c for c in cats if c in targets] or (list(targets) if not cats else [])
    scan = scan_cleanup(scan_cats) if scan_cats else {}
    rb = _recycle_bin_size() if (recycle_bin and (not cats or "geri_donusum" in cats)) else 0
    total = sum(v["bytes"] for v in scan.values()) + rb
    lines = [f"- {c}: {_fmt(v['bytes'])} ({v['files']} dosya)" for c, v in scan.items()]
    if rb:
        lines.append(f"- geri_donusum: {_fmt(rb)}")
    report = "\n".join(lines) or "(temizlenecek bir sey bulunamadi)"
    if not apply:
        return f"TARAMA SONUCU (hicbir sey silinmedi) — toplam {_fmt(total)}:\n{report}\nTemizlemek icin apply=true ile tekrar cagir."

    safety.gate(ctx.task_id, "system_cleanup", {"categories": cats or "hepsi", "toplam": total},
                safety.Risk(safety.CONFIRM, "sistem temizligi (beyaz liste)"),
                f"Gecici dosyalar ve onbellekler temizlenecek (~{_fmt(total)}):\n{report}")
    freed, failed, removed = 0, 0, 0
    for c in scan:
        for root in targets[c]:
            for f in list(_walk_files(root, only_thumbs=(c == "kucuk_resim"))):
                safety.check_stop()
                try:
                    size = f.stat().st_size
                    f.unlink()
                    freed += size
                    removed += 1
                except OSError:
                    failed += 1
            if c != "kucuk_resim":
                # bos kalan alt klasorleri sil (kok klasorun kendisi kalir)
                for dp, dn, _f in os.walk(root, topdown=False):
                    for d in dn:
                        try:
                            os.rmdir(os.path.join(dp, d))
                        except OSError:
                            pass
    rb_done = ""
    if rb and _empty_recycle_bin():
        freed += rb
        rb_done = " Geri Donusum Kutusu bosaltildi."
    store.log_audit(ctx.task_id, "system_cleanup", {"freed": freed}, f"{removed} dosya silindi", "ok")
    return (f"TEMIZLIK TAMAM: {removed} dosya silindi, ~{_fmt(freed)} alan acildi."
            f"{rb_done} Kullanimda oldugu icin atlanan: {failed} dosya (normal)."
            f"\nNot: Prefetch/Windows Update klasorleri yonetici yetkisi ister; yetki yoksa atlanir.")


# ════════════════════════════════════════════════════════════════════════════
# Performans
# ════════════════════════════════════════════════════════════════════════════
def startup_programs() -> str:
    code, out = _ps("Get-CimInstance Win32_StartupCommand | Select-Object -ExpandProperty Name | Sort-Object -Unique", 30)
    return out if code == 0 and out else "(liste alinamadi)"


def performance_boost(ctx: ToolContext, apply: bool = False) -> str:
    """Yuksek performans guc plani + Oyun Modu. Geri alinabilir; hicbir sey silmez."""
    if not IS_WIN:
        return "Bu arac Windows gerektirir."
    code, cur = _ps("powercfg /getactivescheme", 15)
    cur_guid = (re.search(r"([0-9a-fA-F-]{36})", cur) or [None, ""])[1]
    if not apply:
        return (f"Mevcut guc plani: {cur.strip()}\nBaslangicta calisanlar:\n{startup_programs()}\n"
                "Uygulamak icin apply=true: Yuksek Performans plani + Oyun Modu acilir (onceki plan notlara kaydedilir).")
    safety.gate(ctx.task_id, "performance_boost", {}, safety.Risk(safety.CONFIRM, "guc plani/oyun modu"),
                "Guc plani 'Yuksek Performans' yapilacak ve Oyun Modu acilacak (geri alinabilir).")
    if cur_guid:
        store.remember("onceki_guc_plani", cur_guid)
    res = []
    c1, o1 = _ps("powercfg /setactive SCHEME_MIN", 15)
    if c1 != 0:  # plan yoksa olustur
        _ps("powercfg -duplicatescheme 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", 15)
        c1, o1 = _ps("powercfg /setactive SCHEME_MIN", 15)
    res.append("Guc plani: Yuksek Performans" if c1 == 0 else f"Guc plani degistirilemedi: {o1[:120]}")
    c2, o2 = _ps(r"New-Item -Path 'HKCU:\Software\Microsoft\GameBar' -Force | Out-Null; "
                 r"Set-ItemProperty -Path 'HKCU:\Software\Microsoft\GameBar' -Name AutoGameModeEnabled -Value 1 -Type DWord; "
                 r"Set-ItemProperty -Path 'HKCU:\Software\Microsoft\GameBar' -Name AllowAutoGameMode -Value 1 -Type DWord", 15)
    res.append("Oyun Modu: acik" if c2 == 0 else f"Oyun Modu ayarlanamadi: {o2[:120]}")
    return "\n".join(res) + f"\nGeri almak icin onceki plan: {cur_guid or 'bilinmiyor'} (powercfg /setactive <id>)."


# ════════════════════════════════════════════════════════════════════════════
# Kayit defteri (otomatik yedekli)
# ════════════════════════════════════════════════════════════════════════════
_REG_BLOCKED = (
    r"windows defender", r"\\policies\\microsoft\\windows defender", r"\\winlogon", r"\\lsa\\",
    r"\\currentcontrolset\\services\\", r"\\securityproviders", r"\\microsoft\\windows\\currentversion\\policies\\system",
    r"enablelua", r"\\sam\\", r"\\security\\",
)
_REG_TYPES = {"string": "REG_SZ", "dword": "REG_DWORD", "qword": "REG_QWORD",
              "expandstring": "REG_EXPAND_SZ", "multistring": "REG_MULTI_SZ", "binary": "REG_BINARY"}


def _reg_root(path: str) -> str:
    p = path.strip().replace("/", "\\")
    p = re.sub(r"^(HKEY_CURRENT_USER|HKCU:?)", "HKCU", p, flags=re.I)
    p = re.sub(r"^(HKEY_LOCAL_MACHINE|HKLM:?)", "HKLM", p, flags=re.I)
    return p.replace("HKCU:\\", "HKCU\\").replace("HKLM:\\", "HKLM\\")


def registry_set(ctx: ToolContext, path: str, name: str, value: str, type_: str = "string") -> str:
    if not IS_WIN:
        return "Bu arac Windows gerektirir."
    key = _reg_root(path)
    if not re.match(r"^(HKCU|HKLM)\\", key, re.I):
        return "Yalnizca HKCU\\... veya HKLM\\... yollari desteklenir."
    low = key.lower()
    for pat in _REG_BLOCKED:
        if re.search(pat, low):
            return "ENGELLENDI: guvenlik/onyukleme ile ilgili kayit anahtarlari degistirilemez."
    t = _REG_TYPES.get((type_ or "string").lower())
    if not t:
        return f"Gecersiz tur. Gecerli: {', '.join(_REG_TYPES)}"
    backups = ctx.workspace / "_yedekler"
    backups.mkdir(parents=True, exist_ok=True)
    bak = backups / f"reg_{int(time.time())}_{re.sub(r'[^A-Za-z0-9]+', '_', key)[-40:]}.reg"
    ex = subprocess.run(["reg", "export", key, str(bak), "/y"], capture_output=True, text=True, creationflags=_NOWIN)
    backed = ex.returncode == 0
    safety.gate(ctx.task_id, "registry_set", {"key": key, "name": name, "type": t, "yedek": str(bak) if backed else "yok"},
                safety.Risk(safety.CONFIRM, "kayit defteri degisikligi"),
                f"{key}\\{name} = {value} ({t})\nYedek: {bak if backed else 'alinamadi (anahtar yeni olabilir)'}")
    r = subprocess.run(["reg", "add", key, "/v", name, "/t", t, "/d", str(value), "/f"],
                       capture_output=True, text=True, creationflags=_NOWIN)
    if r.returncode != 0:
        return f"Hata: {(r.stderr or r.stdout).strip()[:300]} (HKLM icin yonetici yetkisi gerekebilir)"
    chk = subprocess.run(["reg", "query", key, "/v", name], capture_output=True, text=True, creationflags=_NOWIN)
    return (f"Yazildi ve dogrulandi: {key}\\{name}" if chk.returncode == 0 else "Yazildi ama dogrulanamadi.") + \
        (f"\nYedek: {bak}  (geri almak icin: reg import \"{bak}\")" if backed else "")


def registry(ctx: ToolContext, kind: str, path: str, name: str = "", value: str = "", type_: str = "string") -> str:
    """Kayit defteri (regedit) tam yonetimi: read | list | set | delete_value | delete_key | export.
    Her degisiklikten ONCE .reg yedegi alinir; guvenlik/onyukleme anahtarlari engelli; silme HER ZAMAN sorulur."""
    if not IS_WIN:
        return "Bu arac Windows gerektirir."
    kind = (kind or "").strip().lower()
    key = _reg_root(path)
    if not re.match(r"^(HKCU|HKLM|HKCR|HKU)\\", key, re.I):
        return "Yol HKCU\\..., HKLM\\..., HKCR\\... veya HKU\\... ile baslamali."
    if kind == "set":
        if not re.match(r"^(HKCU|HKLM)\\", key, re.I):
            return "Yazma yalnizca HKCU/HKLM'de desteklenir."
        return registry_set(ctx, path, name, value, type_)
    if kind in ("read", "list"):
        cmd = ["reg", "query", key] + (["/v", name] if (kind == "read" and name) else [])
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=_NOWIN, errors="replace")
        out = (r.stdout or r.stderr).strip()
        return out[:3500] if r.returncode == 0 else f"Hata: {out[:300]}"
    low = key.lower()
    if any(re.search(pat, low) for pat in _REG_BLOCKED):
        return "ENGELLENDI: guvenlik/onyukleme ile ilgili kayit anahtarlari degistirilemez/silinemez."
    backups = ctx.workspace / "_yedekler"
    backups.mkdir(parents=True, exist_ok=True)
    bak = backups / f"reg_{int(time.time())}_{re.sub(r'[^A-Za-z0-9]+', '_', key)[-40:]}.reg"
    ex = subprocess.run(["reg", "export", key, str(bak), "/y"], capture_output=True, text=True, creationflags=_NOWIN)
    backed = ex.returncode == 0
    if kind == "export":
        return f"Yedek alindi: {bak}" if backed else "Hata: anahtar disa aktarilamadi (yok olabilir)."
    if kind == "delete_value":
        if not name:
            return "Hata: silinecek deger adi (name) gerekli."
        safety.gate(ctx.task_id, "registry", {"key": key, "name": name}, safety.Risk(safety.CONFIRM, "kayit defteri degeri silme"),
                    f"Kayit degeri SILINECEK: {key}\\{name}\nYedek: {bak if backed else 'alinamadi'}")
        r = subprocess.run(["reg", "delete", key, "/v", name, "/f"], capture_output=True, text=True, creationflags=_NOWIN)
    elif kind == "delete_key":
        if key.count("\\") < 2:
            return "ENGELLENDI: kok veya ust duzey anahtar silinemez; daha alt bir anahtar ver."
        safety.gate(ctx.task_id, "registry", {"key": key}, safety.Risk(safety.CONFIRM, "kayit anahtari silme"),
                    f"Kayit anahtari ve ALTINDAKILER SILINECEK: {key}\nYedek: {bak if backed else 'alinamadi'}")
        r = subprocess.run(["reg", "delete", key, "/f"], capture_output=True, text=True, creationflags=_NOWIN)
    else:
        return "Gecerli kind: read, list, set, delete_value, delete_key, export."
    if r.returncode != 0:
        return f"Hata: {(r.stderr or r.stdout).strip()[:300]} (HKLM icin yonetici yetkisi gerekebilir)"
    chk = subprocess.run(["reg", "query", key] + (["/v", name] if kind == "delete_value" else []), capture_output=True, text=True, creationflags=_NOWIN)
    gone = chk.returncode != 0
    return ("Silindi ve dogrulandi (artik yok)." if gone else "Komut calisti ama kayit hala gorunuyor.") + \
        (f"\nYedek: {bak}  (geri almak icin: reg import \"{bak}\")" if backed else "")


# ════════════════════════════════════════════════════════════════════════════
# Gelistirici ortami ve IDE
# ════════════════════════════════════════════════════════════════════════════
# Yalnizca resmi winget kimlikleri. Baska kaynak kullanilmaz.
DEV_TOOLS: dict[str, tuple[str, str]] = {
    "python": ("Python.Python.3.12", "python"),
    "node": ("OpenJS.NodeJS.LTS", "node"),
    "git": ("Git.Git", "git"),
    "dotnet": ("Microsoft.DotNet.SDK.8", "dotnet"),
    "java": ("EclipseAdoptium.Temurin.21.JDK", "javac"),
    "go": ("GoLang.Go", "go"),
    "rust": ("Rustlang.Rustup", "rustc"),
    "vscode": ("Microsoft.VisualStudioCode", "code"),
    "visualstudio": ("Microsoft.VisualStudio.2022.Community", "devenv"),
    "mingw": ("BrechtSanders.WinLibs.POSIX.UCRT", "gcc"),
    "cmake": ("Kitware.CMake", "cmake"),
    "php": ("PHP.PHP.8.3", "php"),
    "ruby": ("RubyInstallerTeam.Ruby.3.3", "ruby"),
    "android-studio": ("Google.AndroidStudio", ""),
    "pycharm": ("JetBrains.PyCharm.Community", ""),
    "unity-hub": ("Unity.UnityHub", ""),
    "unreal": ("EpicGames.EpicGamesLauncher", ""),
    "godot": ("GodotEngine.GodotEngine", "godot"),
    "blender": ("BlenderFoundation.Blender", "blender"),
    "inno-setup": ("JRSoftware.InnoSetup", "iscc"),
    "nsis": ("NSIS.NSIS", "makensis"),
    "7zip": ("7zip.7zip", "7z"),
    "ffmpeg": ("Gyan.FFmpeg", "ffmpeg"),
    "davinci": ("BlackmagicDesign.DaVinciResolve", ""),
    "kdenlive": ("KDE.Kdenlive", ""),
    "obs": ("OBSProject.OBSStudio", "obs"),
    "gimp": ("GIMP.GIMP", ""),
    "inkscape": ("Inkscape.Inkscape", "inkscape"),
    "audacity": ("Audacity.Audacity", ""),
    "vlc": ("VideoLAN.VLC", ""),
    "postman": ("Postman.Postman", ""),
    "docker": ("Docker.DockerDesktop", "docker"),
    "github-cli": ("GitHub.cli", "gh"),
    "flutter": ("Google.Flutter", "flutter"),
    "kotlin": ("JetBrains.Kotlin.Compiler", "kotlinc"),
    "intellij": ("JetBrains.IntelliJIDEA.Community", ""),
    "sublime": ("SublimeHQ.SublimeText.4", ""),
    "notepad++": ("Notepad++.Notepad++", ""),
}
_ALIASES = {"unity": "unity-hub", "unity hub": "unity-hub", "unrealengine": "unreal", "unreal engine": "unreal",
            "inno": "inno-setup", "innosetup": "inno-setup", "setup": "inno-setup", "davinci resolve": "davinci",
            "premiere": "davinci", "video editor": "kdenlive", "photoshop": "gimp", "gh": "github-cli",
            "androidstudio": "android-studio", "android": "android-studio", "obs studio": "obs", "npp": "notepad++",
            "vs": "visualstudio", "visual studio": "visualstudio", "vs code": "vscode", "code": "vscode",
            "nodejs": "node", "jdk": "java", "golang": "go", "c++": "mingw", "gcc": "mingw", "c#": "dotnet",
            ".net": "dotnet", "csharp": "dotnet", "cpp": "mingw", "rustc": "rust", "cargo": "rust"}


def _canon(tool: str) -> str:
    t = (tool or "").strip().lower()
    return _ALIASES.get(t, t)


def _vswhere() -> str | None:
    pf = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    p = Path(pf) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    return str(p) if p.exists() else None


def find_visual_studio() -> str | None:
    vw = _vswhere()
    if not vw:
        return None
    try:
        r = subprocess.run([vw, "-latest", "-products", "*", "-property", "productPath"],
                           capture_output=True, text=True, timeout=15, creationflags=_NOWIN)
        p = (r.stdout or "").strip().splitlines()
        return p[0] if p and Path(p[0]).exists() else None
    except Exception:
        return None


def _find_vscode() -> str | None:
    w = shutil.which("code")
    if w:
        return w
    for base in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", "")):
        p = Path(base) / "Programs" / "Microsoft VS Code" / "Code.exe" if base else None
        if p and p.exists():
            return str(p)
        p2 = Path(base) / "Microsoft VS Code" / "Code.exe" if base else None
        if p2 and p2.exists():
            return str(p2)
    return None


def is_installed(tool: str) -> bool:
    t = _canon(tool)
    if t == "visualstudio":
        return bool(find_visual_studio())
    if t == "vscode":
        return bool(_find_vscode())
    exe = DEV_TOOLS.get(t, ("", ""))[1]
    return bool(exe and shutil.which(exe))


def dev_environment_check() -> str:
    rows = []
    for t in DEV_TOOLS:
        rows.append(f"{'VAR  ' if is_installed(t) else 'YOK  '} {t}")
    wg = "VAR" if shutil.which("winget") else "YOK (Microsoft Store'dan 'Uygulama Yukleyicisi' gerekir)"
    return "Gelistirici araclari:\n" + "\n".join(rows) + f"\nwinget: {wg}"


def install_dev_tool(ctx: ToolContext, tool: str) -> str:
    t = _canon(tool)
    if t not in DEV_TOOLS:
        return f"Bilinmeyen arac: {tool}. Gecerli: {', '.join(DEV_TOOLS)}"
    if is_installed(t):
        return f"{t} zaten kurulu."
    if not IS_WIN:
        return "Kurulum yalnizca Windows'ta yapilir."
    if not shutil.which("winget"):
        return "winget bulunamadi. Microsoft Store'dan 'Uygulama Yukleyicisi' (App Installer) kurulmali; sonra tekrar dene."
    wid = DEV_TOOLS[t][0]
    big = t in ("visualstudio", "android-studio")
    safety.gate(ctx.task_id, "install_dev_tool", {"tool": t, "winget": wid},
                safety.Risk(safety.CONFIRM, "program kurma/kaldirma"),
                f"{t} resmi winget kaynagindan ({wid}) kurulacak." + (" Buyuk bir indirme olabilir." if big else ""))
    ctx.say(f"{t} kuruluyor, birkac dakika surebilir.")
    cmd = ["winget", "install", "-e", "--id", wid, "--accept-package-agreements", "--accept-source-agreements", "--silent"]
    if t == "visualstudio":
        cmd += ["--override", "--add Microsoft.VisualStudio.Workload.ManagedDesktop "
                              "--add Microsoft.VisualStudio.Workload.NativeDesktop --passive --norestart"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1500, creationflags=_NOWIN,
                           encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return "Kurulum 25 dakikada bitmedi; arka planda surmus olabilir. Birazdan dev_environment_check ile bak."
    out = ((r.stdout or "") + (r.stderr or "")).strip()[-500:]
    if r.returncode not in (0, -1978335189):   # -1978335189 = zaten kurulu
        return f"Kurulum BASARISIZ (kod {r.returncode}): {out}"
    ok = is_installed(t)
    return (f"{t} kuruldu." if ok else f"{t} kuruldu gorunuyor ama PATH henuz guncellenmedi; "
            "yeni bir terminal/oturumda gorunur.") + f"\n{out[-200:]}"


def ide_open(ctx: ToolContext, ide: str, path: str = "") -> str:
    t = _canon(ide or "vscode")
    p = ctx.resolve(path) if path else None
    if t == "visualstudio":
        exe = find_visual_studio()
        if not exe:
            res = install_dev_tool(ctx, "visualstudio")
            exe = find_visual_studio()
            if not exe:
                return f"Visual Studio acilamadi. {res}"
        target = [exe] + ([str(p)] if p else [])
    elif t == "vscode":
        exe = _find_vscode()
        if not exe:
            res = install_dev_tool(ctx, "vscode")
            exe = _find_vscode()
            if not exe:
                return f"VS Code acilamadi. {res}"
        target = [exe] + ([str(p)] if p else [])
    else:
        return "Desteklenen IDE: vscode, visualstudio"
    try:
        subprocess.Popen(target, creationflags=_NOWIN if t == "vscode" and exe.lower().endswith(".cmd") else 0)
    except Exception as e:
        return f"IDE baslatilamadi: {e}"
    store.learn_app("Visual Studio" if t == "visualstudio" else "Visual Studio Code", exe)
    return f"{t} acildi" + (f": {p}" if p else ".")


# ════════════════════════════════════════════════════════════════════════════
# Chrome + YouTube (dogrudan URL: arama kutusuna/dugmesine tiklamaya BAGLI DEGIL)
# ════════════════════════════════════════════════════════════════════════════
def youtube_results_url(query: str) -> str:
    return "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(query.strip())


def find_chrome() -> str | None:
    cands = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    w = shutil.which("chrome")
    if w:
        cands.insert(0, Path(w))
    for c in cands:
        if c.exists():
            return str(c)
    return None


def chrome_open_url(ctx: ToolContext, url: str, new_tab: bool = False) -> str:
    """Adresi ACIK tarayici sekmesinde acar (yeni sekme/pencere acmaz); kapaliysa baslatir."""
    from . import browser_nav

    res = browser_nav.navigate(url, new_tab=new_tab)
    try:
        chrome = find_chrome()
        if chrome:
            store.learn_app("Google Chrome", chrome)
    except Exception:
        pass
    return res


def youtube_search(ctx: ToolContext, query: str, play_first: bool = False) -> str:
    """Arama sonuclari dogrudan URL ile acilir; ilk videoyu oynat istenirse play_youtube kullanilir."""
    q = (query or "").strip()
    if not q:
        return "Arama sorgusu bos."
    try:
        from . import eroai_browser

        if eroai_browser.enabled():
            b = eroai_browser.get()
            if b:
                return "[EROAI tarayicisi] " + b.youtube_search(q, play_first)
    except Exception:
        pass
    if play_first:
        from actions.browser import browser_control

        return browser_control("play_youtube", query=q)
    return "YouTube aramasi: " + chrome_open_url(ctx, youtube_results_url(q))


# ════════════════════════════════════════════════════════════════════════════
# Uygulama ogrenme
# ════════════════════════════════════════════════════════════════════════════
def learn_after_open(app_name: str) -> None:
    """open_app sonrasi: uygulamayi ve (bulunabilirse) exe yolunu kaydeder."""
    try:
        path = ""
        if IS_WIN:
            try:
                import psutil

                token = re.sub(r"[^a-z0-9]", "", app_name.lower())
                time.sleep(1.2)
                for p in psutil.process_iter(["name", "exe", "create_time"]):
                    nm = re.sub(r"[^a-z0-9]", "", (p.info.get("name") or "").lower())
                    if token and token[:6] in nm and p.info.get("exe") and time.time() - p.info["create_time"] < 15:
                        path = p.info["exe"]
                        break
            except Exception:
                pass
        store.learn_app(app_name, path)
        try:
            from memory.memory_manager import update_memory

            apps = ", ".join(f"{a['name']} ({a['opens']})" for a in store.list_apps(12))
            update_memory({"notes": {"sik_kullanilan_programlar": {"value": apps}}})
        except Exception:
            pass
    except Exception:
        pass


def learned_apps_text(limit: int = 10) -> str:
    rows = store.list_apps(limit)
    return ", ".join(f"{r['name']}" for r in rows)


# ════════════════════════════════════════════════════════════════════════════
# Gizli mod (pencere gizle / goster) ve Windows ile baslat
# ════════════════════════════════════════════════════════════════════════════
_hidden_hwnds: list[int] = []


def _find_sari_windows() -> list[int]:
    if not IS_WIN:
        return []
    import ctypes

    user32 = ctypes.windll.user32
    found: list[int] = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                t = buf.value
                if t == "EROAI" or t.startswith("EROAI v3"):
                    found.append(int(hwnd))
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return found


def hide_windows() -> int:
    if not IS_WIN:
        return 0
    import ctypes

    global _hidden_hwnds
    ws = _find_sari_windows()
    for h in ws:
        ctypes.windll.user32.ShowWindow(h, 0)   # SW_HIDE
    _hidden_hwnds = list(set(_hidden_hwnds + ws))
    return len(ws)


def show_windows() -> int:
    if not IS_WIN:
        return 0
    import ctypes

    global _hidden_hwnds
    n = 0
    for h in _hidden_hwnds:
        ctypes.windll.user32.ShowWindow(h, 9)   # SW_RESTORE
        ctypes.windll.user32.SetForegroundWindow(h)
        n += 1
    _hidden_hwnds = []
    return n


def start_hidden_hotkey(toggle) -> bool:
    """Ctrl+Alt+F11 → gizle/goster (AltGr cakismasi olmayan F tusu)."""
    if not IS_WIN:
        return False
    import threading

    def loop():
        import ctypes

        u = ctypes.windll.user32
        while True:
            try:
                d = lambda vk: bool(u.GetAsyncKeyState(vk) & 0x8000)
                if d(0x11) and d(0x12) and d(0x7A):
                    toggle()
                    time.sleep(1.0)
            except Exception:
                pass
            time.sleep(0.06)

    threading.Thread(target=loop, daemon=True, name="sari-hide-hotkey").start()
    return True


def set_autostart(enabled: bool) -> str:
    if not IS_WIN:
        return "Windows ile baslatma yalnizca Windows'ta calisir."
    try:
        import make_shortcut

        if enabled:
            p = make_shortcut.create_startup_shortcut()
            return f"EROAI Windows ile baslayacak ({p.name})."
        make_shortcut.remove_startup_shortcut()
        return "Windows ile baslatma kapatildi."
    except Exception as e:
        return f"Ayarlanamadi: {type(e).__name__}: {e}"


# ════════════════════════════════════════════════════════════════════════════
# Yonetici (UIPI) tespiti
# ════════════════════════════════════════════════════════════════════════════
def foreground_is_elevated_blocking() -> bool:
    """On plandaki pencere bizden yuksek yetkideyse (yonetici) giris olaylarimiz engellenir."""
    if not IS_WIN:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        if ctypes.windll.shell32.IsUserAnAdmin():
            return False
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid))
        h = k.OpenProcess(0x1000, False, pid.value)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return True      # acilamiyorsa buyuk olasilikla yukseltilmis
        tok = wintypes.HANDLE()
        ok = ctypes.windll.advapi32.OpenProcessToken(h, 0x8, ctypes.byref(tok))   # TOKEN_QUERY
        k.CloseHandle(h)
        if not ok:
            return True
        elev = wintypes.DWORD()
        sz = wintypes.DWORD()
        ctypes.windll.advapi32.GetTokenInformation(tok, 20, ctypes.byref(elev), ctypes.sizeof(elev), ctypes.byref(sz))
        k.CloseHandle(tok)
        return bool(elev.value)
    except Exception:
        return False


UIPI_NOTE = ("\nUYARI: On plandaki pencere YONETICI yetkisiyle calisiyor; EROAI normal yetkide oldugu icin "
             "fare/klavye girdisi bu pencereye ulasmayabilir. Cozum: EROAI'yi 'Yonetici olarak calistir' ile ac.")
