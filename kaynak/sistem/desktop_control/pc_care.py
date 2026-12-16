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
import threading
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


def _watch_progress_log(ctx, log_path: str, timeout: float = 1800.0) -> None:
    """Build -65 DUZELTME (kullanici bildirimi: surucu kurma/indirme/silme gibi uzun suren
    islemler SESSIZCE beklettigi icin 'hata verdi' saniliyordu — aslinda arka planda calisiyordu
    ama HICBIR adim/yuzde gorunmuyordu). Log dosyasindaki "ILERLEME|i|toplam|baslik",
    "BITTI|mesaj", "HATA|mesaj" bicimindeki satirlari CANLI okuyup ctx.step(baslik, durum, yuzde)
    ile sohbete GERCEK zamanli adim/yuzde karti olarak yazar. Ayri bir arka plan ipliginde
    calisir; asil arac cagrisini (dispatch) BLOKLAMAZ, o aninda "arka planda basladi" doner."""

    def _watch() -> None:
        seen = 0
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
                    lines = f.readlines()
            except OSError:
                lines = []
            new_lines, seen = lines[seen:], len(lines)
            for raw in new_lines:
                line = raw.strip()
                if not line:
                    continue
                parts = line.split("|")
                tag = parts[0].strip().upper()
                if tag == "ILERLEME" and len(parts) >= 4:
                    try:
                        i, total = int(parts[1]), int(parts[2])
                    except ValueError:
                        continue
                    title = "|".join(parts[3:]).strip()
                    pct = round(i / total * 100) if total else None
                    ctx.step(title, "calisiyor", pct)
                elif tag == "BITTI":
                    msg = "|".join(parts[1:]).strip() or "Islem tamamlandi."
                    ctx.step(msg, "tamam", 100)
                    ui = getattr(ctx, "ui", None)
                    if ui:
                        try:
                            ui.write_log(f"EROAI: {msg}")
                        except Exception:
                            pass
                    return
                elif tag == "HATA":
                    msg = "|".join(parts[1:]).strip() or "Islem hata verdi."
                    ctx.step(msg, "hata", None)
                    return
            time.sleep(1.0)
        ctx.step("Zaman asimi — islem hala suruyor olabilir, Aygit Yoneticisi'nden/Windows Update'ten kontrol edin.", "hata", None)

    threading.Thread(target=_watch, daemon=True, name="sari-pc-care-progress").start()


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
        # Build -65 DUZELTME: eskiden TEK, buyuk bir toplu islem olarak (st.run_elevated ile,
        # 1500 saniyeye kadar) BLOKE eder, hicbir ilerleme gostermeden beklenirdi — kullanici
        # bunu "hata veriyor/cok bekletiyor" olarak bildirdi. Artik her surucu TEK TEK indirilip
        # kuruluyor, her adimda log dosyasina "ILERLEME|i|toplam|baslik" satiri yaziliyor;
        # _watch_progress_log bunu CANLI okuyup sohbette gercek adim/yuzde karti olarak gosterir.
        script = r"""
$s = New-Object -ComObject Microsoft.Update.Session
$q = $s.CreateUpdateSearcher().Search("IsInstalled=0 and Type='Driver'")
$total = $q.Updates.Count
if ($total -eq 0) { 'BITTI|Kurulacak surucu guncellemesi bulunamadi.'; exit 0 }
$i = 0
foreach ($u in $q.Updates) {
    $i++
    "ILERLEME|$i|$total|$($u.Title) indiriliyor"
    $u.AcceptEula()
    $c1 = New-Object -ComObject Microsoft.Update.UpdateColl
    [void]$c1.Add($u)
    $dl = $s.CreateUpdateDownloader(); $dl.Updates = $c1; [void]$dl.Download()
    "ILERLEME|$i|$total|$($u.Title) kuruluyor"
    $inst = $s.CreateUpdateInstaller(); $inst.Updates = $c1; [void]$inst.Install()
}
"BITTI|Surucu kurulumu tamamlandi ($total adet). Bazi suruculer icin bilgisayarin yeniden baslatilmasi gerekebilir."
"""
        log = os.path.join(tempfile.gettempdir(), "eroai_surucu_kurulum.txt")
        _async_elevated(script, log)
        _watch_progress_log(ctx, log)
        return "Surucu kurulumu arka planda basladi; her surucunun adimi ve yuzdesi sohbette canli gorunecek."
    if k == "system_files":
        safety.gate(tid, "pc_care", {"kind": k}, safety.Risk(safety.CONFIRM, "sistem dosyasi onarimi (sfc/DISM)"),
                    "sfc /scannow ve DISM /RestoreHealth calistirilacak (10-30 dk surebilir, yonetici izni gerekir).")
        # Build -65: artik sadece "log dosyasini kendin oku" denmiyor; bir baslangic adim karti
        # gosteriliyor ve tamamlaninca ayri bir kart + sohbet mesajiyla GERCEKTEN haber veriliyor.
        ctx.step("Sistem dosyasi onarimi basladi (sfc + DISM, 10-30 dk surebilir)", "calisiyor", 0)
        log = os.path.join(tempfile.gettempdir(), "eroai_sistem_onarim.txt")
        _async_elevated("sfc /scannow; DISM /Online /Cleanup-Image /RestoreHealth; "
                        "'BITTI|Sistem dosyasi onarimi tamamlandi.'", log)
        _watch_progress_log(ctx, log, timeout=2400)
        return f"Onarim yonetici olarak arka planda basladi; bittiginde sohbette haber verilecek (log: {log})."
    if k == "runtimes":
        safety.gate(tid, "pc_care", {"kind": k}, safety.Risk(safety.CONFIRM, "program kurulumu (winget)"),
                    "Resmi calisma zamanlari kurulacak: " + ", ".join(n for _, n in RUNTIMES))
        # Build -65 DUZELTME: eskiden tum paketler TEK bir bloke eden cagri icinde kuruluyordu,
        # hicbir ara ilerleme bildirilmiyordu. Artik tek bir yonetici betigi (TEK UAC) icinde
        # paketler SIRAYLA kuruluyor, her biri icin "ILERLEME|i|toplam|ad" satiri yaziliyor.
        total = len(RUNTIMES)
        steps = []
        for idx, (pid, name) in enumerate(RUNTIMES, start=1):
            nm = name.replace("'", "''")
            steps.append(f'"ILERLEME|{idx}|{total}|{nm} kuruluyor"')
            steps.append(f"winget install --id {pid} -e --silent --accept-package-agreements --accept-source-agreements | Out-Null")
            steps.append(f'"SONUC|{pid}|kod $LASTEXITCODE"')
        script = "\n".join(steps) + '\n"BITTI|Calisma zamani kurulumu tamamlandi (kod 0 / -1978335189 = zaten kurulu)."'
        log = os.path.join(tempfile.gettempdir(), "eroai_calisma_zamani_kurulum.txt")
        _async_elevated(script, log)
        _watch_progress_log(ctx, log)
        return "Calisma zamani kurulumu arka planda basladi; her paketin adimi ve yuzdesi sohbette canli gorunecek."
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
        ctx.step(f"{mode} baslatildi (Microsoft Defender)" + (f" — {path}" if path else ""), "calisiyor", 0)
        log = os.path.join(tempfile.gettempdir(), "eroai_virus_tarama.txt")
        sc = (f"Start-MpScan -ScanType {mode}" + (f" -ScanPath '{path}'" if path else "") +
              "; 'BITTI|Tarama tamamlandi; tehdit varsa pc_care kind=virus_status ile GERCEK listeyi gor.'"
              "; Get-MpThreat | ForEach-Object { 'TEHDIT: ' + $_.ThreatName }")
        _async_elevated(sc, log)
        _watch_progress_log(ctx, log, timeout=3600)
        return f"{mode} baslatildi (arka planda). Bittiginde sohbette haber verilecek; detay icin: {log} veya pc_care kind=virus_status."
    if k == "health":
        out = st.run_normal("Get-PhysicalDisk | ForEach-Object { 'Disk: {0} — {1} — {2}' -f $_.FriendlyName,$_.HealthStatus,$_.OperationalStatus }; "
                            "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object { 'Surucu {0} bos: {1} GB / {2} GB' -f $_.DeviceID,[math]::Round($_.FreeSpace/1GB),[math]::Round($_.Size/1GB) }; "
                            "'Calisma suresi: ' + ((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime).ToString('d\\.hh\\:mm')", 60)
        return out or "Saglik bilgisi okunamadi."
    return "Gecersiz tur. Kullanilabilir: drivers_check, drivers_install, system_files, runtimes, dll (arg=dll adi), virus_status, virus_update, virus_scan (arg=quick|full), virus_custom (arg=klasor), health."
