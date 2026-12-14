"""InstagramConnector: Instagram DOM'u uzerinden GERCEK okuma (yazma/gonderme YOK, bu round'da
sadece okuma istendi). Resmi bir "kisisel DM okuma" API'si YOKTUR (Instagram/Meta boyle bir seyi
ucuncu parti bagimsiz uygulamalara sunmaz); bu yuzden sayfa METNI/yapisi okunur — Instagram arayuzu
degisirse bu modul BOZULABILIR (best-effort, acikca soylenir). CAPTCHA/guvenlik dogrulamasi/2FA
GORULURSE asilmaya CALISILMAZ, oldugu gibi kullaniciya bildirilir.

Fonksiyon adlari spec ile birebir eslesir (snake_case):
  connect / checkAuthentication / searchContact / locateConversation /
  readAccessibleMessages / detectNewMessages / saveLastMessage / disconnect
"""
from __future__ import annotations

import re
import time


class InstagramConnector:
    def __init__(self, browser_manager):
        self.bm = browser_manager
        self.last_message_cache: dict[str, str] = {}  # contact_id -> son gorulen mesaj metni (hash degil, kisa ozet)

    # ---- spec: connect() ----
    def connect(self) -> tuple[bool, str]:
        ok, msg = self.bm.open_platform()
        if not ok:
            return False, msg
        auth = self.check_authentication()
        if not auth["logged_in"]:
            return False, f"Baglanilamadi: {auth.get('error', 'oturum yok')}"
        return True, "Instagram'a baglanildi (mevcut oturum kullanildi)."

    # ---- spec: checkAuthentication() ----
    def check_authentication(self) -> dict:
        return self.bm.check_session()

    def _security_check_text(self, page) -> str | None:
        """CAPTCHA/guvenlik dogrulama/2FA sayfada GORULUYOR mu? Gorulurse metnini dondurur (asilmaya
        CALISILMAZ)."""
        try:
            body = page.inner_text("body", timeout=3000).lower()
        except Exception:
            return None
        markers = ("we suspect automated behavior", "confirm it's you", "enter the code we sent",
                   "help us confirm", "unusual login attempt", "doğrulama kodu", "güvenlik kontrolü",
                   "suspicious activity", "captcha", "two-factor")
        for m in markers:
            if m in body:
                return m
        return None

    # ---- spec: searchContact() ----
    def search_contact(self, name: str) -> tuple[bool, str]:
        name = (name or "").strip()
        if not name:
            return False, "Aranacak kisi adi bos."
        page = self.bm.page
        if page is None:
            return False, "Tarayici acik degil (once connect())."
        sec = self._security_check_text(page)
        if sec:
            return False, f"GUVENLIK DOGRULAMASI GORULDU ('{sec}'); SARI bunu asmaya CALISMAZ. Kullanicinin kendisi tarayicida tamamlamasi gerekiyor."
        try:
            page.goto("https://www.instagram.com/direct/inbox/", wait_until="domcontentloaded", timeout=20000)
            btn = page.get_by_role("button", name=re.compile("new message|yeni mesaj", re.I))
            if btn.count():
                btn.first.click(timeout=4000)
            search = page.get_by_placeholder(re.compile("search|ara", re.I))
            search.first.fill(name, timeout=4000)
            page.wait_for_timeout(1200)
            results = page.locator('[role="dialog"] >> text=' + re.escape(name))
            if results.count() == 0:
                return False, f"'{name}' icin sonuc bulunamadi (DOM okunmus olabilir ama eslesme yok)."
            return True, f"'{name}' icin sonuc(lar) bulundu."
        except Exception as e:  # noqa: BLE001
            return False, f"Arama basarisiz (sayfa yapisi degismis olabilir): {type(e).__name__}: {e}"

    # ---- spec: locateConversation() ----
    def locate_conversation(self, name: str) -> tuple[bool, str]:
        page = self.bm.page
        if page is None:
            return False, "Tarayici acik degil."
        sec = self._security_check_text(page)
        if sec:
            return False, f"GUVENLIK DOGRULAMASI GORULDU ('{sec}'); asilmaya calisilmadi."
        try:
            link = page.locator(f'a[href*="/direct/t/"]:has-text("{name}")')
            if link.count() == 0:
                ok, msg = self.search_contact(name)
                if not ok:
                    return False, msg
                link = page.locator(f'a[href*="/direct/t/"]:has-text("{name}")')
            if link.count() == 0:
                return False, f"'{name}' ile bir konusma bulunamadi."
            link.first.click(timeout=4000)
            page.wait_for_timeout(1000)
            return True, f"'{name}' konusmasi acildi: {page.url}"
        except Exception as e:  # noqa: BLE001
            return False, f"Konusma acilamadi: {type(e).__name__}: {e}"

    # ---- spec: readAccessibleMessages() ----
    def read_accessible_messages(self, limit: int = 20) -> tuple[bool, list[dict]]:
        """Su an ACIK olan konusmadaki, EKRANDA GORUNEN (DOM'da erisilebilir) mesajlari okur.
        Instagram mesaj govdesine kararli/benzersiz bir ID atamadigi icin, mesaj metni+sirasindan
        SARI'nin kendi turettigi bir ozet-ID kullanilir (saveLastMessage/detectNewMessages bunu kullanir)."""
        page = self.bm.page
        if page is None:
            return False, []
        sec = self._security_check_text(page)
        if sec:
            return False, []
        try:
            nodes = page.locator('[role="row"] div[dir="auto"]')
            n = min(nodes.count(), max(1, int(limit)))
            out = []
            for i in range(n):
                try:
                    txt = nodes.nth(i).inner_text(timeout=1500).strip()
                except Exception:
                    continue
                if txt:
                    out.append({"text": txt[:500], "idx": i})
            return True, out
        except Exception:
            return False, []

    @staticmethod
    def _msg_id(contact_id: str, text: str, idx: int) -> str:
        import hashlib

        h = hashlib.sha1(f"{contact_id}|{idx}|{text}".encode("utf-8", "ignore")).hexdigest()[:16]
        return h

    # ---- spec: detectNewMessages() ----
    def detect_new_messages(self, contact_id: str) -> tuple[bool, list[dict]]:
        """store.ig_mark_message_seen ile GERCEK dedupe yapar: ayni mesaj IKI KEZ bildirilmez."""
        from . import store

        ok, msgs = self.read_accessible_messages()
        if not ok:
            return False, []
        new_ones = []
        for m in msgs:
            mid = self._msg_id(contact_id, m["text"], m["idx"])
            if store.ig_mark_message_seen("instagram", mid, contact_id):
                new_ones.append({"message_id": mid, "text": m["text"]})
        return True, new_ones

    # ---- spec: saveLastMessage() ----
    def save_last_message(self, contact_id: str, text: str) -> None:
        self.last_message_cache[contact_id] = text[:300]

    # ---- spec: disconnect() ----
    def disconnect(self) -> None:
        self.bm.close_browser()
