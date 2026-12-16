"""
Guvenlik katmani: risk siniflandirma, kullanici onayi, acil durdurma.

Ilkeler
  * BLOCKED  → hicbir onayla calismaz (diski silen/bicimlendiren, onarimi
               zor sistem komutlari). Kullanici bunlari kendisi yapmali.
  * CONFIRM  → kullaniciya Evet/Hayir sorulur; onay yoksa calismaz.
  * OK       → dogrudan calisir, yine de denetim kaydina yazilir.
  * Onay mekanizmasi baglanmamissa (arayuz yok) CONFIRM islemleri REDDEDILIR.
"""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

IS_WIN = sys.platform == "win32"

# ── Acil durdurma ───────────────────────────────────────────────────────────
STOP_EVENT = threading.Event()


class TaskStopped(Exception):
    """Kullanici gorevi durdurdu (acil durdurma / 'dur')."""


def request_stop() -> None:
    STOP_EVENT.set()


def clear_stop() -> None:
    STOP_EVENT.clear()


def check_stop() -> None:
    if STOP_EVENT.is_set():
        raise TaskStopped("Gorev kullanici tarafindan durduruldu.")


_hotkey_thread: threading.Thread | None = None


def start_hotkey_watcher() -> bool:
    """
    Ctrl+Alt+F12 acil durdurma tusu (Windows). Harf kombinasyonu secilmedi:
    Turkce klavyede AltGr = Ctrl+Alt oldugundan 'Ctrl+Alt+Q' gibi bir kisayol
    '@' yazarken yanlislikla tetiklenirdi.
    """
    global _hotkey_thread
    if not IS_WIN or (_hotkey_thread and _hotkey_thread.is_alive()):
        return False

    def _loop():
        import ctypes

        user32 = ctypes.windll.user32
        VK_CONTROL, VK_MENU, VK_F12 = 0x11, 0x12, 0x7B
        while True:
            try:
                down = lambda vk: bool(user32.GetAsyncKeyState(vk) & 0x8000)
                if down(VK_CONTROL) and down(VK_MENU) and down(VK_F12):
                    if not STOP_EVENT.is_set():
                        STOP_EVENT.set()
                    time.sleep(1.0)
            except Exception:
                pass
            time.sleep(0.05)

    _hotkey_thread = threading.Thread(target=_loop, daemon=True, name="erhan-stop-hotkey")
    _hotkey_thread.start()
    return True


# ── Risk siniflandirma ──────────────────────────────────────────────────────
OK, CONFIRM, BLOCKED = "ok", "confirm", "blocked"


@dataclass
class Risk:
    level: str
    reason: str = ""


_BLOCKED_PATTERNS: list[tuple[str, str]] = [
    (r"\bformat(-volume)?\s+[a-z]:", "disk bicimlendirme"),
    (r"\bformat-volume\b", "disk bicimlendirme"),
    (r"\bdiskpart\b", "disk bolumleme araci"),
    (r"\bclear-disk\b|\bremove-partition\b|\binitialize-disk\b", "disk/bolum silme"),
    (r"\bbcdedit\b", "onyukleme yapilandirmasi"),
    (r"vssadmin\s+delete", "golge kopya silme"),
    (r"\bcipher\s+/w", "bos alani silme"),
    (r"\bmkfs\b|\bdd\s+if=", "disk yazma"),
    (r"rm\s+-rf\s+/(\s|$)", "kok dizin silme"),
    (r"(del|rd|rmdir|remove-item)\b[^\n]*\b[a-z]:\\\s*($|[;&|])", "surucu kokunu silme"),
    (r"(del|rd|rmdir|remove-item)\b[^\n]*\bc:\\windows\b", "Windows klasorunu silme"),
    (r"(del|rd|rmdir|remove-item)\b[^\n]*\bc:\\users\s*($|[;&|])", "Users klasorunu silme"),
]

_SECURITY_PATTERNS = [
    r"set-mppreference", r"add-mppreference", r"disable-windowsoptionalfeature",
    r"netsh\s+advfirewall", r"set-netfirewallprofile", r"enablelua",
    r"windows\s*defender", r"set-executionpolicy", r"\buac\b",
]

