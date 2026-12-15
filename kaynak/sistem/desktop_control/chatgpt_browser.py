"""BrowserManager: SARI'nin ChatGPT icin GORUNUR-giris, kalici Playwright/Chromium motoru.

desktop_control/ig_browser.py'deki BrowserManager ile AYNI mimari (kalici, SARI'ya ozel profil;
varsayilan headless/arka plan; ilk giris veya oturum gecersizse GORUNUR mod) -- ama platforma ozel
GIRIS TESPITI (login detection) ve chatgpt.com'un sohbet arayuzune GERCEK mesaj yazip GERCEK
cevabi okuma (send_message) burada AYRI yazildi. Instagram'in dosyasina (ig_browser.py) KASITLI
olarak DOKUNULMADI -- zaten calisan, test edilmis bir ozellik riske atilmasin diye.

Build -66: kullanicinin istegine karsilik yazildi -- "ChatGPT motorunu API/OAuth ile degil,
NORMAL bir kullanici gibi (kendi hesabinla, gercek web arayuzunden) baglan". SARI parolayi/2FA
kodunu KENDISI YAZMAZ: ilk giriste tarayici GORUNUR acilir, kullanici KENDI sifresini yazar;
sonraki aramalarda oturum (kalici profil sayesinde) hatirlanir ve arka planda (gorunmez) calisir.

Eski API/OAuth tabanli motor (chatgpt_oauth.py) bu build'de HENUZ kaldirilmadi -- kullanicinin
onayladigi plana gore bu, ayri, SONRAKI bir build'de yapilacak (once bu yeni motor kendi basina
test edilip dogrulanmali).

Build -68: kullanici GERCEK kullanimda Google'in "Bir robot olmadiginizi dogrulayin" ekranina
takildi (izole/otomasyon profili Google'in otomasyon-karsiti sistemlerini tetikliyor). Kullaniciya
soruldu, "ikisini de secenek olarak sun" dedi -- artik IKI mod var: "izole" (varsayilan, SARI'ya
ozel ayri profil -- yukarida anlatilan) ve "kendi_chrome" (kullanicinin GUNLUK Chrome'una CDP ile
baglanir; zaten o tarayicida buyuk ihtimalle ChatGPT'ye giris yapilmis OLDUGU icin yeni bir Google
oturum-acma akisina hic girilmez, captcha da COGUNLUKLA CIKMAZ). "kendi_chrome" modunun bedeli
ACIKCA soyleniyor: SARI baglantili oldugu surece o Chrome penceresini (sadece ChatGPT sekmesini
DEGIL) teknik olarak kontrol edebilir hale gelir, ve profil zaten varsayilan konumda acik oldugundan
SARI onu once KAPATIP yeniden acmasi gerekir -- bu yuzden "Tam Yetki" ACIK OLSA BILE HER SEFERINDE
(profil zaten hata ayiklama modunda degilse) acik bir onay istenir (admin_autostart.py'deki "cok
riskli islemler icin genel Tam Yetki YETERLI SAYILMAZ" kuraliyla BIREBIR tutarli).
"""
from __future__ import annotations

import sys
import time

IS_WIN = sys.platform == "win32"

CHATGPT_URL = "https://chatgpt.com/"
# chatgpt.com oturumsuzken bunlardan birine yonlendirir/bunlari gosterir.
_LOGIN_URL_HINTS = ("auth.openai.com", "chatgpt.com/auth", "/auth/login", "accounts.google.com")
_COMPOSER_SELECTOR = '#prompt-textarea, div[contenteditable="true"]'
_STOP_BUTTON_SELECTOR = 'button[data-testid="stop-button"], button[aria-label*="Stop" i], button[aria-label*="Durdur" i]'
_ASSISTANT_MSG_SELECTOR = '[data-message-author-role="assistant"]'
_OWN_CHROME_PORT = 9334  # sari_browser.py'nin KENDI otomasyon tarayicisinin portundan (9333) FARKLI


