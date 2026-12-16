# EROAI Kurulum Sihirbazi — animasyonlu, tamamen Turkce. Yonetici izni GEREKMEZ.
# Bu dosya EROAI_Kurulum.bat icine gomulur (kurulum\yap_setup.py ile); $global:EroaiPayload = base64 zip.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.Windows.Forms.Application]::EnableVisualStyles()
Add-Type -Namespace EroaiWin -Name Kabuk -MemberDefinition '[System.Runtime.InteropServices.DllImport("shell32.dll")] public static extern void SHChangeNotify(int e, uint f, System.IntPtr a, System.IntPtr b);'

$SURUM = '3.0 PRO'
$script:Hedef = Join-Path $env:LOCALAPPDATA 'Programs\EROAI'
$script:Faz = 'hos'
$script:GecisT = 0.0
$script:Aci = 0.0
$script:Yuzde = 0.0
$script:Gosterilen = 0.0
$script:Durum = 'Hazırlanıyor...'
$script:TikT = 0.0
$script:Hata = ''
$script:Kurulan = ''
$rnd = New-Object System.Random

if (-not $global:EroaiPayload) { [System.Windows.Forms.MessageBox]::Show('Kurulum verisi bulunamadı. Dosya bozulmuş olabilir; yeniden indirin.', 'EROAI Kurulum') | Out-Null; exit 1 }
$zipBytes = [Convert]::FromBase64String($global:EroaiPayload)
$zipStream = New-Object System.IO.MemoryStream(, $zipBytes)
$zip = New-Object System.IO.Compression.ZipArchive($zipStream, [System.IO.Compression.ZipArchiveMode]::Read)

$build = '1'
$vEntry = $zip.GetEntry('sistem/version.py')
if ($vEntry) {
    $sr = New-Object System.IO.StreamReader($vEntry.Open()); $vt = $sr.ReadToEnd(); $sr.Close()
    if ($vt -match 'BUILD\s*=\s*"([^"]+)"') { $build = $Matches[1] }
}
$logo = $null
$lEntry = $zip.GetEntry('kurulum/eroai.png')
if ($lEntry) {
    $ms = New-Object System.IO.MemoryStream; $st = $lEntry.Open(); $st.CopyTo($ms); $st.Close()
    $logo = [System.Drawing.Image]::FromStream($ms)
}

# ---------- renkler / yazi tipleri (mavi -- EROAI'nin kendi uygulama icindeki varsayilan
# "safir" temasiyla AYNI RGB degerleri; eskiden burasi altin/sari idi) ----------
function Renk($a, $r, $g, $b) { return [System.Drawing.Color]::FromArgb($a, $r, $g, $b) }
$altin = Renk 255 58 160 255
$altin2 = Renk 255 108 192 255
$yazi = Renk 255 244 241 232
$soluk = Renk 255 169 164 150
$fBaslik = New-Object System.Drawing.Font('Segoe UI Semibold', 21)
$fMetin = New-Object System.Drawing.Font('Segoe UI', 11)
$fKalin = New-Object System.Drawing.Font('Segoe UI Semibold', 11)
$fBuyuk = New-Object System.Drawing.Font('Segoe UI Black', 30)
$fYuzde = New-Object System.Drawing.Font('Segoe UI Semibold', 26)
$fKucuk = New-Object System.Drawing.Font('Segoe UI', 9)

# ---------- parcaciklar ----------
$parcalar = @()
for ($i = 0; $i -lt 34; $i++) {
    $parcalar += @{ x = $rnd.Next(0, 250); y = $rnd.Next(0, 480); v = (0.25 + $rnd.NextDouble() * 0.9); s = (1.5 + $rnd.NextDouble() * 3.0); a = $rnd.Next(60, 200) }
}

# ---------- form ----------
$form = New-Object System.Windows.Forms.Form
$form.Text = 'EROAI Kurulum'
$form.FormBorderStyle = 'None'
$form.StartPosition = 'CenterScreen'
$form.ClientSize = New-Object System.Drawing.Size(760, 480)
$form.BackColor = Renk 255 14 12 9
$form.ForeColor = $yazi
$form.Font = $fMetin
$form.ShowInTaskbar = $true
$flags = [System.Reflection.BindingFlags]'Instance,NonPublic'
[System.Windows.Forms.Control].GetProperty('DoubleBuffered', $flags).SetValue($form, $true, $null)
try {
    $ie = $zip.GetEntry('kurulum/eroai.ico')
    if ($ie) { $ims = New-Object System.IO.MemoryStream; $ist = $ie.Open(); $ist.CopyTo($ims); $ist.Close(); $ims.Position = 0; $form.Icon = New-Object System.Drawing.Icon($ims) }
} catch {}

function Yuvarlak($w, $h, $r) {
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = $r * 2
    $p.AddArc(0, 0, $d, $d, 180, 90); $p.AddArc($w - $d, 0, $d, $d, 270, 90)
    $p.AddArc($w - $d, $h - $d, $d, $d, 0, 90); $p.AddArc(0, $h - $d, $d, $d, 90, 90); $p.CloseFigure()
    return $p
}
$form.Region = New-Object System.Drawing.Region((Yuvarlak 760 480 18))

# surukleme
$script:SurX = 0; $script:SurY = 0; $script:Surukle = $false
$form.Add_MouseDown({ if ($_.Y -lt 60) { $script:Surukle = $true; $script:SurX = $_.X; $script:SurY = $_.Y } })
$form.Add_MouseMove({ if ($script:Surukle) { $form.Left += $_.X - $script:SurX; $form.Top += $_.Y - $script:SurY } })
$form.Add_MouseUp({ $script:Surukle = $false })

# ---------- kontroller ----------
function Dugme($metin, $x, $y, $w) {
    $b = New-Object System.Windows.Forms.Button
    $b.Text = $metin; $b.Location = New-Object System.Drawing.Point($x, $y); $b.Size = New-Object System.Drawing.Size($w, 38)
    $b.FlatStyle = 'Flat'; $b.FlatAppearance.BorderColor = $altin; $b.FlatAppearance.BorderSize = 1
    $b.BackColor = Renk 255 26 22 14; $b.ForeColor = $yazi; $b.Font = $fKalin; $b.Cursor = [System.Windows.Forms.Cursors]::Hand
    $b.FlatAppearance.MouseOverBackColor = Renk 255 20 48 76
    $form.Controls.Add($b)
    return $b
}
$bGeri = Dugme '‹ Geri' 290 416 100
$bIleri = Dugme 'İleri ›' 540 416 190
$bIptal = Dugme 'İptal' 400 416 100
$bIleri.BackColor = Renk 255 15 70 130

