"""BUILD -71: ChatGPT'nin RESMI Windows masaustu uygulamasini (Electron tabanli, OpenAI'nin
kendi programi) OS-seviyesinde (win32/UI Automation) kontrol eder.

NEDEN: Build -68/-69/-70'te "kendi Chrome'um" modu bile GERCEK kullanimda Google/OpenAI'nin
otomasyon-tespit sistemlerine takildi -- kullanici bildirdi: "kendi tarayicisida bot olarak
algiliyor, dogrulama gelmiyor". Bu, Playwright/CDP baglantisinin KENDISININ tespit edilebilir
olmasindan kaynaklanir (navigator.webdriver, CDP parmak izi, vb.) -- SARI bu tespiti ATLATACAK
bir hile YAPMAZ/YAPMAYACAK (kurallara aykiridir).

Bu modul KOKTEN FARKLI bir yontemdir: bir web sitesine Playwright/CDP ile HIC BAGLANMAZ.
Sadece, kullanicinin ZATEN KURMUS ve (varsayilan olarak) GIRIS YAPMIS oldugu ChatGPT masaustu
programini, tipki kullanicinin kendisi gibi fare/klavye ile kullanir (ayni desktop_control/gui.py
+ actions/open_app.py altyapisi, SARI'nin genel masaustu otomasyonunda zaten kullandigi).
Otomasyon-tespiti SOZ KONUSU DEGILDIR: bu bir web sitesini "bot" gibi kontrol etmek degil,
kullanicinin kendi programini onun yerine tiklayip yazmaktir (ayni WhatsApp Desktop ozelligi
icin actions/whatsapp.py'nin yaptigi gibi).

SINIRLAMA (durustce belirtilmeli, UYDURULMAZ): cevabi okumak UI Automation agacina DAYANIR.
Uygulama erisilebilirlik agacini GOSTERMEZSE (ornegin gelecekteki bir surumde kapatilirsa)
cevap okunamaz; bu durumda sahte/uydurma bir cevap DONDURULMEZ, acik bir hata mesaji donulur.
SARI parola/2FA kodu YAZMAZ -- ilk giris kullanicinin kendisi tarafindan yapilmalidir.
"""
from __future__ import annotations

import time

_WINDOW_HINT = "chatgpt"
_APP_NAME = "ChatGPT"
_TEXTY_TYPES = ("Text", "Document")
_EDIT_TYPES = ("Edit", "Document")


def _window_open() -> bool:
    try:
        from . import gui

        gui._find_hwnd(_WINDOW_HINT)
        return True
    except Exception:
        return False


def _focus() -> tuple[bool, str]:
    """ChatGPT masaustu uygulamasini acar (kapaliysa) ve one getirir."""
    try:
        from actions.open_app import open_app
    except Exception as e:  # noqa: BLE001
        return False, f"Uygulama acma modulu yuklenemedi: {type(e).__name__}: {e}"
    msg = open_app(_APP_NAME)
    lowered = msg.lower()
    if "bulunamadi" in lowered or ("acilamadi" in lowered and "acildi" not in lowered):
        return False, (f"ChatGPT masaustu uygulamasi bulunamadi/acilamadi: {msg} "
                        "(kurulu oldugundan emin olun; kurulu degilse OpenAI'nin resmi "
                        "Windows uygulamasini kurup tekrar deneyin).")
    time.sleep(1.2)
    try:
        from . import gui

        r = gui.focus_window(_WINDOW_HINT)
        return True, r
    except Exception as e:  # noqa: BLE001
        return False, (f"ChatGPT penceresi bulunamadi/one getirilemedi: {type(e).__name__}: {e}. "
                        "Uygulama henuz acilmis olabilir, bir sure sonra tekrar deneyin.")