def _profile_dir():
    from app_paths import data_path

    p = data_path("chatgpt_profile", ".keep").parent
    return p


class BrowserManager:
    """ChatGPT icin kalici, bagimsiz bir Chromium ornegini yonetir (gorunur giris, sonra arka plan)."""

    def __init__(self):
        self._pw = None
        self._ctx = None
        self._page = None
        self._browser = None           # CDP baglantisinda (kendi_chrome modu) kullanilir
        self._own_chrome = False       # True = kullanicinin GUNLUK Chrome'una baglanildi
        self._own_chrome_proc = None
        self._exe: str | None = None
        self.headless = True
        self.error = ""
        self.last_status_check = 0.0

    def _get_mode(self) -> str:
        try:
            from . import settings

            m = (settings.get("chatgpt_browser_mode") or "izole").strip().lower()
            return m if m in ("izole", "kendi_chrome", "masaustu") else "izole"
        except Exception:
            return "izole"

    def initialize(self) -> tuple[bool, str]:
        """Playwright kurulu mu / bir Chromium-tabanli tarayici (Chrome/Edge) bulunabiliyor mu
        kontrol eder. HICBIR SEY baslatmaz. ig_browser.py ile AYNI tasarim nedeniyle: kullanicinin
        zaten kurulu Chrome/Edge'i kullanilir, ayri bir "playwright install chromium" indirmesi
        GEREKMEZ; kullanicinin GUNLUK tarayici profiline yine de DOKUNULMAZ (ayri userDataDir)."""
        try:
            import playwright.sync_api  # noqa: F401
        except Exception:
            self.error = "playwright paketi kurulu degil (pip install playwright)"
            return False, self.error
        from . import sari_browser

        probe = sari_browser.SariBrowser()
        if not probe.available():
            self.error = probe.error or "Chrome/Edge bulunamadi."
            return False, self.error
        self._exe = probe.exe
        return True, f"Hazir ({probe.exe})."

    def create_persistent_profile(self):
        d = _profile_dir()
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _kill_stale_profile_processes(self) -> int:
        """BUILD -66b DUZELTME: SARI yeniden baslatildiginda (ornegin bir guncelleme sonrasi)
        'chatgpt_profile' klasorunu kullanan ONCEKI bir chrome.exe penceresi ACIK KALABILIR --
        Playwright'in Python tarafindaki nesnesi (bu BrowserManager) yeni bir surec oldugu icin
        o ESKI pencereyi ARTIK TAKIP ETMEZ/BILMEZ, ama Chrome AYNI profil klasorune IKINCI bir
        surec acilmasina IZIN VERMEZ -- yeni baslatma girisimi bu yuzden ANINDA basarisiz olur
        (TargetClosedError). Bu, SADECE komut satirinda TAM OLARAK bu profil klasorunun yolunu
        iceren surecleri GUVENLI sekilde kapatir -- kullanicinin GUNLUK/kisisel Chrome'u FARKLI
        bir --user-data-dir kullandigi icin ASLA ETKILENMEZ. psutil kurulu degilse (olmamasi
        beklenmez, ama) sessizce 0 doner, hata UYDURMAZ."""
        try:
            import psutil
        except Exception:
            return 0
        prof = str(_profile_dir())
        n = 0
        for p in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                name = (p.info.get("name") or "").lower()
                if "chrome" not in name and "msedge" not in name:
                    continue
                cmdline = " ".join(p.info.get("cmdline") or [])
                if prof not in cmdline:
                    continue
                p.terminate()
                n += 1
            except Exception:
                continue
        return n

    def _protected_profile_dirs(self) -> list[str]:
        """BUILD -69 DUZELTME: SARI'nin KENDI arayuz penceresi de bir chrome.exe/msedge.exe
        surecidir (sari_ui/server.py, '--app=... --user-data-dir=<ui_profile>' ile acar) --
        _kill_all_chrome_processes BUNU da kapatirsa SARI'nin TUM penceresi/uygulamasi kullaniciya
        '''kendiliginden kapaniyor''' gibi gorunur (GERCEK bir kullanici bildirimiyle BULUNDU).
        Bu yuzden, komut satirinda bu profil yollarindan HERHANGI BIRINI iceren surecler ASLA
        kapatilmaz: SARI'nin kendi arayuz penceresi, Instagram'in izole tarayici profili, ve
        ChatGPT'nin KENDI izole profili (ikisi de ayri, SARI-yonetimli otomasyon pencereleridir,
        'kendi_chrome' modunun hedefi olan kullanicinin GUNLUK/varsayilan Chrome'u DEGILDIR)."""
        dirs: list[str] = [str(_profile_dir())]
        try:
            from app_paths import data_path

            dirs.append(str(data_path("ui_profile", ".keep").parent))
        except Exception:
            pass
        try:
            from . import ig_browser

            dirs.append(str(ig_browser._profile_dir("instagram")))
        except Exception:
            pass
        return [d for d in dirs if d]

    def _kill_all_chrome_processes(self) -> int:
        """BUILD -68: 'kendi_chrome' modu icin -- kullanicinin GUNLUK Chrome'unun VARSAYILAN
        profilini serbest birakmak uzere chrome.exe/msedge.exe surecleri kapatilir.
        _kill_stale_profile_processes'den FARKLI olarak KASITLI OLARAK genis kapsamlidir --
        SADECE kullanici bunu ACIKCA onayladiktan SONRA (_launch_own_chrome icindeki safety.confirm)
        cagrilir, hicbir zaman sessizce/kendiliginden degil. BUILD -69: artik SARI'nin KENDI
        yonetimli profillerini (arayuz penceresi, Instagram, ChatGPT'nin izole profili) komut
        satirindan tanıyıp ASLA kapatmaz (bkz. _protected_profile_dirs)."""
        try:
            import psutil
        except Exception:
            return 0
        protected = self._protected_profile_dirs()
        procs = []
        for p in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                name = (p.info.get("name") or "").lower()
                if name not in ("chrome.exe", "msedge.exe", "chrome", "msedge"):
                    continue
                cmdline = " ".join(p.info.get("cmdline") or [])
                if any(prot in cmdline for prot in protected):
                    continue
                p.terminate()
                procs.append(p)
            except Exception:
                continue
        # BUILD -70 DUZELTME: terminate() sadece sinyal GONDERIR, surecin GERCEKTEN
        # oldugunu BEKLEMEZ. Chrome onlarca yardimci surec (GPU, crashpad, renderer)
        # baslatir ve bunlar hemen olmeyebilir; bu surede profilin "SingletonLock"
        # dosyasi hala TUTULUR. Eger yeni bir chrome.exe bu kilit hala varken
        # baslatilirsa, Chrome YENI bir pencere ACMAZ -- sadece ESKI (olmekte olan)
        # surece sinyal gonderip KENDISI ANINDA KAPANIR; bu da "hata ayiklama portu
        # acilmadi (zaman asimi)" hatasina yol acar (GERCEK kullanici bildirimiyle
        # BULUNDU). Bu yuzden surecler GERCEKTEN olene kadar beklenir; 5 sn icinde
        # olmeyenler zorla (kill) kapatilir ve tekrar beklenir.
        if procs:
            try:
                gone, alive = psutil.wait_procs(procs, timeout=5)
                for p in alive:
                    try:
                        p.kill()
                    except Exception:
                        pass
                if alive:
                    psutil.wait_procs(alive, timeout=3)
            except Exception:
                pass
        return len(procs)

    def _launch_own_chrome(self) -> tuple[bool, str]:
        """BUILD -68: kullanicinin GUNLUK Chrome'una CDP ile baglanir -- zaten o tarayicida
        ChatGPT'ye GIRIS YAPILMIS olmasi COK muhtemel oldugu icin Google'in otomasyon-karsiti
        'robot' kontrolu buyuk ihtimalle HIC CIKMAZ (yeni bir Google oturum-acma akisina GIRILMEZ).
        Bedeli ACIKCA kullaniciya soylenir ve HER SEFERINDE (profil zaten hata ayiklama modunda
        degilse) acik onay istenir -- Tam Yetki bunu ATLATAMAZ (admin_autostart.py ile AYNI kural)."""
        from . import sari_browser

        if not sari_browser._port_open(_OWN_CHROME_PORT):
            from . import safety

            ok = safety.confirm(
                "Kendi Chrome'unuzla ChatGPT'ye baglan",
                "SARI, gunluk kullandiginiz Chrome'a baglanabilmek icin ACIK olan TUM Chrome "
                "pencerelerini KAPATIP, hata ayiklama modunda YENIDEN ACACAK. Acik sekmeleriniz "
                "Chrome'un 'kaldigi yerden devam et' ozelligine bagli olarak geri gelebilir ya da "
                "gelmeyebilir. Baglanti suresince SARI bu Chrome penceresini (sadece ChatGPT "
                "sekmesini degil) teknik olarak kontrol edebilir hale gelir. Devam edilsin mi?")
            if not ok:
                self.error = "Kullanici onaylamadi; kendi Chrome'a baglanma iptal edildi."
                return False, self.error
            self._kill_all_chrome_processes()
            time.sleep(1.5)
            try:
                import subprocess

                self._own_chrome_proc = subprocess.Popen(
                    [self._exe, f"--remote-debugging-port={_OWN_CHROME_PORT}", "--remote-allow-origins=*"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as e:  # noqa: BLE001
                self.error = f"Kendi Chrome baslatilamadi: {type(e).__name__}: {e}"
                return False, self.error
            for _ in range(60):
                if sari_browser._port_open(_OWN_CHROME_PORT):
                    break
                time.sleep(0.25)
            else:
                self.error = "Kendi Chrome hata ayiklama portu acilmadi (zaman asimi)."
                return False, self.error
        try:
            from playwright.sync_api import sync_playwright

            if self._pw is None:
                self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.connect_over_cdp(f"http://127.0.0.1:{_OWN_CHROME_PORT}")
            ctx = self._browser.contexts[0] if self._browser.contexts else self._browser.new_context()
            self._ctx = ctx
            pages = [pg for pg in ctx.pages if not pg.is_closed()]
            self._page = pages[-1] if pages else ctx.new_page()
        except Exception as e:  # noqa: BLE001
            self.error = f"Kendi Chrome'a baglanilamadi: {type(e).__name__}: {e}"
            return False, self.error
        self._own_chrome = True
        self.headless = False
        # BUILD -70 DUZELTME: Chrome zorla kapatilip yeniden acildiginda, baglandigimiz
        # sekme pencerede GORUNEN/AKTIF sekme OLMAYABILIR (ozellikle Chrome'un "Sayfalar
        # geri yuklensin mi?" uyarisiyla farkli bir sekme govdesi olusturmasi durumunda).
        # SARI mesaj yazip cevap okuyacagi sekmeyi kullaniciya da GORUNUR kilmak icin
        # one getirir -- aksi halde kullanici "google sayfasi acik, chatgpt'ye girmiyor"
        # sanir, oysa SARI AYRI, gorunmeyen bir sekmede calisiyor olabilir (GERCEK
        # kullanici bildirimiyle BULUNDU).
        try:
            self._page.bring_to_front()
        except Exception:
            pass
        return True, "Kendi Chrome'unuza baglanildi."

    def launch_browser(self, headless: bool | None = None, _retry: bool = True) -> tuple[bool, str]:
        ok, msg = self.initialize()
        if not ok:
            return False, msg
        if self._ctx is not None:
            return True, "Zaten acik."
        if self._get_mode() == "kendi_chrome":
            return self._launch_own_chrome()
        prof = self.create_persistent_profile()
        self.headless = bool(headless) if headless is not None else self.headless
        try:
            from playwright.sync_api import sync_playwright

            self._pw = sync_playwright().start()
            self._ctx = self._pw.chromium.launch_persistent_context(
                str(prof), executable_path=self._exe, headless=self.headless,
                viewport={"width": 1280, "height": 860},
                args=["--disable-blink-features=AutomationControlled"])
            self._page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
        except Exception as e:  # noqa: BLE001
            try:
                if self._pw is not None:
                    self._pw.stop()
            except Exception:
                pass
            self._pw = None
            self._ctx = None
            # BUILD -66b: bu HATA DESENI (TargetClosedError / "has been closed") GENELLIKLE
            # ESKI, ARTIK TAKIP EDILMEYEN bir chrome.exe'nin ayni profili KILITLEMESINDEN
            # kaynaklanir (bkz. _kill_stale_profile_processes docstring). Once GUVENLI sekilde
            # o surecleri temizleyip, sadece BIR KEZ tekrar denenir -- sonsuz donguye GIRMEZ.
            looks_locked = "targetclosederror" in type(e).__name__.lower() or "has been closed" in str(e).lower()
            if looks_locked and _retry:
                killed = self._kill_stale_profile_processes()
                if killed:
                    time.sleep(1.0)
                    return self.launch_browser(headless=headless, _retry=False)
            if looks_locked:
                self.error = ("Tarayici acilamadi: ChatGPT tarayici profili baska bir pencerede "
                               "acik/kilitli olabilir (ornegin onceki bir 'Giris Yap' denemesinden "
                               "kalmis olabilir). Acik olan ChatGPT tarayici penceresini kapatip "
                               "tekrar deneyin; SARI de otomatik temizlemeyi denedi ama basarili "
                               f"olamadi. (Teknik detay: {type(e).__name__}: {e})")
            else:
                self.error = f"Tarayici acilamadi: {type(e).__name__}: {e}"
            return False, self.error
        return True, f"Tarayici acildi ({'gorunmez' if self.headless else 'GORUNUR'} mod), profil: {prof}"

    def open_chatgpt(self) -> tuple[bool, str]:
        if self._ctx is None:
            ok, msg = self.launch_browser()
            if not ok:
                return False, msg
        try:
            self._page.goto(CHATGPT_URL, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:  # noqa: BLE001
            self.error = f"Sayfa acilamadi: {type(e).__name__}: {e}"
            return False, self.error
        try:
            self._page.bring_to_front()  # BUILD -70: kullanici dogru sekmeyi GORSUN
        except Exception:
            pass
        return True, f"ChatGPT acildi: {self._page.url}"

    def check_session(self) -> dict:
        """GERCEKTEN sayfaya bakarak oturumun gecerli olup olmadigini soyler (tahmin ETMEZ)."""
        self.last_status_check = time.time()
        if self._get_mode() == "masaustu":
            from . import chatgpt_desktop

            return chatgpt_desktop.check_session()
        if self._page is None:
            ok, msg = self.open_chatgpt()
            if not ok:
                return {"logged_in": False, "error": msg}
        try:
            self._page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:
            pass
        try:
            url = self._page.url
        except Exception as e:  # noqa: BLE001
            return {"logged_in": False, "error": f"sayfa okunamadi: {type(e).__name__}: {e}"}
        if any(h in url for h in _LOGIN_URL_HINTS):
            return {"logged_in": False, "error": "giris ekraninda (oturum yok/gecersiz)"}
        try:
            composer = self._page.locator(_COMPOSER_SELECTOR)
            if composer.count() == 0:
                return {"logged_in": False, "error": "sohbet kutusu gorunmuyor (muhtemelen giris gerekiyor)"}
        except Exception:
            pass
        return {"logged_in": True, "error": ""}

    def recover_session(self) -> tuple[bool, str]:
        """Oturum gecersizse GORUNUR modda yeniden acar ki kullanici kontrollu bicimde tekrar
        giris yapabilsin. SARI parola/2FA kodu YAZMAZ."""
        if self._get_mode() == "masaustu":
            from . import chatgpt_desktop

            return chatgpt_desktop.connect()
        self.close_browser()
        ok, msg = self.launch_browser(headless=False)
        if not ok:
            return False, msg
        ok2, msg2 = self.open_chatgpt()
        if not ok2:
            return False, msg2
        return True, ("Giris icin tarayici GORUNUR modda acildi; kullanici KENDI hesabiyla giris "
                       "yapmali (SARI parola/dogrulama kodu girmez).")

    def get_browser_status(self) -> dict:
        mode = self._get_mode()
        if mode == "masaustu":
            from . import chatgpt_desktop

            st = chatgpt_desktop.get_status()
            return {
                "platform": "chatgpt",
                "open": st.get("open", False),
                "headless": False,
                "last_status_check": self.last_status_check,
                "error": self.error,
                "mode": mode,
                "own_chrome": False,
            }
        return {
            "platform": "chatgpt",
            "open": self._ctx is not None,
            "headless": self.headless,
            "last_status_check": self.last_status_check,
            "error": self.error,
            "mode": mode,
            "own_chrome": self._own_chrome,
        }

    def close_browser(self) -> None:
        if self._get_mode() == "masaustu":
            # BUILD -71: ChatGPT masaustu uygulamasi KULLANICININ KENDI programidir --
            # SARI onu ASLA kapatmaz (tipki WhatsApp Desktop'ta oldugu gibi); sadece
            # SARI tarafindaki baglanti/izleme durumu sifirlanir (zaten tutulan bir sey yok).
            return
        if self._own_chrome:
            # BUILD -68: kullanicinin GERCEK, gunluk Chrome'una baglaniliyordu -- sadece
            # BAGLANTI KESILIR, kullanicinin Chrome penceresi/sekmeleri ASLA KAPATILMAZ
            # (kullanici gunluk tarayicisini SARI disinda da kullanmaya devam eder).
            try:
                if self._pw is not None:
                    self._pw.stop()
            except Exception:
                pass
            self._ctx = None
            self._page = None
            self._pw = None
            self._browser = None
            self._own_chrome = False
            return
        try:
            if self._ctx is not None:
                self._ctx.close()
        except Exception:
            pass
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:
            pass
        self._ctx = None
        self._page = None
        self._pw = None
        # BUILD -66b: kullanici ACIKCA "Kapat" dedigi icin (onay zaten verildi), bu profili
        # kullanan BASKA/ARTAN surecler de (ornegin onceki bir SARI surecinden kalmis) ayni
        # anda temizlenir -- boylece bir sonraki "Giris Yap" KILITLI profil hatasi ALMAZ.
        self._kill_stale_profile_processes()

    def send_message(self, text: str, timeout: float = 90.0) -> tuple[bool, str]:
        """Sohbet kutusuna GERCEK bir mesaj yazar, gonderir, ChatGPT'nin GERCEK cevabini
        (sayfadan okuyarak -- UYDURMADAN) dondurur. Cevap "yaziliyor" (streaming) bitene kadar
        bekler ('Durdur' dugmesinin kaybolmasiyla anlasilir); bu sure timeout ile sinirlidir."""
        if self._get_mode() == "masaustu":
            from . import chatgpt_desktop

            return chatgpt_desktop.send_message(text, timeout=timeout)
        if self._page is None or self._ctx is None:
            return False, "Tarayici acik degil (once baglanti/giris gerekir)."
        try:
            composer = self._page.locator(_COMPOSER_SELECTOR).first
            composer.click(timeout=10000)
            composer.fill(text)
            composer.press("Enter")
        except Exception as e:  # noqa: BLE001
            return False, f"Mesaj yazilamadi: {type(e).__name__}: {e}"
        try:
            stop_btn = self._page.locator(_STOP_BUTTON_SELECTOR)
            try:
                stop_btn.first.wait_for(state="visible", timeout=5000)
            except Exception:
                pass  # cevap cok hizli gelmis olabilir, bu normal
            deadline = time.time() + timeout
            while time.time() < deadline:
                if stop_btn.count() == 0:
                    break
                time.sleep(0.5)
        except Exception:
            pass
        try:
            msgs = self._page.locator(_ASSISTANT_MSG_SELECTOR)
            n = msgs.count()
            if n == 0:
                return False, "Cevap bulunamadi (sayfa yapisi degismis olabilir)."
            reply = msgs.nth(n - 1).inner_text()
        except Exception as e:  # noqa: BLE001
            return False, f"Cevap okunamadi: {type(e).__name__}: {e}"
        reply = (reply or "").strip()
        if not reply:
            return False, "Cevap bos geldi (zaman asimina ugramis olabilir)."
        return True, reply

    @property
    def page(self):
        return self._page


_shared: BrowserManager | None = None


def get_manager() -> BrowserManager:
    """Modul icinde TEK, paylasilan bir BrowserManager — her cagrida yeni tarayici ACILMASIN,
    oturum/baglanti tekrar kullanilsin diye (ig_connector.py'nin ig_browser icin yaptigi gibi)."""
    global _shared
    if _shared is None:
        _shared = BrowserManager()
    return _shared


def run(ctx, kind: str, a: dict) -> str:
    """toolset.py'nin 'chatgpt_web' araci icin dispatch -- diger araclarla (chatgpt_oauth.run,
    github_connector.run vb.) AYNI kalipta: kind'a gore BrowserManager metodlarini cagirir,
    SONUCU AYNEN iletir (sahte basari UYDURMAZ)."""
    bm = get_manager()
    k = (kind or "durum").strip().lower()
    if k == "durum":
        st = bm.get_browser_status()
        sess = bm.check_session() if st["open"] else {"logged_in": False, "error": "tarayici henuz acik degil"}
        mode_txt = "kendi Chrome'unuz" if st.get("mode") == "kendi_chrome" else "izole profil"
        return (f"Tarayici: {'acik' if st['open'] else 'kapali'}"
                f" ({'arka planda' if st['headless'] else 'GORUNUR'}, mod: {mode_txt})"
                f" | Oturum: {'GIRIS YAPILMIS' if sess.get('logged_in') else 'giris gerekiyor'}"
                + (f" ({sess['error']})" if sess.get("error") else ""))
    if k in ("baglan", "giris", "giris_yap"):
        ok, msg = bm.recover_session()
        return msg if ok else f"Baglanamadi: {msg}"
    if k == "dogrula":
        sess = bm.check_session()
        if sess.get("logged_in"):
            return "Oturum GECERLI, giris yapilmis."
        return f"Oturum GECERSIZ: {sess.get('error') or 'bilinmiyor'}. kind=baglan ile GORUNUR girise ac."
    if k == "gonder":
        text = str(a.get("text", "")).strip()
        if not text:
            return "Hata: gonderilecek 'text' bos olamaz."
        sess = bm.check_session()
        if not sess.get("logged_in"):
            return f"Once baglanti/giris gerekiyor ({sess.get('error') or 'oturum yok'}); kind=baglan dene."
        ok, out = bm.send_message(text, timeout=float(a.get("timeout") or 90))
        return out if ok else f"ChatGPT'den cevap alinamadi: {out}"
    if k == "kapat":
        bm.close_browser()
        return "ChatGPT tarayicisi kapatildi."
    return "Gecersiz tur. Kullanilabilir: durum, baglan, dogrula, gonder (arg=text), kapat."