$kutu = New-Object System.Windows.Forms.TextBox
$kutu.Text = $script:Hedef; $kutu.Location = New-Object System.Drawing.Point(290, 175); $kutu.Size = New-Object System.Drawing.Size(335, 28)
$kutu.BackColor = Renk 255 26 22 14; $kutu.ForeColor = $yazi; $kutu.BorderStyle = 'FixedSingle'; $kutu.Font = $fMetin
$form.Controls.Add($kutu)
$bGez = Dugme 'Gözat' 635 171 95
$bGez.Size = New-Object System.Drawing.Size(95, 32)
$kApi = New-Object System.Windows.Forms.TextBox
$kApi.Location = New-Object System.Drawing.Point(290, 190); $kApi.Size = New-Object System.Drawing.Size(440, 28)
$kApi.BackColor = Renk 255 26 22 14; $kApi.ForeColor = $yazi; $kApi.BorderStyle = 'FixedSingle'; $kApi.Font = $fMetin
$kApi.UseSystemPasswordChar = $true
$form.Controls.Add($kApi)
$kApi.Visible = $false
$cMasa = New-Object System.Windows.Forms.CheckBox
$cMasa.Text = 'Masaüstüne kısayol oluştur'; $cMasa.Checked = $true; $cMasa.Location = New-Object System.Drawing.Point(290, 225); $cMasa.Size = New-Object System.Drawing.Size(440, 28)
$cMasa.ForeColor = $yazi; $cMasa.BackColor = [System.Drawing.Color]::Transparent; $form.Controls.Add($cMasa)
$cOto = New-Object System.Windows.Forms.CheckBox
$cOto.Text = 'Windows açılınca EROAI otomatik başlasın'; $cOto.Checked = $false; $cOto.Location = New-Object System.Drawing.Point(290, 258); $cOto.Size = New-Object System.Drawing.Size(440, 28)
$cOto.ForeColor = $yazi; $cOto.BackColor = [System.Drawing.Color]::Transparent; $form.Controls.Add($cOto)
$cBaslat = New-Object System.Windows.Forms.CheckBox
$cBaslat.Text = 'EROAI''yı şimdi başlat'; $cBaslat.Checked = $true; $cBaslat.Location = New-Object System.Drawing.Point(290, 330); $cBaslat.Size = New-Object System.Drawing.Size(440, 28)
$cBaslat.ForeColor = $yazi; $cBaslat.BackColor = [System.Drawing.Color]::Transparent; $form.Controls.Add($cBaslat)
$cSes = New-Object System.Windows.Forms.CheckBox
$cSes.Text = 'Sesli anlatım'; $cSes.Checked = $true; $cSes.Location = New-Object System.Drawing.Point(290, 395); $cSes.Size = New-Object System.Drawing.Size(420, 24)
$cSes.ForeColor = $soluk; $cSes.BackColor = [System.Drawing.Color]::Transparent; $cSes.Visible = $false; $form.Controls.Add($cSes)
# ---------- sesli anlatim: yalnizca Gemini dogal Turkce ses (Windows/Ingilizce robot ses KULLANILMAZ) ----------
$script:Ses = $null; $script:SesTr = $false
# Gemini dogal ses (anahtar dogrulaninca): arka planda uretilir ve calinir; olmazsa Windows sesine duser.
$script:GKey = ''
$script:GKilit = New-Object object
[AppDomain]::CurrentDomain.SetData('eroai_gen', 0)
$script:GSesBlok = {
    param($anahtar, $metin, $kilit, $nesil)
    function Gunluk($s) { try { Add-Content -Path (Join-Path $env:TEMP 'eroai_kurulum_ses.txt') -Value ((Get-Date -Format 'HH:mm:ss') + ' ' + $s) -Encoding UTF8 } catch {} }
    [System.Threading.Monitor]::Enter($kilit)
    try {
        if ([AppDomain]::CurrentDomain.GetData('eroai_gen') -ne $nesil) { return }
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            # Model adi surume gore degisebildigi icin once hesabin TTS modellerini bul, sonra sirayla dene.
            $modeller = [AppDomain]::CurrentDomain.GetData('eroai_ttsmodel')
            if (-not $modeller) {
                $modeller = @()
                try {
                    $l = Invoke-RestMethod -Uri 'https://generativelanguage.googleapis.com/v1beta/models?pageSize=200' -Headers @{ 'x-goog-api-key' = $anahtar } -TimeoutSec 20
                    $modeller = @($l.models | Where-Object { $_.name -match 'tts' -and ($_.supportedGenerationMethods -contains 'generateContent') } | ForEach-Object { $_.name -replace '^models/', '' })
                } catch { Gunluk ('model listesi alinamadi: ' + $_.Exception.Message) }
                $modeller = @($modeller | Sort-Object { if ($_ -match 'flash') { 0 } else { 1 } })
                if ($modeller.Count -eq 0) { $modeller = @('gemini-2.5-flash-preview-tts', 'gemini-2.5-pro-preview-tts') }
                [AppDomain]::CurrentDomain.SetData('eroai_ttsmodel', $modeller)
            }
            $pcm = $null
            foreach ($mdl in $modeller) {
                foreach ($ses in @('Kore', 'Aoede')) {
                    try {
                        $govde = @{ contents = @(@{ parts = @(@{ text = $metin }) })
                                    generationConfig = @{ responseModalities = @('AUDIO'); speechConfig = @{ languageCode = 'tr-TR'; voiceConfig = @{ prebuiltVoiceConfig = @{ voiceName = $ses } } } } } | ConvertTo-Json -Depth 10
                        $r = Invoke-RestMethod -Method Post -Uri ('https://generativelanguage.googleapis.com/v1beta/models/' + $mdl + ':generateContent') -Headers @{ 'x-goog-api-key' = $anahtar } -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($govde)) -TimeoutSec 40
                        $pcm = [Convert]::FromBase64String([string]$r.candidates[0].content.parts[0].inlineData.data)
                        if ($pcm -and $pcm.Length -gt 1000) { break }
                    } catch { Gunluk ($mdl + '/' + $ses + ' hata: ' + $_.Exception.Message); $pcm = $null }
                }
                if ($pcm) { break }
            }
            if (-not $pcm) { Gunluk 'ses uretilemedi; sessiz kaliniyor (Ingilizce yedek ses kullanilmaz)'; return }
            $ms = New-Object System.IO.MemoryStream
            $bw = New-Object System.IO.BinaryWriter($ms)
            $bw.Write([Text.Encoding]::ASCII.GetBytes('RIFF')); $bw.Write([int](36 + $pcm.Length)); $bw.Write([Text.Encoding]::ASCII.GetBytes('WAVEfmt '))
            $bw.Write([int]16); $bw.Write([int16]1); $bw.Write([int16]1); $bw.Write([int]24000); $bw.Write([int]48000); $bw.Write([int16]2); $bw.Write([int16]16)
            $bw.Write([Text.Encoding]::ASCII.GetBytes('data')); $bw.Write([int]$pcm.Length); $bw.Write($pcm); $bw.Flush(); $ms.Position = 0
            if ([AppDomain]::CurrentDomain.GetData('eroai_gen') -ne $nesil) { return }
            $sp = New-Object System.Media.SoundPlayer($ms)
            [AppDomain]::CurrentDomain.SetData('eroai_sp', $sp)
            $sp.PlaySync()
        } catch { Gunluk ('beklenmeyen hata: ' + $_.Exception.Message) }
    } finally { [System.Threading.Monitor]::Exit($kilit) }
}
function Soyle([string]$m, [bool]$temizle = $false) {
    if (-not $cSes.Checked) { return }
    if ($temizle) {
        [AppDomain]::CurrentDomain.SetData('eroai_gen', ([int][AppDomain]::CurrentDomain.GetData('eroai_gen') + 1))
        try { $eski = [AppDomain]::CurrentDomain.GetData('eroai_sp'); if ($eski) { $eski.Stop() } } catch {}
        try { if ($script:Ses) { $script:Ses.SpeakAsyncCancelAll() } } catch {}
    }
    # Yabancı sözcükler İngilizce okunmasın: Türkçe okunuşla değiştir
    $m = $m -replace 'Python', 'Paytın' -replace 'API', 'ey pi ay' -replace 'Gemini', 'Cemini' -replace 'EROAI', 'Eroai' -replace 'ERHAN YAMAN', 'Erhan Yaman'
    if ($script:GKey) {
        try {
            $ps = [powershell]::Create()
            [void]$ps.AddScript($script:GSesBlok.ToString()).AddArgument($script:GKey).AddArgument($m).AddArgument($script:GKilit).AddArgument([int][AppDomain]::CurrentDomain.GetData('eroai_gen'))
            [void]$ps.BeginInvoke()
            return
        } catch {}
    }
    # Gemini anahtari yoksa robot gibi Windows sesi KULLANILMAZ (sessiz kalir); dogal ses anahtar dogrulaninca baslar.
}
$bGez.Add_Click({
    $d = New-Object System.Windows.Forms.FolderBrowserDialog
    $d.Description = 'EROAI''nın kurulacağı klasörü seçin'
    if ($d.ShowDialog() -eq 'OK') { $kutu.Text = Join-Path $d.SelectedPath 'EROAI' }
})
$bX = New-Object System.Windows.Forms.Label
$bX.Text = '✕'; $bX.ForeColor = $soluk; $bX.BackColor = [System.Drawing.Color]::Transparent; $bX.Font = $fKalin; $bX.AutoSize = $false
$bX.Size = New-Object System.Drawing.Size(34, 28); $bX.Location = New-Object System.Drawing.Point(718, 8); $bX.TextAlign = 'MiddleCenter'; $bX.Cursor = [System.Windows.Forms.Cursors]::Hand
$bX.Add_Click({ if ($script:Faz -ne 'kur') { $form.Close() } })
$bX.Add_MouseEnter({ $bX.ForeColor = $altin })
$bX.Add_MouseLeave({ $bX.ForeColor = $soluk })
$form.Controls.Add($bX)

