"""Bilgisayar bakimi: eksik surucu, calisma kitapliklari (DLL), sistem dosyasi onarimi, virus taramasi.

Ilkeler: yalnizca RESMI kaynaklar (Windows Update surucu katalogu, winget'in resmi paketleri, Microsoft Defender).
DLL dosyasi indirme sitelerinden ASLA dosya indirilmez (zararli yazilim riski); eksik DLL'in ait oldugu resmi paket kurulur.
Kurulum/onarim islemleri kullaniciya sorulur; yonetici gereken adimlarda Windows UAC penceresi cikar.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time

from . import safety, system_tweaks as st

IS_WIN = sys.platform == "win32"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

RUNTIMES = [
    ("Microsoft.VCRedist.2015+.x64", "Visual C++ 2015-2022 (x64)"),
    ("Microsoft.VCRedist.2015+.x86", "Visual C++ 2015-2022 (x86)"),
    ("Microsoft.DirectX", "DirectX son kullanici calisma zamani"),
    ("Microsoft.DotNet.DesktopRuntime.8", ".NET 8 Masaustu Calisma Zamani"),
]

DLL_HINTS = (
    (("msvcp", "vcruntime", "concrt", "vcomp", "msvcr", "ucrtbase", "api-ms-win-crt"), "Visual C++ yeniden dagitilabilir paketleri", ["Microsoft.VCRedist.2015+.x64", "Microsoft.VCRedist.2015+.x86"]),
    (("d3dx", "d3dcompiler", "xinput", "xaudio", "x3daudio", "d3dx9", "d3d9"), "DirectX calisma zamani", ["Microsoft.DirectX"]),
    (("mscoree", "hostfxr", "coreclr", "clrjit", "system.runtime"), ".NET calisma zamani", ["Microsoft.DotNet.DesktopRuntime.8"]),
    (("opencl", "nvcuda", "nvapi", "cudart", "cublas"), "Ekran karti surucusu (NVIDIA/AMD/Intel)", []),
)


def dll_advice(name: str) -> str:
    low = (name or "").lower()
    for keys, what, ids in DLL_HINTS:
        if any(k in low for k in keys):
            tip = f"Resmi paket: {', '.join(ids)} (pc_care kind=runtimes ile kurulur)." if ids else "pc_care kind=drivers_check / drivers_install veya uretici surucusu (winget: Nvidia.GeForceExperience, AMD, Intel)."
            return f"'{name}' → {what} bilesenine ait. {tip} DLL'i dll-indirme sitelerinden indirme; zararli olabilir."
    return (f"'{name}' bilinen bir sistem paketine eslesmedi. Dene: pc_care kind=system_files (sfc/DISM onarimi), ilgili programi yeniden kur, "
            "runtimes paketlerini kur. DLL dosyasini dis sitelerden indirmem.")


def _async_elevated(script: str, log: str) -> str:
    """Yonetici betigini bekletmeden baslatir; cikti `log` dosyasina yazilir."""
    d = tempfile.mkdtemp(prefix="sari_care_")
    sp = os.path.join(d, "c.ps1")
    with open(sp, "w", encoding="utf-8-sig") as f:
        f.write("& {\n" + script + "\n} *>&1 | Out-File -FilePath '" + log + "' -Encoding utf8\n")
    if st._is_admin():
        subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", sp], creationflags=_NOWIN)
    else:
        cmd = f"Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"{sp}\"'"
        subprocess.Popen(["powershell.exe", "-NoProfile", "-Command", cmd], creationflags=_NOWIN)
    return log


def run(ctx, kind: str, arg: str = "") -> str:
    k = (kind or "").strip().lower()
    if not IS_WIN:
        return "Bu arac yalnizca Windows'ta calisir."
    tid = getattr(ctx, "task_id", None)
    if k in ("drivers_check", "surucu", "suruculer"):
        out = st.run_normal("Get-CimInstance Win32_PnPEntity | Where-Object { $_.ConfigManagerErrorCode -ne 0 } | "
                            "ForEach-Object { '{0} | kod {1} | {2}' -f $_.Name, $_.ConfigManagerErrorCode, $_.DeviceID }", 90)
        return ("Sorunlu/eksik surucusu olan cihazlar (kod 28 = surucu yok, 10 = baslatilamadi, 43 = cihaz hata verdi):\n" + out) if out else \
            "Eksik veya hatali surucu gorunmuyor (Aygit Yoneticisi'nde sorunlu cihaz yok)."
    if k == "drivers_install":
        safety.gate(tid, "pc_care", {"kind": k}, safety.Risk(safety.CONFIRM, "surucu kurulumu (Windows Update)"),
                    "Windows Update surucu katalogundan eksik/guncel suruculer aranip kurulacak (yonetici izni gerekir).")
        script = r"""
