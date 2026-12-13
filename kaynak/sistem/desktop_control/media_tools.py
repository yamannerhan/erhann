"""Ses / medya kontrolu: sistem sesi, UYGULAMA sesi (Spotify...), oynat-duraklat-sonraki. Insan gibi: once API ile, olmazsa klavye kisayoluyla.

Siralama:
 1) pycaw varsa: ses seviyesini DOGRUDAN ayarlar ve geri okuyup dogrular ("DOGRULANDI: %40").
 2) Yoksa: Windows medya tuslari (sistem sesi) / Spotify icin Ctrl+Yukari/Asagi (uygulama sesi). Bu yolda gercek seviye OKUNAMAZ;
    sonuc "gonderildi, dogrulanamadi" der ve ekrana bakip dogrulanmasi gerekir.
"""
from __future__ import annotations

import re
import sys
import time

IS_WIN = sys.platform == "win32"
VK = {"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD, "play_pause": 0xB3, "next": 0xB0, "prev": 0xB1, "stop": 0xB2}
KEYUP = 0x0002
APP_PROC = {"spotify": "spotify.exe", "chrome": "chrome.exe", "youtube": "chrome.exe", "edge": "msedge.exe", "vlc": "vlc.exe",
            "discord": "discord.exe", "firefox": "firefox.exe", "oyun": ""}


def _key(vk: int, n: int = 1) -> None:
    import ctypes

    for _ in range(max(1, n)):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, KEYUP, 0)
        time.sleep(0.03)


def _pycaw():
    try:
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # noqa: F401
        return True
    except Exception:
        return False


def master_get() -> float | None:
    if not (IS_WIN and _pycaw()):
        return None
    try:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        dev = AudioUtilities.GetSpeakers()
        itf = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(itf, POINTER(IAudioEndpointVolume)).GetMasterVolumeLevelScalar()
    except Exception:
        return None


def master_set(level: float) -> bool:
    try:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        dev = AudioUtilities.GetSpeakers()
        itf = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        cast(itf, POINTER(IAudioEndpointVolume)).SetMasterVolumeLevelScalar(max(0.0, min(1.0, level)), None)
        return True
    except Exception:
        return False


def app_sessions(proc: str):
    from pycaw.pycaw import AudioUtilities

    out = []
    for s in AudioUtilities.GetAllSessions():
        try:
            if s.Process and s.Process.name().lower() == proc.lower():
                out.append(s)
        except Exception:
            continue
    return out


def app_volume(proc: str, level: float | None = None, delta: float = 0.0):
    """pycaw ile uygulama sesi: (eski, yeni) veya None."""
    if not (IS_WIN and _pycaw()) or not proc:
        return None
    try:
        ss = app_sessions(proc)
        if not ss:
            return None
        cur = ss[0].SimpleAudioVolume.GetMasterVolume()
        new = max(0.0, min(1.0, level if level is not None else cur + delta))
        for s in ss:
            s.SimpleAudioVolume.SetMasterVolume(new, None)
        return cur, ss[0].SimpleAudioVolume.GetMasterVolume()
    except Exception:
        return None


def parse_pct(s: str) -> int | None:
    m = re.search(r"(\d{1,3})", str(s or ""))
    return min(100, int(m.group(1))) if m else None


