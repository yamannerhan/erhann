"""EROAI'yi her acilista otomatik YONETICI (admin) yetkisiyle, UAC penceresi CIKMADAN baslatma.

NEDEN SCHTASKS (Gorev Zamanlayicisi): Windows'ta bir .exe/.bat dogrudan cift tiklanip yonetici
istenirse (uygulama "manifest"i ile ya da ShellExecute 'runas' ile) Windows HER SEFERINDE bir UAC
onay penceresi gosterir — bu, Windows'un kendi guvenlik tasarimidir, EROAI bunu atlayamaz ve
atlamamalidir. Bilinen TEK gercek/guvenli istisna: bir Gorev Zamanlayicisi gorevi "en yuksek
yetkiyle calistir" olarak KAYDEDILIR (bu kayit BIR KERE, acik yonetici onayi ile yapilir),
sonrasinda o gorev `schtasks /run` ile baslatildiginda Gorev Zamanlayicisi servisi kendi
yetkisiyle sureci baslatir ve ayrica bir UAC penceresi GOSTERMEZ. Bu yuzden "otomatik yonetici"
ozelligi BIR KERELIK (acik onayli) bir kayit + ondan sonraki her acilista o kayitli gorevi
calistirma seklinde calisir (BASLAT.ps1 bu modulun durumuna bakar).

DURUSTLUK NOTLARI:
- Bu, EROAI'ye SUREKLI tam sistem (yonetici) yetkisi verir — GUVENLIK ACISINDAN onemli bir
  degisikliktir. Bu yuzden "yonetici" kelimesi safety.ALWAYS_ASK_WORDS icinde oldugu icin bu
  ozelligin kur/kaldir islemleri "Tam Yetki" acik olsa BILE HER ZAMAN acik onay ister.
- Kullanicinin kendi Windows hesabi zaten Yoneticiler grubunda DEGILSE bu yontem GERCEKTEN
  calismaz (Gorev Zamanlayicisi yeni yetki URETMEZ, sadece hesabin zaten SAHIP OLDUGU yetkiyi
  UAC sormadan kullanir) — boyle bir durumda GERCEK hata donulur, sahte basari UYDURULMAZ.
"""
from __future__ import annotations

import subprocess
import sys

IS_WIN = sys.platform == "win32"
TASK_NAME = "EROAI_YoneticiBaslat"
_ESKI_TASK_NAME = "SARI_YoneticiBaslat"  # eski kurulumlardan kalan gorevi de temizlemek icin
_NOWIN = 0x08000000 if IS_WIN else 0


def is_admin() -> bool:
    if not IS_WIN:
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _run(args: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                           creationflags=_NOWIN, errors="replace")
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except FileNotFoundError:
        return 1, "schtasks bulunamadi (bu yalnizca Windows'ta calisir)."
    except subprocess.TimeoutExpired:
        return 1, "Zaman asimi."
    except Exception as e:  # noqa: BLE001
        return 1, f"{type(e).__name__}: {e}"


def is_registered() -> bool:
    if not IS_WIN:
        return False
    rc, _ = _run(["schtasks", "/query", "/tn", TASK_NAME])
    return rc == 0


def status() -> dict:
    return {"is_win": IS_WIN, "admin_now": is_admin(), "registered": is_registered()}


def register(pythonw_exe: str, main_py: str, workdir: str, runner=None) -> tuple[bool, str]:
    """Gorevi KAYDEDER (bir kerelik, yonetici onayi ister). runner: test icin degistirilebilir
    (normalde system_tweaks.run_elevated — zaten UAC/Start-Process -Verb RunAs mantigini icerir)."""
    if not IS_WIN and runner is None:
        return False, "Bu ozellik yalnizca Windows'ta calisir."
    run = runner
    if run is None:
        from . import system_tweaks

        run = system_tweaks.run_elevated
    tr = f'"{pythonw_exe}" "{main_py}"'
    # /sc once /st 00:00 /sd 01/01/2000: gorev KENDILIGINDEN TETIKLENMEZ (tarih gecmiste) —
    # sadece `schtasks /run` ile elle/BASLAT.ps1 uzerinden cagrildiginda calisir.
    cmd = (f'schtasks /create /tn "{TASK_NAME}" /tr {_ps_quote(tr)} /sc once '
           f'/st 00:00 /sd 01/01/2000 /rl highest /f')
    script = f"Set-Location {_ps_quote(workdir)}\n{cmd}\nexit $LASTEXITCODE"
    code, out = run(script)
    if code != 0:
        return False, f"Gorev kaydedilemedi (yonetici izni verilmedi olabilir): {out or code}"
    return True, "Gorev Zamanlayicisi'na kaydedildi; sonraki acilista EROAI UAC sormadan yonetici olarak baslayacak."


def unregister(runner=None) -> tuple[bool, str]:
    if not IS_WIN and runner is None:
        return False, "Bu ozellik yalnizca Windows'ta calisir."
    run = runner
    if run is None:
        from . import system_tweaks

        run = system_tweaks.run_elevated
    script = (f'schtasks /delete /tn "{TASK_NAME}" /f\n$k1=$LASTEXITCODE\n'
              f'schtasks /delete /tn "{_ESKI_TASK_NAME}" /f 2>$null\n'
              f'exit $k1')
    code, out = run(script)
    if code != 0 and "bulunamadi" not in out.lower() and "cannot find" not in out.lower():
        return False, f"Gorev silinemedi: {out or code}"
    return True, "Otomatik yonetici baslatma kaldirildi."


def run_elevated_via_task() -> tuple[bool, str]:
    """Kayitli gorevi calistirir (UAC sormadan yonetici surec baslatir). BASLAT.ps1'in PowerShell
    karsiligi dogrudan `schtasks /run /tn ...` cagirir; bu fonksiyon Python tarafindan (ornegin
    arac/tani testi) cagrildiginda ayni islemi yapar."""
    code, out = _run(["schtasks", "/run", "/tn", TASK_NAME])
    if code != 0:
        return False, f"Gorev calistirilamadi: {out or code}"
    return True, "Yonetici surec baslatildi."


def _ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"
