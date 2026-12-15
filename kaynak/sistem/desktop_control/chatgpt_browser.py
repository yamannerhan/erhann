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
        self._exe: str | None = None
        self.headless = True
        self.error = ""
        self.last_status_check = 0.0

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

    def launch_browser(self, headless: bool | None = None, _retry: bool = True) -> tuple[bool, str]:
        ok, msg = self.initialize()
        if not ok:
            return False, msg
        if self._ctx is not None:
            return True, "Zaten acik."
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
        return True, f"ChatGPT acildi: {self._page.url}"

    def check_session(self) -> dict:
        """GERCEKTEN sayfaya bakarak oturumun gecerli olup olmadigini soyler (tahmin ETMEZ)."""
        self.last_status_check = time.time()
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
        return {
            "platform": "chatgpt",
            "open": self._ctx is not None,
            "headless": self.headless,
            "last_status_check": self.last_status_check,
            "error": self.error,
        }

    def close_browser(self) -> None:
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
        return (f"Tarayici: {'acik' if st['open'] else 'kapali'}"
                f" ({'arka planda' if st['headless'] else 'GORUNUR'})"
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
