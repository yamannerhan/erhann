"""Gmail entegrasyonu (IMAP/SMTP + Google 'Uygulama sifresi').

Neden uygulama sifresi: normal Google sifresi bu yolla calismaz; 2 adimli dogrulama acikken
myaccount.google.com/apppasswords adresinden 16 haneli uygulama sifresi uretilir. Sifre DPAPI ile sifrelenip saklanir.
Baglanti YALNIZCA arayuzden (sifre modele/sohbete gitmesin diye) kurulur.
Google Drive icin ayri bir API yok: SARI tarayicisiyla (oturum acik hesapta) yapilir.
"""
from __future__ import annotations

import email
import imaplib
import re
import smtplib
import ssl
from email.header import decode_header, make_header
from email.message import EmailMessage
from pathlib import Path

from . import safety, secrets_store, settings

IMAP_HOST, SMTP_HOST = "imap.gmail.com", "smtp.gmail.com"
KEYWORDS = ("kod", "code", "dogrulama", "doğrulama", "verification", "verify", "otp", "onay", "confirm", "activate",
            "aktivasyon", "güvenlik", "security", "sifre", "şifre", "password")
SPECIAL = {"inbox": None, "spam": "\\Junk", "trash": "\\Trash", "sent": "\\Sent", "all": "\\All", "drafts": "\\Drafts"}
FALLBACK = {"spam": "[Gmail]/Spam", "trash": "[Gmail]/Trash", "sent": "[Gmail]/Sent Mail", "all": "[Gmail]/All Mail",
            "drafts": "[Gmail]/Drafts"}
ALIASES = {"gelen": "inbox", "gelen kutusu": "inbox", "inbox": "inbox", "spam": "spam", "gereksiz": "spam", "junk": "spam",
           "cop": "trash", "çöp": "trash", "trash": "trash", "gonderilen": "sent", "sent": "sent", "tum": "all", "all": "all",
           "taslak": "drafts", "drafts": "drafts"}


def _addr() -> str:
    return secrets_store.get("gmail_adres")


def configured() -> bool:
    return bool(_addr() and secrets_store.get("gmail_sifre"))


def connect(addr: str, app_password: str) -> tuple[bool, str]:
    """Giris dener; basariliysa saklar. Dondurur (ok, mesaj)."""
    addr = (addr or "").strip()
    pw = re.sub(r"\s+", "", app_password or "")
    if "@" not in addr or len(pw) < 12:
        return False, "E-posta adresi veya uygulama şifresi hatalı görünüyor (16 haneli uygulama şifresi gerekir)."
    try:
        m = imaplib.IMAP4_SSL(IMAP_HOST, 993, timeout=20)
        m.login(addr, pw)
        m.logout()
    except imaplib.IMAP4.error:
        return False, ("Google girişi kabul etmedi. 2 adımlı doğrulama açık olmalı ve 'Uygulama şifresi' "
                       "(myaccount.google.com/apppasswords) kullanılmalı; normal şifre çalışmaz.")
    except Exception as e:
        return False, f"Gmail'e ulaşılamadı: {type(e).__name__}. İnterneti kontrol et."
    secrets_store.put("gmail_adres", addr)
    secrets_store.put("gmail_sifre", pw)
    return True, f"Gmail bağlandı: {addr}"


def disconnect() -> str:
    secrets_store.delete("gmail_adres")
    secrets_store.delete("gmail_sifre")
    return "Gmail bağlantısı ve kayıtlı şifre silindi."


def _imap() -> imaplib.IMAP4_SSL:
    if not configured():
        raise RuntimeError("Gmail bagli degil. Kullanici Ayarlar > Gmail bolumunden e-posta ve uygulama sifresiyle baglamali.")
    m = imaplib.IMAP4_SSL(IMAP_HOST, 993, timeout=30)
    m.login(_addr(), secrets_store.get("gmail_sifre"))
    return m


def _folder(m, kind: str) -> str:
    kind = ALIASES.get((kind or "inbox").strip().lower(), "inbox")
    if kind == "inbox":
        return "INBOX"
    flag = SPECIAL[kind]
    try:
        typ, data = m.list()
        for raw in data or []:
            line = raw.decode("utf-8", "ignore") if isinstance(raw, bytes) else str(raw)
            if flag.lower() in line.lower():
                name = line.rsplit(' "/" ', 1)[-1].strip().strip('"')
                return name
    except Exception:
        pass
    return FALLBACK[kind]


def _select(m, name: str, readonly=True):
    typ, _ = m.select('"' + name.replace('"', "") + '"', readonly=readonly)
    if typ != "OK":
        raise RuntimeError(f"Klasor acilamadi: {name}")


