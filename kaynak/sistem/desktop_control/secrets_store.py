"""Gizli bilgi deposu (ornek: Gmail uygulama sifresi).

Windows'ta DPAPI (CryptProtectData): veri yalniz bu Windows kullanicisi tarafindan cozulur; duz metin diske yazilmaz.
Windows disinda (test/gelistirme) cryptography.Fernet + yerel anahtar dosyasi kullanilir.
"""
from __future__ import annotations

import base64
import json
import sys
import threading

_lock = threading.RLock()


def _eski_file():
    from app_paths import data_path

    return data_path("config", "sari_gizli.json")


def _file():
    from app_paths import data_path

    p = data_path("config", "eroai_gizli.json")
    if not p.exists():
        eski = _eski_file()
        if eski.exists():
            try:
                p.write_bytes(eski.read_bytes())  # eski kurulumdan kalan gizli bilgileri kaybetme
                eski_anahtar = eski.with_name("sari_anahtar.bin")
                if eski_anahtar.exists():
                    p.with_name("eroai_anahtar.bin").write_bytes(eski_anahtar.read_bytes())
            except Exception:
                pass
    return p


def _protect(raw: bytes) -> str:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        buf = ctypes.create_string_buffer(raw, len(raw))
        inb = BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out = BLOB()
        if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(inb), "EROAI", None, None, None, 0, ctypes.byref(out)):
            raise OSError("DPAPI sifreleme basarisiz")
        try:
            return "dpapi:" + base64.b64encode(ctypes.string_at(out.pbData, out.cbData)).decode()
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)
    from cryptography.fernet import Fernet

    kf = _file().with_name("eroai_anahtar.bin")
    if not kf.exists():
        kf.write_bytes(Fernet.generate_key())
    return "fernet:" + Fernet(kf.read_bytes()).encrypt(raw).decode()


def _unprotect(tok: str) -> bytes:
    kind, _, body = tok.partition(":")
    if kind == "dpapi":
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = base64.b64decode(body)
        buf = ctypes.create_string_buffer(raw, len(raw))
        inb = BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out = BLOB()
        if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(inb), None, None, None, None, 0, ctypes.byref(out)):
            raise OSError("DPAPI cozme basarisiz")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)
    from cryptography.fernet import Fernet

    return Fernet(_file().with_name("eroai_anahtar.bin").read_bytes()).decrypt(body.encode())


def _load() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def put(name: str, value: str) -> None:
    with _lock:
        d = _load()
        d[name] = _protect(value.encode("utf-8"))
        _file().write_text(json.dumps(d), encoding="utf-8")


def get(name: str) -> str:
    with _lock:
        tok = _load().get(name)
        if not tok:
            return ""
        try:
            return _unprotect(tok).decode("utf-8")
        except Exception:
            return ""


def delete(name: str) -> None:
    with _lock:
        d = _load()
        if d.pop(name, None) is not None:
            _file().write_text(json.dumps(d), encoding="utf-8")
