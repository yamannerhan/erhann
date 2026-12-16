"""NotificationManager: GERCEK Windows masaustu bildirimi + bildirim sesi.

Yeni bir pip paketi EKLENMEDI: Windows'un kendi Toast API'si (Windows.UI.Notifications,
WinRT) PowerShell uzerinden cagrilir (projede zaten power_tools.py'de ayni yontem — PowerShell
subprocess cagrisi — kullaniliyor); ses icin Python'un kendi 'winsound' modulu (stdlib,
Windows'a ozel) kullanilir. Basarisiz olursa SESSIZCE basariliymis gibi DAVRANMAZ; gercek
hata/returncode kontrol edilir.
"""
from __future__ import annotations

import subprocess
import sys

IS_WIN = sys.platform == "win32"
_NOWIN = 0x08000000 if IS_WIN else 0
APP_ID = "EROAI.Instagram"

_TOAST_PS = r'''
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType=WindowsRuntime] | Out-Null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$texts = $xml.GetElementsByTagName("text")
$texts.Item(0).AppendChild($xml.CreateTextNode("{title}")) | Out-Null
$texts.Item(1).AppendChild($xml.CreateTextNode("{body}")) | Out-Null
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("{app_id}").Show($toast)
'''


def _ps_escape(s: str) -> str:
    return (s or "").replace('"', "'")[:200]


def send_desktop_notification(title: str, body: str) -> tuple[bool, str]:
    """GERCEK bir Windows bildirimi gondermeyi DENER; basarisiz olursa gercek hatayi dondurur
    (sahte 'gonderildi' mesaji VERMEZ)."""
    if not IS_WIN:
        return False, "Masaustu bildirimi yalnizca Windows'ta calisir."
    script = _TOAST_PS.format(title=_ps_escape(title), body=_ps_escape(body), app_id=APP_ID)
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                            capture_output=True, text=True, timeout=12, creationflags=_NOWIN)
    except Exception as e:  # noqa: BLE001
        return False, f"Bildirim gonderilemedi (PowerShell calistirilamadi): {type(e).__name__}: {e}"
    if r.returncode != 0:
        return False, f"Bildirim gonderilemedi: {(r.stderr or r.stdout).strip()[:300]}"
    return True, "Bildirim gonderildi."


def play_notification_sound() -> tuple[bool, str]:
    if not IS_WIN:
        return False, "Bildirim sesi yalnizca Windows'ta calisir."
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_ICONASTERISK)
        return True, "Ses calindi."
    except Exception as e:  # noqa: BLE001
        return False, f"Ses calinamadi: {type(e).__name__}: {e}"


def notify_new_message(contact: str, preview: str) -> None:
    title = f"EROAI — Instagram: {contact or 'Yeni mesaj'}"
    body = (preview or "")[:140]
    send_desktop_notification(title, body)
    play_notification_sound()


def notify_session_expired(contact: str = "") -> None:
    send_desktop_notification("EROAI — Instagram oturumu", "Instagram oturumu gecersiz; yeniden giris gerekiyor.")


def notify_task_error(task_name: str, error: str) -> None:
    send_desktop_notification(f"EROAI — Gorev hatasi: {task_name}", (error or "")[:140])
