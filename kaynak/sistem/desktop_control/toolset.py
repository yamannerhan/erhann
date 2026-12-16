"""
Ajan arac kaydi: bildirimler (Gemini function declarations) + dagitici.

Iki ayri liste vardir:
  AGENT_TOOL_DECLARATIONS  → ic ajan dongusunun (agent.py) kullandigi araclar
  LIVE_TOOL_DECLARATIONS   → sesli Gemini Live oturumuna eklenen yuksek seviye araclar
"""

from __future__ import annotations

import time

from . import browser_nav, fs_tools, gui, power_tools, proc_tools, publish_tools, safety, screen_tools, store, web_tools
from .context import ToolContext, ToolResult


def _decl(name: str, desc: str, props: dict | None = None, required: list[str] | None = None) -> dict:
    d: dict = {"name": name, "description": desc}
    if props:
        d["parameters"] = {
            "type": "OBJECT",
            "properties": {k: ({"type": t, "description": dsc, "items": {"type": "STRING"}} if t == "ARRAY"
                               else {"type": t, "description": dsc}) for k, (t, dsc) in props.items()},
            "required": required or [],
        }
    return d


S, N, I, B = "STRING", "NUMBER", "INTEGER", "BOOLEAN"
XY = "0-1000 arasi normalize koordinat (sol-ust=0,0; sag-alt=1000,1000), EKRAN GORUNTUSUNE gore"

