"""BrowserManager: SARI'nin arka plan Instagram izleyicisi icin BAGIMSIZ Playwright/Chromium motoru.

eroai_browser.py'daki SariBrowser'dan KASITLI olarak AYRIDIR: o, kullanicinin KENDI kurulu
Chrome/Edge'ine CDP ile baglanir (gorunur, etkilesimli, tek seferlik gorevler icin). Burasi ise
Kullanicinin zaten kurulu Chrome/Edge'ini (Playwright'in `launch_persistent_context`'i ile, ayri bir
"playwright install chromium" indirmesi GEREKTIRMEDEN) SARI'ya ozel, kullanicinin normal tarayici
profiline ASLA dokunmayan, kalici (oturum hatirlayan) bir profille acar; platform basina (su an
SADECE Instagram) AYRI bir profil klasoru olur. Varsayilan: HEADLESS (arka planda, pencere acmadan).
Ilk giris veya oturum gecersiz oldugunda GORUNUR (headless=False) modda acilir ki kullanici giris
yapabilsin/dogrulayabilsin — SARI parolayi/2FA kodunu kendisi YAZMAZ.

Fonksiyon adlari istenen spesifikasyonla (initialize/launchBrowser/...) BIREBIR eslesir, ancak
projenin geri kalaniyla tutarli olsun diye Python/PEP8 snake_case kullanilir:
  initialize            -> initialize()
  launchBrowser         -> launch_browser()
  createPersistentProfile -> create_persistent_profile()
  openPlatform          -> open_platform()
  checkSession          -> check_session()
  closeBrowser          -> close_browser()
  recoverSession        -> recover_session()
  getBrowserStatus      -> get_browser_status()
"""
from __future__ import annotations

import sys
import time

IS_WIN = sys.platform == "win32"

PLATFORM_URLS = {
    "instagram": "https://www.instagram.com/",
}


def _profile_dir(platform: str):
    from app_paths import data_path

    safe = "".join(c for c in (platform or "genel").lower() if c.isalnum()) or "genel"
    p = data_path("ig_profile", safe, ".keep").parent
    return p


class BrowserManager:
    """Tek bir platform (su an: instagram) icin kalici, bagimsiz bir Chromium ornegini yonetir."""

    def __init__(self, platform: str = "instagram"):
        self.platform = (platform or "instagram").strip().lower()
        self._pw = None
        self._ctx = None
        self._page = None
        self._exe: str | None = None
        self.headless = True
        self.error = ""
        self.last_status_check = 0.0

    # ---- spec: initialize() ----
    def initialize(self) -> tuple[bool, str]:
        """Playwright kurulu mu / bir Chromium-tabanli tarayici (Chrome/Edge) bulunabiliyor mu kontrol
        eder. HICBIR SEY baslatmaz.

        TASARIM NOTU: Playwright'in KENDI indirdigi Chromium yerine kullanicinin zaten kurulu Chrome/
        Edge'i (ayni eroai_browser.find_browser() yardimcisi) kullanilir — boylece kuruluma ~150MB'lik
        ayri bir "playwright install chromium" indirmesi EKLENMEZ. Ikisi de Chromium tabanlidir (spec
        'Chromium tabanlı bağımsız tarayıcı' istiyor); SARI'nin KENDI, AYRI userDataDir'i kullanildigi
        icin kullanicinin GUNLUK Chrome profiline yine de DOKUNULMAZ."""
        try:
            import playwright.sync_api  # noqa: F401
        except Exception:
            self.error = "playwright paketi kurulu degil (pip install playwright)"
            return False, self.error
        from . import eroai_browser

        probe = eroai_browser.SariBrowser()
        if not probe.available():
            self.error = probe.error or "Chrome/Edge bulunamadi."
            return False, self.error
        self._exe = probe.exe
        return True, f"Hazir ({probe.exe})."

    # ---- spec: createPersistentProfile() ----
    def create_persistent_profile(self):
        """Platforma ozel, SARI'ya ait kalici profil klasorunu olusturur (kullanicinin GERCEK Chrome
        profiline ASLA dokunmaz) ve yolunu dondurur."""
        d = _profile_dir(self.platform)
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ---- spec: launchBrowser() ----
    def launch_browser(self, headless: bool | None = None) -> tuple[bool, str]:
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
            self._pw = None
            self._ctx = None
            self.error = f"Tarayici acilamadi: {type(e).__name__}: {e}"
            return False, self.error
        return True, f"Tarayici acildi ({'gorunmez' if self.headless else 'GORUNUR'} mod), profil: {prof}"

    # ---- spec: openPlatform() ----
    def open_platform(self) -> tuple[bool, str]:
        url = PLATFORM_URLS.get(self.platform)
        if not url:
            return False, f"Bilinmeyen platform: {self.platform}"
        if self._ctx is None:
            ok, msg = self.launch_browser()
            if not ok:
                return False, msg
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception as e:  # noqa: BLE001
            self.error = f"Sayfa acilamadi: {type(e).__name__}: {e}"
            return False, self.error
        return True, f"{self.platform} acildi: {self._page.url}"

    # ---- spec: checkSession() ----
    def check_session(self) -> dict:
        """GERCEKTEN sayfaya bakarak oturumun gecerli olup olmadigini soyler (tahmin ETMEZ)."""
        self.last_status_check = time.time()
        if self._page is None:
            ok, msg = self.open_platform()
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
        if "/accounts/login" in url or "/accounts/onetap" in url:
            return {"logged_in": False, "error": "giris ekraninda (oturum yok/gecersiz)"}
        try:
            login_box = self._page.locator('input[name="username"], input[name="password"]')
            if login_box.count() > 0:
                return {"logged_in": False, "error": "sayfada giris formu gorunuyor"}
        except Exception:
            pass
        return {"logged_in": True, "error": ""}

    # ---- spec: recoverSession() ----
    def recover_session(self) -> tuple[bool, str]:
        """Headless oturum calismiyorsa (oturum dusmus olabilir) GORUNUR modda yeniden acar ki
        kullanici kontrollu bicimde tekrar giris yapabilsin. SARI parola/2FA kodu girmez."""
        self.close_browser()
        ok, msg = self.launch_browser(headless=False)
        if not ok:
            return False, msg
        ok2, msg2 = self.open_platform()
        if not ok2:
            return False, msg2
        return True, ("Oturum dogrulama icin tarayici GORUNUR modda acildi; giris gerekiyorsa "
                       "kullanici kendisi giris yapmali (SARI parola/dogrulama kodu girmez).")

    # ---- spec: getBrowserStatus() ----
    def get_browser_status(self) -> dict:
        return {
            "platform": self.platform,
            "open": self._ctx is not None,
            "headless": self.headless,
            "last_status_check": self.last_status_check,
            "error": self.error,
        }

    # ---- spec: closeBrowser() ----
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

    @property
    def page(self):
        return self._page