def _dec(v) -> str:
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return str(v or "")


def _body(msg) -> str:
    text, html = "", ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ct = part.get_content_type()
        if part.get_content_disposition() == "attachment":
            continue
        if ct in ("text/plain", "text/html"):
            try:
                pl = part.get_payload(decode=True) or b""
                s = pl.decode(part.get_content_charset() or "utf-8", "replace")
            except Exception:
                continue
            if ct == "text/plain":
                text += s
            else:
                html += s
    if not text and html:
        text = re.sub(r"<(script|style).*?</\1>", " ", html, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()


def _search_criteria(query: str, unread: bool) -> list[str]:
    crit = []
    if unread:
        crit.append("UNSEEN")
    q = (query or "").strip()
    if q:
        # Gmail'in kendi arama dili (X-GM-RAW) kullanilir: from:, subject:, newer_than:1d ...
        return ["X-GM-RAW", '"' + q.replace('"', "") + '"'] + crit
    return crit or ["ALL"]


def list_mail(folder="inbox", query="", limit=10, unread=False) -> str:
    limit = max(1, min(int(limit or 10), 30))
    m = _imap()
    try:
        name = _folder(m, folder)
        _select(m, name)
        typ, data = m.uid("search", None, *_search_criteria(query, unread))
        uids = (data[0] or b"").split()[-limit:][::-1]
        if not uids:
            return f"'{folder}' klasorunde eslesen e-posta yok."
        rows = []
        for u in uids:
            typ, d = m.uid("fetch", u, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            hdr = email.message_from_bytes(d[0][1]) if d and d[0] else email.message_from_bytes(b"")
            rows.append(f"[{u.decode()}] {_dec(hdr['Date'])[:22]} | {_dec(hdr['From'])[:50]} | {_dec(hdr['Subject'])[:80]}")
        return f"{folder} ({len(rows)} e-posta; numara = uid):\n" + "\n".join(rows)
    finally:
        try:
            m.logout()
        except Exception:
            pass


def read_mail(uid: str, folder="inbox", max_chars=3500) -> str:
    m = _imap()
    try:
        _select(m, _folder(m, folder))
        typ, d = m.uid("fetch", str(uid), "(BODY.PEEK[])")
        if not d or not d[0]:
            return "E-posta bulunamadi."
        msg = email.message_from_bytes(d[0][1])
        atts = [_dec(p.get_filename()) for p in msg.walk() if p.get_content_disposition() == "attachment" and p.get_filename()]
        out = (f"Kimden: {_dec(msg['From'])}\nKonu: {_dec(msg['Subject'])}\nTarih: {_dec(msg['Date'])}\n"
               + (f"Ekler: {', '.join(atts)}\n" if atts else "") + "\n" + _body(msg)[:max_chars])
        return out
    finally:
        try:
            m.logout()
        except Exception:
            pass


def extract_codes(text: str) -> dict:
    codes = []
    for mm in re.finditer(r"(?<!\w)(?<!\d\.)(\d{4,8})(?!\w)(?!\.\d)", text):
        around = text[max(0, mm.start() - 35): mm.end() + 15].lower()
        if any(k in around for k in KEYWORDS) and mm.group(1) not in codes:
            codes.append(mm.group(1))
    links = [u for u in re.findall(r"https?://[^\s<>\"')]+", text)
             if re.search(r"verif|confirm|activate|aktiv|dogrula|onay|token|validate", u, re.I)]
    return {"codes": codes[:4], "links": links[:3]}


def find_codes(query="", minutes=30, folders=("inbox", "spam")) -> str:
    """Gelen kutusu VE spam'de son dakikalardaki dogrulama kodu / onay baglantilarini bulur."""
    q = (query + " newer_than:1d").strip()
    m = _imap()
    out = []
    try:
        for f in folders:
            _select(m, _folder(m, f))
            typ, data = m.uid("search", None, *_search_criteria(q, False))
            for u in (data[0] or b"").split()[-6:][::-1]:
                typ, d = m.uid("fetch", u, "(BODY.PEEK[])")
                if not d or not d[0]:
                    continue
                msg = email.message_from_bytes(d[0][1])
                ex = extract_codes(_dec(msg["Subject"]) + "\n" + _body(msg)[:6000])
                if ex["codes"] or ex["links"]:
                    out.append(f"[{f}/{u.decode()}] {_dec(msg['From'])[:40]} | {_dec(msg['Subject'])[:60]} | "
                               f"kod: {', '.join(ex['codes']) or '-'} | baglanti: {' '.join(ex['links']) or '-'}")
        return "\n".join(out) if out else "Gelen kutusunda ve spam'de dogrulama kodu/onay baglantisi bulunamadi (e-posta henuz gelmemis olabilir; biraz bekleyip tekrar dene)."
    finally:
        try:
            m.logout()
        except Exception:
            pass


def send_mail(ctx, to: str, subject: str, body: str, attachments=None) -> str:
    to = (to or "").strip()
    if not re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+(\s*,\s*[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+)*", to):
        return "Hata: gecerli bir alici e-posta adresi gerekli."
    if not configured():
        return "Hata: Gmail bagli degil (Ayarlar > Gmail)."
    safety.gate(getattr(ctx, "task_id", None), "mail_send", {"to": to, "subject": subject},
                safety.Risk(safety.CONFIRM, "e-posta gonderme"),
                f"E-posta gonderilecek.\nKime: {to}\nKonu: {subject}\n\n{(body or '')[:300]}")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = _addr(), to, subject or "(konu yok)"
    msg.set_content(body or "")
    for p in attachments or []:
        fp = Path(str(p)).expanduser()
        if not fp.is_file() or fp.stat().st_size > 20 * 1024 * 1024:
            return f"Hata: ek bulunamadi veya 20 MB'tan buyuk: {p}"
        msg.add_attachment(fp.read_bytes(), maintype="application", subtype="octet-stream", filename=fp.name)
    with smtplib.SMTP_SSL(SMTP_HOST, 465, context=ssl.create_default_context(), timeout=40) as s:
        s.login(_addr(), secrets_store.get("gmail_sifre"))
        s.send_message(msg)
    return f"E-posta gonderildi: {to} — '{subject}'."


def delete_mail(ctx, uids: list[str], folder="inbox") -> str:
    uids = [str(u) for u in (uids or []) if str(u).strip().isdigit()][:25]
    if not uids:
        return "Hata: silinecek e-posta numarasi (uid) yok."
    safety.gate(getattr(ctx, "task_id", None), "mail_delete", {"uids": uids, "folder": folder},
                safety.Risk(safety.CONFIRM, "e-posta silme (cope tasima)"),
                f"{len(uids)} e-posta Gmail Çöp kutusuna taşınacak ({folder}).")
    m = _imap()
    try:
        _select(m, _folder(m, folder), readonly=False)
        trash = _folder(m, "trash")
        n = 0
        for u in uids:
            typ, _ = m.uid("copy", u, '"' + trash + '"')
            if typ == "OK":
                m.uid("store", u, "+FLAGS", "(\\Deleted)")
                n += 1
        m.expunge()
        return f"{n} e-posta Çöp kutusuna taşındı (Gmail'de 30 gün geri alınabilir)."
    finally:
        try:
            m.logout()
        except Exception:
            pass


def count_new(query="", folder="inbox") -> list[str]:
    """Izleme icin: okunmamis ve eslesen e-postalarin uid listesi."""
    m = _imap()
    try:
        _select(m, _folder(m, folder))
        typ, data = m.uid("search", None, *_search_criteria(query, True))
        return [u.decode() for u in (data[0] or b"").split()]
    finally:
        try:
            m.logout()
        except Exception:
            pass


def run(ctx, kind: str, a: dict) -> str:
    kind = (kind or "").lower()
    try:
        if kind == "status":
            return f"Gmail bagli: {_addr()}" if configured() else "Gmail bagli degil. Ayarlar > Gmail bolumunden e-posta + uygulama sifresi ile baglanir."
        if kind == "connect":
            return "Gmail baglantisi guvenlik icin yalnizca arayuzden kurulur: Ayarlar > Gmail (e-posta + 16 haneli uygulama sifresi). Sifreyi bana soyleme/yazma."
        if kind == "disconnect":
            return disconnect()
        if kind == "list":
            return list_mail(a.get("folder", "inbox"), a.get("query", ""), a.get("limit", 10), bool(a.get("unread_only")))
        if kind == "read":
            return read_mail(a.get("uid", ""), a.get("folder", "inbox"))
        if kind == "find_codes":
            return find_codes(a.get("query", ""))
        if kind == "send":
            att = a.get("attachments") or []
            return send_mail(ctx, a.get("to", ""), a.get("subject", ""), a.get("body", ""), att if isinstance(att, list) else [att])
        if kind == "delete":
            u = a.get("uids") or a.get("uid") or []
            return delete_mail(ctx, u if isinstance(u, list) else str(u).replace(",", " ").split(), a.get("folder", "inbox"))
        return "Bilinmeyen kind. Gecerli: status, list, read, find_codes, send, delete, disconnect."
    except safety.Denied:
        raise
    except safety.TaskStopped:
        raise
    except Exception as e:
        return f"Hata ({type(e).__name__}): {e}"
