"""Kullanicinin ACIKCA istedigi sistem bilesenlerini kapatma/kaldirma (ve geri alma).

Guvenlik ilkeleri:
 * Her uygulama/geri alma kullaniciya ayrintili sorulur — "Tam Yetki" modunda bile (guvenligi dusuren islemler).
 * Yonetici gerekiyorsa Windows UAC penceresi acilir (EROAI UAC'yi atlatmaz).
 * Islemden once geri yukleme noktasi denenir; her islem denetim kaydina yazilir.
 * Sonuc islemden SONRA ayri bir kontrol betigiyle dogrulanir; basarisizsa dogru soylenir (sahte basari yok).
 * Windows'un kendi korumalari (Defender "Kurcalama Korumasi", Edge'in bazi bolgelerde kaldirilamamasi) asilmaz.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time

IS_WIN = sys.platform == "win32"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_REG = "New-Item -Path '{p}' -Force | Out-Null; Set-ItemProperty -Path '{p}' -Name '{n}' -Value {v} -Type {t} -Force"
_REGDEL = "Remove-ItemProperty -Path '{p}' -Name '{n}' -ErrorAction SilentlyContinue"


def _set(p, n, v, t="DWord"):
    return _REG.format(p=p, n=n, v=v, t=t)


def _del(p, n):
    return _REGDEL.format(p=p, n=n)


CATALOG: dict = {
    "smartscreen": dict(
        title="SmartScreen", aliases=("smartscreen", "smart screen", "akilli ekran"),
        info="Windows, Edge ve Store icin SmartScreen (zararli indirme/site uyarisi) kapanir.",
        apply="; ".join([
            _set("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\System", "EnableSmartScreen", 0),
            _set("HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer", "SmartScreenEnabled", "'Off'", "String"),
            _set("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Edge", "SmartScreenEnabled", 0),
        ]),
        undo="; ".join([
            _del("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\System", "EnableSmartScreen"),
            _set("HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer", "SmartScreenEnabled", "'Warn'", "String"),
            _del("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Edge", "SmartScreenEnabled"),
        ]),
        check="(Get-ItemProperty 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\System' -ErrorAction SilentlyContinue).EnableSmartScreen -eq 0",
        risk="Zararli dosya/site uyarilari gelmez.",
    ),
    "defender": dict(
        title="Microsoft Defender (anlik koruma ve hizmetler)", aliases=("defender", "windows defender", "antivirus", "virus korumasi", "antivirüs"),
        info="Anlik koruma, bulut korumasi ve ornek gonderme kapanir; Defender ilkesi 'devre disi' yazilir. "
             "NOT: Windows Guvenligi > 'Kurcalama Korumasi' (Tamper Protection) ACIKSA Windows bunu engeller; once onu sen kapatmalisin.",
        pre="if ((Get-MpComputerStatus -ErrorAction SilentlyContinue).IsTamperProtected) { Write-Output 'TAMPER'; exit 3 }",
        apply="Set-MpPreference -DisableRealtimeMonitoring $true -DisableBehaviorMonitoring $true -DisableIOAVProtection $true "
              "-DisableScriptScanning $true -MAPSReporting 0 -SubmitSamplesConsent 2; "
              + _set("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows Defender", "DisableAntiSpyware", 1)
              + "; " + _set("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows Defender\\Real-Time Protection", "DisableRealtimeMonitoring", 1),
        undo="Set-MpPreference -DisableRealtimeMonitoring $false -DisableBehaviorMonitoring $false -DisableIOAVProtection $false -DisableScriptScanning $false -MAPSReporting 2 -SubmitSamplesConsent 1; "
             + _del("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows Defender", "DisableAntiSpyware")
             + "; " + _del("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows Defender\\Real-Time Protection", "DisableRealtimeMonitoring"),
        check="(Get-MpPreference).DisableRealtimeMonitoring -eq $true",
        risk="Bilgisayar virus/fidye yazilimina karsi korumasiz kalir. Baska bir antivirus kurmanı öneririm.",
    ),
    "windows_update": dict(
        title="Windows Update (otomatik guncelleme)", aliases=("windows update", "guncelleme", "güncelleme", "otomatik guncelleme", "wuauserv"),
        info="Otomatik guncelleme ilkesi kapanir; Windows Update ve Update Orchestrator hizmetleri durdurulup devre disi birakilir.",
        apply=_set("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\WindowsUpdate\\AU", "NoAutoUpdate", 1)
              + "; Stop-Service wuauserv,UsoSvc -Force -ErrorAction SilentlyContinue; Set-Service wuauserv -StartupType Disabled; Set-Service UsoSvc -StartupType Disabled",
        undo=_del("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\WindowsUpdate\\AU", "NoAutoUpdate")
             + "; Set-Service wuauserv -StartupType Manual; Set-Service UsoSvc -StartupType Manual; Start-Service wuauserv -ErrorAction SilentlyContinue",
        check="(Get-Service wuauserv).StartType -eq 'Disabled'",
        risk="Guvenlik yamalari gelmez; bilgisayar zamanla acik kalir.",
    ),
    "edge": dict(
        title="Microsoft Edge (kaldir)", aliases=("edge", "microsoft edge"),
        info="Edge resmi kaldirici (setup.exe --uninstall --force-uninstall) ile kaldirilir ve yeniden kurulmasi engellenir. "
             "EROAI'nin kendi tarayicisi Edge veya Chrome kullanir: Chrome kurulu degilse once Chrome kurulmali. "
             "Bazi Windows surumlerinde Edge sistem bileseni oldugu icin kaldirma reddedilebilir; sonucu dogrulayip dürüstçe bildiririm.",
        pre="$ch = @(Get-ChildItem \"${env:ProgramFiles(x86)}\\Google\\Chrome\\Application\\chrome.exe\",\"$env:ProgramFiles\\Google\\Chrome\\Application\\chrome.exe\" -ErrorAction SilentlyContinue); if (-not $ch) { Write-Output 'CHROMEYOK' }",
        apply="$s = Get-ChildItem \"${env:ProgramFiles(x86)}\\Microsoft\\Edge\\Application\\*\\Installer\\setup.exe\" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1; "
              "if (-not $s) { Write-Output 'EDGEYOK'; exit 0 }; "
              + _set("HKLM:\\SOFTWARE\\Microsoft\\EdgeUpdate", "DoNotUpdateToEdgeWithChromium", 1) + "; "
              "Start-Process $s.FullName -ArgumentList '--uninstall --system-level --verbose-logging --force-uninstall' -Wait",
        undo="winget install --id Microsoft.Edge -e --silent --accept-package-agreements --accept-source-agreements; " + _del("HKLM:\\SOFTWARE\\Microsoft\\EdgeUpdate", "DoNotUpdateToEdgeWithChromium"),
        check="-not (Test-Path \"${env:ProgramFiles(x86)}\\Microsoft\\Edge\\Application\\msedge.exe\")",
        risk="Edge'e bagli pencereler/WebView bilesenleri etkilenebilir.",
    ),
    "onedrive": dict(
        title="OneDrive (kaldir)", aliases=("onedrive", "one drive"),
        info="OneDrive kaldirici calisir (dosyalarin yerel klasorde kalir).",
        apply="taskkill /f /im OneDrive.exe 2>$null; $u = \"$env:SystemRoot\\SysWOW64\\OneDriveSetup.exe\"; if (-not (Test-Path $u)) { $u = \"$env:SystemRoot\\System32\\OneDriveSetup.exe\" }; Start-Process $u -ArgumentList '/uninstall' -Wait",
        undo="winget install --id Microsoft.OneDrive -e --silent --accept-package-agreements --accept-source-agreements",
        check="-not (Test-Path \"$env:LOCALAPPDATA\\Microsoft\\OneDrive\\OneDrive.exe\")",
        risk="Bulutla esitleme durur.",
    ),
    "copilot": dict(
        title="Windows Copilot", aliases=("copilot", "windows copilot"),
        info="Copilot ilkesi ile kapatilir.",
        apply=_set("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\WindowsCopilot", "TurnOffWindowsCopilot", 1),
        undo=_del("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\WindowsCopilot", "TurnOffWindowsCopilot"),
        check="(Get-ItemProperty 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\WindowsCopilot' -ErrorAction SilentlyContinue).TurnOffWindowsCopilot -eq 1",
        risk="Dusuk.",
    ),
    "telemetry": dict(
        title="Telemetri / veri toplama", aliases=("telemetri", "telemetry", "veri toplama", "diagtrack"),
        info="Tani verisi ilkesi en dusuge cekilir, DiagTrack hizmeti kapatilir.",
        apply=_set("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\DataCollection", "AllowTelemetry", 0)
              + "; Stop-Service DiagTrack -Force -ErrorAction SilentlyContinue; Set-Service DiagTrack -StartupType Disabled",
        undo=_del("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Windows\\DataCollection", "AllowTelemetry") + "; Set-Service DiagTrack -StartupType Automatic; Start-Service DiagTrack -ErrorAction SilentlyContinue",
        check="(Get-Service DiagTrack).StartType -eq 'Disabled'",
        risk="Dusuk.",
    ),
    "widgets": dict(
        title="Pencere Ogeleri (Widgets) ve haberler", aliases=("widgets", "widget", "pencere ogeleri", "haberler"),
        info="Gorev cubugu Widgets ve haber akisi kapanir.",
        apply=_set("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Dsh", "AllowNewsAndInterests", 0),
        undo=_del("HKLM:\\SOFTWARE\\Policies\\Microsoft\\Dsh", "AllowNewsAndInterests"),
        check="(Get-ItemProperty 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Dsh' -ErrorAction SilentlyContinue).AllowNewsAndInterests -eq 0",
        risk="Dusuk.",
    ),
    "bing_search": dict(
        title="Baslat menusunde web/Bing aramasi", aliases=("bing", "web aramasi", "baslat aramasi"),
        info="Baslat menusu aramasinda web sonuclari kapanir.",
        apply=_set("HKCU:\\Software\\Policies\\Microsoft\\Windows\\Explorer", "DisableSearchBoxSuggestions", 1),
        undo=_del("HKCU:\\Software\\Policies\\Microsoft\\Windows\\Explorer", "DisableSearchBoxSuggestions"),
        check="(Get-ItemProperty 'HKCU:\\Software\\Policies\\Microsoft\\Windows\\Explorer' -ErrorAction SilentlyContinue).DisableSearchBoxSuggestions -eq 1",
        risk="Dusuk.",
    ),
    "fast_startup": dict(
        title="Hizli baslatma", aliases=("hizli baslatma", "fast startup", "hizli onyukleme"),
        info="Hizli baslatma kapanir (tam kapanis/acilis olur).",
        apply=_set("HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Power", "HiberbootEnabled", 0),
        undo=_set("HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Power", "HiberbootEnabled", 1),
        check="(Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Power').HiberbootEnabled -eq 0",
        risk="Acilis biraz yavaslayabilir.",
    ),
}


def resolve(name: str):
    """Serbest metinden katalog kimligi bulur."""
    low = (name or "").strip().lower().translate(str.maketrans("ığüşöçİ", "igusocI")).replace("_", " ")
    for k, v in CATALOG.items():
        if low == k or low == k.replace("_", " "):
            return k
    for k, v in CATALOG.items():
        for a in v["aliases"]:
            a2 = a.translate(str.maketrans("ığüşöçİ", "igusocI"))
            if a2 and a2 in low:
                return k
    return None


def listing() -> str:
    return "\n".join(f"{k}: {v['title']} — {v['info'][:110]}" for k, v in CATALOG.items())


def _is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def run_elevated(script: str, timeout: int = 300) -> tuple[int, str]:
    """PowerShell betigini YONETICI olarak calistirir (UAC penceresi cikar). (cikis_kodu, cikti)."""
    d = tempfile.mkdtemp(prefix="sari_tweak_")
    sp, op = os.path.join(d, "t.ps1"), os.path.join(d, "out.txt")
    body = f"$ErrorActionPreference='Continue'\ntry {{\n{script}\n}} catch {{ Write-Output ('HATA: ' + $_.Exception.Message) }}\n"
    with open(sp, "w", encoding="utf-8-sig") as f:
        f.write("& {\n" + body + "} *>&1 | Out-File -FilePath '" + op + "' -Encoding utf8\nexit $LASTEXITCODE\n")
    ps = "powershell.exe"
    args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", sp]
    try:
        if _is_admin():
            p = subprocess.run([ps] + args, capture_output=True, text=True, timeout=timeout, creationflags=_NOWIN)
            code = p.returncode
        else:
            cmd = f"$p = Start-Process {ps} -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"{sp}\"'; exit $p.ExitCode"
            p = subprocess.run([ps, "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=timeout, creationflags=_NOWIN)
            code = p.returncode
            if p.returncode != 0 and not os.path.exists(op):
                return 1223, "Yonetici izni (UAC) verilmedi veya pencere acilamadi."
    except subprocess.TimeoutExpired:
        return 124, "Zaman asimi."
    try:
        out = open(op, encoding="utf-8-sig", errors="replace").read().strip()
    except Exception:
        out = ""
    return code, out


def run_normal(script: str, timeout: int = 60) -> str:
    try:
        p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                           capture_output=True, text=True, timeout=timeout, creationflags=_NOWIN, errors="replace")
        return (p.stdout or "").strip()
    except Exception:
        return ""


def apply(ctx, ident: str, undo: bool = False, runner=None, checker=None, confirm=None) -> str:
    """Bir ayari uygular/geri alir. runner/checker/confirm test icin degistirilebilir."""
    from . import safety, store

    key = resolve(ident)
    if not key:
        return "Taninmayan ayar. Kullanilabilir:\n" + listing()
    t = CATALOG[key]
    if not IS_WIN and runner is None:
        return "Bu arac yalnizca Windows'ta calisir."
    verb = "GERI ALMA" if undo else "UYGULAMA"
    msg = (f"{t['title']} — {verb}\n\n{t['info']}\n\nRisk: {t['risk']}\n\n"
           "Islemden once geri yukleme noktasi denenir; yonetici (UAC) izni istenir. "
           f"Geri almak istersen 'bunu geri al' demen yeterli. Devam edilsin mi?")
    ask = confirm or safety.confirm
    ok = bool(ask(f"EROAI — Sistem degisikligi ({t['title']})", msg))
    store.log_audit(getattr(ctx, "task_id", None), "system_tweak", {"id": key, "undo": undo},
                    f"ONAY {'VERILDI' if ok else 'REDDEDILDI'} (sistem degisikligi, ozel onay)", safety.CONFIRM, ok)
    if not ok:
        return "Kullanici onaylamadi; hicbir sey degistirilmedi."
    run = runner or run_elevated
    pre = t.get("pre", "") if not undo else ""
    script = ""
    if not undo:
        script += ("try { Checkpoint-Computer -Description 'EROAI oncesi' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop } catch { }\n")
    if pre:
        script += pre + "\n"
    script += (t["undo"] if undo else t["apply"])
    code, out = run(script)
    if "TAMPER" in out:
        return ("Windows Guvenligi'nde 'Kurcalama Korumasi' (Tamper Protection) ACIK; Windows bunu disaridan kapatmama izin vermez. "
                "Windows Guvenligi > Virus ve tehdit korumasi > Ayarlari yonet > Kurcalama Korumasi'ni KAPAT, sonra tekrar iste.")
    if "CHROMEYOK" in out:
        return "Chrome kurulu degil; Edge'i kaldirirsan tarayici kalmaz. Once install_dev_tool/winget ile Google.Chrome kur, sonra tekrar iste."
    if code == 1223:
        return out
    if "EDGEYOK" in out:
        return "Edge zaten kurulu degil."
    chk = (checker or (lambda s: run_normal(f"try {{ if ({s}) {{ 'EVET' }} else {{ 'HAYIR' }} }} catch {{ 'HATA' }}")))(t["check"])
    applied = "EVET" in str(chk)
    good = (applied and not undo) or ((not applied) and undo)
    store.log_audit(getattr(ctx, "task_id", None), "system_tweak", {"id": key, "undo": undo, "sonuc": chk}, "tamamlandi" if good else "dogrulanamadi", safety.CONFIRM, good)
    if good:
        return f"{t['title']}: {'geri alindi' if undo else 'uygulandi'} (kontrol betigiyle dogrulandi). Bazi degisiklikler yeniden baslatmada tam etkili olur."
    return (f"{t['title']}: islem calisti ama sonuc DOGRULANAMADI (kontrol: {chk or 'yok'}). Cikti: {out[:300] or 'bos'}. "
            "Windows bu bileseni kisitliyor olabilir; baska bir yol gerekiyorsa kullaniciya acikla.")


def uninstall_app(ctx, name: str, confirm=None, runner=None) -> str:
    """winget ile program kaldirir (kullanici onayiyla)."""
    from . import safety, store

    n = (name or "").strip()
    if not n or any(c in n for c in ";|&`$<>\"'\n"):
        return "Gecersiz program adi."
    ok = bool((confirm or safety.confirm)("EROAI — Program kaldir", f"'{n}' programi winget ile KALDIRILACAK. Devam edilsin mi?"))
    store.log_audit(getattr(ctx, "task_id", None), "uninstall_app", {"name": n}, f"ONAY {'VERILDI' if ok else 'REDDEDILDI'}", safety.CONFIRM, ok)
    if not ok:
        return "Kullanici onaylamadi."
    code, out = (runner or run_elevated)(f"winget uninstall --name '{n}' --silent --accept-source-agreements --disable-interactivity")
    return f"winget sonucu (kod {code}): {out[-400:] or 'cikti yok'}"
