# EROAI kaldirici (Denetim Masasi > Kaldir bunu calistirir).
param([switch]$Sessiz)
$ErrorActionPreference = "Continue"
$hedef = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Sessiz) {
    Add-Type -AssemblyName PresentationFramework
    $c = [System.Windows.MessageBox]::Show("EROAI bilgisayarindan kaldirilsin mi?`n`nAyarlar ve hafiza (data klasoru) icin ayrica sorulacak.", "EROAI Kaldir", "YesNo", "Question")
    if ($c -ne "Yes") { exit 0 }
}
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match [regex]::Escape($hedef) -and $_.ProcessId -ne $PID } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

$veriSil = $false
if (-not $Sessiz) {
    $v = [System.Windows.MessageBox]::Show("Ayarlar, hafiza ve kayitlar da silinsin mi?`n(Hayir = saklanir, yeniden kurarsan devam eder)", "EROAI Kaldir", "YesNo", "Question")
    $veriSil = ($v -eq "Yes")
}
Remove-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\EROAI" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SARI" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\EROAI.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\SARI.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("Desktop")) "EROAI.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("Desktop")) "SARI.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\EROAI.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup\SARI.lnk") -Force -ErrorAction SilentlyContinue

# Klasoru, bu betik calisirken silemeyecegimiz icin kisa gecikmeli ayri islemle sil
$tutulan = @()
if (-not $veriSil) { $tutulan = @("sistem\data", "sistem\config", ".env") }
$yedek = Join-Path $env:TEMP ("eroai_veri_" + [guid]::NewGuid().ToString("N"))
if ($tutulan.Count) {
    New-Item -ItemType Directory -Force -Path $yedek | Out-Null
    foreach ($t in $tutulan) { $p = Join-Path $hedef $t; if (Test-Path $p) { $d = Join-Path $yedek $t; New-Item -ItemType Directory -Force -Path (Split-Path $d) | Out-Null; Copy-Item $p $d -Recurse -Force } }
}
$cmd = "Start-Sleep 2; Remove-Item -LiteralPath '$hedef' -Recurse -Force -ErrorAction SilentlyContinue;"
if ($tutulan.Count) { $cmd += " New-Item -ItemType Directory -Force -Path '$hedef' | Out-Null; Copy-Item '$yedek\*' '$hedef' -Recurse -Force; Remove-Item '$yedek' -Recurse -Force;" }
Start-Process powershell -ArgumentList "-NoProfile","-WindowStyle","Hidden","-Command",$cmd
if (-not $Sessiz) { [System.Windows.MessageBox]::Show("EROAI kaldirildi.", "EROAI Kaldir") | Out-Null }
