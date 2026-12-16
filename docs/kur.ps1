# SARI AI - Hizli Kurulum (Windows 10/11)
# Kullanim (PowerShell):
#   irm https://raw.githubusercontent.com/yamannerhan/erhann/main/docs/kur.ps1 | iex
# Yonetici izni GEREKMEZ. Varsa mevcut kurulumun uzerine gunceller; ayarlar ve API anahtari korunur.

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}

$Kaynak = 'https://raw.githubusercontent.com/yamannerhan/erhann/main/update/SARI_acik_kaynak.zip'
$Hedef  = Join-Path $env:LOCALAPPDATA 'Programs\SARI'
$Gecici = Join-Path $env:TEMP ('sari_kur_' + [Guid]::NewGuid().ToString('N'))

function Yaz($m, $r = 'Yellow') { Write-Host $m -ForegroundColor $r }

Clear-Host
Yaz ''
Yaz '   ==================================='
Yaz '              S A R I   A I'
Yaz '   ==================================='
Yaz '   SARI AI - Hizli Kurulum  |  Tasarim: ERHAN YAMAN' 'Gray'
Yaz ''

try {
    New-Item -ItemType Directory -Force -Path $Gecici | Out-Null
    $zip = Join-Path $Gecici 'SARI.zip'

    Yaz '[1/4] SARI indiriliyor...'
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -Uri $Kaynak -OutFile $zip -UseBasicParsing
    $ProgressPreference = 'Continue'

    Yaz '[2/4] Dosyalar aciliyor...'
    $acik = Join-Path $Gecici 'acik'
    Expand-Archive -Path $zip -DestinationPath $acik -Force
    $kok = $acik
    if (-not (Test-Path (Join-Path $kok 'BASLAT.ps1'))) {
        $alt = Get-ChildItem $acik -Directory | Where-Object { Test-Path (Join-Path $_.FullName 'BASLAT.ps1') } | Select-Object -First 1
        if ($alt) { $kok = $alt.FullName } else { throw 'Paket beklenen dosyalari icermiyor (BASLAT.ps1 yok).' }
    }

    $guncelleme = Test-Path (Join-Path $Hedef 'BASLAT.ps1')
    if ($guncelleme) { Yaz '[3/4] Mevcut kurulum bulundu, uzerine guncelleniyor (ayarlar korunuyor)...' }
    else { Yaz ('[3/4] Kuruluyor: ' + $Hedef) }

    Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($Hedef, [StringComparison]::OrdinalIgnoreCase) } | ForEach-Object { try { $_ | Stop-Process -Force } catch {} }

    New-Item -ItemType Directory -Force -Path $Hedef | Out-Null
    # Kullanici verilerine dokunma: .venv, config\*.json (api anahtari), .env
    $korunan = @('\.venv\', '\config\api_keys.json', '\.env')
    Get-ChildItem -Path $kok -Recurse -File | ForEach-Object {
        $goreli = $_.FullName.Substring($kok.Length)
        $hedefDosya = Join-Path $Hedef $goreli
        $atla = $false
        foreach ($k in $korunan) { if ($goreli -like "*$k*" -and (Test-Path $hedefDosya)) { $atla = $true } }
        if (-not $atla) {
            New-Item -ItemType Directory -Force -Path (Split-Path $hedefDosya -Parent) | Out-Null
            Copy-Item $_.FullName $hedefDosya -Force
        }
    }

    Yaz '[4/4] Kisayollar olusturuluyor...'
    $ps = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $ikon = Join-Path $Hedef 'SARI.ico'
    $ws = New-Object -ComObject WScript.Shell
    $masaustu = [Environment]::GetFolderPath('Desktop')
    $menu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
    foreach ($yol in @((Join-Path $masaustu 'SARI AI.lnk'), (Join-Path $menu 'SARI AI.lnk'))) {
        $k = $ws.CreateShortcut($yol)
        $k.TargetPath = $ps
        $k.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $Hedef 'BASLAT.ps1') + '"'
        $k.WorkingDirectory = $Hedef
        if (Test-Path $ikon) { $k.IconLocation = $ikon }
        $k.Description = 'SARI AI - ERHAN YAMAN'
        $k.Save()
    }

    Yaz ''
    Yaz '   Kurulum tamamlandi! SARI aciliyor...' 'Green'
    Yaz '   Ilk acilista gerekli bilesenler kurulur, birkac dakika surebilir.' 'Gray'
    Yaz '   Masaustundeki "SARI AI" kisayoluyla her zaman acabilirsin.' 'Gray'
    Yaz ''
    Start-Process $ps -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $Hedef 'BASLAT.ps1') + '"') -WorkingDirectory $Hedef
}
catch {
    Yaz ''
    Yaz ('   Kurulum basarisiz: ' + $_.Exception.Message) 'Red'
    Yaz '   Internet baglantini kontrol edip tekrar dene. Sorun devam ederse WhatsApp destek hattina yaz.' 'Gray'
}
finally {
    try { Remove-Item $Gecici -Recurse -Force -ErrorAction SilentlyContinue } catch {}
}
