"""BUILD -72 DUZELTME: ChatGPT icin SARI artik SADECE "masaustu uygulamasi" yontemini kullanir.

GECMIS (durustce kayitli kalsin diye OKU_BENI.txt'de de var): Build -66..-70'te burada
Playwright/CDP tabanli IKI yontem vardi -- "izole profil" (SARI'ya ozel, ayri Chromium) ve
"kendi Chrome'um" (kullanicinin gunluk Chrome'una CDP ile baglanma). Kullanici GERCEK, canli
kullanimda bu iki yontemle ARDISIK olarak su hatalarla karsilasti: TargetClosedError (kilitli
profil), "hata ayiklama portu acilmadi (zaman asimi)", yanlis/gorunmeyen sekmede calisma, ve
en sonunda Google/OpenAI'nin otomasyon-karsiti "robot" tespiti ("kendi tarayicimda bile bot
olarak algiliyor, dogrulama gelmiyor"). SARI bu tespiti ATLATACAK bir hile YAPMAZ (kurallara
aykiridir), bu yuzden bu iki yontem KOKTEN cozulemeyen bir duvara dayanmis oldu.

Kullanici acikca istedi: "chat gpt baglantılarını kaldır tum hata verenlerı" (hata veren TUM
ChatGPT baglantilarini kaldir). Bu yuzden Playwright/CDP tabanli HER IKI yontem de bu build'de
TAMAMEN KALDIRILDI -- artik tek yontem var: Build -71'de eklenen, kullanicinin KENDI onerisiyle
yazilan "masaustu uygulamasi" yontemi (desktop_control/chatgpt_desktop.py). Bu yontem Playwright/
CDP'ye hic dokunmaz, bu yuzden yukaridaki hatalarin HICBIRINE acik degildir: SARI, kullanicinin
kendi kurdugu ve kendi hesabiyla giris yapmis ChatGPT masaustu programini, tipki kullanicinin
kendisi gibi fare/klavye ile kullanir (otomasyon-tespiti SOZ KONUSU DEGILDIR, cunku bir web
sitesi degil kullanicinin kendi programi kontrol edilir).

Bu dosya artik sadece ince bir yonlendirme katmanidir -- eroai_ui/api.py'nin cagirdigi metod
isimleri (recover_session, check_session, send_message, get_browser_status, close_browser)
GERIYE DONUK UYUMLULUK icin AYNEN korunur, ama hepsi dogrudan chatgpt_desktop.py'ye gider.
"""
from __future__ import annotations

import time


class BrowserManager:
    """Artik GERCEK bir tarayici yonetmez -- chatgpt_desktop.py'ye ince bir yonlendirme katmanidir
    (bkz. modul docstring'i: Playwright/CDP tabanli iki yontem GERCEK kullanici hatalari nedeniyle
    Build -72'de tamamen kaldirildi)."""

    def __init__(self):
        self.error = ""
        self.last_status_check = 0.0

    def recover_session(self) -> tuple[bool, str]:
        """Uygulamayi acar/one getirir. SARI parola/2FA kodu YAZMAZ -- ilk giris kullanicinin
        kendisine aittir."""
        from . import chatgpt_desktop

        return chatgpt_desktop.connect()

    def check_session(self) -> dict:
        """GERCEKTEN UI Automation agacina bakarak oturumun gecerli olup olmadigini soyler
        (tahmin ETMEZ)."""
        self.last_status_check = time.time()
        from . import chatgpt_desktop

        return chatgpt_desktop.check_session()

    def get_browser_status(self) -> dict:
        from . import chatgpt_desktop

        st = chatgpt_desktop.get_status()
        return {
            "platform": "chatgpt",
            "open": st.get("open", False),
            "headless": False,
            "last_status_check": self.last_status_check,
            "error": self.error,
            "mode": "masaustu",
            "own_chrome": False,
        }

    def close_browser(self) -> None:
        # ChatGPT masaustu uygulamasi KULLANICININ KENDI programidir -- SARI onu ASLA kapatmaz
        # (tipki WhatsApp Desktop'ta oldugu gibi); SARI tarafinda zaten tutulan bir kaynak yok.
        return

    def send_message(self, text: str, timeout: float = 90.0) -> tuple[bool, str]:
        """ChatGPT masaustu uygulamasina GERCEK bir mesaj yazar, gonderir, GERCEK cevabi
        (UI Automation agacindan okuyarak -- UYDURMADAN) dondurur."""
        from . import chatgpt_desktop

        return chatgpt_desktop.send_message(text, timeout=timeout)


_shared: BrowserManager | None = None


def get_manager() -> BrowserManager:
    """Modul icinde TEK, paylasilan bir BrowserManager (geriye donuk uyumluluk icin)."""
    global _shared
    if _shared is None:
        _shared = BrowserManager()
    return _shared


def run(ctx, kind: str, a: dict) -> str:
    """toolset.py'nin 'chatgpt_web' araci icin dispatch -- kind'a gore BrowserManager
    metodlarini cagirir, SONUCU AYNEN iletir (sahte basari UYDURMAZ)."""
    bm = get_manager()
    k = (kind or "durum").strip().lower()
    if k == "durum":
        st = bm.get_browser_status()
        sess = bm.check_session() if st["open"] else {"logged_in": False, "error": "uygulama henuz acik degil"}
        return (f"ChatGPT masaustu uygulamasi: {'acik' if st['open'] else 'kapali'}"
                f" | Oturum: {'GIRIS YAPILMIS' if sess.get('logged_in') else 'giris gerekiyor'}"
                + (f" ({sess['error']})" if sess.get("error") else ""))
    if k in ("baglan", "giris", "giris_yap"):
        ok, msg = bm.recover_session()
        return msg if ok else f"Baglanamadi: {msg}"
    if k == "dogrula":
        sess = bm.check_session()
        if sess.get("logged_in"):
            return "Oturum GECERLI, giris yapilmis."
        return f"Oturum GECERSIZ: {sess.get('error') or 'bilinmiyor'}. kind=baglan ile uygulamayi ac."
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
        return "ChatGPT masaustu uygulamasi SARI tarafindan kapatilmaz (kullanicinin kendi programi) -- baglanti/izleme durumu sifirlandi."
    return "Gecersiz tur. Kullanilabilir: durum, baglan, dogrula, gonder (arg=text), kapat."