function Faz-Ayarla($f) {
    $script:Faz = $f; $script:GecisT = 0.0
    $kutu.Visible = ($f -eq 'sec'); $bGez.Visible = ($f -eq 'sec'); $cMasa.Visible = ($f -eq 'sec'); $cOto.Visible = ($f -eq 'sec')
    $cBaslat.Visible = ($f -eq 'bit')
    $cSes.Visible = ($f -eq 'hos')
    $cSes.Text = 'Doğal sesle anlatım (API anahtarı girilince başlar)'
    $kApi.Visible = ($f -eq 'api')
    $bGeri.Visible = ($f -eq 'sec' -or $f -eq 'api')
    $bIptal.Visible = ($f -eq 'hos' -or $f -eq 'sec' -or $f -eq 'api')
    $bIleri.Visible = ($f -ne 'kur')
    $bIleri.Enabled = $true
    switch ($f) { 'hos' { $bIleri.Text = 'İleri ›' } 'sec' { $bIleri.Text = 'İleri ›' } 'api' { $bIleri.Text = 'Kur' } 'bit' { $bIleri.Text = 'Bitir'; $script:TikT = 0.0 } 'hata' { $bIleri.Text = 'Kapat'; $bIleri.Visible = $true } }
    switch ($f) {
        'hos' { Soyle 'Merhaba, hoş geldiniz. Ben EROAI, kişisel yapay zekâ asistanınız. ERHAN YAMAN tarafından tasarlandım ve geliştirildim. Kurulumu birlikte yapacağız. Devam etmek için İleri düğmesine basın.' $true }
        'sec' { Soyle 'Önce kurulum klasörünü ve kısayol seçeneklerini seçin. Hazırsanız İleri deyin.' $true }
        'api' { Soyle 'Şimdi Gemini API anahtarınızı yapıştırın. İleri dediğinizde anahtarı Google üzerinden kontrol edeceğim. İsterseniz boş bırakıp ilk açılışta da girebilirsiniz.' $true }
        'kur' { Soyle 'Kurulum başlıyor. Dosyalar kopyalanacak, Python ve gerekli paketler kurulacak, sonra kısayollar oluşturulacak. Birkaç dakika sürebilir, lütfen bekleyin.' $true }
        'bit' { Soyle 'Kurulum başarıyla tamamlandı. EROAI kullanıma hazır. Masaüstündeki simgeye tıklayarak beni açabilirsiniz. ERHAN YAMAN tarafından üretildim. İyi kullanımlar.' $true }
        'hata' { Soyle 'Kurulum başarısız oldu. Ekrandaki hata mesajını okuyup bana ya da geliştiriciye iletebilirsiniz.' $true }
    }
    $form.Invalidate()
}

