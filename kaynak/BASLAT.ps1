# ╔══════════════════════════════════════════════════════════╗
# ║   EROAI — TEK TIKLA AC (Windows)                    ║
# ║   Ilk acilista kurar, sonra dogrudan baslatir.            ║
# ║   BASLAT.bat dosyasina cift tikla — baska islem gerekmez. ║
# ╚══════════════════════════════════════════════════════════╝

param([Parameter(ValueFromRemainingArguments = $true)] [string[]]$AppArgs)

$ErrorActionPreference = "Stop"
# Gizli calisirken hatalar sessizce kaybolmasin: pencere ile goster.
function Goster-Hata([string]$mesaj) {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [void][System.Windows.Forms.MessageBox]::Show($mesaj, "EROAI acilamadi", "OK", "Error")
    } catch { }
}
trap { Goster-Hata ("Beklenmeyen hata:`n`n" + $_.Exception.Message + "`n`nSatir: " + $_.InvocationInfo.ScriptLineNumber); exit 1 }
[Console]::OutputEncoding = [Text.Encoding]::UTF8

$ROOT_DIR = Split-Path -Parent $MyInvocation.MyCommand.Path

# Uygulama dosyalari alt klasorde mi (paylasim duzeni) yoksa yaninda mi (dev)?
if (Test-Path (Join-Path $ROOT_DIR "sistem\main.py")) {
    $APP_DIR = Join-Path $ROOT_DIR "sistem"
} else {
    $APP_DIR = $ROOT_DIR
}

$VENV_DIR = Join-Path $APP_DIR ".venv"
$VENV_PY  = Join-Path $VENV_DIR "Scripts\python.exe"
$LOG      = Join-Path $env:TEMP "jarvis_kurulum.log"

# Ilk kurulumda (sanal ortam yok) ilerleme gorunsun: gizli baslatildiysa gorunur pencerede yeniden ac.
if ((-not (Test-Path $VENV_PY)) -and ($AppArgs -notcontains "-Gorunur")) {
    Start-Process -FilePath "powershell.exe" -WindowStyle Normal -ArgumentList @("-NoProfile","-ExecutionPolicy","Bypass","-File",('"' + $PSCommandPath + '"'),"-Gorunur")
    exit 0
}
$MIN_MINOR = 11

function Test-PyVersion([string]$exe) {
    if (-not $exe) { return $false }
    try {
        & $exe -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, $MIN_MINOR) else 1)" 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Find-Python {
    # 1) py launcher — en guvenilir yol
    foreach ($v in @("-3.12", "-3.11", "-3.13", "-3")) {
        try {
            $out = & py $v -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out -and (Test-PyVersion $out)) { return $out.Trim() }
        } catch { }
    }
    # 2) PATH uzerindeki python
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd -and (Test-PyVersion $cmd.Source)) { return $cmd.Source }
    }
    # 3) Bilinen kurulum yollari
    $roots = @("$env:LOCALAPPDATA\Programs\Python", "$env:PROGRAMFILES", "${env:PROGRAMFILES(X86)}", "C:\")
    foreach ($r in $roots) {
        if (-not (Test-Path $r)) { continue }
        $found = Get-ChildItem $r -Filter "Python3*" -Directory -ErrorAction SilentlyContinue |
                 Sort-Object Name -Descending
        foreach ($d in $found) {
            $cand = Join-Path $d.FullName "python.exe"
            if ((Test-Path $cand) -and (Test-PyVersion $cand)) { return $cand }
        }
    }
    return $null
}

# ── Kurulu mu? (venv var + Python 3.11+) ──────────────────────
$NEED_INSTALL = $true
if ((Test-Path $VENV_PY) -and (Test-PyVersion $VENV_PY)) { $NEED_INSTALL = $false }

# requirements.txt degistiyse (ornegin yeni ozellik paketleri) mevcut kurulumu da guncelle
$REQ_FILE  = Join-Path $APP_DIR "requirements.txt"
$REQ_STAMP = Join-Path $VENV_DIR ".req_hash"
$REQ_HASH  = ""
try { $REQ_HASH = (Get-FileHash $REQ_FILE -Algorithm SHA256).Hash } catch { }
$NEED_PKG_UPDATE = $false
if ((-not $NEED_INSTALL) -and $REQ_HASH) {
    $oldHash = ""
    if (Test-Path $REQ_STAMP) { $oldHash = (Get-Content $REQ_STAMP -Raw).Trim() }
    if ($oldHash -ne $REQ_HASH) { $NEED_PKG_UPDATE = $true }
}