AGENT_TOOL_DECLARATIONS: list[dict] = [
    # ── Ekran, fare, klavye ────────────────────────────────────────────────
    _decl("screenshot", "Ekranin guncel goruntusunu al. Her ekran islemi sonrasi otomatik de eklenir."),
    _decl("click", "Ekranda tikla. x,y normalize (0-1000).",
          {"x": (N, XY), "y": (N, XY), "button": (S, "left | right | middle"),
           "clicks": (I, "1 tek, 2 cift tik")}, ["x", "y"]),
    _decl("move_mouse", "Fareyi tiklamadan tasi (hover/menu icin).", {"x": (N, XY), "y": (N, XY)}, ["x", "y"]),
    _decl("mouse_down", "Fare tusunu basili tut (x,y verilirse once oraya git).",
          {"x": (N, XY), "y": (N, XY), "button": (S, "left | right | middle")}),
    _decl("mouse_up", "Basili fare tusunu birak.",
          {"x": (N, XY), "y": (N, XY), "button": (S, "left | right | middle")}),
    _decl("drag", "Surukle-birak.", {"x1": (N, XY), "y1": (N, XY), "x2": (N, XY), "y2": (N, XY)},
          ["x1", "y1", "x2", "y2"]),
    _decl("scroll", "Kaydir. amount pozitif=yukari, negatif=asagi (tekerlek adimi, ornek -5).",
          {"amount": (I, "tekerlek adimi"), "x": (N, XY), "y": (N, XY)}, ["amount"]),
    _decl("type_text", "Odaktaki alana metin yaz (Turkce karakter destekli). Once dogru alana tikla.",
          {"text": (S, "yazilacak metin"), "press_enter": (B, "yazdiktan sonra Enter'a bas")}, ["text"]),
    _decl("press_keys", "Tus veya kisayol: 'enter', 'ctrl+c', 'win+r', 'alt+tab', 'ctrl+shift+esc' ...",
          {"keys": (S, "'+' ile birlestirilmis tuslar"), "repeat": (I, "tekrar sayisi")}, ["keys"]),
    _decl("wait", "Bekle (uygulama acilirken/sayfa yuklenirken).", {"seconds": (N, "1-30")}, ["seconds"]),
    _decl("get_clipboard", "Panodaki metni oku."),
    _decl("set_clipboard", "Panoya metin koy.", {"text": (S, "metin")}, ["text"]),
    # ── Pencereler / UI Automation ─────────────────────────────────────────
    _decl("list_windows", "Acik pencereleri listele (baslik, surec, durum)."),
    _decl("focus_window", "Basligin/surecin bir parcasiyla pencereyi one getir.", {"title": (S, "baslik parcasi")}, ["title"]),
    _decl("window_action", "Pencereyi minimize|maximize|restore|close|move|resize yap.",
          {"title": (S, "baslik parcasi"), "action": (S, "minimize|maximize|restore|close|move|resize"),
           "x": (I, "piksel"), "y": (I, "piksel"), "width": (I, "piksel"), "height": (I, "piksel")},
          ["title", "action"]),
    _decl("list_ui_elements", "Penceredeki dugme/alan/menu ogelerini ad ve koordinatlariyla listele (gorselden daha guvenilir).",
          {"window_title": (S, "baslik parcasi; bos=aktif pencere")}),
    _decl("click_ui_element", "UI Automation ile ada/otomasyon kimligine gore ogeye tikla.",
          {"window_title": (S, "baslik parcasi"), "name": (S, "ogenin gorunen adi"),
           "control_type": (S, "Button, Edit, MenuItem ..."), "auto_id": (S, "otomasyon kimligi")}),
    _decl("open_app", "Uygulamayi adiyla ac (Chrome, Not Defteri, Spotify ...).", {"app_name": (S, "uygulama adi")}, ["app_name"]),
    _decl("open_path", "Dosya, klasor veya URL'yi varsayilan uygulamayla ac.", {"target": (S, "yol veya URL")}, ["target"]),
    # ── Komut / kod ────────────────────────────────────────────────────────
    _decl("run_command", "PowerShell (veya cmd) komutu calistir; cikti ve cikis kodu doner. Hatalari oku ve duzelt.",
          {"command": (S, "komut"), "shell": (S, "powershell | cmd"), "cwd": (S, "calisma klasoru"),
           "timeout": (I, "saniye (varsayilan 60, en fazla 900)")}, ["command"]),
    _decl("start_background", "Sunucu gibi surekli calisan komutu arka planda baslat; pid ve ilk cikti doner.",
          {"command": (S, "komut"), "cwd": (S, "klasor"), "shell": (S, "powershell | cmd")}, ["command"]),
    _decl("read_background_log", "Arka plan isleminin son log satirlari.", {"pid": (I, "pid"), "lines": (I, "satir")}, ["pid"]),
    _decl("stop_background", "Arka plan islemini durdur.", {"pid": (I, "pid")}, ["pid"]),
    _decl("list_background", "Bu oturumdaki arka plan islemlerini listele."),
    _decl("system_info", "Sistem bilgisi: battery|cpu|ram|disk|time|date|network|all.", {"query": (S, "sorgu")}),
    # ── Dosyalar ───────────────────────────────────────────────────────────
    _decl("list_dir", "Klasor icerigi.", {"path": (S, "yol; goreli yollar SARI_Projeler'e gore")}),
    _decl("read_file", "Metin dosyasi oku.", {"path": (S, "yol"), "max_chars": (I, "en fazla karakter"), "start_line": (I, "baslangic satiri")}, ["path"]),
    _decl("write_file", "Dosya yaz/olustur (ust klasorler otomatik). Mevcut dosya uzerine yazma onay ister.",
          {"path": (S, "yol"), "content": (S, "icerik"), "mode": (S, "overwrite | append | create")}, ["path", "content"]),
    _decl("edit_file", "Dosyada birebir eslesen metni degistir (kod duzenleme).",
          {"path": (S, "yol"), "old": (S, "degisecek birebir metin"), "new": (S, "yeni metin"),
           "replace_all": (B, "tum eslesmeler")}, ["path", "old", "new"]),
    _decl("make_dir", "Klasor olustur.", {"path": (S, "yol")}, ["path"]),
    _decl("copy_path", "Dosya/klasor kopyala.", {"src": (S, "kaynak"), "dst": (S, "hedef")}, ["src", "dst"]),
    _decl("move_path", "Dosya/klasor tasi veya yeniden adlandir.", {"src": (S, "kaynak"), "dst": (S, "hedef")}, ["src", "dst"]),
    _decl("delete_path", "Dosya/klasoru sil (HER ZAMAN kullanici onayi ister; Geri Donusum Kutusu'na gider).", {"path": (S, "yol")}, ["path"]),
    _decl("find_files", "Dosya ara (joker karakterli ad; istege bagli icerik).",
          {"root": (S, "baslangic klasoru"), "pattern": (S, "*.py gibi"), "contains": (S, "icerikte gecen metin"), "limit": (I, "en fazla")}),
    _decl("zip_create", "ZIP arsivi olustur.", {"source": (S, "dosya/klasor"), "dest": (S, "hedef .zip")}, ["source", "dest"]),
    _decl("archive_extract", "ZIP/TAR (ve 7-Zip kuruluysa RAR/7z) arsivini ac.", {"archive": (S, "arsiv"), "dest": (S, "hedef klasor")}, ["archive"]),
    _decl("deliver_to_desktop", "Proje klasorunu (gereksizler ve gizli dosyalar haric) ZIP yapip MASAUSTUNE birakir. "
          "Kodlama/proje gorevlerinin SON adimi olarak her zaman cagir.",
          {"source": (S, "proje klasoru"), "name": (S, "zip adi (opsiyonel)")}, ["source"]),
    _decl("github_status", "git/GitHub CLI kurulu mu ve giris yapilmis mi kontrol et."),
    _decl("github_publish", "Projeyi GitHub'a yukle. YALNIZCA kullanici 'GitHub'a yukle' dediginde cagir. Gizli anahtar varsa durdurur; onay ister.",
          {"path": (S, "proje klasoru"), "repo_name": (S, "depo adi"), "private": (B, "true=ozel (varsayilan), false=genel"),
           "description": (S, "kisa aciklama"), "remote_url": (S, "hazir depo adresi (opsiyonel)")}, ["path"]),
    # ── Temizlik / performans / kayit defteri / gelistirici / Chrome ───────
    _decl("system_cleanup", "Windows temizligi: gecici dosyalar, onbellekler, Prefetch, kucuk resim, hata raporlari, Geri Donusum. "
          "ONCE apply=false ile tara ve boyutu raporla; sonra apply=true ile temizle. Yalnizca guvenli beyaz liste temizlenir.",
          {"categories": (S, "bos=hepsi | temp, prefetch, tarayici, windows_update, kucuk_resim, hata_raporu, gunlukler, geri_donusum (virgullu)"),
           "apply": (B, "false=sadece tara, true=temizle")}),
    _decl("performance_boost", "Yuksek Performans guc plani + Oyun Modu (geri alinabilir). Once apply=false ile durumu gor.",
          {"apply": (B, "true=uygula")}),
    _decl("registry_set", "Kayit defterine deger yaz (otomatik .reg yedegi alinir; guvenlik anahtarlari engelli).",
          {"path": (S, "HKCU\\Software\\... veya HKLM\\SOFTWARE\\..."), "name": (S, "deger adi"),
           "value": (S, "deger"), "type": (S, "string|dword|qword|expandstring|multistring|binary")},
          ["path", "name", "value"]),
    _decl("registry", "REGEDIT: kind = read (anahtar/deger oku) | list (anahtarin altini listele) | set (deger ekle/degistir) | delete_value | delete_key | export (yedek). "
          "Degisiklikten once otomatik .reg yedegi alinir ve sonuc dogrulanir; silme her zaman onay ister; guvenlik/onyukleme anahtarlari engelli.",
          {"kind": (S, "islem"), "path": (S, "HKCU\\... / HKLM\\... / HKCR\\..."), "name": (S, "deger adi"), "value": (S, "deger"),
           "type": (S, "string|dword|qword|expandstring|multistring|binary")}, ["kind", "path"]),
    _decl("dev_environment_check", "Kurulu gelistirme araclarini listele (python, node, git, dotnet, java, go, rust, vscode, visualstudio, mingw ...)."),
    _decl("install_dev_tool", "Eksik gelistirme aracini RESMI winget kaynagindan kur (visualstudio, vscode, python, node, git, dotnet, java, go, rust, mingw, cmake, php, ruby, android-studio, unity-hub, unreal, godot, blender, inno-setup (setup exe), nsis, ffmpeg, davinci/kdenlive (video duzenleme), obs, gimp, inkscape, audacity, vlc, postman, docker, flutter, kotlin, intellij, pycharm).",
          {"tool": (S, "arac adi")}, ["tool"]),
    _decl("ide_open", "Visual Studio veya VS Code'u (gerekirse once kurarak) ac; proje/klasor yolu verilebilir.",
          {"ide": (S, "vscode | visualstudio"), "path": (S, "acilacak proje/klasor/dosya")}, ["ide"]),
    _decl("chrome_open_url", "Adresi tarayicida ACIK sekmede ac (yeni sekme/pencere ACMAZ; Ctrl+L ile gezinir). "
          "Tarayici kapaliysa baslatir. Sayfa basligiyla dogrular.",
          {"url": (S, "adres veya arama ifadesi"), "new_tab": (B, "true=yeni sekmede ac (yalnizca gerekirse)")}, ["url"]),
    _decl("browser_navigate", "chrome_open_url ile ayni: acik tarayici sekmesinde adrese git. Giris yapili hesaplar korunur.",
          {"url": (S, "adres veya arama ifadesi"), "new_tab": (B, "true=yeni sekme")}, ["url"]),
    _decl("browser_tab", "Tarayici kisayolu: yeni_sekme, sekmeyi_kapat, kapatilani_ac, sonraki_sekme, onceki_sekme, geri, ileri, yenile, "
          "indirilenler, gecmis, sayfada_ara, yakinlastir, uzaklastir, tam_ekran, gizli_pencere, adres_cubugu, yeni_pencere, yazdir, kaydet.",
          {"action": (S, "eylem adi")}, ["action"]),
    # ── Gorsel (insan gibi) ekran araclari ──
    _decl("find_on_screen", "Ekranda bir ogeyi TARIFLE bul (ornek: 'sol alttaki hoparlor simgesi', 'Gonder dugmesi', 'arama kutusu'). "
          "Koordinat + isaretli goruntu doner. Kucuk simgelerde click yerine once bunu kullan.",
          {"description": (S, "ogenin tarifi: yazan metin, simge, renk, konum"),
           "region": (S, "istege bagli arama alani 'x1,y1,x2,y2' (0-1000)")}, ["description"]),
    _decl("click_element", "Ekranda ogeyi GORUP tikla: tarifle bulur, merkezine tiklar. Piksel tahmini yapmaktan cok daha dogru. "
          "Videonun/sayfanin bos alanina tiklama (video durur); dugmeyi tarifle.",
          {"description": (S, "tiklanacak ogenin tarifi"), "button": (S, "left | right | middle"),
           "clicks": (I, "1 tek, 2 cift"), "region": (S, "istege bagli 'x1,y1,x2,y2' (0-1000)")}, ["description"]),
    _decl("hover_element", "Fareyi tarifle bulunan ogenin ustune getir, TIKLAMA (menu/kontrol cubugu acmak icin).",
          {"description": (S, "ogenin tarifi"), "region": (S, "istege bagli 'x1,y1,x2,y2'")}, ["description"]),
    _decl("drag_element", "Bir ogeyi tarifle bul ve baska bir ogenin/yerin uzerine surukle-birak (dosya tasima, siralama, kaydirma cubugu).",
          {"source": (S, "surukelenecek ogenin tarifi"), "target": (S, "birakilacak yerin tarifi")}, ["source", "target"]),
    _decl("scroll_until", "Ogeyi gorene kadar kaydir (en fazla max_scrolls): uzun sayfa/liste/mail/akis icinde bir sey ararken.",
          {"description": (S, "aranan ogenin tarifi"), "direction": (S, "down | up"), "max_scrolls": (I, "varsayilan 8"),
           "amount": (I, "adim basina tekerlek (varsayilan 5)"), "x": (N, XY), "y": (N, XY)}, ["description"]),
    _decl("wait_for_element", "Bir ogenin ekranda belirmesini (veya gone=true ile kaybolmasini) bekle: indirme/yukleme/sayfa bitti mi.",
          {"description": (S, "ogenin tarifi"), "timeout": (N, "saniye, en fazla 60"), "gone": (B, "true=kaybolmasini bekle")}, ["description"]),
    _decl("read_screen", "Ekrani OKU/yorumla: gorunen metin, mail listesi, bir seyin durumu ('ses kapali mi?', 'indirme bitti mi?'). "
          "Yalnizca gordugunu soyler.",
          {"question": (S, "ekran hakkinda soru"), "region": (S, "istege bagli 'x1,y1,x2,y2'")}, ["question"]),
    _decl("zoom_screen", "Bir noktanin etrafini yuksek cozunurlukte yakinlastir (kucuk simge/yazi/durum icin).",
          {"x": (N, XY), "y": (N, XY), "size": (N, "bolge genisligi (0-1000 olcekte, varsayilan 200)")}, ["x", "y"]),
    _decl("youtube_control", "YouTube oynaticisini GORUP kontrol et ve ekranda DOGRULA: mute/unmute (sesi kapat/ac), pause/play (duraklat/oynat), "
          "fullscreen, exit_fullscreen, next, captions, skip_ad. Videoya tiklamaz (tiklamak duraklatir); once fareyle kontrolleri acar.",
          {"action": (S, "mute | unmute | pause | play | fullscreen | exit_fullscreen | next | captions | skip_ad | volume_down (sesi kis) | volume_up (sesi arttir) | volume_30 (yuzde)")}, ["action"]),
    _decl("file_dialog_fill", "Acik 'Dosya sec / Kaydet' penceresine dosya yolunu yazip onaylar (siteye dosya YUKLEME icin: once sitedeki yukle dugmesine "
          "tikla, pencere acilinca bunu cagir). Gizli anahtar/cerez dosyalari reddedilir.",
          {"path": (S, "dosya yolu"), "save": (B, "true=kaydetme penceresi")}, ["path"]),
    _decl("youtube_search", "YouTube'da ARA: sonuc sayfasini dogrudan adresle acar (arama kutusu/dugmesine TIKLAMA). "
          "play_first=true ise ilk videoyu acip oynatir.",
          {"query": (S, "aranacak"), "play_first": (B, "ilk videoyu oynat")}, ["query"]),
    _decl("ui_read", "SARI'nin KENDI arayuz dosyasini oku (index.html, style.css, app.js, pages.js). Degistirmeden once bak.",
          {"file": (S, "index.html | style.css | app.js | pages.js"), "start": (I, "baslangic satiri"), "lines": (I, "satir sayisi (varsayilan 120)")}, ["file"]),
    _decl("ui_edit", "SARI'nin KENDI arayuzunu degistir (renk, yerlesim, yeni kart/bolum, metin). Birebir eslesen metni degistirir; orijinal dosyalar bozulmaz "
          "(ayri katman). Hata olursa otomatik geri alinir. Once ui_read ile bak; kucuk adimlarla ilerle.",
          {"file": (S, "index.html | style.css | app.js | pages.js"), "old": (S, "degisecek birebir metin"),
           "new": (S, "yeni metin"), "replace_all": (B, "tum eslesmeler")}, ["file", "old", "new"]),
    _decl("ui_restore", "Arayuz degisikliklerini geri al (orijinal arayuze don). file bos ise hepsi.", {"file": (S, "dosya adi (opsiyonel)")}),
    _decl("set_ui_option", "Arayuz ayari: weather_city (hava durumu sehri, bos=otomatik) veya accent (renk: altin, mavi, yesil, kirmizi, mor, turuncu, pembe, turkuaz, beyaz veya #rrggbb).",
          {"option": (S, "weather_city | accent | theme | hide | show | badge (fare simgesi: deger ac/kapat) | phone (telefon baglantisi: ac/kapat; QR ve adres verir) | perf (performans modu: ac/kapat)"), "value": (S, "deger")}, ["option", "value"]),
    _decl("list_learned_apps", "Daha once acilan/ogrenilen uygulamalari listele."),
    _decl("guncelleme", "GERCEK guncelleme kontrolu/kurulumu. kind=kontrol_et: yeni surum var mi bakar (indirmez). "
                        "kind=kur: varsa indirir, SHA256 dogrular, kurar ve SARI'yi yeniden baslatir — bu ADIM "
                        "kullanicidan ONAY ISTER (safety.confirm ile gercek bir onay penceresi acilir, SEN "
                        "onaylayamazsin). Kullanici 'guncelle', 'guncelleme var mi', 'surumu kontrol et' derse bu "
                        "araci kullan; sahte/varsayimsal bir cevap verme.",
          {"kind": (S, "kontrol_et | kur")}),
    _decl("surum_bilgisi", "SARI'nin KENDI guncel surumunu ve GERCEK degisiklik gecmisini (OKU_BENI.txt) doner. "
                           "'Son guncellemede ne degisti', 'hangi ozelliklerin var', 'yeni neler yapabiliyorsun' gibi sorularda "
                           "CEVAP VERMEDEN ONCE bu araci cagir; asla ezberden veya tahminle cevap verme, "
                           "henuz yapilmamis/calismayan bir ozelligi calisiyormus gibi ANLATMA.",
          {"kind": (S, "ozet (varsayilan, mevcut ozellikler) | son_guncelleme | tum_gecmis")}),
    # ── Internet ───────────────────────────────────────────────────────────
    _decl("web_search", "Internette ara (baslik, adres, ozet).", {"query": (S, "arama"), "limit": (I, "sonuc sayisi")}, ["query"]),
    _decl("web_fetch", "Bir web sayfasinin metnini oku.", {"url": (S, "adres"), "max_chars": (I, "karakter")}, ["url"]),
    _decl("download_file", "Dosya indir (calistirilabilir dosyalar onay ister). Yalnizca resmi kaynaklardan indir.",
          {"url": (S, "adres"), "dest": (S, "hedef yol")}, ["url"]),
    _decl("browser_open", "Tarayicida URL ac (kullanicinin Chrome/Edge profiliyle ayri otomasyon penceresi).", {"url": (S, "adres")}, ["url"]),
    _decl("browser_state", "Sayfadaki etkilesimli ogeleri ve metni listele.", {"with_text": (B, "sayfa metnini de ekle")}),
    _decl("browser_click", "Sayfada ogeye tikla.", {"target": (S, "css secici veya metin"), "by": (S, "css | text | label | placeholder | role")}, ["target"]),
    _decl("browser_fill", "Form alanini doldur. Sifre/odeme alanlari kullanici onayi ister.",
          {"target": (S, "secici"), "value": (S, "deger"), "by": (S, "css | text | label | placeholder | role"),
           "submit": (B, "Enter'a bas")}, ["target", "value"]),
    _decl("browser_press", "Tarayicida tus bas.", {"key": (S, "Enter, Tab, ArrowDown ...")}, ["key"]),
    _decl("browser_screenshot", "Tarayici sayfasinin goruntusunu al."),
    _decl("browser_close", "Otomasyon tarayicisini kapat."),
    # ── Hafiza / iletisim / bitis ──────────────────────────────────────────
    _decl("remember", "Kullanici tercihini veya ise yarar bilgiyi kalici kaydet (cozulen hata, proje yolu, tercih).",
          {"key": (S, "kisa anahtar"), "value": (S, "deger")}, ["key", "value"]),
    _decl("recall", "Kalici notlarda ara.", {"query": (S, "aranacak")}),
    _decl("say_to_user", "Kullaniciya KISA sesli ilerleme bildirimi (cok sik kullanma).", {"message": (S, "1-2 cumle")}, ["message"]),
    _decl("ask_user", "Kullaniciya soru sor ve yaniti bekle (belirsizlik, sifre/odeme/kisisel veri, secim).", {"question": (S, "soru")}, ["question"]),
    _decl("web_open", "SARI'nin KENDI tarayicisinda adres ac (ayni sekmede; new_tab=true ise yeni sekme). Hizli ve guvenilir: sayfayi dogrudan okur. Pencere ARKA PLANDA kalir (kullanicinin ekranini calmaz); show=true YALNIZCA kullanici 'goster/one getir' derse.",
          {"url": (S, "adres veya site adi"), "new_tab": (B, "yeni sekme"), "show": (B, "pencereyi one getir (yalnizca kullanici isterse)")}, ["url"]),
    _decl("web_look", "SARI tarayicisindaki sayfayi OKU: baslik, adres, tiklanabilir ogeler (numarali) ve sayfa metni. web_click/web_type icin once bunu cagir.", {}),
    _decl("web_click", "SARI tarayicisinda ogeye tikla: web_look'taki NUMARA veya gorunen yazi (dugme/baglanti adi). Odeme/silme ogeleri onay ister.",
          {"target": (S, "numara veya yazi"), "double": (B, "cift tik")}, ["target"]),
    _decl("web_type", "SARI tarayicisinda alana yaz (numara/etiket/placeholder ile; bos = odaktaki alan). Sifre alanlarina yazmaz.",
          {"target": (S, "alan numarasi veya adi (opsiyonel)"), "text": (S, "metin"), "press_enter": (B, "Enter'a bas")}, ["text"]),
    _decl("web_keys", "SARI tarayicisinda tus/kisayol: Enter, Escape, ArrowDown, Control+f ...", {"keys": (S, "tus")}, ["keys"]),
    _decl("web_scroll", "SARI tarayicisinda sayfayi kaydir.", {"direction": (S, "down | up | top | bottom"), "amount": (I, "piksel (varsayilan 600)")}),
    _decl("web_media", "SARI tarayicisinda video/muzigi kontrol et ve sayfadan DOGRULA: mute, unmute, pause, play, volume_down (sesi kis), volume_up, "
          "volume_30 (yuzde), seek_10 / seek_-10 (sn ileri/geri), speed_1.5, fullscreen, exit_fullscreen, skip_ad.",
          {"action": (S, "eylem")}, ["action"]),
    _decl("web_tabs", "SARI tarayicisi sekmeleri: list | switch | close | new (index ile).",
          {"action": (S, "list | switch | close | new"), "index": (I, "sekme numarasi")}, ["action"]),
    _decl("web_youtube", "SARI tarayicisinda YouTube'da ara; play_first=true daha ONCE ACILMAMIS ilk videoyu oynatir (ayni videoyu iki kez acmaz). "
          "Kullanici 'baska video ac' derse AYNI veya farkli aramayla tekrar cagir: yeni video secilir. Ayni videoyu bilerek tekrar isterse again=true.",
          {"query": (S, "aranacak"), "play_first": (B, "ilk videoyu oynat"), "again": (B, "ayni videoyu tekrar ac")}, ["query"]),
    _decl("web_extension", "SARI tarayicisina eklenti kur: Chrome Web Store/Edge eklenti adresi veya 32 harfli kimlik. Ekle'ye basar; tarayicinin onay penceresini kullanici onaylar.",
          {"ref": (S, "adres veya eklenti kimligi")}, ["ref"]),
    _decl("web_store_search", "CHROME WEB STORE ARAMA (gercek tarayici uzantilari — github_extension'daki acik kaynak projelerle KARISTIRMA, bunlar FARKLI bir sey: "
          "tarayiciya kurulan browser extension'lari). Kullanici 'chrome eklentilerini/uzantilarini goster/ara' derse kullan. Resmi bir arama API'si yok; SARI'nin kendi "
          "tarayicisinda GERCEK magaza arama sayfasi acilir ve sonuclar okunur (best-effort, magaza sayfa yapisi degisirse sonuc gelmeyebilir — o zaman kullaniciya acikca soyle, "
          "BOS SONUCU SESSIZCE GOSTERME). HICBIR SEYI OTOMATIK KURMAZ. Kurmak icin kullanici bir sonuc secince web_extension(ref=<url>) cagir — bu da tarayicinin KENDI 'Ekle' "
          "onay penceresini acar, kullanici kendisi onaylar; SARI bu onayi atlayamaz/zorlayamaz. Kaldirmak icin Chrome'un kendi 'chrome://extensions' sayfasini ac (web_open) ve "
          "kullaniciya orada nasil kaldiracagini goster — SARI gizli/otomatik kaldirma YAPMAZ.",
          {"query": (S, "aranacak uzanti, ornek 'reklam engelleyici'"), "limit": (I, "en fazla kac sonuc (varsayilan 8)")}, ["query"]),
    _decl("see_windows", "TUM acik pencereleri listele: program, baslik, hangi monitorde, on planda mi, simge durumunda mi, YANIT VERMIYOR / UYARI-HATA-ONAY penceresi var mi. "
          "Bir programi (Visual Studio, oyun, vb.) goremiyorsan once bunu cagir, sonra focus_window ile one getir.", {}),
    _decl("look_at_window", "Belirli bir PENCEREYI dogrudan yakala ve sorunu yanitla/yorumla (baska pencerelerin arkasinda olsa da; Visual Studio, Unity, Android Studio, "
          "oyunlar, hata/uyari pencereleri). Metin, hata mesajlari, oyun durumu, kod gorunur. Tikla­mak icin once focus_window sonra click_element.",
          {"window": (S, "pencere basligindan bir parca"), "question": (S, "ne ogrenmek istiyorsun (bos=genel analiz)")}, ["window"]),
    _decl("screenshot_all", "TUM monitorlerin tek goruntusunu al (hangi ekranda ne acik, genel bakis). Tiklamadan once normal screenshot kullan.", {}),
    _decl("system_tweak", "Kullanicinin ACIKCA istedigi Windows bilesenini kapat/kaldir veya GERI AL: smartscreen, defender, windows_update, edge, onedrive, copilot, telemetry, widgets, bing_search, fast_startup. "
          "Ornek: 'Edge'i kaldir' -> id=edge; 'Defender'i kapat' -> id=defender; 'Windows Update'i kapat' -> id=windows_update; 'geri ac/geri al' -> undo=true. id='liste' tum secenekleri gosterir. "
          "Her islem kullaniciya ayrintili sorulur (Tam Yetki'de bile), UAC ister, geri yukleme noktasi dener ve sonucu dogrular. Kullanici ISTEMEDEN ASLA cagirma.",
          {"id": (S, "ayar kimligi veya adi (edge, defender, ...) ya da 'liste'"), "undo": (B, "true = geri al / yeniden ac")}, ["id"]),
    _decl("uninstall_app", "Yuklu bir programi winget ile KALDIR (kullanici onayiyla). Ornek: 'Skype'i kaldir'.", {"name": (S, "programin gorunen adi")}, ["name"]),
    _decl("screen_activity", "Surekli ekran izlemenin kaydi: kullanicinin SON actigi/kapattigi/one getirdigi pencereler (saatli) ve izleme hizi (kare/sn). "
          "'Ne actim?', 'az once ne yaptim?', 'ekran izleme kac fps?' sorularinda kullan."),
    _decl("web_window", "SARI tarayicisinin PENCERESINI ayarla ve DOGRULA: maximize (tam ekran/buyut) | fullscreen (F11 tam ekran modu) | minimize | restore. Sonucu tarayicidan geri okur; 'DOGRULANDI' yazmadiysa yapildi DEME.",
          {"action": (S, "maximize | fullscreen | minimize | restore")}, ["action"]),
    _decl("fullscreen", "PENCEREYI TAM EKRAN yap (herhangi bir uygulama: Chrome, Edge, YouTube, VLC, oyun...): buyut -> F11 -> Alt+Enter -> kenarliksiz tam ekran yontemlerini sirayla dener ve her adimi DOGRULAR; "
          "'DOGRULANDI' yazmiyorsa yapildi DEME. mode: full | maximize | exit (tam ekrandan cik) | close (pencereyi KAPAT ve kapandigini dogrula; 'tarayiciyi kapat' = title tarayici). Close sonucu 'DOGRULANDI/KAPANDI' yazmiyorsa kapatildi DEME. title: pencere basligi/surec adi ('tarayici', 'youtube', 'chrome', ...; bos = aktif pencere).",
          {"mode": (S, "full | maximize | exit | close"), "title": (S, "pencere/uygulama adi (istege bagli)")}),
    _decl("brain", "ORTAK BEYIN (kalici bilgi): kind = recall (bir konuda bilineni getir; bilmedigin/yeni bir is icin ONCE bunu cagir), learn (yeni ogrendigini kaydet: topic, content, keywords; "
          "ayni bilgi iki kez eklenmez, celiskide kullaniciya sor), forget, stats. Sifre/kisisel veri KAYDETME.",
          {"kind": (S, "recall|learn|forget|stats"), "query": (S, "aranan konu"), "topic": (S, "bilgi basligi"), "content": (S, "bilgi metni (adimlar, kisayollar)"),
           "keywords": (S, "virgullu anahtar kelimeler")}, ["kind"]),
    _decl("compare_listings", "ILAN/FIYAT KARSILASTIRMA (TEK site, EKRAN uzerinden): 'en ucuz evi bul', 'hepsini kontrol et siralat' gibi isteklerde kullan. "
          "ONCE normal sekilde (browser_navigate/click_element/type_text) arama SONUC listesinin goruntulendigi sayfaya git, SONRA bu araci cagir: acik "
          "sayfadaki (ve varsa sonraki sayfalardaki) butun fiyatli baglantilari toplar. kind='tara' (varsayilan) her cagirista BIRIKTIRIR (site parametresiyle "
          "hangi siteden geldigini belirt); birden fazla siteyi sirayla gezip her birinde 'tara' cagirdiktan sonra kind='ozet' ile HEPSI TEK LISTEDE fiyata "
          "gore siralanmis gelir. Sanal makineye/ekstra kuruluma gerek yok, SARI'nin zaten acik oldugu tarayici sekmesini kullanir. Birden cok siteyi EKRANI "
          "ACMADAN, arka planda taratmak icin bunun yerine 'price_research' aracina bak (API anahtari varsa).",
          {"max_pages": (I, "kac sayfa/ekran taransin (varsayilan 3, en fazla 8)"), "max_price": (I, "ust fiyat siniri (istege bagli)"),
           "min_rooms": (S, "ornek '2+1' (istege bagli)"), "kind": (S, "tara (topla, varsayilan) | ozet (biriken hepsini fiyata gore birlestirip don)"),
           "site": (S, "bu taramanin hangi site oldugu, ornek 'sahibinden' (istege bagli, ozet listesinde gorunur)")}, []),
    _decl("ai_providers", "YAPAY ZEKA SAGLAYICI DURUMU VE GECISI: kind=durum (varsayilan) — Gemini'nin su an hangi modelleri kullanabildigini "
          "(API'den canli listelenir), son Gemini hatasini ve Ollama'nin kurulu/calisir durumunu gosterir; 'yapay zeka durumu nedir', 'neden hata "
          "verdin', 'ollama calisiyor mu' sorularinda kullan. kind=gec (mode='gemini'|'ollama'|'otomatik') — METIN SOHBETININ hangi saglayiciya "
          "gidecegini GERCEKTEN degistirir (kozmetik degil): 'ollama'ya gec/yerel modele gec' derse mode=ollama, 'gemini'ye gec/bulut modele don' "
          "derse mode=gemini, 'otomatik moda al' derse mode=otomatik cagir. Gecis oncesi Ollama/Gemini erisimi GERCEKTEN dogrulanir; basarisiz olursa "
          "onceki saglayici degismeden kalir ve nedeni soylenir — SESSIZCE basarili gibi davranma. SES her zaman Gemini Live uzerinden gider (Ollama'nin "
          "ses karsiligi yok), bu sadece YAZILI sohbeti yonlendirir — kullaniciya bunu acikca belirt.",
          {"kind": (S, "durum|gec (varsayilan durum)"), "mode": (S, "gec icin: gemini|ollama|otomatik")}, []),
    _decl("software_center", "YAZILIM MAGAZASI: SARI'nin resmi winget katalogu uzerinden program arama/kurma/kaldirma/guncelleme vitrini. "
          "kind=kategoriler (varsayilan kategorileri listeler: office, browsers, ai, coding, video, photo, media, archive, system, gaming, security, internet), "
          "kind=kategori (app_id=kategori anahtari ile o kategorideki onerilen programlari listeler), "
          "kind=ara (app_id=serbest arama metni — CANLI winget katalogundan arar), "
          "kind=kur (app_id=winget ID, name=gorunen ad — ONAY ister, resmi kaynaktan sessiz kurulum yapar), "
          "kind=kaldir (app_id=winget ID — ONAY ister), kind=guncelle (app_id bos ise TUM programlari, doluysa tek programi gunceller — ONAY ister), "
          "kind=guncellemeler (guncellemesi olan programlari listeler), kind=gecmis (son kurulum/kaldirma/guncelleme islemlerini gosterir). "
          "Yalnizca Windows'ta calisir, bunu acikca soyle. Basarisiz bir kurulumu ASLA basariliymis gibi anlatma, gercek hata mesajini ilet.",
          {"kind": (S, "kategoriler|kategori|ara|kur|kaldir|guncelle|guncellemeler|gecmis"),
           "app_id": (S, "winget ID veya arama/kategori metni"), "name": (S, "goruntulenen program adi (istege bagli)")}, []),
    _decl("chatgpt", "CHATGPT HESAP BAGLANTISI: kullanici 'chatgpt'e baglan/hesabimi bagla' derse kind=bagla cagir — bu GERCEK bir "
          "'Sign in with ChatGPT' OAuth akisini baslatir (sistem tarayicisini acar, kullanici kendi ChatGPT hesabiyla giris yapar); "
          "SONUCU AYNEN ilet (basarili/basarisiz, bulunursa gercek hata metni). kind=durum — bagli mi, API anahtari mi kayitli gosterir. "
          "kind=test — GERCEK bir mini istek atip baglantinin calisip calismadigini dogrular (kozmetik degil). kind=baglantiyi_kes — "
          "baglantiyi siler. kind=anahtar_kaydet (key) — API anahtari KAYDETMEK icin (ucretli, plan kullanimindan FARKLI); kullanici "
          "anahtari sesli soylerse SESLI TEKRARLAMA, sadece 'kaydedildi' de. ChatGPT'yi ana beyin yapmak icin Ayarlar > Ana Beyin'den "
          "secim yapilmasi ve SARI'nin yeniden baslatilmasi gerekir (bu arac SADECE baglantiyi yonetir, ana beyni DEGISTIRMEZ).",
          {"kind": (S, "bagla|baglantiyi_kes|durum|test|anahtar_kaydet|anahtar_sil"), "key": (S, "anahtar_kaydet icin OpenAI API anahtari")}, []),
    _decl("chatgpt_web", "CHATGPT'nin RESMI MASAUSTU UYGULAMASINI (API/OAuth DEGIL, tarayici otomasyonu da DEGIL) kullanir — kullanicinin "
          "'ChatGPT ile normal kullanici gibi baglan' istegi icin (Build -66, Build -72'de masaustu uygulamasina gecildi: Playwright/tarayici "
          "tabanli iki eski yontem GERCEK kullanici hatalari -- baglanti kopmasi, zaman asimi, bot tespiti -- nedeniyle kaldirildi). "
          "kind=baglan — uygulama acilir/one getirilir, kullanici KENDI chatgpt.com hesabiyla GIRIS yapar (SARI parola/2FA KODU YAZMAZ); "
          "SONUCU AYNEN ilet. kind=durum — uygulama acik mi, oturum gecerli mi GERCEKTEN (UI Automation ile) kontrol eder. kind=dogrula — "
          "oturumun hala gecerli olup olmadigini dogrular. kind=gonder (text) — yazi kutusuna YAZAR, GERCEK cevabi bekler ve okur, AYNEN "
          "ilet (uydurma/kisaltma YAPMA; cevap UI Automation agacindan okunamazsa durust hata doner); oturum yoksa once kind=baglan onerilir. "
          "Kod icerirse SOHBETTE goster ve dosyaya kaydedip CALISTIRMADAN ONCE kullaniciya SOR (bu arac kendisi dosya yazmaz/calistirmaz — "
          "write_file/run_command ayrica ve her zamanki onay kurallarina tabi cagrilir). kind=kapat — SARI'nin baglanti/izleme durumunu "
          "sifirlar (uygulamanin kendisi KAPATILMAZ, kullanicinin kendi programidir).",
          {"kind": (S, "baglan|durum|dogrula|gonder|kapat"), "text": (S, "gonder icin ChatGPT'ye yazilacak mesaj"),
           "timeout": (I, "gonder icin en fazla bekleme saniyesi (varsayilan 90)")}, []),
    _decl("github_connector", "GITHUB BAGLANTISI (kullanicinin KENDI depolari): desktop_control/gh_extensions.py'den (ucuncu parti "
          "eklenti kurma) AYRI/FARKLI bir araç — bu, kullanicinin GitHub hesabindaki depolari yonetir. KIMLIK DOGRULAMA: resmi "
          "GitHub CLI'nin (`gh`) kendi 'device code' OAuth akisi kullanilir; SARI sifre/token SORMAZ/UYDURMAZ, GERCEK bir giris "
          "ekrani acilir, kullanici kodu KENDISI onaylar. kind=durum — bagli mi, hangi kullanici adiyla. kind=bagla — GERCEK GitHub "
          "giris akisini baslatir, ekrana cikan kodu ve adresi AYNEN ilet, kullanici tarayicida onaylamadan BAGLANMIS SAYMA. "
          "kind=depolar (limit) — kullanicinin depolarini listeler. kind=depo_bilgisi (repo=owner/repo). "
          "kind=depo_olustur (name, private=varsayilan true, description) — GERCEK bir ONAY ister, varsayilan OZEL; GENEL/public "
          "istenirse onay mesajinda acikca belirtilir. kind=klonla (repo, dest) — ONAY ister, bilgisayara indirir. "
          "kind=dosya_guncelle (repo, path, content, message, branch) — ONAY ister; YUKLEMEDEN ONCE icerik gizli-anahtar/sifre "
          "desenlerine karsi taranir, bulunursa YUKLEME DURDURULUR ve gercek sebep soylenir (sahte basari YOK). "
          "kind=dosya_sil (repo, path, message, branch) — ONAY ister, 'KALICI SILINECEK' acikca belirtilir. "
          "kind=dal_olustur (repo, branch, from_branch) — ONAY ister. kind=pr_ac (repo, title, body, base, head) — ONAY ister, "
          "herkese acik bir Pull Request acar. Yalnizca git ve GitHub CLI (gh) kurulu bir makinede calisir; kurulu degilse "
          "SESSIZCE basarisiz olmaz, resmi kurulum talimatini (winget) verir.",
          {"kind": (S, "durum|bagla|depolar|depo_bilgisi|depo_olustur|klonla|dosya_guncelle|dosya_sil|dal_olustur|pr_ac"),
           "limit": (I, "depolar icin, varsayilan 20"), "repo": (S, "owner/repo formatinda"),
           "name": (S, "depo_olustur icin yeni depo adi"), "private": (B, "depo_olustur icin, varsayilan true"),
           "description": (S, "depo_olustur icin aciklama"), "dest": (S, "klonla icin hedef klasor adi (istege bagli)"),
           "path": (S, "depodaki dosya yolu"), "content": (S, "dosya_guncelle icin yeni dosya icerigi"),
           "message": (S, "commit mesaji (istege bagli)"), "branch": (S, "dal adi"),
           "from_branch": (S, "dal_olustur icin taban dal (bos ise varsayilan dal kullanilir)"),
           "title": (S, "pr_ac icin PR basligi"), "body": (S, "pr_ac icin PR aciklamasi"),
           "base": (S, "pr_ac icin hedef dal (bos ise varsayilan dal)"), "head": (S, "pr_ac icin kaynak dal")}, []),
    _decl("yonetici_otomatik", "SARI'NIN HER ACILISTA OTOMATIK YONETICI (ADMIN) OLARAK ACILMASI: Windows'ta normal bir "
          "uygulama yonetici istenirse HER SEFERINDE bir UAC onay penceresi gosterir — SARI bunu atlayamaz. Tek gercek "
          "istisna: bir Gorev Zamanlayicisi gorevinin 'en yuksek yetkiyle calistir' olarak KAYDEDILMESI (bu kayit BIR "
          "KERE, acik onayla yapilir); sonraki her acilista SARI o gorev uzerinden UAC sormadan yonetici olarak "
          "baslayabilir. kind=durum — su an yonetici olarak mi calisiyor, gorev kayitli mi. kind=kur — GERCEK bir ONAY "
          "ister (SARI'ye KALICI/SUREKLI yonetici yetkisi verilecegini acikca soyler) — bu soru 'Tam Yetki' ACIK OLSA "
          "BILE ATLANMAZ (kalici yonetici yetkisi vermek, Tam Yetki'nin otomatik onaylayabilecegi islemlerden ayri "
          "tutulur); onaylanirsa Gorev Zamanlayicisi'na kaydeder (Windows kendi UAC penceresini de gosterir, bu da "
          "ATLANAMAZ). kind=kaldir — ONAY ister, kayitli gorevi siler, "
          "SARI tekrar normal (yonetici olmayan) baslar. Kullanicinin Windows hesabi Yoneticiler grubunda DEGILSE bu "
          "GERCEKTEN calismaz; boyle bir durumda GERCEK hata soylenir, sahte basari UYDURULMAZ.",
          {"kind": (S, "durum|kur|kaldir")}, []),
    _decl("instagram_watch", "INSTAGRAM ARKA PLAN IZLEME: SARI'nin kendi, bagimsiz Playwright/Chromium motoruyla "
          "(kullanicinin GERCEK Chrome profiline ASLA dokunmaz, kendi kalici profili vardir) Instagram'da ADI VERILEN bir "
          "kisiden GELEN yeni mesajlari arka planda izler; GORMEZ/YAZMAZ/GONDERMEZ, SADECE okur ve yeni mesaj gelince SESLI+masaustu "
          "bildirimiyle haber verir. kind=olustur (name=gorev adi, contact=izlenecek kisinin Instagram'daki gorunen adi) — once gorev "
          "olustur. kind=baslat (id) — GERCEK bir ONAY ister (kisisel hesaba erisim), onaylanirsa AYRI bir arka plan sureci baslatir/kullanir; "
          "ilk girişte veya oturum gecersizse tarayici GORUNUR acilir ki kullanici KENDISI giris yapsin (SARI parola/2FA kodu yazmaz, "
          "CAPTCHA/guvenlik dogrulamasini asmaya CALISMAZ). kind=duraklat/devam (id). kind=durdur (id) — gorevi durdurur (silmez). "
          "kind=sil (id) — ONAY ister, kalici siler. kind=liste veya kind=durum (id, istege bagli) — gorev(ler)in GERCEK durumunu gosterir "
          "(OLUSTURULDU/CALISIYOR/OTURUM_GECERSIZ/KISI_BULUNAMADI/HATA/DURAKLATILDI/DURDURULDU — uydurma durum YOK). "
          "kind=worker_durdur — arka plan surecini tamamen kapatir. SU AN SADECE Instagram desteklenir, baska platform YOK.",
          {"kind": (S, "olustur|baslat|duraklat|devam|durdur|sil|liste|durum|worker_durdur"),
           "id": (S, "gorev id (baslat/duraklat/devam/durdur/sil/durum icin)"),
           "name": (S, "olustur icin gorev adi"), "contact": (S, "olustur icin izlenecek Instagram kullanicisinin gorunen adi")}, []),
    _decl("screen_follow", "GERCEK ZAMANLI EKRAN TAKIBI: kullanici bir pencereyi/uygulamayi ADIYLA ('Claude'i takip et', 'Steam indirmesini izle' gibi) "
          "takip etmeni isterse kullan. kind=basla (hint=pencere basligi/program adinin bir kismi, task_name=istege bagli etiket) — ONCE pencereyi GERCEKTEN "
          "bulmaya calisir, bulamazsa ACIKCA 'bulunamadi' der (asla sahte 'takip basladi' demez). Takip arka planda (scheduler, ~20sn'de bir GERCEK bir "
          "ekran goruntusu+Gemini analiziyle) devam eder; durum degisince (TAMAMLANDI/HATA_OLUSTU/TAKILDI) kullaniciya SESLI otomatik haber verilir "
          "([GOREV MERKEZI KURALI]ndakine benzer sekilde sohbete dusen sistem mesajini ilet). kind=liste — su an takip edilenleri gosterir. kind=durum "
          "(id) — tek bir takibin son GERCEK durumunu gosterir (ekranda ne goruldugunu, tahmini degil). kind=durdur (id veya hint) — takibi birakir. "
          "ONEMLI: ekran okunamadiginda veya pencere artik yoksa bunu ACIKCA soyle, islemi 'tamamlandi' saymadan once GERCEKTEN kanitlanmis olmasini bekle.",
          {"kind": (S, "basla|durdur|liste|durum"), "hint": (S, "pencere basligi/program adi (basla/durdur icin)"),
           "task_name": (S, "istege bagli, gorev icin kisa bir etiket"), "id": (S, "durum/durdur icin takip id'si (once kind=liste ile ogren)")}, []),
    _decl("code_ai", "YEREL, UCRETSIZ, SINIRSIZ KODLAMA (Ollama): Gemini kota/hiz hatasi verirse veya agir/uzun kod uretimi gerekirse kullan. "
          "kind=durum (kurulu mu, hangi model oneriliyor), kind=kur (Ollama'yi winget ile RESMI kaynaktan kurar, ONAY ister), "
          "kind=hazirla (donanima uygun kod modelini indirir, ilk seferinde birkac GB/birkac dk surebilir), "
          "kind=yaz (path, instructions: BIR DOSYANIN TAM icerigini yerel modelle uretip yazar — buyuk/tekrarli kod dosyalari icin Gemini yerine bunu kullan). "
          "Ollama kurulu/hazir degilse HATA doner, o zaman SEN (Gemini) yazmaya devam et — sessizce atlama.",
          {"kind": (S, "durum|kur|hazirla|yaz"), "path": (S, "yaz icin: dosya yolu"), "instructions": (S, "yaz icin: dosyanin ne yapmasi gerektiginin tarifi"),
           "tur": (S, "hazirla icin: kod|bilgi (varsayilan kod)")}, ["kind"]),
    _decl("save_api_key", "Kullanici sohbette/sesli bir servis API anahtarini SOYLER/YAPISTIRIRSA (Tavily, Brave, SerpApi, Firecrawl, YouTube) "
          "bunu HEMEN bu aracla kaydet — Ayarlar'a gitmesine gerek yok. Anahtari SESLI OLARAK TEKRARLAMA/OKUMA (gizlilik), sadece 'kaydedildi' de. "
          "Gemini anahtari icin bunu KULLANMA (o, Ayarlar/ilk kurulumdaki dogrulamali akistan girilir).",
          {"service": (S, "tavily | brave | serpapi | firecrawl | youtube"), "api_key": (S, "anahtarin kendisi")}, ["service", "api_key"]),
    _decl("price_research", "ARKA PLANDA, EKRAN ACMADAN COKLU SITE FIYAT/URUN ARASTIRMASI (Tavily/Brave Search/SerpApi/Firecrawl API'lari ile; akakce, cimri, "
          "hepsiburada, sahibinden, arabam gibi siteler otomatik dahil edilir). 'su urunun en ucuzunu tum sitelerde bul', 'arka planda arastir, bana sonra "
          "listele' gibi isteklerde kullan — run_computer_task icinde cagir ki gercekten arka planda, kullaniciyi bekletmeden calissin. Sonuc hem sohbete hem "
          "KALICI NOT DEFTERINE yazilir. Hicbir API anahtari girilmemisse CALISMAZ ve kullaniciya hangi (ucretsiz) servisin anahtarini Ayarlar'a girmesi "
          "gerektigini soyler (SARI hesap acamaz/anahtar alamaz) — o durumda compare_listings (ekrandan, tek tek site) alternatifini kullan.",
          {"query": (S, "aranacak urun/ilan, ornek 'iphone 15 128gb'"), "category": (S, "telefon|elektronik|emlak|oto|market|yemek|mobilya|tekstil|kozmetik|insaat|evcilhayvan|kitap|spor|bebek|uluslararasi|genel (varsayilan genel)"),
           "max_price": (I, "ust fiyat siniri (istege bagli)")}, ["query"]),
    _decl("smart_search", "AKILLI ILAN/URUN ARAMA (SARI Smart Search): serbest metinden kriterleri (konum, fiyat araligi, oda sayisi, marka/model, sifir/ikinci el) "
          "KENDI AYIKLAR ve Tavily/Firecrawl ile coklu site tarar; ozellikle EMLAK/ARAC gibi 'gebze 1+1 kiralik 10-20 bin' tarzi KARMASIK, cok kriterli "
          "aramalarda price_research'ten daha guclu bir ayiklayicidir (basit 'en ucuz telefon' gibi aramalarda price_research yeterlidir). "
          "run_computer_task icinde cagir (arka planda calissin). Ayni API anahtarlarini (Tavily/Firecrawl) price_research ile PAYLASIR, ayrica anahtar girilmez; "
          "hicbiri yoksa CALISMAZ ve kullaniciya hangi servisin anahtarina ihtiyac oldugunu soyler.",
          {"text": (S, "serbest metin arama/tarif, ornek 'kocaeli gebze sekerpinar 1+1 kiralik 10-20 bin'"),
           "max_price": (I, "ust fiyat siniri (istege bagli, metinde zaten varsa gerekmez)")}, ["text"]),
    _decl("indirim_takip", "INDIRIM TAKIPCISI: kullanicinin belirttigi urun/aramayi SARI acikken ~30 dakikada bir arka planda tarar; onceki en dusuk "
          "fiyatin belirgin altina dusen ya da acik 'indirim/kampanya' ifadesiyle cikan sonuclari SESLI haber verir. TEK bir magaza degil, urunun "
          "etiketine (kategorisine) gore BIRDEN FAZLA magaza/site taranir (price_research ile ayni kategori listesi: elektronik, tekstil, mutfak/market, "
          "mobilya, kozmetik vb.) ve indirimi bulan TUM magazalar siralanir. kind=ekle (ad, tag) yeni urun takibe al (tag bos birakilabilir -> genel arama); "
          "kind=sil (id) takipten cikar; kind=liste takip edilenleri goster; kind=etiket_ekle / kind=etiket_sil (id, tag) bir urune etiket ekle/kaldir "
          "(etiket eklenince o kategorinin siteleri de taranmaya baslar); kind=simdi_kontrol_et hemen (30 dk beklemeden) tüm listeyi tarar ve sonucu dondurur "
          "(kullanici 'simdi kontrol et' derse ya da Uygulamalar panelinden elle calistirilinca budur). Ayni API anahtarlarini (Tavily/Brave/SerpApi/Firecrawl) "
          "price_research ile PAYLASIR, ayrica anahtar girilmez; hicbiri yoksa calismaz. Durustluk: resmi bir 'fiyat gecmisi' servisi DEGILDIR, sezgisel bir "
          "karsilastirmadir; SARI KAPALIYKEN tarama YAPILMAZ, tekrar acilinca kaldigi yerden devam eder.",
          {"kind": (S, "ekle|sil|liste|etiket_ekle|etiket_sil|simdi_kontrol_et"), "ad": (S, "ekle icin: takip edilecek urun/arama adi"),
           "tag": (S, "kategori etiketi: telefon|elektronik|emlak|oto|market|yemek|mobilya|tekstil|kozmetik|insaat|evcilhayvan|kitap|spor|bebek|uluslararasi|genel"),
           "id": (S, "sil/etiket_ekle/etiket_sil icin: urunun kimligi (liste cikisinda [t...] seklinde gorunur)")}, ["kind"]),
    _decl("ui_mode", "ARAYUZ MODU: kullanici 'sade moda gec/arayuzu sadelestir/sade arayuz' derse kind=sade; 'normal moda don/eski arayuze don' derse kind=normal cagir. "
          "Sade modda tum paneller (yan menu, CPU/RAM, hava durumu, gorevler, sohbet gecmisi) gizlenir, yalniz orta logo + dinleme durumu + yazi kutusu kalir.",
          {"kind": (S, "sade|normal|durum")}, ["kind"]),
    _decl("github_extension", "GITHUB EKLENTI MAGAZASI: arama, kurulum, calistirma, devre disi birakma/etkinlestirme, kaldirma+geri yukleme, guncelleme. "
          "kind=ara (query ile GitHub'da acik kaynak proje arar, yildiz/dil/aciklama ile listeler — kullaniciya HANGISINI istedigini SOR, tahmin etme), "
          "kind=kur (repo='owner/repo' veya github linki; ONAY ister, sadece INDIRIR, OTOMATIK CALISTIRMAZ; on-guvenlik taramasindan gecer, Uygulamalar panelinde simgesiyle gorunur), "
          "kind=liste (kurulu+etkin eklentileri sayar), kind=calistir (name; HER SEFERINDE onay ister, uclu-taraf/internetten kod oldugu icin), "
          "kind=devredisi (name; dosyalari SILMEDEN calismasini/baglantisini durdurur), kind=etkinlestir (name; devre disini geri acar), "
          "kind=kaldir (name; dosyalarini siler ama ONCE yedek alir, onay ister, SADECE o eklentinin kendi klasorune dokunur), "
          "kind=geri_yukle (name; kaldirilmis/bozulmus bir eklentiyi son yedekten geri getirir), "
          "kind=guncelle (name; GitHub'daki guncel surumle degistirir, eski surumun yedegini alir), "
          "kind=guncellemeler (kurulu eklentilerde yeni surum var mi kontrol eder). "
          "Kullanici 'kendi kendine kur ve calistirsin, sorma' derse bile kurulum/calistirma onayi ATLANMAZ (indirilen kod guvenligi); "
          "silme SADECE o eklentinin kendi dosyalarini hedefler, ortak/asistan dosyalarina ASLA dokunmaz.",
          {"kind": (S, "ara|kur|liste|calistir|devredisi|etkinlestir|kaldir|geri_yukle|guncelle|guncellemeler"),
           "query": (S, "ara icin: aranacak konu, ornek 'youtube indirici'"),
           "repo": (S, "kur icin: owner/repo veya GitHub linki"), "name": (S, "calistir/devredisi/etkinlestir/kaldir/geri_yukle/guncelle icin: eklenti adi"),
           "limit": (I, "ara icin: kac sonuc (varsayilan 8)")}, ["kind"]),
    _decl("teach_mode", "OGRENME MODU: kullanici bir programi ILK KEZ sana gosterirken kullan. kind=baslat (app=program adi; verilmezse aktif pencereden alinir) ile baslar; "
          "'bitir' ile biter; 'durum'; 'ogren' (app, text: kullanicinin soyledigi aciklamayi O PROGRAMA bagli kaydet, ornek text='cikis icin plaka alani'); "
          "'neresi' (fare imlecinin ALTINDAKI/YANINDAKI oge NEDIR diye gorerek aciklar, mod acikken otomatik ogrenir). Kullanici 'bu ne' derse VEYA bir seyi anlatirken "
          "'ogren' ile hemen kaydet. Sifre/kisisel veri kaydetme.",
          {"kind": (S, "baslat|bitir|durum|ogren|neresi"), "app": (S, "program adi"), "text": (S, "kullanicinin anlattigi bilgi")}, ["kind"]),
    _decl("make_image", "SOHBETTE GORSEL URET (ChatGPT gibi): kullanici resim/gorsel/logo/poster isterse Gemini ile uretir, sohbette gosterir, INDIR dugmesi olur. "
          "prompt = ayrintili tarif (konu, stil, renk, kompozisyon; Ingilizce daha iyi). Kullanici kendi prompt'unu verdiyse AYNEN kullan. Alakasiz cikarsa tarifi duzeltip tekrar uret.",
          {"prompt": (S, "ayrintili gorsel tarifi"), "name": (S, "dosya adi (istege bagli)")}, ["prompt"]),
    _decl("make_document", "BELGE URET: Word (docx), PDF veya duz METIN (txt); sohbette kart + INDIR dugmesi. Tutanak, dilekce, savunma, rapor, mektup, sozlesme gibi "
          "RESMI/UZUN belgeler ya da kullanicinin ACIKCA 'dosya/belge/indirilebilir/word/pdf/txt/metin dosyasi olarak ver' dedigi HER ICERIK icin kullan. "
          "Siir/kisa yazi/kisa cevap gibi kisa, gundelik icerikleri kullanici ACIKCA dosya istemedikce make_document ile dosyaya CEVIRME, dogrudan sohbette yaz "
          "(bkz. [CIKTI KURALI]). Resmi belgeler icin ONCE kullaniciya gerekli bilgileri SOR (kim/kimler, tarih, yer, olay, taraflar, plaka vb. - eksikse uydurma), "
          "sonra TAM metni yaz. Kullanici 'metin belgesi/txt/düz yazı' derse format='txt' kullan (docx'e CEVIRME). "
          "body: # baslik, ## alt baslik, - madde, 1. numarali, | tablo |, **kalin**.",
          {"format": (S, "docx, pdf veya txt"), "title": (S, "belge basligi"), "body": (S, "belgenin tam metni (basit isaretleme)"), "name": (S, "dosya adi"),
           "images": (S, "belgeye eklenecek gorsel yollari, virgulle (istege bagli, sadece docx/pdf)")}, ["format", "title", "body"]),
    _decl("make_audio", "METNI SESE CEVIR ve sohbette oynatilabilir/indirilebilir ses dosyasi ver (dogal Turkce, Gemini TTS).",
          {"text": (S, "seslendirilecek metin"), "name": (S, "dosya adi")}, ["text"]),
    _decl("deliver_zip", "Bir dosyayi/klasoru (orn. yazdigin bir kod projesi) ZIP'leyip SOHBETTE indirilebilir kart olarak ver. Kod/proje yazma gorevini bitirince, "
          "kullanici 'zip ver/indir' demesini BEKLEMEDEN, proje klasorunu bununla teslim et — sessizce diskte birakma.",
          {"source": (S, "ziplenecek dosya/klasor yolu"), "name": (S, "zip dosya adi (istege bagli)")}, ["source"]),
    _decl("media_control", "SES / MEDYA: sistem sesi veya UYGULAMA sesi (Spotify, Chrome, VLC...) kis/arttir/ayarla, sessize al, oynat-duraklat, sonraki/onceki sarki. "
          "action: volume_down | volume_up | volume_set (value=yuzde) | mute | unmute | play_pause | next | prev. app: 'spotify' vb. (bos = sistem sesi). "
          "Sonuc 'DOGRULANDI' yazmiyorsa seviyeyi okuyamadi: ekrana bakip dogrula, 'yaptim' DEME.",
          {"action": (S, "volume_down | volume_up | volume_set | mute | unmute | play_pause | next | prev"), "app": (S, "spotify | chrome | vlc ... (bos=sistem)"),
           "value": (S, "yuzde (volume_set icin)"), "steps": (I, "kac adim (istege bagli)")}, ["action"]),
    _decl("download", "DOSYA INDIR: kind=file (url, dest=klasor, filename): dogrudan baglanti ve Google Drive linkleri otomatik indirilir (devam/dogrulama, exe/zip icin Defender taramasi). "
          "Mega, Turbobit, Rapidgator, MediaFire, WeTransfer, Dropbox gibi dosya sitelerinde: kind=prepare (indirme klasoru) -> web_open -> indir dugmesi (web_click) -> kind=wait. "
          "Captcha/bekleme/premium engelleri ASILMAZ (ask_user ile kullaniciya sor). Korsan/crack/keygen indirmez. kind=info baglanti turunu soyler.",
          {"kind": (S, "file | info | prepare | wait | folder"), "url": (S, "baglanti"), "dest": (S, "hedef klasor (bos = Indirilenler/SARI_Indirilenler)"),
           "filename": (S, "dosya adi (istege bagli)"), "timeout": (I, "wait icin saniye")}, ["kind"]),
    _decl("browser_setup", "TARAYICIYI HAZIRLA: kind = status | install_chrome (resmi winget ile Chrome kur, ONAY ister) | install_extensions "
          "(reklam engelleme uBlock Origin Lite + YouTube otomatik HD/reklam atlama eklentilerini hazirlar ve tarayiciyi yeniler) | all | "
          "use_chrome (kullanici 'chrome kullan/chrome'a gec' derse — SARI'NIN KENDI otomasyon tarayicisini Chrome'a gecirir, "
          "WINDOWS'UN VARSAYILAN TARAYICISINI DEGISTIRMEZ, Chrome kurulu degilse soyler) | use_edge (ayni, Edge icin). "
          "Eklentiler yalniz SARI tarayicisinda, performans modunda calisir.",
          {"kind": (S, "status | install_chrome | install_extensions | all | use_chrome | use_edge")}, ["kind"]),
    _decl("app_launch", "UYGULAMA/SITE ACICI: 'sahibinden, letgo, dolap, trendyol, gmail, drive, whatsapp, spotify, discord, telegram ...' gibi isimle: once kuruluysa DOGRUDAN acar; "
          "resmi winget paketi varsa (onayla) kurar; yoksa site olarak uygulama penceresinde acar ve masaustune kisayol birakir. name='liste' bilinenleri sayar.",
          {"name": (S, "uygulama/site adi"), "install": (B, "eksikse kur (varsayilan true)"), "shortcut": (B, "masaustu kisayolu (varsayilan true)")}, ["name"]),
    _decl("mail", "GMAIL (IMAP/SMTP, kullanicinin bagladigi hesap): kind = status | list (folder: inbox|spam|trash|sent|all, query: Gmail arama dili ornek 'from:github newer_than:1d', unread_only, limit) | "
          "read (uid, folder) | find_codes (query: son e-postalarda gelen kutusu+spam icinde DOGRULAMA KODU/onay baglantisi bulur; hesap acma/onay icin) | "
          "send (to, subject, body, attachments[]) | delete (uids[], folder; Cope tasir, onay ister) | disconnect. Sifre ASLA sorulmaz/yazilmaz; baglanti Ayarlar'dan kurulur.",
          {"kind": (S, "islem"), "folder": (S, "inbox|spam|trash|sent|all"), "query": (S, "Gmail arama ifadesi"), "limit": (I, "adet"),
           "unread_only": (B, "yalniz okunmamis"), "uid": (S, "e-posta uid"), "uids": ("ARRAY", "uid listesi"),
           "to": (S, "alici"), "subject": (S, "konu"), "body": (S, "metin"), "attachments": ("ARRAY", "ek dosya yollari")}, ["kind"]),
    _decl("schedule", "ZAMANLI IS: kind = add | list | remove. add icin job_kind: task (zamaninda SARI'ye gorev ver: 'WhatsApp Web'den X grubuna su mesaji yaz'), "
          "notify (hatirlat), mail_watch (her every_seconds sn'de Gmail'e bak, yeni e-posta gelince haber ver; query ile sinirla, en az 15 sn). "
          "Zaman: at='HH:MM' veya 'YYYY-MM-DD HH:MM', ya da in_minutes, ya da every_seconds; daily=true her gun. remove icin id ('hepsi' hepsini siler).",
          {"kind": (S, "add|list|remove"), "job_kind": (S, "task|notify|mail_watch"), "goal": (S, "yapilacak is (task)"), "text": (S, "hatirlatma metni"),
           "at": (S, "HH:MM veya tarih saat"), "in_minutes": (N, "kac dakika sonra"), "every_seconds": (N, "tekrar araligi sn"),
           "daily": (B, "her gun tekrarla"), "query": (S, "mail_watch Gmail aramasi"), "id": (S, "silinecek is")}, ["kind"]),
    _decl("profile", "Kullanici profili: kind = get | set (ad, soyad, yas, hitap, sehir, meslek, not). Bilgisayarin sahibini ogrenince kaydet; ona adiyla/hitabiyla seslen.",
          {"kind": (S, "get|set"), "ad": (S, "ad"), "soyad": (S, "soyad"), "yas": (S, "yas"), "hitap": (S, "nasil hitap edilsin (patron...)"),
           "sehir": (S, "sehir"), "meslek": (S, "meslek"), "not": (S, "not")}, ["kind"]),
    _decl("pc_care", "Bilgisayar bakimi: kind = drivers_check (eksik/hatali surucuyu bul), drivers_install (Windows Update'ten surucu kur), system_files (sfc+DISM onarimi), "
          "runtimes (VC++/DirectX/.NET resmi paketleri - eksik DLL cozumu), dll (arg: eksik dll adi -> hangi resmi paket), virus_status, virus_update, "
          "virus_scan (arg: quick|full), virus_custom (arg: klasor), health (disk sagligi). DLL'i internet sitelerinden ASLA indirme.",
          {"kind": (S, "islem turu"), "arg": (S, "dll adi / tarama turu / klasor (istege bagli)")}, ["kind"]),
    _decl("design_image", "TASARIM GORSELI: Gemini ile uygulama/site/arayuz tasarim GORSELI uretir ve SOHBETTE kullaniciya gosterir. Yeni arayuz isteginde KOD YAZMADAN ONCE bunu cagir. "
          "prompt: ekranlar, bolumler, duzen, renk paleti, yazi stili, gercekci icerik, oneriler (Ingilizce veya Turkce, ayrintili). Degisiklik icin revise_of = onceki gorsel dosya yolu.",
          {"project": (S, "proje adi"), "prompt": (S, "ayrintili tasarim tarifi"), "revise_of": (S, "degistirilecek onceki gorselin yolu (istege bagli)")}, ["project", "prompt"]),
    _decl("view_image", "Bir gorsel dosyayi (tasarim, ekran goruntusu) gor. Onayli tasarimi birebir uygulamadan once ve sonuc kontrolunde kullan.",
          {"path": (S, "dosya yolu")}, ["path"]),
    _decl("design_preview", "TASARIM-ONCE: bir arayuz/uygulama/site yapmadan ONCE gorsel taslak uret. 'html' = tam, satir ici CSS'li, gercekci icerikli, MODERN bir HTML sayfasi (ekran goruntusu gibi); "
          "hedef dil/cerceve ne olursa olsun (Python, C#, Kotlin, Unity UI, web...) taslak budur. Dosyayi kaydeder, SARI tarayicisinda acar, PNG alir. Sonra ask_user ile onay iste.",
          {"project": (S, "proje adi veya tam klasor yolu"), "html": (S, "tam HTML (<!doctype html>...)"), "title": (S, "taslak basligi"),
           "notes": (S, "tasarim kararlari: renk paleti, yazi tipi, yerlesim, oneriler")}, ["project", "html"]),
    _decl("design_approve", "Kullanici taslagi ONAYLADIKTAN sonra cagir; onayli tasarimi kaydeder. Uretim bu taslagi birebir izler.",
          {"project": (S, "proje adi/yolu"), "version": (I, "taslak surumu (bos=son)"), "note": (S, "kullanicinin istedigi ek degisiklikler")}, ["project"]),
    _decl("project_list", "SARI_Projeler klasorundeki projeleri, TAM YOLLARIYLA listele (kullanici 'projeler nerede' derse)."),
    _decl("project_show", "Bir projenin yolunu ve dosya agacini goster; klasoru Dosya Gezgini'nde ac. Proje duzeltme/inceleme oncesi kullan.",
          {"project": (S, "proje adi veya yolu"), "open_folder": (B, "Gezgin'de ac (varsayilan true)")}, ["project"]),
    _decl("task_complete", "Gorev BITTIGINDE cagir. Once sonucu gercekten kontrol et (dosya var mi, komut hatasiz mi, ekranda gorunuyor mu).",
          {"success": (B, "basarili mi"), "summary": (S, "ne yapildi, nerede, nasil dogrulandi")}, ["success", "summary"]),
]

