"""SARI Yazilim Magazasi (Software Center).

Kullanici program arayabilsin, kategorilere goz atabilsin, programlari indirip
kurabilsin/kaldirabilsin/guncelleyebilsin. Alt yapi olarak WinGet (resmi
Microsoft paket yoneticisi) kullanilir — SARI kendi paket deposunu TUTMAZ,
ucuncu parti/guvensiz kaynaklardan hicbir sey indirmez.

Kategoriler, winget'in kendisinde "kategori" alani olmadigi icin SARI
tarafindan ONERILEN/CURATED bir listedir (bilinen, yaygin, resmi paket
ID'leri). Serbest arama (search) ise GERCEK winget katalogunu CANLI tarar.

Durustluk ilkeleri:
  - Yalnizca Windows'ta calisir (winget); baska platformda bunu acikca soyler.
  - Kurulum/kaldirma/toplu guncelleme CONFIRM gerektirir (safety.gate).
  - Sessiz kurulum YALNIZCA winget'in kendi resmi "--silent" bayragiyla yapilir;
    kirik/korsan kaynak ya da dogrulanmamis exe ASLA calistirilmaz.
  - Her islem (basarili/basarisiz) kalici bir "kurulum gecmisi" dosyasina
    yazilir; sahte "basarili" mesaji VERILMEZ, winget'in GERCEK cikis koduna
    gore rapor edilir.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from . import safety

IS_WIN = sys.platform == "win32"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ── Kategori katalogu (curated, resmi winget ID'leri) ───────────────────────
CATEGORIES: dict[str, dict] = {
    "office": {
        "label": "Microsoft Office ve ofis araclari",
        "apps": [
            ("Microsoft.Office", "Microsoft 365 / Office", "Word, Excel, PowerPoint ve diger Office uygulamalari"),
            ("LibreOffice.LibreOffice", "LibreOffice", "Ucretsiz, acik kaynakli ofis paketi"),
            ("Adobe.Acrobat.Reader.64-bit", "Adobe Acrobat Reader", "PDF okuyucu"),
        ],
    },
    "browsers": {
        "label": "Tarayicilar",
        "apps": [
            ("Google.Chrome", "Google Chrome", "Yaygin kullanilan tarayici"),
            ("Microsoft.Edge", "Microsoft Edge", "Windows'un kendi tarayicisi"),
            ("Mozilla.Firefox", "Mozilla Firefox", "Gizlilik odakli tarayici"),
            ("Opera.Opera", "Opera", "Entegre VPN'li tarayici"),
        ],
    },
    "ai": {
        "label": "Yapay zeka uygulamalari",
        "apps": [
            ("Ollama.Ollama", "Ollama", "Yerel AI modelleri calistirma (SARI'nin kendisi de kullanir)"),
            ("OpenAI.ChatGPT", "ChatGPT (masaustu)", "OpenAI'nin resmi masaustu istemcisi"),
        ],
    },
    "coding": {
        "label": "Kodlama programlari",
        "apps": [
            ("Microsoft.VisualStudioCode", "Visual Studio Code", "Hafif, populer kod editoru"),
            ("Git.Git", "Git", "Surum kontrol araci"),
            ("Python.Python.3.12", "Python 3.12", "Python calisma zamani"),
            ("GitHub.cli", "GitHub CLI", "Komut satirindan GitHub islemleri"),
        ],
    },
    "video": {
        "label": "Video duzenleme",
        "apps": [
            ("BlackmagicDesign.DaVinciResolve", "DaVinci Resolve", "Profesyonel ucretsiz video duzenleme"),
            ("ShotcutApp.Shotcut", "Shotcut", "Acik kaynakli video duzenleyici"),
        ],
    },
    "photo": {
        "label": "Fotograf duzenleme",
        "apps": [
            ("GIMP.GIMP", "GIMP", "Ucretsiz Photoshop alternatifi"),
            ("Inkscape.Inkscape", "Inkscape", "Vektorel cizim/duzenleme"),
        ],
    },
    "media": {
        "label": "Ses ve medya",
        "apps": [
            ("VideoLAN.VLC", "VLC Media Player", "Hemen hemen her formati oynatan oynatici"),
            ("Spotify.Spotify", "Spotify", "Muzik akis uygulamasi"),
        ],
    },
    "archive": {
        "label": "Sikistirma araclari",
        "apps": [
            ("7zip.7zip", "7-Zip", "Ucretsiz sikistirma/acma araci"),
            ("WinRAR.WinRAR", "WinRAR", "Yaygin bilinen sikistirma araci"),
        ],
    },
    "system": {
        "label": "Sistem araclari",
        "apps": [
            ("Microsoft.PowerToys", "PowerToys", "Microsoft'un resmi verimlilik araclari"),
            ("CrystalDiskInfo.CrystalDiskInfo", "CrystalDiskInfo", "Disk sagligi izleme"),
        ],
    },
    "gaming": {
        "label": "Oyun yardimcilari",
        "apps": [
            ("Valve.Steam", "Steam", "Oyun magazasi/platformu"),
            ("Discord.Discord", "Discord", "Oyuncu sohbet uygulamasi"),
        ],
    },
    "security": {
        "label": "Guvenlik programlari",
        "apps": [
            ("Bitwarden.Bitwarden", "Bitwarden", "Acik kaynakli sifre yoneticisi"),
            ("Malwarebytes.Malwarebytes", "Malwarebytes", "Zararli yazilim temizleme araci"),
        ],
    },
    "internet": {
        "label": "Internet araclari",
        "apps": [
            ("qBittorrent.qBittorrent", "qBittorrent", "Acik kaynakli torrent istemcisi"),
            ("Microsoft.PowerShell", "PowerShell 7", "Modern komut satiri"),
        ],
    },
}


def categories() -> list[dict]:
    """Kategori listesini (uygulama sayisiyla) dondurur."""
    return [{"key": k, "label": v["label"], "count": len(v["apps"])} for k, v in CATEGORIES.items()]


def category_apps(key: str) -> list[dict]:
    cat = CATEGORIES.get((key or "").strip().lower())
    if not cat:
        return []
    return [{"id": i, "name": n, "desc": d} for i, n, d in cat["apps"]]


# ── Gecmis (kurulum/kaldirma/guncelleme kaydi) ──────────────────────────────
def _history_path() -> Path:
    from app_paths import data_dir
    return data_dir() / "software_history.json"


def _load_history() -> list[dict]:
    p = _history_path()
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []


def _append_history(entry: dict) -> None:
    items = _load_history()
    items.append(entry)
    items = items[-200:]
    try:
        _history_path().write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def history(limit: int = 30) -> list[dict]:
    items = _load_history()
    return list(reversed(items))[: max(1, int(limit))]


# ── winget cagrilari ─────────────────────────────────────────────────────────
def _run_winget(args: list[str], timeout: int = 120) -> tuple[int, str]:
    try:
        r = subprocess.run(["winget", *args], capture_output=True, text=True, timeout=timeout, creationflags=_NOWIN)
        out = (r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")
        return r.returncode, out
    except FileNotFoundError:
        return -1, "winget bulunamadi (App Installer kurulu olmayabilir; Microsoft Store'dan 'App Installer' kurulabilir)."
    except subprocess.TimeoutExpired:
        return -1, "winget zaman asimina ugradi."
    except Exception as e:
        return -1, f"winget calistirilamadi: {type(e).__name__}: {e}"


def _parse_table(out: str) -> list[dict]:
    """winget'in tablo ciktisini ayristirir (Name/Id/Version[/Match][/Source]).

    winget sutunlari TEK bosluktan FAZLA bosluk ile ayirir (genislik veriye
    gore degisir) — bu yuzden sabit konuma degil, 2+ bosluk bolmesine gore
    ayristirilir; baslik satirindaki sutun ADLARI ile veri satirlarindaki
    deger SAYISI eslestirilir.
    """
    import re
    lines = [l for l in out.splitlines() if l.strip()]
    hdr_idx = None
    header_cols: list[str] = []
    for i, l in enumerate(lines):
        low = l.lower()
        if "id" in low and "name" in low and "version" in low:
            header_cols = [c.strip() for c in re.split(r"\s{2,}", l.strip()) if c.strip()]
            hdr_idx = i
            break
    if hdr_idx is None or len(header_cols) < 3:
        return []
    results = []
    for l in lines[hdr_idx + 1:]:
        if set(l.strip()) <= {"-"}:
            continue
        parts = [p.strip() for p in re.split(r"\s{2,}", l.strip()) if p.strip()]
        if len(parts) < 3:
            continue
        row = dict(zip(header_cols, parts))
        if row.get("Id") and row.get("Name"):
            results.append({"id": row.get("Id", ""), "name": row.get("Name", ""),
                             "version": row.get("Version", ""), "source": row.get("Source", "")})
    return results


def search(query: str) -> list[dict]:
    if not IS_WIN:
        return []
    if not (query or "").strip():
        return []
    code, out = _run_winget(["search", query.strip(), "--accept-source-agreements"], timeout=60)
    if code != 0:
        return []
    return _parse_table(out)[:25]


def installed() -> list[dict]:
    if not IS_WIN:
        return []
    code, out = _run_winget(["list", "--accept-source-agreements"], timeout=60)
    if code != 0:
        return []
    return _parse_table(out)


def is_installed(app_id: str) -> bool:
    aid = (app_id or "").strip().lower()
    if not aid:
        return False
    for row in installed():
        if row.get("id", "").lower() == aid:
            return True
    return False


def _step(ctx, title: str, state: str = "calisiyor") -> None:
    """Build -55: GOREV KARTI. ctx gercek bir ToolContext (step alani var) OLABILIR ya da
    eroai_ui/api.py'nin kullandigi hafif SimpleNamespace(task_id=None) (step YOK) OLABILIR;
    ikisinde de GUVENLE calisir, cagirmak ZORUNLU degildir."""
    fn = getattr(ctx, "step", None)
    if callable(fn):
        try:
            fn(title, state)
        except Exception:
            pass


def install(ctx, app_id: str, name: str = "") -> str:
    if not IS_WIN:
        return "Yazilim Magazasi yalnizca Windows'ta calisir."
    app_id = (app_id or "").strip()
    if not app_id:
        return "Hata: program ID'si bos."
    tid = getattr(ctx, "task_id", None)
    label = name or app_id
    _step(ctx, f"'{label}' icin onay isteniyor...")
    try:
        safety.gate(tid, "software_center", {"kind": "install", "id": app_id}, safety.Risk(safety.CONFIRM, "program kurulumu (winget)"),
                    f"'{label}' resmi kaynaktan (winget) indirilip kurulacak.")
    except safety.Denied as e:
        msg = f"Kurulum onaylanmadi: {label}."
        _step(ctx, msg, "hata")
        _append_history({"ts": time.time(), "action": "install", "id": app_id, "name": label, "ok": False, "detail": str(e)})
        return msg
    _step(ctx, f"'{label}' winget ile indiriliyor/kuruluyor (birkac dakika surebilir)...")
    code, out = _run_winget(["install", "--id", app_id, "-e", "--silent",
                              "--accept-package-agreements", "--accept-source-agreements"], timeout=600)
    ok = code == 0 or "already installed" in out.lower() or "zaten kurulu" in out.lower()
    msg = (f"'{label}' kuruldu." if ok else f"'{label}' kurulumu basarisiz (kod {code}): {out[-300:]}")
    _step(ctx, msg, "tamam" if ok else "hata")
    _append_history({"ts": time.time(), "action": "install", "id": app_id, "name": label, "ok": ok, "detail": out[-500:]})
    return msg


def uninstall(ctx, app_id: str, name: str = "") -> str:
    if not IS_WIN:
        return "Yazilim Magazasi yalnizca Windows'ta calisir."
    app_id = (app_id or "").strip()
    if not app_id:
        return "Hata: program ID'si bos."
    tid = getattr(ctx, "task_id", None)
    label = name or app_id
    _step(ctx, f"'{label}' icin onay isteniyor...")
    try:
        safety.gate(tid, "software_center", {"kind": "uninstall", "id": app_id}, safety.Risk(safety.CONFIRM, "program kaldirma (winget)"),
                    f"'{label}' bilgisayardan KALDIRILACAK.")
    except safety.Denied as e:
        _step(ctx, f"Kaldirma onaylanmadi: {label}.", "hata")
        _append_history({"ts": time.time(), "action": "uninstall", "id": app_id, "name": label, "ok": False, "detail": str(e)})
        return f"Kaldirma onaylanmadi: {label}."
    _step(ctx, f"'{label}' winget ile kaldiriliyor...")
    code, out = _run_winget(["uninstall", "--id", app_id, "-e", "--silent"], timeout=300)
    ok = code == 0
    msg = (f"'{label}' kaldirildi." if ok else f"'{label}' kaldirilamadi (kod {code}): {out[-300:]}")
    _step(ctx, msg, "tamam" if ok else "hata")
    _append_history({"ts": time.time(), "action": "uninstall", "id": app_id, "name": label, "ok": ok, "detail": out[-500:]})
    return msg


def upgrade(ctx, app_id: str = "") -> str:
    if not IS_WIN:
        return "Yazilim Magazasi yalnizca Windows'ta calisir."
    tid = getattr(ctx, "task_id", None)
    app_id = (app_id or "").strip()
    if app_id:
        _step(ctx, f"'{app_id}' icin onay isteniyor...")
        try:
            safety.gate(tid, "software_center", {"kind": "upgrade", "id": app_id}, safety.Risk(safety.CONFIRM, "program guncelleme (winget)"),
                        f"'{app_id}' guncellenecek.")
        except safety.Denied as e:
            _step(ctx, f"Guncelleme onaylanmadi: {app_id}.", "hata")
            _append_history({"ts": time.time(), "action": "upgrade", "id": app_id, "ok": False, "detail": str(e)})
            return f"Guncelleme onaylanmadi: {app_id}."
        _step(ctx, f"'{app_id}' winget ile guncelleniyor...")
        code, out = _run_winget(["upgrade", "--id", app_id, "-e", "--silent",
                                  "--accept-package-agreements", "--accept-source-agreements"], timeout=600)
    else:
        _step(ctx, "Tum programlar icin onay isteniyor...")
        try:
            safety.gate(tid, "software_center", {"kind": "upgrade_all"}, safety.Risk(safety.CONFIRM, "tum programlari guncelleme (winget)"),
                        "Guncellemesi olan TUM programlar guncellenecek.")
        except safety.Denied as e:
            _step(ctx, "Toplu guncelleme onaylanmadi.", "hata")
            _append_history({"ts": time.time(), "action": "upgrade_all", "ok": False, "detail": str(e)})
            return "Toplu guncelleme onaylanmadi."
        _step(ctx, "Tum programlar winget ile guncelleniyor (uzun surebilir)...")
        code, out = _run_winget(["upgrade", "--all", "--silent",
                                  "--accept-package-agreements", "--accept-source-agreements"], timeout=1800)
    ok = code == 0
    msg = (f"Guncelleme tamamlandi ({app_id or 'tum programlar'})." if ok else f"Guncelleme basarisiz (kod {code}): {out[-300:]}")
    _step(ctx, msg, "tamam" if ok else "hata")
    _append_history({"ts": time.time(), "action": "upgrade", "id": app_id or "(tumu)", "ok": ok, "detail": out[-500:]})
    return msg


def list_upgrades() -> list[dict]:
    """Guncellemesi olan programlari listeler (toplu guncelleme oncesi onizleme icin)."""
    if not IS_WIN:
        return []
    code, out = _run_winget(["upgrade", "--accept-source-agreements"], timeout=90)
    if code != 0:
        return []
    return _parse_table(out)


def run(ctx, kind: str, app_id: str = "", name: str = "") -> str:
    k = (kind or "").strip().lower()
    if k == "ara":
        rows = search(app_id)
        if not rows:
            return "Sonuc bulunamadi." if IS_WIN else "Yazilim Magazasi yalnizca Windows'ta calisir."
        return "\n".join(f"{r['name']} ({r['id']}) - {r['version']}" for r in rows)
    if k == "kategoriler":
        return "\n".join(f"{c['key']}: {c['label']} ({c['count']} program)" for c in categories())
    if k == "kategori":
        rows = category_apps(app_id)
        return "\n".join(f"{r['name']} ({r['id']}) - {r['desc']}" for r in rows) if rows else "Kategori bulunamadi."
    if k == "kur":
        return install(ctx, app_id, name)
    if k == "kaldir":
        return uninstall(ctx, app_id, name)
    if k == "guncelle":
        return upgrade(ctx, app_id)
    if k == "guncellemeler":
        rows = list_upgrades()
        return "\n".join(f"{r['name']} ({r['id']}) - {r['version']}" for r in rows) if rows else "Guncellemesi olan program yok."
    if k == "gecmis":
        items = history(20)
        return "\n".join(f"{('OK' if h.get('ok') else 'HATA')} {h.get('action')} {h.get('name') or h.get('id')}" for h in items) if items else "Kurulum gecmisi bos."
    return "Gecersiz tur. Kullanilabilir: ara, kategoriler, kategori, kur, kaldir, guncelle, guncellemeler, gecmis."