# ══════════════════════════════════════════════════════════════
#  KURULUM (yalnizca ilk acilista veya eksik/eski kurulumda)
# ══════════════════════════════════════════════════════════════
if ($NEED_INSTALL) {
    Start-Transcript -Path $LOG -Force | Out-Null
    Clear-Host
    Write-Host ""
    Write-Host "╔══════════════════════════════════════════════════════════╗" -ForegroundColor Cyan
    Write-Host "║      EROAI  ILK KURULUM       —  Lutfen bekleyin        ║" -ForegroundColor Cyan
    Write-Host "╚══════════════════════════════════════════════════════════╝" -ForegroundColor Cyan
    Write-Host ""

    # 1) Python 3.11+
    $PYTHON = Find-Python
    if (-not $PYTHON) {
        Write-Host "Python 3.11+ bulunamadi. Kuruluyor (bir kerelik)..." -ForegroundColor Yellow
        $winget = Get-Command winget -ErrorAction SilentlyContinue
        if ($winget) {
            winget install --id Python.Python.3.12 --scope user `
                --accept-package-agreements --accept-source-agreements `
                --silent --disable-interactivity
            # Tek satir olmali: PowerShell satir sonundaki '+' ile devam etmiyor.
            $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
            $PYTHON = Find-Python
        }
    }
    if (-not $PYTHON) {
        Write-Host ""
        Write-Host "Python 3.11+ kurulamadi." -ForegroundColor Red
        Write-Host "https://www.python.org/downloads/ adresinden Python 3.12'yi kur"
        Write-Host "('Add python.exe to PATH' kutusunu ISARETLE) ve BASLAT.bat'a tekrar cift tikla."
        Stop-Transcript | Out-Null
        Read-Host "Kapatmak icin Enter'a bas"
        exit 1
    }
    Write-Host ("Python: " + (& $PYTHON --version 2>&1)) -ForegroundColor Green

    # 2) Sanal ortam
    if ((Test-Path $VENV_DIR) -and -not (Test-PyVersion $VENV_PY)) {
        Write-Host "Eski kurulum yenileniyor..." -ForegroundColor Yellow
        Remove-Item $VENV_DIR -Recurse -Force
    }
    if (-not (Test-Path $VENV_DIR)) {
        Write-Host "Sanal ortam olusturuluyor..."
        & $PYTHON -m venv $VENV_DIR
    }

    # 3) Paketler
    # Not: Windows'ta pyaudio icin hazir wheel var, PortAudio derlemek gerekmez.
    Write-Host "Paketler yukleniyor (birkac dakika)..."
    & $VENV_PY -m pip install --upgrade pip --quiet
    & $VENV_PY -m pip install -r (Join-Path $APP_DIR "requirements.txt") --quiet
    if ($LASTEXITCODE -ne 0) {
        Write-Host ""
        Write-Host "Paket kurulumu basarisiz. Internetini kontrol et, tekrar dene." -ForegroundColor Red
        Write-Host "Sorun surerse su dosyayi gonder: $LOG"
        Stop-Transcript | Out-Null
        Read-Host "Kapatmak icin Enter'a bas"
        exit 1
    }

    if ($REQ_HASH) { Set-Content -Path $REQ_STAMP -Value $REQ_HASH -Encoding ASCII }

    # 4) Masaustu kisayolu
    Write-Host "Masaustu kisayolu ekleniyor..."
    Push-Location $APP_DIR
    try { & $VENV_PY "make_shortcut.py" } catch { } finally { Pop-Location }

    Write-Host ""
    Write-Host "Kurulum tamam! EROAI baslatiliyor..." -ForegroundColor Green
    Stop-Transcript | Out-Null
    Start-Sleep -Seconds 1
}

# ══════════════════════════════════════════════════════════════
#  PAKET GUNCELLEME (yalnizca requirements.txt degistiyse)
#  Basarisiz olursa uygulama yine de acilir; eski ozellikler calismaya devam eder.
# ══════════════════════════════════════════════════════════════
if ($NEED_PKG_UPDATE) {
    Write-Host ""
    Write-Host "ERHAN AI: yeni ozellik paketleri kuruluyor (bir kerelik, 1-3 dk)..." -ForegroundColor Cyan
    & $VENV_PY -m pip install -r $REQ_FILE --quiet
    if ($LASTEXITCODE -eq 0) {
        Set-Content -Path $REQ_STAMP -Value $REQ_HASH -Encoding ASCII
    } else {
        Write-Host "Bazi paketler kurulamadi (internet?). Mevcut ozellikler calisir; bilgisayar kontrolu icin tekrar dene." -ForegroundColor Yellow
    }
}