AGENT_TOOL_NAMES = {d["name"] for d in AGENT_TOOL_DECLARATIONS}

# Bunlardan sonra ekranin yeni goruntusu modele eklenir
GUI_TOOLS = {"click", "move_mouse", "mouse_down", "mouse_up", "drag", "scroll", "type_text", "press_keys",
             "focus_window", "window_action", "click_ui_element", "open_app", "open_path", "wait", "screenshot",
             "click_element", "hover_element", "drag_element", "scroll_until", "youtube_control", "file_dialog_fill",
             "browser_navigate", "chrome_open_url", "browser_tab", "youtube_search"}

# Ilk kullanimda JARVIS penceresinin ekrani kapatmamasi icin gizlenmesi gerekenler
SCREEN_TOOLS = {"screenshot", "screenshot_all", "click", "move_mouse", "mouse_down", "mouse_up", "drag", "scroll", "type_text",
                "press_keys", "focus_window", "window_action", "click_ui_element", "list_ui_elements",
                "click_element", "hover_element", "drag_element", "scroll_until", "youtube_control",
                "file_dialog_fill", "find_on_screen", "read_screen", "zoom_screen", "wait_for_element",
                "chrome_open_url", "browser_navigate", "browser_tab", "youtube_search"}


# ── Sesli (Live) oturuma eklenen yuksek seviye araclar ─────────────────────
LIVE_TOOL_DECLARATIONS: list[dict] = [
    _decl("run_computer_task",
          "Bilgisayarda GERCEK bir isi baslatir ve arka planda tamamlar: program acma/kullanma, dosya islemleri, "
          "kod yazma-calistirma-hata duzeltme, web sitesi/uygulama gelistirme, internette arastirma/indirme, "
          "tarayicida islem, Windows ayarlari. Birden fazla adim gerektiren HER bilgisayar gorevi icin kullan. "
          "Hemen doner; bitince sana bildirim gelir.",
          {"goal": (S, "Gorevin eksiksiz, acik tarifi (kullanicinin istedigi sonuc dahil)"),
           "max_steps": (I, "en fazla adim (varsayilan 60)")}, ["goal"]),
    _decl("computer_type",
          "Su an ODAKTA olan pencereye HEMEN metin yazar (Not Defteri, Word, tarayici arama kutusu vb.). "
          "Kullanici 'yaz', 'sunu yaz', 'not al' dediginde kullan; once ilgili uygulamayi open_app ile ac. "
          "Turkce karakter destekli.",
          {"text": (S, "yazilacak metin"), "press_enter": (B, "yazdiktan sonra Enter")}, ["text"]),
    _decl("computer_keys", "Odaktaki pencereye tus/kisayol gonderir: 'enter', 'ctrl+s', 'ctrl+a', 'alt+tab', 'win+d' ...",
          {"keys": (S, "'+' ile birlestirilmis tuslar"), "repeat": (I, "tekrar")}, ["keys"]),
    _decl("computer_youtube", "ACIK YouTube videosunu GORUP aninda kontrol eder ve ekranda dogrular: mute (sesi kapat), unmute (sesi ac), "
          "pause (duraklat), play (oynat/devam), fullscreen, exit_fullscreen, next, captions, skip_ad. Kullanici 'sesi kapat', 'durdur', "
          "'devam et', 'tam ekran yap', 'reklami atla' dediginde; 'sesi KIS/azalt' = volume_down, 'sesi ARTTIR' = volume_up, 'sesi %30 yap' = volume_30 (kapat=mute DEGIL);  bunu kullan; run_computer_task gerekmez.",
          {"action": (S, "mute | unmute | pause | play | fullscreen | exit_fullscreen | next | captions | skip_ad | volume_down (sesi kis) | volume_up (sesi arttir) | volume_30 (yuzde)")}, ["action"]),
    _decl("computer_click", "Ekranda GORUNEN bir ogeyi tarifle bulup tiklar (dugme, baglanti, simge, alan). Ornek: 'Gonder dugmesi', 'sag ustteki ayarlar disli simgesi'. "
          "Tek adimlik hizli tiklama icin; cok adimli isler icin run_computer_task.",
          {"description": (S, "tiklanacak ogenin tarifi"), "double": (B, "cift tik")}, ["description"]),
    _decl("computer_look", "Ekrani oku/yorumla ve soruyu yanitla (gorunen metin, bir seyin durumu, bir ogenin yeri). Yalnizca gordugunu soyler.",
          {"question": (S, "ekran hakkinda soru")}, ["question"]),
    _decl("computer_open_url", "Adresi tarayicinin ACIK sekmesinde acar (yeni sekme acmaz). Adres veya arama ifadesi verilebilir.",
          {"url": (S, "adres veya arama"), "new_tab": (B, "true=yeni sekme")}, ["url"]),
    _decl("web_open", "SARI'nin KENDI tarayicisinda adres ac (ayni sekmede; new_tab=true ise yeni sekme). Hizli ve guvenilir: sayfayi dogrudan okur. Pencere ARKA PLANDA kalir (kullanicinin ekranini calmaz); show=true YALNIZCA kullanici 'goster/one getir' derse.",
          {"url": (S, "adres veya site adi"), "new_tab": (B, "yeni sekme"), "show": (B, "pencereyi one getir (yalnizca kullanici isterse)")}, ["url"]),
    _decl("web_look", "SARI tarayicisindaki sayfayi OKU: baslik, adres, tiklanabilir ogeler (numarali) ve sayfa metni. web_click/web_type icin once bunu cagir.", {}),
    _decl("web_click", "SARI tarayicisinda ogeye tikla: web_look'taki NUMARA veya gorunen yazi (dugme/baglanti adi). Odeme/silme ogeleri onay ister.",
          {"target": (S, "numara veya yazi"), "double": (B, "cift tik")}, ["target"]),
    _decl("web_type", "SARI tarayicisinda alana yaz (numara/etiket/placeholder ile; bos = odaktaki alan). Sifre alanlarina yazmaz.",
          {"target": (S, "alan numarasi veya adi (opsiyonel)"), "text": (S, "metin"), "press_enter": (B, "Enter'a bas")}, ["text"]),
    _decl("web_keys", "SARI tarayicisinda tus/kisayol: Enter, Escape, ArrowDown, Control+f ...", {"keys": (S, "tus")}, ["keys"]),
    _decl("web_scroll", "SARI tarayicisinda sayfayi kaydir.", {"direction": (S, "down | up | top | bottom"), "amount": (I, "piksel (varsayilan 600)")}),
    _decl("web_media", "SARI tarayicisinda video/muzigi kontrol et ve sayfadan DOGRULA: mute, unmute, pause, play, volume_down (sesi kis), volume_up, "
          "volume_30 (yuzde), seek_10 / seek_-10 (sn ileri/geri), speed_1.5, fullscreen, exit_fullscreen, skip_ad.",
          {"action": (S, "eylem")}, ["action"]),
    _decl("web_tabs", "SARI tarayicisi sekmeleri: list | switch | close | new (index ile).",
          {"action": (S, "list | switch | close | new"), "index": (I, "sekme numarasi")}, ["action"]),
    _decl("web_youtube", "SARI tarayicisinda YouTube'da ara; play_first=true daha ONCE ACILMAMIS ilk videoyu oynatir (ayni videoyu iki kez acmaz). "
          "Kullanici 'baska video ac' derse AYNI veya farkli aramayla tekrar cagir: yeni video secilir. Ayni videoyu bilerek tekrar isterse again=true.",
          {"query": (S, "aranacak"), "play_first": (B, "ilk videoyu oynat"), "again": (B, "ayni videoyu tekrar ac")}, ["query"]),
    _decl("web_extension", "SARI tarayicisina eklenti kur: Chrome Web Store/Edge eklenti adresi veya 32 harfli kimlik. Ekle'ye basar; tarayicinin onay penceresini kullanici onaylar.",
          {"ref": (S, "adres veya eklenti kimligi")}, ["ref"]),
    _decl("web_store_search", "CHROME WEB STORE ARAMA (gercek tarayici uzantilari, github_extension'daki acik kaynak projelerden FARKLI). Kullanici 'chrome eklentilerini/uzantilarini "
          "goster/ara' derse kullan. SARI'nin kendi tarayicisinda GERCEK magaza arama sayfasi acilir, sonuclar okunur (best-effort). HICBIR SEYI OTOMATIK KURMAZ; kurmak icin "
          "web_extension(ref=<url>) cagir (tarayicinin KENDI onay penceresini acar).",
          {"query": (S, "aranacak uzanti"), "limit": (I, "en fazla kac sonuc (varsayilan 8)")}, ["query"]),
    _decl("screen_activity", "Surekli ekran izlemenin kaydi: kullanicinin SON actigi/kapattigi pencereler (saatli) ve izleme hizi (kare/sn). 'Ne actim?', 'az once ne yaptim?' icin."),
    _decl("see_windows", "TUM acik pencereleri listele: program, baslik, hangi monitorde, on planda mi, simge durumunda mi, YANIT VERMIYOR / UYARI-HATA-ONAY penceresi var mi. "
          "Bir programi (Visual Studio, oyun, vb.) goremiyorsan once bunu cagir, sonra focus_window ile one getir.", {}),
    _decl("look_at_window", "Belirli bir PENCEREYI dogrudan yakala ve sorunu yanitla/yorumla (baska pencerelerin arkasinda olsa da; Visual Studio, Unity, Android Studio, "
          "oyunlar, hata/uyari pencereleri). Metin, hata mesajlari, oyun durumu, kod gorunur. Tikla­mak icin once focus_window sonra click_element.",
          {"window": (S, "pencere basligindan bir parca"), "question": (S, "ne ogrenmek istiyorsun (bos=genel analiz)")}, ["window"]),
    _decl("screenshot_all", "TUM monitorlerin tek goruntusunu al (hangi ekranda ne acik, genel bakis). Tiklamadan once normal screenshot kullan.", {}),
    _decl("restart_as_admin", "SARI'yi YONETICI olarak yeniden baslat (Windows UAC penceresini kullanici onaylar). Yonetici yetkisinde calisan programlara (Visual Studio vb.) tikla/yaz engellendiginde kullan; once kullaniciya soyle.", {}),
    _decl("set_voice", "Ses cipini (sesi) ANINDA degistirir. Kullanici 'sesini degistir', 'Juniper sesine gec', 'erkek sese gec' dediginde kullan. "
          "ref: cip adi (gorunen ad) veya kimligi: sicak, charon, puck, kore, aoede, fenrir, zephyr, leda, orus.",
          {"ref": (S, "cip adi veya kimligi")}, ["ref"]),
    _decl("rename_voice", "Bir ses cipinin gorunen adini degistirir. Ornek: 'sicak sesin adini Elif yap'. Bos ad = varsayilan ad.",
          {"ref": (S, "degisecek cip (mevcut adi veya kimligi)"), "name": (S, "yeni ad")}, ["ref", "name"]),
    _decl("set_ui_option", "SARI arayuzunde hizli ayar: weather_city (hava durumu sehri, ornek 'Ankara'; bos=otomatik konum) veya accent (arayuz rengi: altin, mavi, yesil, kirmizi, mor, turuncu, pembe, turkuaz, beyaz). "
          "theme: tema paketi (altin, safir, zumrut, yakut, ametist, gunes, okyanus, neon, cam, minimal). hide/show: arayuz ogesini gizle/goster (sistem, saat, hava, avatar, baslik, mikrofon, hizli, sohbet, yan, profil, sekmeler, marka, cevrimici, durum, fps; show+hepsi = hepsini goster). "
          "Kullanici 'hava durumunu Izmir yap', 'arayuzu mavi yap', 'neon temasi', 'sohbeti gizle', 'hava durumunu goster' derse bunu kullan. Daha kapsamli arayuz degisikligi icin run_computer_task.",
          {"option": (S, "weather_city | accent | theme | hide | show"), "value": (S, "deger")}, ["option", "value"]),
    _decl("set_hidden_mode", "SARI penceresini gizler/gosterir (arka planda calismaya devam eder). Kullanici 'kendini gizle', 'arka plana gec' derse hidden=true; 'gel', 'goster' derse false.",
          {"hidden": (B, "true=gizle, false=goster")}, ["hidden"]),
    _decl("set_full_control", "Tam Kontrol modunu acar/kapatir. Aciksa SARI siradan onaylari sormadan yapar; guvenlik ayari, sifre/odeme, silme ve kapatma HER ZAMAN sorulur.",
          {"enabled": (B, "true=ac")}, ["enabled"]),
    _decl("stop_computer_task", "Calisan bilgisayar gorevini HEMEN durdurur. Kullanici 'dur', 'iptal', 'vazgec' derse kullan."),
    _decl("computer_task_status", "Calisan bilgisayar gorevinin durumunu ve son adimlarini verir."),
    _decl("computer_task_history", "Gecmis bilgisayar gorevlerini ve basarilarini listeler (kullanici 'neler yaptin' derse).",
          {"query": (S, "aranacak kelime (opsiyonel)"), "limit": (I, "kayit sayisi")}),
    _decl("clear_computer_history", "Kullanici ISTERSE gorev gecmisi ve islem kayitlarini siler.",
          {"include_notes": (B, "ajanin kalici notlarini da sil")}),
]
LIVE_TOOL_DECLARATIONS += [d for d in AGENT_TOOL_DECLARATIONS if d["name"] in ("mail", "schedule", "profile", "web_window", "browser_setup", "app_launch", "registry", "fullscreen", "download", "media_control", "brain", "make_image", "make_document", "make_audio", "deliver_zip", "teach_mode", "compare_listings", "code_ai", "save_api_key", "ai_providers", "github_extension", "ui_mode", "indirim_takip", "surum_bilgisi", "guncelleme", "software_center", "screen_follow")]
LIVE_TOOL_NAMES = {d["name"] for d in LIVE_TOOL_DECLARATIONS}