$s = New-Object -ComObject Microsoft.Update.Session
$q = $s.CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver'")
if ($q.Updates.Count -eq 0) { 'Kurulacak surucu guncellemesi bulunamadi.'; exit 0 }
$c = New-Object -ComObject Microsoft.Update.UpdateColl
foreach ($u in $q.Updates) { $u.AcceptEula(); [void]$c.Add($u); ('Bulundu: ' + $u.Title) }
$d = $s.CreateUpdateDownloader(); $d.Updates = $c; [void]$d.Download()
$i = $s.CreateUpdateInstaller(); $i.Updates = $c; $r = $i.Install()
('Sonuc kodu: ' + $r.ResultCode + ' (2 = basarili); yeniden baslatma gerekli mi: ' + $r.RebootRequired)
"""
        code, out = st.run_elevated(script, 1500)
        return out or f"Surucu kurulumu tamamlandi (kod {code}); cikti yok."
    if k == "system_files":
        safety.gate(tid, "pc_care", {"kind": k}, safety.Risk(safety.CONFIRM, "sistem dosyasi onarimi (sfc/DISM)"),
                    "sfc /scannow ve DISM /RestoreHealth calistirilacak (10-30 dk surebilir, yonetici izni gerekir).")
        log = os.path.join(tempfile.gettempdir(), "sari_sistem_onarim.txt")
        _async_elevated("sfc /scannow; DISM /Online /Cleanup-Image /RestoreHealth; 'BITTI'", log)
        return f"Onarim yonetici olarak arka planda basladi. Ilerleme/sonuc: {log} (read_file ile oku; 'BITTI' yazinca tamamdir)."
    if k == "runtimes":
        safety.gate(tid, "pc_care", {"kind": k}, safety.Risk(safety.CONFIRM, "program kurulumu (winget)"),
                    "Resmi calisma zamanlari kurulacak: " + ", ".join(n for _, n in RUNTIMES))
        script = "\n".join(f"winget install --id {i} -e --silent --accept-package-agreements --accept-source-agreements; ('{i}: kod ' + $LASTEXITCODE)" for i, _ in RUNTIMES)
        code, out = st.run_elevated(script, 1500)
        return "Calisma zamani kurulumu (kod 0 / -1978335189 = zaten kurulu):\n" + (out[-900:] or "cikti yok")
    if k == "dll":
        return dll_advice(arg)
    if k == "virus_status":
        out = st.run_normal("$s=Get-MpComputerStatus; ('Koruma hizmeti: {0}; Anlik koruma: {1}; Tanim surumu: {2} ({3} gun once); Son hizli tarama: {4}; Son tam tarama: {5}' -f "
                            "$s.AMServiceEnabled,$s.RealTimeProtectionEnabled,$s.AntivirusSignatureVersion,$s.AntivirusSignatureAge,$s.QuickScanEndTime,$s.FullScanEndTime); "
                            "$t=@(Get-MpThreat); if($t.Count){ $t | ForEach-Object { 'TEHDIT: ' + $_.ThreatName + ' (id ' + $_.ThreatID + ')' } } else { 'Bilinen aktif tehdit yok.' }", 60)
        return out or "Defender durumu okunamadi (Defender kapali veya baska antivirus aktif olabilir)."
    if k == "virus_update":
        code, out = st.run_elevated("Update-MpSignature; 'Tanimlar guncellendi.'", 600)
        return out or f"Guncelleme kodu {code}."
    if k in ("virus_scan", "virus_quick", "virus_full", "virus_custom"):
        mode = "FullScan" if k == "virus_full" or "full" in (arg or "").lower() else "QuickScan"
        path = ""
        if k == "virus_custom" and arg:
            mode, path = "CustomScan", arg
        safety.gate(tid, "pc_care", {"kind": k, "arg": arg}, safety.Risk(safety.CONFIRM, "virus taramasi"),
                    f"Microsoft Defender {mode} baslatilacak" + (f" ({path})" if path else "") + " (yonetici izni gerekir).")
        log = os.path.join(tempfile.gettempdir(), "sari_virus_tarama.txt")
        sc = f"Start-MpScan -ScanType {mode}" + (f" -ScanPath '{path}'" if path else "") + "; 'TARAMA BITTI'; Get-MpThreat | ForEach-Object { 'TEHDIT: ' + $_.ThreatName }"
        _async_elevated(sc, log)
        return f"{mode} baslatildi (arka planda). Sonuc: {log} veya pc_care kind=virus_status. Tam tarama uzun surer."
    if k == "health":
        out = st.run_normal("Get-PhysicalDisk | ForEach-Object { 'Disk: {0} — {1} — {2}' -f $_.FriendlyName,$_.HealthStatus,$_.OperationalStatus }; "
                            "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object { 'Surucu {0} bos: {1} GB / {2} GB' -f $_.DeviceID,[math]::Round($_.FreeSpace/1GB),[math]::Round($_.Size/1GB) }; "
                            "'Calisma suresi: ' + ((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime).ToString('d\\.hh\\:mm')", 60)
        return out or "Saglik bilgisi okunamadi."
    return "Gecersiz tur. Kullanilabilir: drivers_check, drivers_install, system_files, runtimes, dll (arg=dll adi), virus_status, virus_update, virus_scan (arg=quick|full), virus_custom (arg=klasor), health."