# ══════════════════════════════════════════════════════════════
#  OTOMATIK YONETICI DEVRI (varsa, kullanici "yonetici_otomatik kur" ile actiysa)
#  Ayarlar/config/eroai_settings.json'daki admin_autostart=true VE Gorev Zamanlayicisi'nda
#  EROAI_YoneticiBaslat gorevi KAYITLIYSA: su an yonetici DEGILSEK, UAC SORMADAN o gorev
#  uzerinden yonetici olarak yeniden baslatilir (schtasks /run) ve bu normal (yonetici
#  olmayan) surec kapanir. Ayar kapaliysa veya gorev kayitli degilse davranis DEGISMEZ.
# ══════════════════════════════════════════════════════════════
try {
    $isAdminNow = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltinRole]::Administrator)
    if (-not $isAdminNow) {
        $ayarDosya = Join-Path $APP_DIR "config\eroai_settings.json"
        if (-not (Test-Path $ayarDosya)) { $ayarDosya = Join-Path $APP_DIR "config\sari_settings.json" }
        $adminAcik = $false
        if (Test-Path $ayarDosya) {
            try { $adminAcik = [bool](Get-Content $ayarDosya -Raw | ConvertFrom-Json).admin_autostart } catch { }
        }
        if ($adminAcik) {
            $gorevVarMi = $false
            try { schtasks /query /tn "EROAI_YoneticiBaslat" 2>$null | Out-Null; $gorevVarMi = ($LASTEXITCODE -eq 0) } catch { }
            if (-not $gorevVarMi) {
                try { schtasks /query /tn "SARI_YoneticiBaslat" 2>$null | Out-Null; $gorevVarMi = ($LASTEXITCODE -eq 0) } catch { }
                $eskiGorevAdi = "SARI_YoneticiBaslat"
            } else {
                $eskiGorevAdi = "EROAI_YoneticiBaslat"
            }
            if ($gorevVarMi) {
                Write-Host "Otomatik yonetici baslatma acik — UAC sormadan yonetici olarak baslatiliyor..." -ForegroundColor Cyan
                schtasks /run /tn $eskiGorevAdi | Out-Null
                if ($LASTEXITCODE -eq 0) {
                    Start-Sleep -Seconds 1
                    exit 0   # yonetici surec devraldi; bu (normal) surec kapanir
                }
                Write-Host "Yonetici gorevi baslatilamadi, normal (yonetici olmayan) baslatiliyor..." -ForegroundColor Yellow
            }
        }
    }
} catch { }

# ══════════════════════════════════════════════════════════════
#  BASLAT
# ══════════════════════════════════════════════════════════════
Set-Location $APP_DIR
Clear-Host
Write-Host "EROAI baslatiliyor..." -ForegroundColor Cyan
# Konsol penceresi acmadan baslat (pythonw). Hata ayiklamak icin: EROAI_KONSOL=1 veya -Konsol
$VENV_PYW = Join-Path $VENV_DIR "Scripts\pythonw.exe"
$konsol = ($env:EROAI_KONSOL -eq "1") -or ($AppArgs -contains "-Konsol") -or ($AppArgs -contains "--konsol")
$AppArgs = @($AppArgs | Where-Object { $_ -ne "-Konsol" -and $_ -ne "--konsol" -and $_ -ne "-Gorunur" })
if ((-not $konsol) -and (Test-Path $VENV_PYW)) {
    # Konsolsuz baslat; main.py cikti/hatalari kendisi %LOCALAPPDATA%\EROAI\eroai_log.txt dosyasina yazar.
    $logDosya = Join-Path $env:LOCALAPPDATA "EROAI\eroai_log.txt"
    $oncekiBoyut = 0
    try { if (Test-Path $logDosya) { $oncekiBoyut = (Get-Item $logDosya).Length } } catch { }
    $arg = "main.py"
    if ($AppArgs -and $AppArgs.Count -gt 0) { $arg = "main.py " + ($AppArgs -join " ") }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = [string]$VENV_PYW
    $psi.Arguments = [string]$arg
    $psi.WorkingDirectory = [string]$APP_DIR
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $pr = [System.Diagnostics.Process]::Start($psi)
    # 15 sn icinde kapandiysa nedenini GORUNUR pencerede goster (sessiz kapanma yok)
    if ($pr -and $pr.WaitForExit(15000)) {
        $hataMetni = ""
        try {
            if (Test-Path $logDosya) {
                $tum = Get-Content $logDosya -Raw -Encoding UTF8
                if ($tum.Length -gt $oncekiBoyut) { $tum = $tum.Substring([Math]::Min($oncekiBoyut, $tum.Length)) }
                $satirlar = @($tum -split "`n" | Where-Object { $_.Trim() })
                $hataMetni = ($satirlar | Select-Object -Last 14) -join "`n"
            }
        } catch { }
        if (($pr.ExitCode -ne 0) -or ($hataMetni -match "Traceback|Error|Exception")) {
            Goster-Hata ("EROAI baslatilamadi (cikis kodu " + $pr.ExitCode + ").`n`n" + $hataMetni + "`n`nTam kayit: " + $logDosya + "`nBu metni gelistiriciye gonderebilirsin.")
        }
    }
} elseif ($AppArgs -and $AppArgs.Count -gt 0) {
    & $VENV_PY "main.py" @AppArgs
} else {
    & $VENV_PY "main.py"
}