_CONFIRM_PATTERNS: list[tuple[str, str]] = [
    (r"\bremove-item\b|\bdel\b|\berase\b|\brd\b|\brmdir\b|(^|[\s;&|])rm\s", "dosya/klasor silme"),
    (r"\bmove-item\b|(^|[\s;&|])mv\s|(^|[\s;&|])move\s", "dosya tasima"),
    (r"\brename-item\b|(^|\s)ren\s", "yeniden adlandirma"),
    (r"\breg\s+(add|delete|import)\b", "kayit defteri degisikligi"),
    (r"(set|new|remove)-itemproperty[^\n]*(hk(lm|cu|cr|u)|registry::)", "kayit defteri degisikligi"),
    (r"\bsc(\.exe)?\s+(stop|delete|config|create)\b|\b(stop|set|restart)-service\b", "servis degisikligi"),
    (r"\btaskkill\b|\bstop-process\b", "islem sonlandirma"),
    (r"\bshutdown\b|\brestart-computer\b|\bstop-computer\b", "bilgisayari kapatma/yeniden baslatma"),
    (r"\bwinget\s+(install|uninstall|upgrade)\b|\bchoco\s+(install|uninstall|upgrade)\b|\bscoop\s+(install|uninstall)\b", "program kurma/kaldirma"),
    (r"\bmsiexec\b|\buninstall\b|\bremove-appxpackage\b|\bwmic\s+product", "program kurma/kaldirma"),
    (r"-verb\s+runas|\brunas\b", "yonetici yetkisi (UAC)"),
    (r"\bnetsh\b", "ag ayari degisikligi"),
    (r"\bschtasks\b|\bregister-scheduledtask\b|\bnew-scheduledtask\b", "zamanlanmis gorev"),
    (r"\b(invoke-expression|iex)\b", "indirilen/uretilen kodu calistirma"),
    (r"\bgit\s+(push|reset\s+--hard|clean|checkout\s+--)\b", "geri alinmasi zor git islemi"),
    (r"\bnpm\s+(install|i)\s+(-g|--global)\b|\bpip\s+uninstall\b", "genel paket degisikligi"),
    (r"\bset-clipboard\b.*password|\bconvertto-securestring\b", "gizli bilgi isleme"),
    (r"\bdisable-|\benable-(windowsoptionalfeature)", "Windows ozelligi degisikligi"),
]

_PROTECTED_DIR_HINTS = (
    "\\windows\\", "\\program files", "\\programdata\\", "\\system32",
    "\\.ssh\\", "\\appdata\\roaming\\microsoft\\", "/etc/", "/usr/", "/bin/",
)

_SENSITIVE_WINDOW_WORDS = (
    "password", "parola", "şifre", "sifre", "sign in", "oturum aç", "giriş yap",
    "login", "payment", "ödeme", "odeme", "checkout", "kredi kart", "credit card",
    "bank", "banka", "paypal", "wallet", "cüzdan", "2fa", "doğrulama kodu",
)

_EXEC_EXTENSIONS = (".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".scr", ".jar",
                    ".msix", ".appx", ".reg", ".com", ".dll")


def classify_command(command: str) -> Risk:
    """Kabuk komutunun riskini siniflandirir."""
    text = (command or "").strip()
    low = text.lower()
    if not low:
        return Risk(OK)
    for pat, why in _BLOCKED_PATTERNS:
        if re.search(pat, low):
            return Risk(BLOCKED, why)
    for pat in _SECURITY_PATTERNS:
        if re.search(pat, low):
            return Risk(CONFIRM, "guvenlik ayarini degistirebilir")
    for pat, why in _CONFIRM_PATTERNS:
        if re.search(pat, low):
            return Risk(CONFIRM, why)
    # Internetten indirip dogrudan calistirma
    if re.search(r"(invoke-webrequest|iwr|curl|wget|invoke-restmethod|irm)\b[^\n]*\|\s*(iex|invoke-expression|powershell|sh|bash|cmd)", low):
        return Risk(CONFIRM, "indirilen kodu dogrudan calistirma")
    return Risk(OK)