# ---------- cizim ----------
$form.Add_Paint({
    $g = $_.Graphics
    $g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'ClearTypeGridFit'; $g.InterpolationMode = 'HighQualityBicubic'
    # arka plan
    $rect = [System.Drawing.Rectangle]::new(0, 0, 760, 480)
    $bg = New-Object System.Drawing.Drawing2D.LinearGradientBrush($rect, (Renk 255 7 10 14), (Renk 255 8 22 36), [single]55.0)
    $g.FillRectangle($bg, $rect); $bg.Dispose()
    # sol sahne
    $sol = [System.Drawing.Rectangle]::new(0, 0, 250, 480)
    $sb = New-Object System.Drawing.Drawing2D.LinearGradientBrush($sol, (Renk 255 7 16 26), (Renk 255 5 8 10), [single]90.0)
    $g.FillRectangle($sb, $sol); $sb.Dispose()
    foreach ($p in $parcalar) {
        $br = New-Object System.Drawing.SolidBrush((Renk $p.a 58 160 255))
        $g.FillEllipse($br, [single]$p.x, [single]$p.y, [single]$p.s, [single]$p.s); $br.Dispose()
    }
    $cx = 125.0; $cy = 175.0
    # nabiz atan isik
    $nab = 0.5 + 0.5 * [Math]::Sin($script:Aci / 18.0)
    for ($k = 0; $k -lt 5; $k++) {
        $rr = 92.0 + $k * 6.0 + $nab * 6.0
        $pen = New-Object System.Drawing.Pen((Renk ([int](34 - $k * 6)) 58 160 255), 3.0)
        $g.DrawEllipse($pen, [single]($cx - $rr), [single]($cy - $rr), [single]($rr * 2), [single]($rr * 2)); $pen.Dispose()
    }
    # donen yaylar
    $yayR = 84.0
    $pen1 = New-Object System.Drawing.Pen($altin, 4.0); $pen1.StartCap = 'Round'; $pen1.EndCap = 'Round'
    $pen2 = New-Object System.Drawing.Pen((Renk 200 108 192 255), 2.0); $pen2.StartCap = 'Round'; $pen2.EndCap = 'Round'
    $g.DrawArc($pen1, [single]($cx - $yayR), [single]($cy - $yayR), [single]($yayR * 2), [single]($yayR * 2), [single]$script:Aci, 80.0)
    $g.DrawArc($pen1, [single]($cx - $yayR), [single]($cy - $yayR), [single]($yayR * 2), [single]($yayR * 2), [single]($script:Aci + 180), 80.0)
    $g.DrawArc($pen2, [single]($cx - $yayR - 9), [single]($cy - $yayR - 9), [single](($yayR + 9) * 2), [single](($yayR + 9) * 2), [single](-1.6 * $script:Aci), 120.0)
    $pen1.Dispose(); $pen2.Dispose()
    if ($logo) { $g.DrawImage($logo, [single]($cx - 62), [single]($cy - 62), [single]124, [single]124) }
    # ad
    $fmt = New-Object System.Drawing.StringFormat; $fmt.Alignment = 'Center'
    $g.DrawString('EROAI', $fBuyuk, (New-Object System.Drawing.SolidBrush($altin)), [System.Drawing.RectangleF]::new(0, 292, 250, 56), $fmt)
    $g.DrawString("Kişisel Yapay Zekâ Asistanı", $fKucuk, (New-Object System.Drawing.SolidBrush($soluk)), [System.Drawing.RectangleF]::new(0, 350, 250, 20), $fmt)
    $g.DrawString("Tasarım: ERHAN YAMAN", $fKucuk, (New-Object System.Drawing.SolidBrush($soluk)), [System.Drawing.RectangleF]::new(0, 370, 250, 20), $fmt)
    $g.DrawString("v$SURUM  •  yapı $build", $fKucuk, (New-Object System.Drawing.SolidBrush((Renk 255 120 115 100))), [System.Drawing.RectangleF]::new(0, 440, 250, 20), $fmt)

    # sag icerik (kayarak gelir)
    $t = [Math]::Min(1.0, $script:GecisT); $e = 1 - [Math]::Pow(1 - $t, 3)
    $ox = [single]((1 - $e) * 36); $al = [int](255 * $e)
    $bBas = New-Object System.Drawing.SolidBrush((Renk $al 58 160 255))
    $bYaz = New-Object System.Drawing.SolidBrush((Renk $al 244 241 232))
    $bSol = New-Object System.Drawing.SolidBrush((Renk $al 169 164 150))
    $x0 = 290 + $ox
    switch ($script:Faz) {
        'hos' {
            $g.DrawString('EROAI Kurulumuna Hoş Geldiniz', $fBaslik, $bBas, [System.Drawing.PointF]::new($x0, 70))
            $g.DrawString("Bu sihirbaz EROAI'yı bilgisayarınıza kuracak.`n`n   ✦  Başlat Menüsü ve Masaüstü kısayolu`n   ✦  Denetim Masası'nda EROAI kaydı`n   ✦  Yönetici izni gerekmez`n   ✦  Ayarlarınız güncellemede korunur`n`nDevam etmek için İleri'ye tıklayın.", $fMetin, $bYaz, [System.Drawing.RectangleF]::new($x0, 125, 440, 260))
        }
        'sec' {
            $g.DrawString('Kurulum Seçenekleri', $fBaslik, $bBas, [System.Drawing.PointF]::new($x0, 70))
            $g.DrawString('Kurulum klasörü:', $fKalin, $bYaz, [System.Drawing.PointF]::new($x0, 140))
            $g.DrawString("Python ve gerekli paketler bu sihirbazda, pencere açılmadan kurulur; bir sonraki adımda Gemini API anahtarınız istenir.", $fKucuk, $bSol, [System.Drawing.RectangleF]::new($x0, 310, 430, 50))
        }
        'api' {
            $g.DrawString('Gemini API Anahtarı', $fBaslik, $bBas, [System.Drawing.PointF]::new($x0, 70))
            $g.DrawString("EROAI'nın sesi ve zekâsı Google Gemini ile çalışır. Anahtarını buraya yapıştır; kurulum bitince EROAI doğrudan açılır.", $fMetin, $bYaz, [System.Drawing.RectangleF]::new($x0, 125, 440, 56))
            $g.DrawString("Anahtarı ücretsiz almak için: aistudio.google.com/apikey`nAnahtar yalnızca bu bilgisayarda saklanır, kimseyle paylaşılmaz. Boş bırakırsan EROAI ilk açılışta sorar.", $fKucuk, $bSol, [System.Drawing.RectangleF]::new($x0, 235, 440, 80))
        }
        'kur' {
            $g.DrawString('EROAI Kuruluyor...', $fBaslik, $bBas, [System.Drawing.PointF]::new($x0, 70))
            $g.DrawString($script:Durum, $fMetin, $bYaz, [System.Drawing.RectangleF]::new($x0, 130, 440, 40))
            $g.DrawString(('%' + [int]$script:Gosterilen), $fYuzde, $bBas, [System.Drawing.PointF]::new($x0, 190))
            # ilerleme cubugu
            $bx = 290; $by = 280; $bw = 440; $bh = 16
            $zem = New-Object System.Drawing.SolidBrush((Renk 255 16 22 30))
            $g.FillPath($zem, (Yuvarlak2 $bx $by $bw $bh 8))
            $dolu = [int]($bw * $script:Gosterilen / 100.0)
            if ($dolu -gt 12) {
                $gr = New-Object System.Drawing.Drawing2D.LinearGradientBrush([System.Drawing.Rectangle]::new($bx, $by, [Math]::Max(2, $dolu), $bh), (Renk 255 31 122 224), (Renk 255 108 192 255), [single]0.0)
                $g.FillPath($gr, (Yuvarlak2 $bx $by $dolu $bh 8)); $gr.Dispose()
                # akan parilti
                $sx = $bx + (($script:Aci * 3.0) % ($dolu + 60)) - 40
                $kl = [System.Drawing.Rectangle]::new($bx, $by, $dolu, $bh)
                $g.SetClip((Yuvarlak2 $bx $by $dolu $bh 8))
                $sh = New-Object System.Drawing.Drawing2D.LinearGradientBrush([System.Drawing.Rectangle]::new([int]$sx, $by, 40, $bh), (Renk 0 255 255 255), (Renk 120 255 255 255), [single]0.0)
                $g.FillRectangle($sh, [int]$sx, $by, 40, $bh); $sh.Dispose()
                $g.ResetClip()
            }
            $zem.Dispose()
        }
        'bit' {
            $g.DrawString('Kurulum Tamamlandı', $fBaslik, $bBas, [System.Drawing.PointF]::new($x0, 70))
            $g.DrawString("EROAI başarıyla kuruldu.`n`n   ✦  Başlat Menüsü ve Masaüstünde EROAI kısayolu var`n   ✦  Denetim Masası > Programlar ve Özellikler'de görünür`n   ✦  Gemini API anahtarını ilk açılışta arayüz ister", $fMetin, $bYaz, [System.Drawing.RectangleF]::new($x0, 125, 440, 170))
            # animasyonlu onay isareti (sol sahnede, logonun altinda degil: sag ust)
            $tt = [Math]::Min(1.0, $script:TikT)
            $penT = New-Object System.Drawing.Pen((Renk 255 55 224 106), 5.0); $penT.StartCap = 'Round'; $penT.EndCap = 'Round'; $penT.LineJoin = 'Round'
            $ccx = 690.0; $ccy = 90.0
            $g.DrawArc($penT, [single]($ccx - 24), [single]($ccy - 24), 48.0, 48.0, -90.0, [single](360.0 * [Math]::Min(1.0, $tt * 1.6)))
            if ($tt -gt 0.55) {
                $q = ($tt - 0.55) / 0.45
                $p1 = [System.Drawing.PointF]::new([single]($ccx - 11), [single]($ccy + 1))
                $p2 = [System.Drawing.PointF]::new([single]($ccx - 3), [single]($ccy + 10))
                $p3 = [System.Drawing.PointF]::new([single]($ccx + 13), [single]($ccy - 9))
                if ($q -lt 0.4) { $m = $q / 0.4; $g.DrawLine($penT, $p1, [System.Drawing.PointF]::new([single]($p1.X + ($p2.X - $p1.X) * $m), [single]($p1.Y + ($p2.Y - $p1.Y) * $m))) }
                else { $m = ($q - 0.4) / 0.6; $g.DrawLine($penT, $p1, $p2); $g.DrawLine($penT, $p2, [System.Drawing.PointF]::new([single]($p2.X + ($p3.X - $p2.X) * $m), [single]($p2.Y + ($p3.Y - $p2.Y) * $m))) }
            }
            $penT.Dispose()
        }
        'hata' {
            $g.DrawString('Kurulum Başarısız', $fBaslik, (New-Object System.Drawing.SolidBrush((Renk $al 255 90 80))), [System.Drawing.PointF]::new($x0, 70))
            $g.DrawString(("Bir sorun oluştu:`n`n" + $script:Hata), $fMetin, $bYaz, [System.Drawing.RectangleF]::new($x0, 125, 440, 250))
        }
    }
    $bBas.Dispose(); $bYaz.Dispose(); $bSol.Dispose()
})

