"""EROAI sahibi araci (BU DOSYA KURULUM PAKETINE GIRMEZ): lisans anahtari uret/listele/sil + GitHub'a surum yayinla.

Gereken: Python 3, git, GitHub CLI (gh) ve 'gh auth login' yapilmis olmali. GIZLI anahtar dosyasi (lisans_gizli.key) YALNIZ sende kalir;
kimseyle paylasma, depoya YUKLEME. Anahtar kaybolursa yeni lisans uretemezsin; sizarsa herkes lisans uretebilir.

Ornekler (proje klasorunden):
  python kurulum/eroai_yonetici.py --depo C:\\eroai-depo --gizli C:\\guvenli\\lisans_gizli.key anahtar --plan yillik --not "Ali"
  python kurulum/eroai_yonetici.py --depo C:\\eroai-depo liste
  python kurulum/eroai_yonetici.py --depo C:\\eroai-depo sil <id>          # kayit defterinden siler -> anahtar gecersiz olur
  python kurulum/eroai_yonetici.py --depo C:\\eroai-depo iptal <id>        # status=revoked
  python kurulum/eroai_yonetici.py --depo C:\\eroai-depo kayit-yayinla      # licenses.json'u GitHub'a gonderir
  python kurulum/eroai_yonetici.py --depo C:\\eroai-depo --repo kullanici/depo surum   # EROAI_update.zip + .sha256 uretir, GitHub Release acar
Planlar: gunluk, haftalik, yillik, sinirsiz
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sistem"))


def _reg(depo: Path):
    p = depo / "licenses.json"
    return p, (json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {"keys": []})


def _save(p: Path, d):
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def _run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"Komut basarisiz: {' '.join(cmd)}\n{r.stderr or r.stdout}")
    return r.stdout.strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--depo", required=True, help="GitHub deposunun yerel klasoru (git clone)")
    ap.add_argument("--gizli", default="lisans_gizli.key")
    ap.add_argument("--repo", default="", help="kullanici/depo (surum icin)")
    sp = ap.add_subparsers(dest="c", required=True)
    a = sp.add_parser("anahtar"); a.add_argument("--plan", required=True, choices=["gunluk", "haftalik", "yillik", "sinirsiz"]); a.add_argument("--not", dest="note", default="")
    sp.add_parser("liste")
    for n in ("sil", "iptal", "ac"):
        sp.add_parser(n).add_argument("id")
    sp.add_parser("kayit-yayinla")
    sp.add_parser("surum")
    o = ap.parse_args()
    depo = Path(o.depo)
    p, reg = _reg(depo)
    if o.c == "anahtar":
        from desktop_control import license_tools as L
        sk = bytes.fromhex(Path(o.gizli).read_text().strip())
        key, kid = L.make_key(sk, o.plan)
        reg["keys"].append({"id": kid, "plan": o.plan, "note": o.note, "status": "active"})
        _save(p, reg)
        print("ANAHTAR (musteriye ver):\n" + key + f"\nid={kid}  plan={o.plan}\nlicenses.json guncellendi; 'kayit-yayinla' ile GitHub'a gonder.")
    elif o.c == "liste":
        for k in reg["keys"]:
            print(k["id"], k["plan"], k["status"], k.get("note", ""))
    elif o.c in ("sil", "iptal", "ac"):
        n = len(reg["keys"])
        if o.c == "sil":
            reg["keys"] = [k for k in reg["keys"] if k["id"] != o.id]
        else:
            for k in reg["keys"]:
                if k["id"] == o.id:
                    k["status"] = "revoked" if o.c == "iptal" else "active"
        _save(p, reg)
        print("Tamam." if reg["keys"] != n else "Bulunamadi.")
    elif o.c == "kayit-yayinla":
        _run(["git", "add", "licenses.json"], depo)
        _run(["git", "commit", "-m", "licenses.json guncellendi"], depo)
        _run(["git", "push"], depo)
        print("licenses.json GitHub'a gonderildi.")
    elif o.c == "surum":
        import io
        import os
        import zipfile
        from version import BUILD
        ex_dirs = {"tests", "__pycache__", "ui_profile", "_yedekler", "ui_custom", ".pytest_cache", ".venv", "browser_profile", ".git", "exe", "_cikti"}
        ex_files = {"eroai_gizli.json", "eroai_profil.json", "eroai_zamanli.json", "eroai_anahtar.bin",
                    "sari_gizli.json", "sari_anahtar.bin", "sari_profil.json", "sari_zamanli.json",
                    "erhan_desktop.db", "eroai_settings.json", "sari_settings.json", "test.db",
                    "licenses.json", "lisans_gizli.key", "eroai_yonetici.py", "EROAI_Kurulum.exe", "EROAI_Kurulum.bat",
                    "eroai_log.txt", "sari_log.txt", "api_keys.json"}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for d, ds, fs in os.walk(ROOT):
                ds[:] = [x for x in ds if x not in ex_dirs]
                for f in fs:
                    if f in ex_files or f.endswith(".pyc") or f.endswith(".key") or f.endswith(".eroai_part"):
                        continue
                    pth = Path(d) / f
                    zf.write(pth, pth.relative_to(ROOT).as_posix())
        out = depo / "_cikti"
        out.mkdir(exist_ok=True)
        z = out / "EROAI_update.zip"
        z.write_bytes(buf.getvalue())
        (out / "EROAI_update.zip.sha256").write_text(hashlib.sha256(z.read_bytes()).hexdigest() + "  EROAI_update.zip\n")
        if not o.repo:
            sys.exit("--repo kullanici/depo gerekli")
        _run(["gh", "release", "create", BUILD, str(z), str(out / "EROAI_update.zip.sha256"), "--repo", o.repo, "--title", f"EROAI {BUILD}", "--notes", f"EROAI {BUILD}"])
        print(f"Surum {BUILD} GitHub'a yayinlandi: EROAI kullanicilari Ayarlar > Lisans ve guncelleme > Guncelle ile alir.")


if __name__ == "__main__":
    main()