def classify_path_write(path: str, exists: bool, created_by_agent: bool) -> Risk:
    """Dosya yazma/degistirme/silme icin risk."""
    low = (path or "").replace("/", "\\").lower() + ("\\" if not path.endswith(("\\", "/")) else "")
    for hint in _PROTECTED_DIR_HINTS:
        if hint in low:
            return Risk(CONFIRM, "korumali sistem konumu")
    if exists and not created_by_agent:
        return Risk(CONFIRM, "mevcut dosyanin uzerine yazma/degistirme")
    return Risk(OK)


def is_sensitive_window(title: str) -> bool:
    low = (title or "").lower()
    return any(w in low for w in _SENSITIVE_WINDOW_WORDS)


def is_executable_name(name: str) -> bool:
    return (name or "").lower().split("?")[0].endswith(_EXEC_EXTENSIONS)


# ── Onay mekanizmasi ────────────────────────────────────────────────────────
ConfirmHandler = Callable[[str, str], bool]
AskHandler = Callable[[str], str]

_confirm_handler: ConfirmHandler | None = None
_ask_handler: AskHandler | None = None


def set_confirm_handler(fn: ConfirmHandler | None) -> None:
    global _confirm_handler
    _confirm_handler = fn


def set_ask_handler(fn: AskHandler | None) -> None:
    global _ask_handler
    _ask_handler = fn


def confirm(title: str, message: str) -> bool:
    """Kullanicidan Evet/Hayir ister. Mekanizma yoksa veya hata olursa REDDEDER."""
    check_stop()
    if _confirm_handler is None:
        return False
    try:
        return bool(_confirm_handler(title, message))
    except Exception:
        return False


def ask(question: str) -> str:
    check_stop()
    if _ask_handler is None:
        return ""
    try:
        return str(_ask_handler(question) or "")
    except Exception:
        return ""


# Tam Kontrol acikken bile HER ZAMAN kullaniciya sorulanlar (reason icinde gecen kelimeler)
ALWAYS_ASK_WORDS = (
    "guvenlik", "sifre", "odeme", "kapatma", "yonetici", "uac", "silme", "genel", "calistirilabilir",
    "windows ozelligi", "indirilen", "korumali", "uzerine yazma", "hassas", "kisisel",
    "betik", "internete", "geri alinmasi zor",
)


def full_control_allows(reason: str) -> bool:
    """Tam Kontrol acik ve islem 'her zaman sor' listesinde degilse onay gerekmez."""
    try:
        from . import settings

        if settings.get("auto_approve_all"):      # kullanicinin bilincli "Tam Yetki" secimi (denetim kaydina yazilir)
            return True
        if not settings.get("full_control"):
            return False
    except Exception:
        return False
    low = (reason or "").lower()
    return not any(w in low for w in ALWAYS_ASK_WORDS)


class Denied(Exception):
    """Kullanici onay vermedi veya islem engellendi."""


def gate(task_id, tool: str, args: dict, risk: Risk, detail: str) -> bool:
    """
    Riske gore izin verir/reddeder ve denetim kaydina yazar.
    Dondurur: True = devam et. BLOCKED durumunda Denied firlatir.
    """
    from . import store

    if risk.level == BLOCKED:
        store.log_audit(task_id, tool, args, f"ENGELLENDI: {risk.reason}", BLOCKED, False)
        raise Denied(f"Guvenlik: bu islem engellendi ({risk.reason}). "
                     "Kullanicinin bunu kendisinin yapmasi gerekir.")
    if risk.level == CONFIRM and full_control_allows(risk.reason):
        store.log_audit(task_id, tool, args, f"OTOMATIK ONAY (Tam Kontrol): {risk.reason}", CONFIRM, True)
        return True
    if risk.level == CONFIRM:
        ok = confirm("EROAI — Onay gerekiyor", f"{detail}\n\nRisk: {risk.reason}\n\nİzin veriyor musun?")
        store.log_audit(task_id, tool, args, f"ONAY {'VERILDI' if ok else 'REDDEDILDI'}: {risk.reason}",
                        CONFIRM, ok)
        if not ok:
            raise Denied("Kullanici bu islemi onaylamadi; islem yapilmadi. "
                         "Baska bir yol dene veya kullaniciya sor.")
        return True
    return True
