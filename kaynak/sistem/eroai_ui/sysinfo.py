"""Sistem durumu toplayicilari (psutil). Hata olursa None doner; sahte deger URETMEZ."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time

try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None

IS_WIN = sys.platform == "win32"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GEMINI_HOST = "generativelanguage.googleapis.com"


def fmt_bytes(n: float) -> str:
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


def tcp_ping(host: str, port: int = 443, timeout: float = 2.0):
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return int((time.perf_counter() - t0) * 1000)
    except Exception:
        return None


class GpuReader:
    """NVIDIA icin nvidia-smi; yoksa Windows GPU Engine sayaci (yavas, seyrek). Okunamazsa None."""

    def __init__(self):
        self.value = None
        self._last = 0.0
        self._busy = False
        self._smi = shutil.which("nvidia-smi")

    def poll(self):
        if self._busy or time.time() - self._last < (5.0 if self._smi else 20.0):   # agir surec: seyrek oku
            return self.value
        self._busy = True
        self._last = time.time()
        threading.Thread(target=self._read, daemon=True).start()
        return self.value

    def _read(self):
        try:
            if self._smi:
                r = subprocess.run([self._smi, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                                   capture_output=True, text=True, timeout=4, creationflags=_NOWIN)
                vals = [float(x) for x in r.stdout.split() if x.replace(".", "", 1).isdigit()]
                if vals:
                    self.value = max(vals)
                    return
            if IS_WIN:
                ps = ("(Get-Counter '\\GPU Engine(*engtype_3D)\\Utilization Percentage' -ErrorAction Stop)"
                      ".CounterSamples | Measure-Object CookedValue -Sum | Select-Object -ExpandProperty Sum")
                r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                                   capture_output=True, text=True, timeout=8, creationflags=_NOWIN)
                txt = (r.stdout or "").strip().replace(",", ".")
                self.value = min(100.0, float(txt)) if txt else None
        except Exception:
            self.value = None
        finally:
            self._busy = False


class NetRate:
    def __init__(self):
        self._prev = None

    def read(self):
        if not psutil:
            return 0.0, 0.0
        c = psutil.net_io_counters()
        now = time.time()
        if self._prev is None:
            self._prev = (now, c.bytes_recv, c.bytes_sent)
            return 0.0, 0.0
        t0, r0, s0 = self._prev
        dt = max(0.2, now - t0)
        self._prev = (now, c.bytes_recv, c.bytes_sent)
        return max(0.0, (c.bytes_recv - r0) / dt / 1024), max(0.0, (c.bytes_sent - s0) / dt / 1024)


def system_drive() -> str:
    return (os.environ.get("SystemDrive", "C:") + "\\") if IS_WIN else "/"


# ── Islem listesi (CPU yuzdesi icin Process nesneleri onbellekte tutulur) ──
_procs: dict[int, "psutil.Process"] = {}
_plock = threading.Lock()


def process_snapshot() -> list[dict]:
    if not psutil:
        return []
    out = []
    with _plock:
        alive = set()
        for p in psutil.process_iter(["pid", "name", "username", "memory_info"]):
            pid = p.info["pid"]
            alive.add(pid)
            proc = _procs.get(pid)
            if proc is None:
                _procs[pid] = proc = p
                try:
                    proc.cpu_percent(None)
                except Exception:
                    pass
                cpu = 0.0
            else:
                try:
                    cpu = proc.cpu_percent(None) / max(1, psutil.cpu_count() or 1)
                except Exception:
                    cpu = 0.0
            mi = p.info.get("memory_info")
            rss = mi.rss if mi else 0
            out.append({"pid": pid, "name": p.info.get("name") or "?", "cpu": cpu, "rss": rss,
                        "mem": fmt_bytes(rss), "user": (p.info.get("username") or "").split("\\")[-1]})
        for pid in list(_procs):
            if pid not in alive:
                _procs.pop(pid, None)
    return out


# ───────────── Ekran yenileme hizi (Hz) ve ayrintili donanim bilgisi ─────────────
def refresh_rate():
    """Ana monitorun GERCEK yenileme hizi (Hz) ve desteklenen en yuksek deger. Okunamazsa (None, None)."""
    if not IS_WIN:
        return None, None
    try:
        import ctypes
        from ctypes import wintypes

        class DEVMODEW(ctypes.Structure):
            _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD),
                        ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                        ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG), ("dmDisplayOrientation", wintypes.DWORD),
                        ("dmDisplayFixedOutput", wintypes.DWORD), ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
                        ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
                        ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
                        ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                        ("dmDisplayFrequency", wintypes.DWORD), ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
                        ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD), ("dmReserved1", wintypes.DWORD),
                        ("dmReserved2", wintypes.DWORD), ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD)]
        u = ctypes.windll.user32
        dm = DEVMODEW(); dm.dmSize = ctypes.sizeof(DEVMODEW)
        cur = None
        if u.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
            cur = int(dm.dmDisplayFrequency)
        best, i = cur or 0, 0
        w, h = dm.dmPelsWidth, dm.dmPelsHeight
        while u.EnumDisplaySettingsW(None, i, ctypes.byref(dm)) and i < 2000:
            if dm.dmPelsWidth == w and dm.dmPelsHeight == h:
                best = max(best, int(dm.dmDisplayFrequency))
            i += 1
        return cur, (best or None)
    except Exception:
        return None, None


def set_max_refresh() -> str:
    """Ana monitorun yenileme hizini ayni cozunurlukte desteklenen EN YUKSEK degere ayarlar (once CDS_TEST; kalici)."""
    cur, best = refresh_rate()
    if not IS_WIN or not best:
        return "Ekran yenileme hizi okunamadi."
    if cur and cur >= best:
        return f"Ekran zaten en yuksek hizda: {cur} Hz."
    import ctypes
    from ctypes import wintypes

    class DEVMODEW(ctypes.Structure):
        _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD),
                    ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                    ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG), ("dmDisplayOrientation", wintypes.DWORD),
                    ("dmDisplayFixedOutput", wintypes.DWORD), ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
                    ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
                    ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
                    ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                    ("dmDisplayFrequency", wintypes.DWORD), ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
                    ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD), ("dmReserved1", wintypes.DWORD),
                    ("dmReserved2", wintypes.DWORD), ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD)]
    u = ctypes.windll.user32
    dm = DEVMODEW(); dm.dmSize = ctypes.sizeof(DEVMODEW)
    if not u.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
        return "Ekran ayari okunamadi."
    dm.dmDisplayFrequency = int(best)
    dm.dmFields = 0x400000          # DM_DISPLAYFREQUENCY
    if u.ChangeDisplaySettingsExW(None, ctypes.byref(dm), None, 2, None) != 0:      # CDS_TEST
        return f"Windows {best} Hz'i bu baglantida kabul etmedi (kablo/ayar siniri olabilir)."
    r = u.ChangeDisplaySettingsExW(None, ctypes.byref(dm), None, 1, None)           # CDS_UPDATEREGISTRY
    return f"Ekran yenileme hizi {cur} Hz → {best} Hz yapildi." if r == 0 else f"Degistirilemedi (kod {r})."


_PS_DETAIL = r"""
$ErrorActionPreference='SilentlyContinue'
$mt=@{20='DDR';21='DDR2';24='DDR3';26='DDR4';34='DDR5'}
$o=[ordered]@{}
$o.board=Get-CimInstance Win32_BaseBoard|Select Manufacturer,Product,Version
$o.bios=Get-CimInstance Win32_BIOS|Select Manufacturer,SMBIOSBIOSVersion,@{n='Date';e={$_.ReleaseDate.ToString('yyyy-MM-dd')}}
$o.cpu=Get-CimInstance Win32_Processor|Select Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed
$o.ram=@(Get-CimInstance Win32_PhysicalMemory|Select Manufacturer,PartNumber,@{n='GB';e={[math]::Round($_.Capacity/1GB)}},Speed,ConfiguredClockSpeed,@{n='Type';e={$mt[[int]$_.SMBIOSMemoryType]}},BankLabel,DeviceLocator)
$o.gpu=@(Get-CimInstance Win32_VideoController|Select Name,DriverVersion,CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate,@{n='VRAM_GB';e={[math]::Round($_.AdapterRAM/1GB,1)}})
$o.disks=@(Get-CimInstance Win32_DiskDrive|Select Model,@{n='GB';e={[math]::Round($_.Size/1GB)}},InterfaceType,MediaType)
$o.os=Get-CimInstance Win32_OperatingSystem|Select Caption,Version,BuildNumber,OSArchitecture,@{n='Install';e={$_.InstallDate.ToString('yyyy-MM-dd')}}
$o.monitors=@(Get-CimInstance -Namespace root\wmi WmiMonitorID|ForEach-Object{[pscustomobject]@{Name=(($_.UserFriendlyName|?{$_ -ne 0}|%{[char]$_}) -join '');Maker=(($_.ManufacturerName|?{$_ -ne 0}|%{[char]$_}) -join '')}})
$o|ConvertTo-Json -Depth 4 -Compress
"""
_detail_cache = {"t": 0.0, "v": None}


def detail(force: bool = False):
    """Anakart, BIOS, CPU, RAM (marka/model/hiz), GPU, disk, OS, monitor. Windows disinda None."""
    if not IS_WIN:
        return None
    if _detail_cache["v"] and not force and time.time() - _detail_cache["t"] < 600:
        return _detail_cache["v"]
    import json

    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _PS_DETAIL],
                           capture_output=True, text=True, timeout=60, creationflags=_NOWIN, encoding="utf-8", errors="replace")
        d = json.loads(r.stdout.strip())
    except Exception:
        return None
    cur, mx = refresh_rate()
    d["refresh"] = {"current_hz": cur, "max_hz": mx}
    _detail_cache.update(t=time.time(), v=d)
    return d


def detail_lines(d: dict) -> list:
    """Ayrinti sozlugunu (baslik, [(etiket, deger)]) bolumlerine cevirir. Bos alan atlanir."""
    def one(x):
        return x if isinstance(x, dict) else (x[0] if isinstance(x, list) and x else {})

    def L(pairs):
        return [(a, str(b)) for a, b in pairs if b not in (None, "", 0, "0")]
    out = []
    b = one(d.get("board"))
    out.append(("Anakart", L([("Üretici", b.get("Manufacturer")), ("Model", b.get("Product")), ("Sürüm", b.get("Version"))])))
    bi = one(d.get("bios"))
    out.append(("BIOS", L([("Üretici", bi.get("Manufacturer")), ("Sürüm", bi.get("SMBIOSBIOSVersion")), ("Tarih", bi.get("Date"))])))
    c = one(d.get("cpu"))
    out.append(("İşlemci", L([("Model", c.get("Name")), ("Çekirdek / iş parçacığı", f"{c.get('NumberOfCores')} / {c.get('NumberOfLogicalProcessors')}" if c.get("NumberOfCores") else None),
                              ("Azami saat", f"{c.get('MaxClockSpeed')} MHz" if c.get("MaxClockSpeed") else None)])))
    ram = d.get("ram") or []
    ram = ram if isinstance(ram, list) else [ram]
    rows = []
    for i, m in enumerate(ram, 1):
        spd = m.get("ConfiguredClockSpeed") or m.get("Speed")
        rows.append((f"Modül {i} ({m.get('DeviceLocator') or m.get('BankLabel') or ''})".strip(),
                     f"{m.get('GB')} GB {m.get('Type') or ''} {spd or ''} MHz — {str(m.get('Manufacturer') or '').strip()} {str(m.get('PartNumber') or '').strip()}".replace("  ", " ")))
    if ram:
        rows.insert(0, ("Toplam", f"{sum(int(m.get('GB') or 0) for m in ram)} GB ({len(ram)} modül)"))
    out.append(("Bellek (RAM)", rows))
    g = d.get("gpu") or []
    g = g if isinstance(g, list) else [g]
    out.append(("Ekran kartı", [(x.get("Name") or "GPU", f"sürücü {x.get('DriverVersion') or '?'}"
                                 + (f" · {x.get('CurrentHorizontalResolution')}x{x.get('CurrentVerticalResolution')} @ {x.get('CurrentRefreshRate')} Hz" if x.get("CurrentHorizontalResolution") else "")
                                 + (f" · ~{x.get('VRAM_GB')} GB VRAM (4 GB üstü kartlarda eksik görünebilir)" if x.get("VRAM_GB") else "")) for x in g]))
    mon = d.get("monitors") or []
    mon = mon if isinstance(mon, list) else [mon]
    rf = d.get("refresh") or {}
    mrows = [(f"Monitör {i}", f"{m.get('Maker') or ''} {m.get('Name') or ''}".strip() or "bilinmiyor") for i, m in enumerate(mon, 1)]
    if rf.get("current_hz"):
        mrows.append(("Yenileme hızı", f"{rf['current_hz']} Hz (bu çözünürlükte desteklenen en yüksek: {rf.get('max_hz')} Hz)"))
    out.append(("Monitör", mrows))
    dk = d.get("disks") or []
    dk = dk if isinstance(dk, list) else [dk]
    out.append(("Diskler", [(x.get("Model") or "Disk", f"{x.get('GB')} GB · {x.get('InterfaceType') or ''} {x.get('MediaType') or ''}".strip()) for x in dk]))
    o = one(d.get("os"))
    out.append(("Windows", L([("Sürüm", o.get("Caption")), ("Yapı", f"{o.get('Version')} ({o.get('BuildNumber')})" if o.get("Version") else None), ("Mimari", o.get("OSArchitecture")), ("Kurulum tarihi", o.get("Install"))])))
    return [(t, r) for t, r in out if r]
