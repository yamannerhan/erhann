"""Gorev Merkezi: arka planda calisan/biten SARI islemlerini (indirme, kurulum, derleme/komut) tek
yerden izler ve tamamlandiginda/hata verdiginde kullaniciya SESLI haber verir.

Durustluk siniri: burada uretilen hicbir deger SAHTE DEGIL. "Ilerleme yuzdesi" uretmeyiz (ornegin
Steam'in kendi indirme yuzdesi gibi ucuncu parti bir uygulamanin ic durumuna SARI'nin erisimi yoktur);
yalnizca SARI'nin KENDI baslattigi arka plan sureclerinin GERCEK calisiyor/tamam/hata durumunu bilir
(proc_tools._bg uzerinden, gercek process.poll() sonucu). Ucuncu parti bir kurulum/indirme (ornegin
Steam'den oyun indirme) icin yalnizca ilgili PENCERENIN acik olup olmadigini (list_windows) gosterebiliriz;
bunu kullaniciya da boyle, durust bicimde anlatiriz.
"""
from __future__ import annotations

import time

_reported: set[int] = set()   # tamamlandigi zaten bildirilmis pid'ler


def snapshot() -> list[dict]:
    """SARI'nin kendi basladigi arka plan sureclerinin GUNCEL (canli) durumu."""
    from . import proc_tools

    rows: list[dict] = []
    with proc_tools._bg_lock:
        items = list(proc_tools._bg.items())
    for pid, info in items:
        rc = info["proc"].poll()
        rows.append({
            "pid": pid,
            "command": str(info.get("command", ""))[:160],
            "status": "calisiyor" if rc is None else ("tamam" if rc == 0 else "hata"),
            "code": rc,
        })
    return rows


def windows_snapshot() -> tuple[bool, list[dict] | str]:
    """Acik pencereler (ok, rows) veya (False, hata_metni). Yalnizca Windows'ta calisir."""
    try:
        from . import gui

        return True, gui.list_windows()
    except Exception as e:  # noqa: BLE001 - GuiUnavailable ve diger platform hatalari
        return False, str(e) or f"{type(e).__name__}"


def poll_and_notify(manager) -> None:
    """Scheduler'in 1 sn'lik tick'inde cagrilir: yeni biten bir arka plan surecini BIR KEZ bildirir.
    manager: desktop_control.manager.DesktopController (ya da ._log/._notify_live sunan herhangi bir nesne)."""
    from . import proc_tools

    with proc_tools._bg_lock:
        items = list(proc_tools._bg.items())
    for pid, info in items:
        if pid in _reported:
            continue
        rc = info["proc"].poll()
        if rc is None:
            continue
        _reported.add(pid)
        cmd = str(info.get("command", ""))[:140]
        if rc == 0:
            manager._log(f"Arka plan islemi tamamlandi (pid {pid}): {cmd}")
            manager._notify_live(
                f"[GOREV TAMAMLANDI] Arka planda calisan islem bitti (kod 0): {cmd}\n"
                "Kullaniciya kisa, dogal bir cumleyle sesli haber ver.")
        else:
            manager._log(f"Arka plan islemi HATA ile bitti (pid {pid}, kod {rc}): {cmd}")
            manager._notify_live(
                f"[GOREV HATA] Arka planda calisan islem HATA ile sonlandi (cikis kodu {rc}): {cmd}\n"
                "Kullaniciya durumu DOGRU soyle (basarisiz oldu), log'a bakmasini veya tekrar "
                "denemeyi onerebilirsin. Basariliymis gibi SOYLEME.")


def reset_reported_for_tests() -> None:
    """Yalnizca testler icin: _reported kumesini temizler."""
    _reported.clear()