function Yuvarlak2($x, $y, $w, $h, $r) {
    $p = New-Object System.Drawing.Drawing2D.GraphicsPath
    $d = [Math]::Min($r * 2, [Math]::Min($w, $h))
    $p.AddArc($x, $y, $d, $d, 180, 90); $p.AddArc($x + $w - $d, $y, $d, $d, 270, 90)
    $p.AddArc($x + $w - $d, $y + $h - $d, $d, $d, 0, 90); $p.AddArc($x, $y + $h - $d, $d, $d, 90, 90); $p.CloseFigure()
    return $p
}

# ---------- animasyon zamanlayicisi ----------
$zaman = New-Object System.Windows.Forms.Timer
$zaman.Interval = 16
$zaman.Add_Tick({
    $script:Aci = ($script:Aci + 2.4) % 3600
    $script:GecisT += 0.05
    if ($script:Faz -eq 'bit') { $script:TikT += 0.022 }
    $fark = $script:Yuzde - $script:Gosterilen
    if ([Math]::Abs($fark) -gt 0.05) { $script:Gosterilen += $fark * 0.12 } else { $script:Gosterilen = $script:Yuzde }
    foreach ($p in $parcalar) {
        $p.y -= $p.v
        $p.x += [Math]::Sin(($script:Aci + $p.y) / 25.0) * 0.25
        if ($p.y -lt -6) { $p.y = 486; $p.x = $rnd.Next(0, 250) }
    }
    $form.Invalidate()
})
$zaman.Start()