def _find_composer():
    """UIA agacinda yazi kutusunu bulur -- genelde pencerenin EN ALTINDAKI Edit/Document kontrolu."""
    from . import gui

    try:
        els = gui.list_ui_elements(_WINDOW_HINT, max_items=150, time_budget=6.0)
    except Exception:
        return None
    edits = [e for e in els if e.get("type") in _EDIT_TYPES]
    if not edits:
        return None
    edits.sort(key=lambda e: e.get("y", 0))
    return edits[-1]


def check_session() -> dict:
    """GERCEKTEN UI Automation agacina bakarak soyler (tahmin ETMEZ); pencereyi one GETIRMEZ
    (durum sorgusu her cagrildiginda kullanicinin odagini calmasin diye)."""
    if not _window_open():
        return {"logged_in": False, "error": "ChatGPT masaustu penceresi acik degil (once 'baglan')"}
    composer = _find_composer()
    if composer is None:
        return {"logged_in": False,
                "error": "yazi kutusu gorunmuyor (giris gerekebilir ya da UI Automation agaci okunamiyor)"}
    return {"logged_in": True, "error": ""}


def get_status() -> dict:
    return {"platform": "chatgpt", "open": _window_open()}


def connect() -> tuple[bool, str]:
    """Uygulamayi acar/one getirir. SARI parola/2FA YAZMAZ -- giris kullanicinin kendisine aittir."""
    ok, msg = _focus()
    if not ok:
        return False, msg
    sess = check_session()
    if sess.get("logged_in"):
        return True, (f"{msg} ChatGPT masaustu uygulamasi hazir gorunuyor "
                       "(yazi kutusu bulundu).")
    return True, (f"{msg} Giris durumu otomatik DOGRULANAMADI ({sess.get('error')}) -- "
                   "ekrana bakip gerekiyorsa KENDI hesabinizla giris yapin.")


def send_message(text: str, timeout: float = 90.0) -> tuple[bool, str]:
    """Yazi kutusuna GERCEK bir mesaj yazar, gonderir, UI Automation agacindan cevabi okumaya
    calisir. Metin elemanlari bir sure degismeyi BIRAKINCA ('kararli' oldugunda) cevabin
    tamamlandigi varsayilir (Playwright'teki 'Durdur dugmesi kayboldu' testinin UIA karsiligi --
    bu uygulamada Playwright'in gordugu gibi ozel bir 'Durdur' dugmesi secici-ile GUVENILIR
    bulunamadigindan bu yontem tercih edildi)."""
    from . import gui

    ok, msg = _focus()
    if not ok:
        return False, msg
    composer = _find_composer()
    if composer is None:
        return False, ("ChatGPT penceresinde yazi kutusu bulunamadi (UI Automation agaci "
                        "gorunmuyor olabilir). Uygulamanin acik ve giris yapilmis oldugundan emin olun.")
    try:
        gui.click(composer["x"], composer["y"])
        time.sleep(0.15)
        gui.type_text(text, press_enter=True)
    except Exception as e:  # noqa: BLE001
        return False, f"Mesaj yazilamadi: {type(e).__name__}: {e}"
    deadline = time.time() + timeout
    last_texts: list[str] = []
    stable_since: float | None = None
    while time.time() < deadline:
        time.sleep(1.0)
        try:
            els = gui.list_ui_elements(_WINDOW_HINT, max_items=200, time_budget=4.0)
        except Exception:
            continue
        texts = [e.get("name", "") for e in els if e.get("type") in _TEXTY_TYPES and len(e.get("name", "")) > 2]
        if texts == last_texts and texts:
            if stable_since is None:
                stable_since = time.time()
            elif time.time() - stable_since > 2.0:
                break
        else:
            stable_since = None
            last_texts = texts
    if not last_texts:
        return False, "Cevap okunamadi (UI Automation agacinda metin bulunamadi; zaman asimina ugramis olabilir)."
    reply = (last_texts[-1] or "").strip()
    if not reply:
        return False, "Cevap bos geldi (zaman asimina ugramis olabilir)."
    return True, reply
