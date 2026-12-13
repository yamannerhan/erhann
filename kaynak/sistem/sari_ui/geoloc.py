"""Bilgisayardan konum (Windows Konum Servisi) + izinler.

* coords(): Windows konum servisinden enlem/boylam okur (izin yoksa None). Sonuc onbellege alinir.
* permission_status(): Konum / mikrofon / kamera / bildirim izin durumu (Windows ConsentStore).
* open_permission(): ilgili Windows Gizlilik ayar sayfasini acar (izni kullanici verir; Windows baska yol sunmaz).
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time

IS_WIN = sys.platform == "win32"
_NOWIN = 0x08000000 if IS_WIN else 0

_cache: dict = {"coords": None, "at": 0.0}
_lock = threading.Lock()

PERMS = {
    "location": ("Konum", "location", "ms-settings:privacy-location"),
    "microphone": ("Mikrofon", "microphone", "ms-settings:privacy-microphone"),
    "webcam": ("Kamera", "webcam", "ms-settings:privacy-webcam"),
    "notifications": ("Bildirimler", None, "ms-settings:notifications"),
}

_PS = r"""
Add-Type -AssemblyName System.Device
$w = New-Object System.Device.Location.GeoCoordinateWatcher([System.Device.Location.GeoPositionAccuracy]::Default)
$null = $w.TryStart($false, [TimeSpan]::FromSeconds(6))
$i = 0
while ($w.Status -ne 'Ready' -and $i -lt 24) { Start-Sleep -Milliseconds 250; $i++ }
$c = $w.Position.Location
if ($c -and -not $c.IsUnknown) { [string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0},{1}', $c.Latitude, $c.Longitude) } else { 'YOK:' + $w.Permission + ':' + $w.Status }
"""


def parse_coords(text: str):
    t = (text or "").strip().splitlines()[-1:] or [""]
    try:
        la, lo = [float(x) for x in t[0].split(",")[:2]]
        if -90 <= la <= 90 and -180 <= lo <= 180:
            return la, lo
    except Exception:
        pass
    return None


def _win_coords():
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS],
                           capture_output=True, text=True, timeout=25, creationflags=_NOWIN)
        return parse_coords(r.stdout)
    except Exception:
        return None


def enable_location() -> bool:
    """Kullanicinin konum iznini (HKCU, yonetici gerekmez) 'Allow' yapar. Konum servisi Windows'ta tamamen kapaliysa ayar sayfasini acmak gerekir."""
    if not IS_WIN:
        return False
    try:
        import winreg

        ok = False
        for sub in ("location", r"location\NonPackaged"):
            try:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                                      rf"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\{sub}") as k:
                    winreg.SetValueEx(k, "Value", 0, winreg.REG_SZ, "Allow")
                    ok = True
            except Exception:
                pass
        return ok
    except Exception:
        return False


def _ip_coords():
    """Windows konumu alinamazsa IP tabanli yaklasik konum (sehir duzeyi)."""
    import requests

    for url, f in (("https://ipwho.is/", lambda j: (j.get("latitude"), j.get("longitude")) if j.get("success", True) else None),
                   ("http://ip-api.com/json/?fields=status,lat,lon", lambda j: (j.get("lat"), j.get("lon")) if j.get("status") == "success" else None)):
        try:
            r = requests.get(url, timeout=8, headers={"User-Agent": "SARI"})
            c = f(r.json())
            if c and c[0] is not None and c[1] is not None:
                return float(c[0]), float(c[1])
        except Exception:
            continue
    return None


def coords(max_age: float = 6 * 3600):
    """(enlem, boylam) veya None. Sira: Windows Konum Servisi -> (izin kapaliysa acmayi dene) -> IP tabanli yaklasik konum."""
    with _lock:
        if _cache["coords"] and time.time() - _cache["at"] < max_age:
            return _cache["coords"]
    c = None
    src = ""
    if IS_WIN:
        c = _win_coords()
        if not c and enable_location():
            c = _win_coords()
        src = "windows"
    if not c:
        c = _ip_coords()
        src = "ip"
    if c:
        with _lock:
            _cache.update(coords=c, at=time.time(), src=src)
    return c


def source() -> str:
    return str(_cache.get("src") or "")


def start_background():
    """Acilista konumu arka planda al (izin kapaliysa acmayi dener) ve onbellege koy."""
    threading.Thread(target=coords, kwargs={"max_age": 0}, daemon=True, name="sari-geoloc").start()


def permission_status() -> list[dict]:
    out = []
    for key, (label, reg, uri) in PERMS.items():
        state = "bilinmiyor"
        if IS_WIN and reg:
            try:
                import winreg

                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                    rf"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\{reg}") as k:
                    v = str(winreg.QueryValueEx(k, "Value")[0])
                state = "acik" if v.lower() == "allow" else "kapali"
            except Exception:
                state = "bilinmiyor"
        out.append({"id": key, "name": label, "state": state})
    return out


def open_permission(kind: str) -> bool:
    item = PERMS.get(kind)
    if not item:
        return False
    if not IS_WIN:
        return False
    try:
        import os

        os.startfile(item[2])      # type: ignore[attr-defined]
        return True
    except Exception:
        return False