# ---------- kurulum ----------
function Adim($yuzde, $metin) {
    $script:Yuzde = $yuzde; $script:Durum = $metin
    $t0 = Get-Date
    while (((Get-Date) - $t0).TotalMilliseconds -lt 220) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 10 }
}

function Kur {
    param([string]$hedef, [bool]$masaustu, [bool]$otoBaslat, [string]$apiAnahtar = '')
    Adim 4 'Klasör hazırlanıyor...'
    Soyle 'Dosyalar kopyalanıyor.'
    New-Item -ItemType Directory -Force -Path $hedef | Out-Null

    $korunan = @('sistem/config/', 'sistem/data/', '.env', 'erhan_desktop.db', 'eroai_settings.json', 'sari_settings.json', 'api_keys.json')
    $girdiler = @($zip.Entries | Where-Object { $_.Name -ne '' })
    $n = $girdiler.Count; $i = 0
    foreach ($e in $girdiler) {
        $i++
        $yol = Join-Path $hedef ($e.FullName -replace '/', '\')
        $atla = $false
        foreach ($k in $korunan) { if ((($e.FullName -like ($k + '*')) -or ($e.Name -eq $k)) -and (Test-Path $yol)) { $atla = $true } }
        if (-not $atla) {
            New-Item -ItemType Directory -Force -Path (Split-Path $yol) | Out-Null
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($e, $yol, $true)
        }
        $script:Yuzde = 5 + 40.0 * $i / $n
        $script:Durum = 'Dosyalar kopyalanıyor...  ' + $e.Name
        if (($i % 2) -eq 0) { [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 18 }
    }
    Copy-Item (Join-Path $hedef 'kurulum\kaldir.ps1') (Join-Path $hedef 'kaldir.ps1') -Force

    # ---- API anahtari ----
    if ($apiAnahtar) {
        try {
            $cfgDir = Join-Path $hedef 'sistem\config'
            New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null
            $cfgYol = Join-Path $cfgDir 'api_keys.json'
            $cfg = @{}
            if (Test-Path $cfgYol) { try { $o = Get-Content $cfgYol -Raw -Encoding UTF8 | ConvertFrom-Json; $o.PSObject.Properties | ForEach-Object { $cfg[$_.Name] = $_.Value } } catch {} }
            $cfg['gemini_api_key'] = $apiAnahtar
            [System.IO.File]::WriteAllText($cfgYol, ($cfg | ConvertTo-Json), (New-Object System.Text.UTF8Encoding($false)))
        } catch {}
    }

    # ---- Python + paketler (pencere acmadan, ilerleme bu sihirbazda) ----
    Soyle 'Python ve gerekli paketler kuruluyor. Bu adım birkaç dakika sürebilir.'
    $appDir = Join-Path $hedef 'sistem'
    if (-not (Test-Path (Join-Path $appDir 'main.py'))) { $appDir = $hedef }
    $venvDir = Join-Path $appDir '.venv'; $venvPy = Join-Path $venvDir 'Scripts\python.exe'
    $sade = {
        param($exe, $argler, $metin, $y0, $y1, $log)
        $script:Durum = $metin
        $out = Join-Path $env:TEMP 'eroai_kurulum_cikti.txt'; $err = Join-Path $env:TEMP 'eroai_kurulum_hata.txt'
        Remove-Item $out, $err -Force -ErrorAction SilentlyContinue
        # cmd /c ile calistir: cikti dosyalara yazilir, pencere acilmaz, cikis kodu guvenilir okunur.
        $komut = '/c ""' + $exe + '" ' + ($argler -join ' ') + ' > "' + $out + '" 2> "' + $err + '""'
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $env:ComSpec; $psi.Arguments = $komut
        $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true; $psi.WindowStyle = 'Hidden'
        $pr = [System.Diagnostics.Process]::Start($psi)
        $t0 = Get-Date; $son = ''; $say = 0
        while (-not $pr.HasExited) {
            [System.Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 40
            $sn = ((Get-Date) - $t0).TotalSeconds
            $script:Yuzde = $y0 + ($y1 - $y0) * (1 - [Math]::Exp(-$sn / 60.0))
            $say++
            if (($say % 25) -eq 0) {
                try { $l = Get-Content $out -Tail 1 -ErrorAction SilentlyContinue; if ($l -and $l.Length -gt 3) { $son = ([string]$l).Trim() } } catch {}
                if ($son) { $script:Durum = $metin + "`n" + $(if ($son.Length -gt 60) { $son.Substring(0, 60) + '...' } else { $son }) }
            }
        }
        $pr.WaitForExit()
        return [int]$pr.ExitCode
    }
    $importTam = {
        $k = & $sade $venvPy @('-c', '"import google.genai, pyaudio, psutil, PIL, requests, cryptography, win32api, mss"') 'Kurulum denetleniyor...' 88 89
        return ($k -eq 0)
    }
    function Py-Bul([string[]]$surumler) {
        foreach ($v in $surumler) {
            try {
                $o = & py ('-' + $v) -c 'import sys; print(sys.executable)' 2>$null
                if ($LASTEXITCODE -eq 0 -and $o) { return ([string]$o).Trim() }
            } catch {}
        }
        foreach ($r in @("$env:LOCALAPPDATA\Programs\Python", $env:PROGRAMFILES, "C:\")) {
            if (-not (Test-Path $r)) { continue }
            foreach ($d in (Get-ChildItem $r -Filter 'Python3*' -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending)) {
                $c = Join-Path $d.FullName 'python.exe'
                if (-not (Test-Path $c)) { continue }
                foreach ($v in $surumler) { if ($d.Name -like ('Python' + $v.Replace('.', '') + '*')) { return $c } }
            }
        }
        return $null
    }
    function Py-Minor($exe) { try { $m = & $exe -c 'import sys; print(sys.version_info[1])' 2>$null; return [int]$m } catch { return 0 } }
    # PyAudio (mikrofon) hazir paketi 3.12'ye kadar var: once 3.12 / 3.11 tercih edilir.
    if ((Test-Path $venvPy) -and ((Py-Minor $venvPy) -gt 12)) {
        Adim 46 'Eski sanal ortam yenileniyor (Python 3.12 uyumu)...'
        try { Remove-Item $venvDir -Recurse -Force -ErrorAction Stop } catch {}
    }
    if (-not (Test-Path $venvPy)) {
        Adim 46 'Python aranıyor...'
        $py = Py-Bul @('3.12', '3.11')
        if (-not $py) {
            if (Get-Command winget -ErrorAction SilentlyContinue) {
                [void](& $sade 'winget' @('install', '--id', 'Python.Python.3.12', '-e', '--silent', '--accept-package-agreements', '--accept-source-agreements') 'Python 3.12 kuruluyor (resmi kaynak, bir kerelik)...' 46 54)
                $py = Py-Bul @('3.12', '3.11')
            }
        }
        if (-not $py) { $py = Py-Bul @('3.13', '3.14') }
        if (-not $py) { throw 'Python bulunamadı ve otomatik kurulamadı. https://www.python.org/downloads/ adresinden Python 3.12 kurun (Add to PATH işaretli), sonra bu kurulumu yeniden çalıştırın.' }
        $kod = & $sade $py @('-m', 'venv', ('"' + $venvDir + '"')) 'Sanal ortam hazırlanıyor...' 54 58
        if ($kod -ne 0 -or -not (Test-Path $venvPy)) { throw 'Python sanal ortamı oluşturulamadı.' }
    }
    $req = Join-Path $appDir 'requirements.txt'
    if ((Test-Path $venvPy) -and (Test-Path $req)) {
        [void](& $sade $venvPy @('-m', 'pip', 'install', '--upgrade', 'pip', '--quiet', '--disable-pip-version-check') 'Paket yöneticisi güncelleniyor...' 58 60)
        $kod = & $sade $venvPy @('-m', 'pip', 'install', '-r', ('"' + $req + '"'), '--prefer-binary', '--disable-pip-version-check', '--no-input') 'Paketler kuruluyor (birkaç dakika sürebilir)...' 60 84
        $basarisiz = @()
        $tamam = (& $importTam)
        if (-not $tamam) {
            # Toplu kurulum olmadiysa paketleri tek tek dene; hangisinin sorun cikardigini bul.
            $satirlar = @(Get-Content $req -Encoding UTF8 | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith('#') })
            $k = 0
            foreach ($sat in $satirlar) {
                $k++
                if ($sat -match 'sys_platform\s*==\s*"win32"') { $sat = ($sat -split ';')[0].Trim() } elseif ($sat -match ';') { continue }
                $kod2 = & $sade $venvPy @('-m', 'pip', 'install', $sat, '--prefer-binary', '--disable-pip-version-check', '--no-input') ('Paket kuruluyor: ' + $sat) (84 + 5.0 * $k / [Math]::Max(1, $satirlar.Count)) (85 + 5.0 * $k / [Math]::Max(1, $satirlar.Count))
                if ($kod2 -ne 0) { $basarisiz += $sat }
            }
            $zorunlu = @('google-genai', 'pyaudio', 'psutil', 'Pillow', 'requests', 'cryptography', 'pywin32', 'mss')
            $kritik = @($basarisiz | Where-Object { $b = $_.ToLower(); ($zorunlu | Where-Object { $b.StartsWith($_.ToLower()) }).Count -gt 0 })
            if (($kritik.Count -gt 0) -and -not (& $importTam)) {
                $ayrinti = ''
                try { $ayrinti = ((Get-Content (Join-Path $env:TEMP 'eroai_kurulum_hata.txt') -Tail 4 -ErrorAction SilentlyContinue) + (Get-Content (Join-Path $env:TEMP 'eroai_kurulum_cikti.txt') -Tail 2 -ErrorAction SilentlyContinue) | ForEach-Object { ([string]$_).Trim() } | Where-Object { $_ }) -join ' | ' } catch {}
                if ($ayrinti.Length -gt 330) { $ayrinti = $ayrinti.Substring(0, 330) + '...' }
                throw ('Şu paketler kurulamadı: ' + ($kritik -join ', ') + "`nİnternet bağlantınızı kontrol edip kurulumu yeniden çalıştırın.`n`nAyrıntı: " + $ayrinti)
            }
            $script:KurulamayanOpsiyonel = $basarisiz
        }
        try { Set-Content -Path (Join-Path $venvDir '.req_hash') -Value (Get-FileHash $req -Algorithm SHA256).Hash -Encoding ASCII } catch {}
    }

    Soyle 'Paketler hazır. Kısayollar oluşturuluyor.'
    Adim 90 'Simge hazırlanıyor...'
    $ico = Join-Path $hedef 'EROAI_simge_2026.ico'          # yeni dosya adi → Windows eski simgeyi onbellekten kullanmaz
    Copy-Item (Join-Path $hedef 'kurulum\eroai.ico') $ico -Force

    Adim 92 'Eski kısayollar temizleniyor...'
    $masa = [Environment]::GetFolderPath('Desktop')
    $masaOrtak = [Environment]::GetFolderPath('CommonDesktopDirectory')
    $menu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
    foreach ($d in @($masa, $masaOrtak, $menu)) {
        foreach ($ad in @('EROAI*.lnk', 'SARI*.lnk', 'JARVIS*.lnk', 'ERHAN*.lnk')) {
            Get-ChildItem -Path $d -Filter $ad -ErrorAction SilentlyContinue | ForEach-Object { try { Remove-Item $_.FullName -Force } catch {} }
        }
    }

    Adim 94 'Kısayollar oluşturuluyor...'
    $ws = New-Object -ComObject WScript.Shell
    $kisayol = {
        param($yol)
        $k = $ws.CreateShortcut($yol)
        $k.TargetPath = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $k.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $hedef 'BASLAT.ps1') + '"'
        $k.WorkingDirectory = $hedef
        $k.IconLocation = "$ico,0"
        $k.WindowStyle = 7
        $k.Description = 'EROAI - Kişisel Yapay Zekâ Asistanı (Tasarım: ERHAN YAMAN)'
        $k.Save()
    }
    & $kisayol (Join-Path $menu 'EROAI.lnk')
    if ($masaustu) { & $kisayol (Join-Path $masa 'EROAI.lnk') }
    if ($otoBaslat) { & $kisayol (Join-Path $menu 'Startup\EROAI.lnk') }

    Adim 97 'Denetim Masası kaydı yapılıyor...'
    $anahtar = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\EROAI'
    New-Item -Path $anahtar -Force | Out-Null
    $boyut = [int]((Get-ChildItem $hedef -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1KB)
    $kaldir = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $hedef 'kaldir.ps1') + '"'
    $deg = @{
        DisplayName = 'EROAI - Kişisel Yapay Zekâ Asistanı'; DisplayVersion = "$SURUM ($build)"; Publisher = 'ERHAN YAMAN'
        DisplayIcon = $ico; InstallLocation = $hedef; UninstallString = $kaldir; QuietUninstallString = "$kaldir -Sessiz"
        Comments = 'Gemini Live tabanlı sesli bilgisayar asistanı'
    }
    foreach ($k in $deg.Keys) { New-ItemProperty -Path $anahtar -Name $k -Value $deg[$k] -PropertyType String -Force | Out-Null }
    New-ItemProperty -Path $anahtar -Name EstimatedSize -Value $boyut -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $anahtar -Name NoModify -Value 1 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $anahtar -Name NoRepair -Value 1 -PropertyType DWord -Force | Out-Null

    Adim 99 'Simgeler yenileniyor...'
    try { Remove-Item (Join-Path $env:LOCALAPPDATA 'IconCache.db') -Force -ErrorAction SilentlyContinue } catch {}
    try { Start-Process 'ie4uinit.exe' -ArgumentList '-ClearIconCache' -WindowStyle Hidden -Wait } catch {}
    try { Start-Process 'ie4uinit.exe' -ArgumentList '-show' -WindowStyle Hidden -Wait } catch {}
    try { [EroaiWin.Kabuk]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero) } catch {}
    Adim 100 'Tamamlandı.'
}

$bGeri.Add_Click({ Faz-Ayarla 'hos' })
$bIptal.Add_Click({ $form.Close() })
$bIleri.Add_Click({
    switch ($script:Faz) {
        'hos' { Faz-Ayarla 'sec' }
        'sec' {
            $h = $kutu.Text.Trim()
            if (-not $h) { [System.Windows.Forms.MessageBox]::Show('Lütfen bir kurulum klasörü seçin.', 'EROAI Kurulum') | Out-Null; return }
            Faz-Ayarla 'api'
        }
        'api' {
            $h = $kutu.Text.Trim()
            $ak = $kApi.Text.Trim()
            if ($ak -and (($ak.Length -lt 20) -or ($ak -match '\s'))) { [System.Windows.Forms.MessageBox]::Show('Anahtar geçersiz görünüyor (en az 20 karakter, boşluksuz). Boş bırakıp ilk açılışta da girebilirsin.', 'EROAI Kurulum') | Out-Null; return }
            if ($ak) {
                $bIleri.Text = 'Doğrulanıyor...'; $bIleri.Enabled = $false; [System.Windows.Forms.Application]::DoEvents()
                $gecerli = $null
                try {
                    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
                    $yan = Invoke-WebRequest -Uri 'https://generativelanguage.googleapis.com/v1beta/models?pageSize=1' -Headers @{ 'x-goog-api-key' = $ak } -UseBasicParsing -TimeoutSec 20
                    $gecerli = ([int]$yan.StatusCode -eq 200)
                } catch {
                    $dk = 0
                    try { $dk = [int]$_.Exception.Response.StatusCode } catch {}
                    if ($dk -eq 400 -or $dk -eq 401 -or $dk -eq 403) { $gecerli = $false }
                }
                $bIleri.Text = 'Kur'; $bIleri.Enabled = $true
                if ($gecerli -eq $true) { $script:GKey = $ak; Soyle 'Anahtarın doğrulandı, harika! Ben EROAI. Beni Erhan Yaman tasarladı. Şimdi kurulumu başlatıyorum, birkaç dakika sürecek, sen rahatla.' $true }
                if ($gecerli -eq $false) {
                    Soyle 'Anahtar doğrulanamadı. Başarısız. Lütfen anahtarı kontrol edin.' $true
                    [System.Windows.Forms.MessageBox]::Show('Bu anahtar Google tarafından reddedildi. Anahtarı aistudio.google.com/apikey adresinden yeniden kopyalayıp yapıştırın.', 'EROAI Kurulum') | Out-Null
                    return
                }
                if ($null -eq $gecerli) {
                    $c = [System.Windows.Forms.MessageBox]::Show('Anahtar şu an doğrulanamadı (internet yok olabilir). Yine de kaydedilsin mi? EROAI ilk açılışta tekrar dener.', 'EROAI Kurulum', 'YesNo')
                    if ($c -ne 'Yes') { return }
                }
            }
            Faz-Ayarla 'kur'
            try {
                Kur -hedef $h -masaustu $cMasa.Checked -otoBaslat $cOto.Checked -apiAnahtar $ak
                $script:Kurulan = $h
                Start-Sleep -Milliseconds 400
                Faz-Ayarla 'bit'
            } catch {
                $script:Hata = $_.Exception.Message
                Faz-Ayarla 'hata'
            }
        }
        'bit' {
            if ($cBaslat.Checked -and $script:Kurulan) { Start-Process (Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe') -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + (Join-Path $script:Kurulan 'BASLAT.ps1') + '"') -WorkingDirectory $script:Kurulan }
            $form.Close()
        }
        'hata' { $form.Close() }
    }
})

Faz-Ayarla 'hos'
[void]$form.ShowDialog()
$zaman.Stop()