# ── Dagitici ────────────────────────────────────────────────────────────────
def _i(v, default=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def dispatch(ctx: ToolContext, name: str, args: dict) -> ToolResult:
    """Bir araci calistirir. Her sonuc ToolResult; TaskStopped yukari firlatilir."""
    args = dict(args or {})
    safety.check_stop()
    try:
        if name in INPUT_TOOLS:
            # Paralel gorevler fare/klavyeyi sirayla kullanir (tek fiziksel girdi); durdurma beklerken de calisir
            while not gui.INPUT_LOCK.acquire(timeout=0.25):
                safety.check_stop()
            try:
                res = _call(ctx, name, args)
            finally:
                gui.INPUT_LOCK.release()
        else:
            res = _call(ctx, name, args)
        if not isinstance(res, ToolResult):
            res = ToolResult(str(res if res is not None else "Tamam."))
        if name in ("click", "type_text", "press_keys", "drag", "scroll", "click_element", "drag_element",
                    "youtube_control") and power_tools.foreground_is_elevated_blocking():
            res.text += power_tools.UIPI_NOTE
        store.log_audit(ctx.task_id, name, args, res.text, "ok")
        return res
    except safety.TaskStopped:
        raise
    except safety.Denied as e:
        return ToolResult(f"REDDEDILDI: {e}")
    except gui.GuiUnavailable as e:
        store.log_audit(ctx.task_id, name, args, f"HATA {e}", "error")
        return ToolResult(f"Hata: bu ozellik su an kullanilamiyor — {e}")
    except Exception as e:  # arac hatasi modele geri verilir, ajan duzeltir
        store.log_audit(ctx.task_id, name, args, f"HATA {type(e).__name__}: {e}", "error")
        return ToolResult(f"Hata ({type(e).__name__}): {e}")


INPUT_TOOLS = {"media_control", "click", "move_mouse", "mouse_down", "mouse_up", "drag", "scroll", "type_text", "press_keys",
               "focus_window", "window_action", "fullscreen", "click_ui_element", "list_ui_elements", "open_app", "open_path",
               "click_element", "hover_element", "drag_element", "scroll_until", "youtube_control",
               "file_dialog_fill", "chrome_open_url", "browser_navigate", "browser_tab", "youtube_search",
               "wait_for_element", "find_on_screen", "screenshot"}
MOUSE_TOOLS = {"click", "move_mouse", "mouse_down", "mouse_up", "drag", "scroll", "click_ui_element",
               "click_element", "hover_element", "drag_element", "scroll_until", "youtube_control"}
KEYBOARD_TOOLS = {"type_text", "press_keys", "file_dialog_fill", "browser_tab"}


def _region(v):
    """'x1,y1,x2,y2' (0-1000) → liste veya None."""
    if not v:
        return None
    try:
        parts = [float(p) for p in str(v).replace(";", ",").split(",")]
        return parts if len(parts) == 4 else None
    except ValueError:
        return None


WEB_TOOLS = {"web_open", "web_look", "web_click", "web_type", "web_keys", "web_scroll", "web_media", "web_tabs",
             "web_youtube", "web_extension", "web_window", "web_store_search"}


def _web(ctx: ToolContext, name: str, a: dict) -> ToolResult:
    from . import sari_browser

    b = sari_browser.get()
    if b is None:
        return ToolResult("SARI tarayicisi kullanilamiyor (" + (sari_browser.SariBrowser().error or "playwright/Edge/Chrome eksik") +
                          "). Eski yontemler: chrome_open_url, youtube_control, click_element.")
    try:
        if name == "web_open":
            return ToolResult(b.open(a.get("url", ""), bool(a.get("new_tab", False)), bool(a.get("show", False))))
        if name == "web_look":
            return ToolResult(b.look())
        if name == "web_click":
            label = b.target_text(a.get("target", ""))
            reason = screen_tools.risky_click_reason(label)
            if reason:
                safety.gate(ctx.task_id, "web_click", {"hedef": label[:120]}, safety.Risk(safety.CONFIRM, reason),
                            f"SARI tarayicida su ogeye tiklamak istiyor: '{label[:120]}'")
            return ToolResult(b.click(a.get("target", ""), bool(a.get("double", False))))
        if name == "web_type":
            return ToolResult(b.type(a.get("target", ""), str(a.get("text", "")), bool(a.get("press_enter", False))))
        if name == "web_keys":
            return ToolResult(b.keys(str(a.get("keys", ""))))
        if name == "web_scroll":
            return ToolResult(b.scroll(str(a.get("direction", "down")), int(a.get("amount") or 600)))
        if name == "web_media":
            return ToolResult(b.media(str(a.get("action", ""))))
        if name == "web_tabs":
            idx = a.get("index")
            return ToolResult(b.tabs(str(a.get("action", "list")), int(idx) if idx is not None else None))
        if name == "web_youtube":
            return ToolResult(b.youtube_search(str(a.get("query", "")), bool(a.get("play_first", False)), bool(a.get("again", False))))
        if name == "web_window":
            return ToolResult(b.window(str(a.get("action", "maximize"))))
        if name == "web_extension":
            safety.gate(ctx.task_id, "web_extension", {"ref": str(a.get("ref", ""))[:120]},
                        safety.Risk(safety.CONFIRM, "tarayiciya yazilim/eklenti kurulumu"), "SARI tarayicisina eklenti kuracak")
            return ToolResult(b.install_extension(str(a.get("ref", ""))))
        if name == "web_store_search":
            items = b.chrome_store_search(str(a.get("query", "")), int(a.get("limit") or 8))
            if not items:
                return ToolResult(f"Chrome Web Store'da '{a.get('query','')}' icin sonuc bulunamadi (ya da magaza sayfasi acilamadi/yapisi degismis olabilir).")
            lines = [f"Chrome Web Store sonuclari (bunlar GITHUB ACIK KAYNAK EKLENTILERI DEGIL, GERCEK TARAYICI UZANTILARI — kurmak icin tarayicinin kendi 'Ekle' onayi gerekir):"]
            for it in items:
                lines.append(f"- {it.get('name','')} — {it.get('desc','')[:100]} ({it.get('url','')})")
            return ToolResult("\n".join(lines))
    except (safety.Denied, safety.TaskStopped):
        raise
    except Exception as e:      # noqa: BLE001
        return ToolResult(f"SARI tarayicisi hatasi: {type(e).__name__}: {str(e)[:200]}")
    return ToolResult("Bilinmeyen web araci.")


def _look_at_window(ctx: ToolContext, a: dict) -> ToolResult:
    hw = gui._find_hwnd(str(a.get("window", "")))
    if not hw:
        return ToolResult("Bu adda pencere bulunamadi. see_windows ile acik pencerelere bak.")
    try:
        img, black = gui.capture_window(hw)
    except Exception as e:      # noqa: BLE001
        return ToolResult(f"Pencere yakalanamadi: {e}")
    jpg = gui.jpeg_bytes(img, 1600, 70)
    if black:
        return ToolResult("Pencere goruntusu SIYAH geldi: tam ekran (exclusive) DirectX oyunu/uygulamasi dogrudan yakalanamaz. "
                          "Cozum: oyunu 'Pencereli' veya 'Cercevesiz pencere' modunda calistir, sonra tekrar dene.", image=jpg)
    q = str(a.get("question", "")).strip() or ("Bu pencerede ne goruluyor? Acik dosya/proje, menu, dugmeler, hata veya uyari mesajlari (tam metni), "
                                              "oyunsa oyun durumu (can, skor, harita, dusmanlar) ozetle.")
    try:
        ask = screen_tools._ask(ctx)
        ans = ask("Bu bir masaustu penceresinin goruntusu. Turkce, kisa ve somut yanitla. " + q, [jpg])
    except Exception as e:      # noqa: BLE001
        return ToolResult(f"Pencere yakalandi ama yorumlanamadi: {e}", image=jpg)
    return ToolResult(str(ans).strip(), image=jpg)


def _call(ctx: ToolContext, name: str, a: dict):
    from . import settings

    if name in MOUSE_TOOLS and settings.get("mouse") is False:
        return ToolResult("Fare kontrolu KAPALI (kullanici arayuzden kapatti). Tiklamadan baska bir yol dene "
                          "(klavye, dogrudan URL, komut) veya kullaniciya fareyi acmasini soyle.")
    if name in KEYBOARD_TOOLS and settings.get("keyboard") is False:
        return ToolResult("Klavye kontrolu KAPALI (kullanici arayuzden kapatti). Yazmadan baska bir yol dene "
                          "(dosya araclari, komut) veya kullaniciya klavyeyi acmasini soyle.")
    if name in SCREEN_TOOLS:
        ctx.before_gui()

    # Ekran / giris
    if name == "screenshot":
        return ToolResult("Ekran goruntusu alindi.\n" + gui.windows_overview(12), image=gui.screenshot_jpeg())
    if name == "see_windows":
        return ToolResult(gui.windows_overview(40) or "Pencere listesi alinamadi (yalnizca Windows).")
    if name == "screenshot_all":
        img = gui.grab_all_screens()
        return ToolResult(f"Tum monitorler ({img.width}x{img.height}). Not: tiklama koordinatlari bu goruntuye gore degil; once ilgili ekranda screenshot al.",
                          image=gui.jpeg_bytes(img, 1800, 65))
    if name == "look_at_window":
        return _look_at_window(ctx, a)
    if name == "click":
        return gui.click(a["x"], a["y"], a.get("button", "left"), _i(a.get("clicks"), 1))
    if name == "move_mouse":
        return gui.move(a["x"], a["y"])
    if name == "mouse_down":
        return gui.mouse_down(a.get("x"), a.get("y"), a.get("button", "left"))
    if name == "mouse_up":
        return gui.mouse_up(a.get("x"), a.get("y"), a.get("button", "left"))
    if name == "drag":
        return gui.drag(a["x1"], a["y1"], a["x2"], a["y2"])
    if name == "scroll":
        return gui.scroll(_i(a.get("amount"), -3), a.get("x"), a.get("y"))
    if name == "type_text":
        title = gui.foreground_title()
        if safety.is_sensitive_window(title):
            safety.gate(ctx.task_id, "type_text", {"window": title, "chars": len(str(a.get("text", "")))},
                        safety.Risk(safety.CONFIRM, "sifre/odeme/giris penceresi"),
                        f"Hassas olabilecek bir pencereye ('{title[:60]}') yazilacak.")
        return gui.type_text(a.get("text", ""), bool(a.get("press_enter", False)))
    if name == "press_keys":
        return gui.press_keys(a.get("keys", ""), _i(a.get("repeat"), 1))
    if name == "wait":
        end = time.time() + max(0.2, min(30.0, float(a.get("seconds", 1))))
        while time.time() < end:
            safety.check_stop()
            time.sleep(0.2)
        return "Beklendi."
    if name == "get_clipboard":
        return gui.get_clipboard() or "(pano bos)"
    if name == "set_clipboard":
        gui.set_clipboard(str(a.get("text", "")))
        return "Panoya kopyalandi."

    # Pencereler
    if name == "list_windows":
        rows = gui.list_windows()
        return "\n".join(f"{w['title'][:70]} | {w['process']}{' | simge' if w['minimized'] else ''}" for w in rows) or "Pencere yok."
    if name == "focus_window":
        return gui.focus_window(a["title"])
    if name == "window_action":
        return gui.window_action(a["title"], a["action"], _i(a.get("x")), _i(a.get("y")),
                                 _i(a.get("width")), _i(a.get("height")))
    if name == "list_ui_elements":
        els = gui.list_ui_elements(a.get("window_title", ""))
        return "\n".join(f"{e['type']} | {e['name']} | id={e['auto_id']} | x={e['x']} y={e['y']}" for e in els) or "Oge bulunamadi."
    if name == "click_ui_element":
        return gui.click_ui_element(a.get("window_title", ""), a.get("name", ""),
                                    a.get("control_type", ""), a.get("auto_id", ""))
    if name == "open_app":
        from actions.open_app import open_app

        res = open_app(a.get("app_name", "")) or f"{a.get('app_name')} acildi."
        if "acilamadi" not in res.lower() and "bulunamad" not in res.lower() and "hata" not in res.lower():
            import threading

            threading.Thread(target=power_tools.learn_after_open, args=(a.get("app_name", ""),), daemon=True).start()
        return res
    if name == "open_path":
        return proc_tools.open_with_default(ctx, a.get("target", ""))

    # Komutlar
    if name == "run_command":
        return proc_tools.run_command(ctx, a.get("command", ""), a.get("shell", "powershell"),
                                      a.get("cwd", ""), _i(a.get("timeout"), 60))
    if name == "start_background":
        return proc_tools.start_background(ctx, a.get("command", ""), a.get("cwd", ""), a.get("shell", "powershell"))
    if name == "read_background_log":
        return proc_tools.tail_log(_i(a.get("pid"), -1), _i(a.get("lines"), 40))
    if name == "stop_background":
        return proc_tools.stop_background(_i(a.get("pid"), -1))
    if name == "list_background":
        return proc_tools.list_background()
    if name == "system_info":
        from actions.sys_info import sys_info

        return sys_info(a.get("query", "all")) or "Bilgi alinamadi."

    # Dosyalar
    if name == "list_dir":
        return fs_tools.list_dir(ctx, a.get("path", "."))
    if name == "read_file":
        return fs_tools.read_file(ctx, a["path"], _i(a.get("max_chars"), fs_tools.MAX_READ), _i(a.get("start_line"), 0))
    if name == "write_file":
        return fs_tools.write_file(ctx, a["path"], a.get("content", ""), a.get("mode", "overwrite"))
    if name == "edit_file":
        return fs_tools.edit_file(ctx, a["path"], a.get("old", ""), a.get("new", ""), bool(a.get("replace_all", False)))
    if name == "make_dir":
        return fs_tools.make_dir(ctx, a["path"])
    if name == "copy_path":
        return fs_tools.copy_path(ctx, a["src"], a["dst"])
    if name == "move_path":
        return fs_tools.move_path(ctx, a["src"], a["dst"])
    if name == "delete_path":
        return fs_tools.delete_path(ctx, a["path"])
    if name == "find_files":
        return fs_tools.find_files(ctx, a.get("root", "."), a.get("pattern", "*"), _i(a.get("limit"), 100), a.get("contains", ""))
    if name == "zip_create":
        return fs_tools.zip_create(ctx, a["source"], a["dest"])
    if name == "archive_extract":
        return fs_tools.archive_extract(ctx, a["archive"], a.get("dest", ""))

    # Teslim / GitHub
    if name == "deliver_to_desktop":
        return publish_tools.deliver_to_desktop(ctx, a["source"], a.get("name", ""))
    if name == "github_status":
        return publish_tools.github_status(ctx)
    if name == "github_publish":
        return publish_tools.github_publish(ctx, a["path"], a.get("repo_name", ""), bool(a.get("private", True)),
                                            a.get("description", ""), a.get("remote_url", ""))

    # Temizlik / performans / gelistirici / Chrome
    if name == "system_cleanup":
        return power_tools.system_cleanup(ctx, a.get("categories", ""), bool(a.get("apply", False)))
    if name == "performance_boost":
        return power_tools.performance_boost(ctx, bool(a.get("apply", False)))
    if name == "registry_set":
        return power_tools.registry_set(ctx, a["path"], a["name"], str(a.get("value", "")), a.get("type", "string"))
    if name == "dev_environment_check":
        return power_tools.dev_environment_check()
    if name == "install_dev_tool":
        return power_tools.install_dev_tool(ctx, a["tool"])
    if name == "ide_open":
        return power_tools.ide_open(ctx, a.get("ide", "vscode"), a.get("path", ""))
    if name in ("chrome_open_url", "browser_navigate"):
        return power_tools.chrome_open_url(ctx, a["url"], bool(a.get("new_tab", False)))
    if name == "browser_tab":
        return browser_nav.tab_action(a.get("action", ""))
    if name == "find_on_screen":
        return screen_tools.find_on_screen(ctx, a["description"], _region(a.get("region")))
    if name == "click_element":
        return screen_tools.click_element(ctx, a["description"], a.get("button", "left"),
                                          _i(a.get("clicks"), 1), _region(a.get("region")))
    if name == "hover_element":
        return screen_tools.hover_element(ctx, a["description"], _region(a.get("region")))
    if name == "drag_element":
        return screen_tools.drag_element(ctx, a["source"], a["target"])
    if name == "scroll_until":
        return screen_tools.scroll_until(ctx, a["description"], a.get("direction", "down"), _i(a.get("max_scrolls"), 8),
                                         _i(a.get("amount"), 5), a.get("x"), a.get("y"))
    if name == "wait_for_element":
        return screen_tools.wait_for_element(ctx, a["description"], float(a.get("timeout", 20)), bool(a.get("gone", False)))
    if name == "read_screen":
        return screen_tools.read_screen(ctx, a.get("question", ""), _region(a.get("region")))
    if name == "zoom_screen":
        return screen_tools.zoom_screen(ctx, float(a["x"]), float(a["y"]), float(a.get("size", 200)))
    if name == "youtube_control":
        return screen_tools.youtube_control(ctx, a.get("action", ""))
    if name == "file_dialog_fill":
        return screen_tools.file_dialog_fill(ctx, a.get("path", ""), bool(a.get("save", False)))
    if name.startswith("web_"):
        return _web(ctx, name, a)
    if name == "youtube_search":
        return power_tools.youtube_search(ctx, a["query"], bool(a.get("play_first", False)))
    if name in ("ui_read", "ui_edit", "ui_restore", "set_ui_option"):
        from sari_ui import customize

        try:
            if name == "ui_read":
                lines = customize.read(a["file"]).splitlines()
                st = max(0, _i(a.get("start"), 0) or 0)
                n = max(1, min(400, _i(a.get("lines"), 120) or 120))
                chunk = lines[st:st + n]
                return f"{a['file']} satir {st + 1}-{st + len(chunk)} / {len(lines)}:\n" + "\n".join(chunk)
            if name == "ui_edit":
                safety.gate(ctx.task_id, "ui_edit", {"file": a.get("file"), "old": str(a.get("old", ""))[:80]},
                            safety.Risk(safety.CONFIRM, "arayuz degisikligi"), f"SARI kendi arayuzunu degistirecek: {a.get('file')}")
                return customize.edit(a["file"], a.get("old", ""), a.get("new", ""), bool(a.get("replace_all", False)))
            if name == "ui_restore":
                return customize.restore(a.get("file", ""))
            return customize.set_option(getattr(ctx, "ui", None), a.get("option", ""), str(a.get("value", "")))
        except ValueError as e:
            return f"Hata: {e}"
    if name == "list_learned_apps":
        rows = store.list_apps(40)
        return "\n".join(f"{r['name']} — {r['opens']} kez" + (f" — {r['path']}" if r['path'] else "") for r in rows) or "Henuz ogrenilen uygulama yok."
    if name == "surum_bilgisi":
        from . import version_info

        return version_info.run(str(a.get("kind", "ozet")))
    if name == "guncelleme":
        from . import settings, updater

        kind = str(a.get("kind", "kontrol_et")).strip().lower()
        repo = str(settings.get("update_repo") or "").strip()
        if not repo:
            return "Hata: henuz bir guncelleme kaynagi (GitHub deposu) ayarlanmamis. Ayarlar'dan ekle."
        r = updater.check(repo)
        if not r.get("ok"):
            return f"Guncelleme kontrol edilemedi: {r.get('error', 'bilinmeyen hata')}"
        if not r.get("newer"):
            return f"SARI zaten guncel (surum {updater.current_build()})."
        if kind != "kur":
            return f"Yeni surum var: {r['build']}. Kurmak icin 'guncelle' de."
        safety.gate(ctx.task_id, "guncelleme", {"build": r["build"]},
                    safety.Risk(safety.CONFIRM, "SARI guncellenecek ve yeniden baslayacak"),
                    f"SARI {r['build']} surumune guncellenecek ve yeniden baslayacak. Ayarlarin/verilerin korunur.")
        ok, msg = updater.apply(r, log=ctx.log)
        if not ok:
            return f"Guncelleme basarisiz: {msg}"
        updater.restart()
        return f"{msg} SARI yeniden baslatiliyor..."

    if name == "software_center":
        from . import software_center

        kind = str(a.get("kind", "kategoriler")).strip().lower()
        return software_center.run(ctx, kind, str(a.get("app_id", "") or ""), str(a.get("name", "") or ""))

    if name == "screen_follow":
        from . import screen_follow

        kind = str(a.get("kind", "liste")).strip().lower()
        return screen_follow.run(ctx, kind, a)

    if name == "chatgpt":
        from . import chatgpt_oauth

        kind = str(a.get("kind", "durum")).strip().lower()
        return chatgpt_oauth.run(ctx, kind, a)

    if name == "chatgpt_web":
        from . import chatgpt_browser

        kind = str(a.get("kind", "durum")).strip().lower()
        return chatgpt_browser.run(ctx, kind, a)

    if name == "instagram_watch":
        from . import ig_tasks

        kind = str(a.get("kind", "liste")).strip().lower()
        return ig_tasks.run(ctx, kind, a)

    if name == "github_connector":
        from . import github_connector

        kind = str(a.get("kind", "durum")).strip().lower()
        return github_connector.run(ctx, kind, a)

    if name == "yonetici_otomatik":
        from . import admin_autostart, settings

        kind = str(a.get("kind", "durum")).strip().lower()
        if kind == "durum":
            st = admin_autostart.status()
            if not st["is_win"]:
                return "Bu ozellik yalnizca Windows'ta calisir."
            return (f"Su an {'YONETICI' if st['admin_now'] else 'normal (yonetici degil)'} olarak calisiyor. "
                    f"Otomatik yonetici baslatma gorevi: {'KAYITLI' if st['registered'] else 'kayitli DEGIL'}. "
                    f"Ayar: {'ACIK' if settings.get('admin_autostart') else 'KAPALI'}.")
        if kind == "kaldir":
            safety.gate(ctx.task_id, "yonetici_otomatik", {"kind": "kaldir"},
                        safety.Risk(safety.CONFIRM, "SARI'nin yonetici otomatik baslatma yetkisi kaldirilacak"),
                        "SARI'nin her acilista otomatik yonetici (admin) olarak baslamasi KAPATILACAK; "
                        "Gorev Zamanlayicisi'ndaki kayit silinecek. Devam edilsin mi?")
            ok, msg = admin_autostart.unregister()
            if ok:
                settings.set_value("admin_autostart", False)
            return msg
        if kind == "kur":
            from . import store

            # "yonetici" ALWAYS_ASK_WORDS listesinde oldugu icin normal safety.gate zaten
            # Tam Yetki/full_control acikken bile sormali — ama SARI'ye KALICI/SUREKLI yonetici
            # yetkisi vermek (bundan sonraki HER aracin tam sistem yetkisiyle calismasi demek)
            # BLOCKED kadar ciddi; bu yuzden burada safety.confirm DOGRUDAN cagrilir — Tam
            # Yetki/auto_approve_all'in full_control_allows() icindeki genel gecis-izni ("her
            # seyi otomatik onayla") BU islem icin GECERSIZ sayilir, HICBIR ayar bu soruyu atlatamaz.
            ok = safety.confirm(
                "SARI — Kalici Yonetici Yetkisi",
                "SARI'nin her acilista UAC SORMADAN, dogrudan YONETICI (admin) olarak baslamasi "
                "ISTENIYOR. Bu, SARI'nin BUNDAN SONRAKI HER ACILISINDA tam sistem yetkisiyle "
                "calisacagi anlamina gelir (kalici bir guvenlik degisikligi; 'Tam Yetki' ayari bu "
                "soruyu ATLATMAZ). Windows kendi yonetici onay (UAC) penceresini bir kez gosterecek "
                "(bu adim ATLANAMAZ). Devam edilsin mi?")
            store.log_audit(ctx.task_id, "yonetici_otomatik", {"kind": "kur"},
                            f"ONAY {'VERILDI' if ok else 'REDDEDILDI'} (kalici yonetici yetkisi, Tam Yetki GECERSIZ)",
                            safety.CONFIRM, ok)
            if not ok:
                return "Kullanici onaylamadi; yonetici otomatik baslatma kurulmadi."
            import sys as _sys
            from pathlib import Path as _Path

            pyexe = _sys.executable.replace("python.exe", "pythonw.exe")
            workdir = str(_Path(__file__).resolve().parent.parent)
            main_py = str(_Path(workdir) / "main.py")
            ok, msg = admin_autostart.register(pyexe, main_py, workdir)
            if ok:
                settings.set_value("admin_autostart", True)
            return msg
        return "Taninmayan kind. Kullan: durum | kur | kaldir."

    # Internet
    if name == "web_search":
        return web_tools.web_search(ctx, a["query"], _i(a.get("limit"), 8))
    if name == "web_fetch":
        return web_tools.web_fetch(ctx, a["url"], _i(a.get("max_chars"), 8000))
    if name == "download_file":
        return web_tools.download_file(ctx, a["url"], a.get("dest", ""))
    if name == "browser_open":
        return web_tools.browser_open(ctx, a["url"])
    if name == "browser_state":
        return web_tools.browser_state(ctx, bool(a.get("with_text", True)))
    if name == "browser_click":
        return web_tools.browser_click(ctx, a["target"], a.get("by", "css"))
    if name == "browser_fill":
        return web_tools.browser_fill(ctx, a["target"], str(a.get("value", "")), a.get("by", "css"), bool(a.get("submit", False)))
    if name == "browser_press":
        return web_tools.browser_press(ctx, a["key"])
    if name == "browser_screenshot":
        return web_tools.browser_screenshot(ctx)
    if name == "browser_close":
        return web_tools.browser_close(ctx)

    # Hafiza / iletisim
    if name == "remember":
        store.remember(str(a.get("key", "")), str(a.get("value", "")))
        return f"Kaydedildi: {a.get('key')}"
    if name == "recall":
        rows = store.recall(str(a.get("query", "")))
        return "\n".join(f"{r['key']}: {r['value']}" for r in rows) or "Kayit yok."
    if name == "say_to_user":
        ctx.say(str(a.get("message", "")))
        return "Iletildi."
    if name == "system_tweak":
        from . import system_tweaks
        if str(a.get("id", "")).lower().strip() in ("liste", "list", "hepsi", ""):
            return ToolResult(system_tweaks.listing() + "\nGenel kayit defteri icin registry_set; program kaldirma icin uninstall_app.")
        return ToolResult(system_tweaks.apply(ctx, str(a.get("id", "")), bool(a.get("undo", False))))
    if name == "uninstall_app":
        from . import system_tweaks
        return ToolResult(system_tweaks.uninstall_app(ctx, str(a.get("name", ""))))
    if name == "screen_activity":
        from . import screen_watch
        sw = screen_watch.get()
        sw.ensure_started()
        return ToolResult((sw.summary(25) or "Kayitli etkinlik yok (izleme yeni basladi).") + "\n" + sw.stats())
    if name == "registry":
        return ToolResult(power_tools.registry(ctx, str(a.get("kind", "")), str(a.get("path", "")), str(a.get("name", "")), str(a.get("value", "")), str(a.get("type", "string"))))
    if name == "download":
        from . import download_tools
        return ToolResult(download_tools.run(ctx, str(a.get("kind", "file")), a))
    if name == "make_image":
        from . import media_out
        return media_out.make_image(ctx, str(a.get("prompt", "")), str(a.get("name", "")))
    if name == "make_document":
        from . import media_out
        return media_out.make_document(ctx, str(a.get("format", "docx")), str(a.get("title", "")), str(a.get("body", "")), str(a.get("name", "")), str(a.get("images", "")))
    if name == "make_audio":
        from . import media_out
        return media_out.make_audio(ctx, str(a.get("text", "")), str(a.get("name", "")))
    if name == "deliver_zip":
        from . import media_out
        return media_out.deliver_zip(ctx, str(a.get("source", "")), str(a.get("name", "")))
    if name == "brain":
        from . import brain
        return ToolResult(brain.run(str(a.get("kind", "recall")), a))
    if name == "teach_mode":
        from . import teach_mode
        return ToolResult(teach_mode.run(str(a.get("kind", "durum")), a, ctx))
    if name == "compare_listings":
        from . import listing_finder
        return ToolResult(listing_finder.run(ctx, _i(a.get("max_pages"), 3) or 3, float(a.get("max_price") or 0), str(a.get("min_rooms", "")),
                                              str(a.get("kind", "tara")), str(a.get("site", ""))))
    if name == "save_api_key":
        svc = str(a.get("service", "")).strip().lower()
        key = str(a.get("api_key", "")).strip()
        field = {"tavily": "tavily_api_key", "brave": "brave_api_key", "serpapi": "serpapi_api_key",
                 "firecrawl": "firecrawl_api_key", "youtube": "youtube_api_key"}.get(svc)
        if not field:
            return ToolResult("Hata: gecerli servis degil (tavily|brave|serpapi|firecrawl|youtube).")
        if len(key) < 8:
            return ToolResult("Hata: anahtar cok kisa gorunuyor, tekrar dene.")
        from app_config import save_app_config
        save_app_config({field: key})
        return ToolResult(f"{svc} anahtari kaydedildi.")
    if name == "ui_mode":
        from . import settings as _settings

        kind = str(a.get("kind", "durum")).strip().lower()
        if kind in ("sade", "basit", "minimal"):
            _settings.set_value("ui_simple_mode", True)
        elif kind in ("normal", "tam", "geri"):
            _settings.set_value("ui_simple_mode", False)
        if getattr(ctx, "ui", None):
            try:
                ctx.ui.push_settings()
            except Exception:
                pass
        on = bool(_settings.get("ui_simple_mode"))
        return ToolResult("Sade arayuz acik." if on else "Normal (tam) arayuz acik.")
    if name == "github_extension":
        from . import gh_extensions
        return ToolResult(gh_extensions.run(ctx, str(a.get("kind", "ara")), a))
    if name == "ai_providers":
        from . import ai_status
        kind = str(a.get("kind", "durum")).strip().lower()
        if kind in ("gec", "degistir", "switch"):
            ok, msg = ai_status.switch(a.get("mode", "otomatik"))
            return ToolResult(msg)
        return ToolResult(ai_status.report())
    if name == "code_ai":
        from . import ollama_tools
        return ToolResult(ollama_tools.run(str(a.get("kind", "durum")), a, ctx))
    if name == "price_research":
        from . import web_research
        return ToolResult(web_research.run(ctx, str(a.get("query", "")), str(a.get("category", "genel")) or "genel", float(a.get("max_price") or 0)))
    if name == "smart_search":
        from . import smart_search_tool
        return smart_search_tool.run(ctx, str(a.get("text", "")), float(a.get("max_price") or 0))
    if name == "indirim_takip":
        from . import discount_tracker
        return ToolResult(discount_tracker.run(str(a.get("kind", "")), a))
    if name == "media_control":
        from . import media_tools
        return ToolResult(media_tools.run(str(a.get("action", "")), str(a.get("app", "")), str(a.get("value", "")), int(a.get("steps") or 0)))
    if name == "fullscreen":
        from . import window_tools
        return ToolResult(window_tools.run(str(a.get("mode", "full")), str(a.get("title", ""))))
    if name == "browser_setup":
        from . import browser_boost
        return ToolResult(browser_boost.setup(ctx, str(a.get("kind", "status"))))
    if name == "app_launch":
        from . import web_apps
        return ToolResult(web_apps.launch(ctx, str(a.get("name", "")), a.get("install", True) is not False, a.get("shortcut", True) is not False))
    if name == "mail":
        from . import mail_tools
        return ToolResult(mail_tools.run(ctx, str(a.get("kind", "")), a))
    if name == "schedule":
        from . import scheduler
        return ToolResult(scheduler.run(str(a.get("kind", "")), a))
    if name == "profile":
        from . import profile
        if str(a.get("kind", "get")) == "set":
            profile.save({k: a[k] for k in profile.FIELDS if k in a})
        return ToolResult(profile.summary())
    if name == "pc_care":
        from . import pc_care
        return ToolResult(pc_care.run(ctx, str(a.get("kind", "")), str(a.get("arg", ""))))
    if name == "design_image":
        from . import design_tools
        return design_tools.design_image(ctx, a.get("project", ""), str(a.get("prompt", "")), str(a.get("revise_of", "")))
    if name == "view_image":
        from . import design_tools
        return design_tools.view_image(ctx, a.get("path", ""))
    if name == "design_preview":
        from . import design_tools
        return design_tools.design_preview(ctx, a.get("project", ""), str(a.get("html", "")), a.get("title", ""), a.get("notes", ""))
    if name == "design_approve":
        from . import design_tools
        return design_tools.design_approve(ctx, a.get("project", ""), _i(a.get("version"), 0), a.get("note", ""))
    if name == "project_list":
        from . import design_tools
        return design_tools.project_list(ctx)
    if name == "project_show":
        from . import design_tools
        return design_tools.project_show(ctx, a.get("project", ""), a.get("open_folder", True) is not False)
    if name == "ask_user":
        ans = safety.ask(str(a.get("question", "")))
        return f"Kullanici yaniti: {ans}" if ans else "Kullanici yanit vermedi (iptal/zaman asimi). Tahmin yurutme; guvenli bir yol sec veya gorevi durdur."

    return f"Bilinmeyen arac: {name}"
