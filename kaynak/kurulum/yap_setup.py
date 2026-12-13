"""Tek dosyalik kurulum uretir: SARI_Kurulum.bat (animasyonlu sihirbaz + tum program icinde).

Kullanim (proje kokunden):  python kurulum/yap_setup.py [cikti_klasoru]
"""
import base64
import io
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EX_DIRS = {"panel", "exe", "tests", "__pycache__", "ui_profile", "_yedekler", "ui_custom", ".pytest_cache", ".venv", "browser_profile", ".git"}
EX_FILES = {"sari_gizli.json", "sari_profil.json", "sari_zamanli.json", "sari_anahtar.bin", "tts_cache", "erhan_desktop.db", "sari_settings.json", "test.db", "SARI_Kurulum.bat", "SARI_KURULUM.bat", "SARI_Kurulum.exe", "exe", "sihirbaz.ps1", "yap_setup.py", "SARI.iss", "sari_yonetici.py", "licenses.json", "lisans_gizli.key"}

HEADER = (
    "@echo off\r\n"
    "chcp 65001 >nul\r\n"
    "set \"SARI_SELF=%~f0\"\r\n"
    "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command \""
    "$t=[IO.File]::ReadAllText($env:SARI_SELF,[Text.Encoding]::UTF8);"
    "$i=$t.IndexOf('#PS1'+'START');$j=$t.IndexOf('#PAY'+'LOAD:');"
    "$global:SariPayload=$t.Substring($j+9).Trim();"
    "iex $t.Substring($i,$j-$i)\"\r\n"
    "exit /b\r\n"
)


def build_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for d, ds, fs in os.walk(ROOT):
            ds[:] = [x for x in ds if x not in EX_DIRS]
            for f in fs:
                if f in EX_FILES or f.endswith(".pyc"):
                    continue
                p = Path(d) / f
                z.write(p, p.relative_to(ROOT).as_posix())
    return buf.getvalue()


def main(out_dir: str | None = None) -> Path:
    ps = (ROOT / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8")
    assert "#PAYLOAD:" not in ps and "#PS1START" not in ps
    payload = base64.b64encode(build_zip()).decode("ascii")
    out = Path(out_dir or ROOT) / "SARI_Kurulum.bat"
    data = HEADER + "#PS1START\r\n" + ps.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n#PAYLOAD:" + payload
    out.write_bytes(data.encode("utf-8"))
    return out


def build_exe(out_dir: str | None = None) -> Path:
    """Sari 'S' ikonlu gercek SARI_Kurulum.exe (Go ile Windows icin capraz derleme)."""
    import shutil
    import subprocess
    import tempfile

    src = ROOT / "kurulum" / "exe"
    ps = (ROOT / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8-sig")
    assert "#PAYLOAD:" not in ps
    work = Path(tempfile.mkdtemp(prefix="sari_exe_"))
    for f in ("main.go", "go.mod"):
        shutil.copy(src / f, work / f)
    (work / "sihirbaz.ps1").write_bytes(ps.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))
    (work / "payload.b64").write_text(base64.b64encode(build_zip()).decode("ascii"), encoding="ascii")
    sys.path.insert(0, str(src))
    import ico_syso

    ico_syso.build(str(ROOT / "kurulum" / "sari.ico"), str(work / "rsrc_windows_amd64.syso"))
    out = Path(out_dir or ROOT) / "SARI_Kurulum.exe"
    env = dict(os.environ, GOOS="windows", GOARCH="amd64", CGO_ENABLED="0", GOFLAGS="-mod=mod")
    r = subprocess.run(["go", "build", "-trimpath", "-ldflags", "-H=windowsgui -s -w", "-o", str(out)], cwd=work, env=env,
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("go build hatasi: " + r.stderr[-800:])
    shutil.rmtree(work, ignore_errors=True)
    return out


if __name__ == "__main__":
    o = sys.argv[1] if len(sys.argv) > 1 else None
    p = build_exe(o)
    print(p, p.stat().st_size // 1024, "KB")