def run(action: str, app: str = "", value: str = "", steps: int = 0) -> str:
    if not IS_WIN:
        return "Hata: ses/medya kontrolu yalnizca Windows'ta."
    a = (action or "").lower().strip()
    app = (app or "").lower().strip()
    proc = APP_PROC.get(app, app + ".exe" if app and not app.endswith(".exe") else app)
    pct = parse_pct(value)
    n = int(steps) if steps else 0

    if a in ("play_pause", "play", "pause", "next", "prev", "stop"):
        _key(VK["play_pause" if a in ("play", "pause") else a])
        return f"Medya tusu gonderildi ({a}). Not: calma durumu okunamadi; gerekirse ekrana bakip dogrula."

    if a in ("mute", "unmute", "toggle_mute"):
        if proc and app and _pycaw():
            try:
                ss = app_sessions(proc)
                for s in ss:
                    s.SimpleAudioVolume.SetMute(a == "mute", None)
                if ss:
                    return f"DOGRULANDI: {app} {'sessize alindi' if a == 'mute' else 'sesi acildi'}."
            except Exception:
                pass
        _key(VK["mute"])
        return "Sistem sessiz tusu gonderildi (acik/kapali durumu okunamadi; ses simgesine bakip dogrula)."

    if a not in ("volume_up", "volume_down", "volume_set"):
        return "Gecersiz eylem: volume_up | volume_down | volume_set | mute | unmute | play_pause | next | prev."

    # ---- uygulama sesi (ornek Spotify) ----
    if app and app not in ("sistem", "system", "bilgisayar"):
        if a == "volume_set" and pct is not None:
            r = app_volume(proc, pct / 100)
        else:
            r = app_volume(proc, delta=(0.1 if a == "volume_up" else -0.1) * (n or 2) / 2)
        if r:
            return f"DOGRULANDI: {app} sesi %{round(r[0] * 100)} -> %{round(r[1] * 100)}."
        if app == "spotify":     # pycaw yok: Spotify'i one al, Ctrl+Yukari/Asagi (uygulama ici ses)
            try:
                from . import window_tools

                window_tools.raise_by_hint("spotify")
                time.sleep(0.4)
                import ctypes

                VK_CTRL, VK_UP, VK_DOWN = 0x11, 0x26, 0x28
                key = VK_UP if a != "volume_down" else VK_DOWN
                count = n or (10 if a != "volume_set" else 10)
                if a == "volume_set" and pct is not None:
                    for _ in range(20):                       # once dibe, sonra yukari
                        ctypes.windll.user32.keybd_event(VK_CTRL, 0, 0, 0); _key(VK_DOWN); ctypes.windll.user32.keybd_event(VK_CTRL, 0, KEYUP, 0)
                    key, count = VK_UP, round(pct / 5)
                for _ in range(count):
                    ctypes.windll.user32.keybd_event(VK_CTRL, 0, 0, 0)
                    _key(key)
                    ctypes.windll.user32.keybd_event(VK_CTRL, 0, KEYUP, 0)
                    time.sleep(0.03)
                return "Spotify'a ses kisayolu gonderildi (Ctrl+Yukari/Asagi). Gercek seviye OKUNAMADI; ekrandaki ses cubuguna bakip dogrula."
            except Exception as e:  # noqa: BLE001
                return f"Hata: Spotify'a ses kisayolu gonderilemedi ({e})."
        return f"{app} icin uygulama sesi ayarlanamadi (uygulama acik ve ses cikariyor olmali; pycaw gerekir)."

    # ---- sistem sesi ----
    if _pycaw():
        cur = master_get()
        if cur is not None:
            tgt = pct / 100 if (a == "volume_set" and pct is not None) else cur + (0.1 if a == "volume_up" else -0.1) * (n or 2) / 2
            if master_set(tgt):
                now = master_get()
                return f"DOGRULANDI: sistem sesi %{round(cur * 100)} -> %{round((now if now is not None else tgt) * 100)}."
    count = n or (5 if a != "volume_set" else 0)
    if a == "volume_set" and pct is not None:
        _key(VK["volume_down"], 50)
        count = round(pct / 2)
        _key(VK["volume_up"], count)
        return f"Sistem sesi yaklasik %{pct} yapildi (50 adim kisildi, {count} adim artirildi); gercek seviye okunamadi."
    _key(VK["volume_up" if a == "volume_up" else "volume_down"], count)
    return f"Ses tusu {count} kez gonderildi ({a}); gercek seviye okunamadi, Windows ses gostergesine bakip dogrula."
