"""Build -56: GITHUB CONNECTOR.

Kullanicinin KENDI GitHub hesabindaki depolari SARI sohbetinden yonetir: listeleme,
depo bilgisi, depo olusturma, klonlama, tek dosya guncelleme/silme (GitHub Contents
API uzerinden — otomatik commit atar), dal (branch) olusturma, pull request acma.

Bu, desktop_control/gh_extensions.py (GITHUB'DAN ucuncu parti ACIK KAYNAK eklenti
indirip KURMA) ile KARISTIRILMAMALI — tamamen farkli bir amac: burada kullanicinin
KENDI depolarini yonetmesi var.

KIMLIK DOGRULAMA: Resmi GitHub CLI'nin (`gh`) kendi OAuth "device code" akisi
kullanilir (`gh auth login --web`) — SARI kullaniciya sifre/token SORMAZ, kendi
API anahtari/token'ini da UYDURMAZ; tarayicida GERCEK bir GitHub giris ekrani acilir,
kullanici kodu kendisi onaylar. Bu, projedeki diger entegrasyonlarla (ChatGPT OAuth,
Instagram goruneo giris) AYNI ilkeyi takip eder: SARI kimlik dogrulamayi ASLA
simule etmez/atlamaz.

GUVENLIK:
  - Depo OLUSTURMA, dosya GUNCELLEME/SILME, dal OLUSTURMA ve PR ACMA GERCEK bir
    onay penceresi (safety.gate) ister — "disari veri gonderme"/"silme" GOREV
    SPEKTE acikca istendigi icin.
  - Dosya guncellemeden ONCE icerik, publish_tools'daki AYNI gizli-anahtar
    desenleriyle taranir; bir sifre/API anahtari/private key deseni bulunursa
    yukleme DURDURULUR (sahte basari verilmez, GERCEK sebep soylenir).
  - Depo OLUSTURMA varsayilan OZEL (private); genel/public acikca istenmeli ve
    onay mesajinda ayrica belirtilir.
  - Yalnizca `gh` (GitHub CLI) ve git kurulu bir makinede calisir; kurulu
    degilse SESSIZCE basarisiz olmaz, resmi kurulum talimatini (winget) verir.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import safety
from .context import ToolContext

IS_WIN = sys.platform == "win32"


def _run(args: list[str], cwd: Path | None = None, timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(args, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, "gh/git bulunamadi"
    except subprocess.TimeoutExpired:
        return 124, "zaman asimi"
    except Exception as e:  # noqa: BLE001
        return 1, f"{type(e).__name__}: {e}"


def _ready() -> str:
    """Bos donus = hazir. Degilse kullaniciya gosterilecek GERCEK eksik/adim metni."""
    if not shutil.which("git"):
        return "git kurulu degil ('winget install Git.Git' ile kurulabilir, onay gerektirir)."
    if not shutil.which("gh"):
        return "GitHub CLI (gh) kurulu degil ('winget install GitHub.cli' ile kurulabilir, onay gerektirir)."
    code, _ = _run(["gh", "auth", "status"], timeout=20)
    if code != 0:
        return "GitHub'a giris yapilmamis (kind=bagla ile gercek GitHub giris ekranini acabilirsin)."
    return ""


def status() -> str:
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    code, out = _run(["gh", "api", "user", "-q", ".login"], timeout=20)
    who = out.strip() if code == 0 else "(kullanici adi alinamadi)"
    return f"Baglı: GitHub hesabi '{who}' olarak giris yapilmis."


_LOGIN_STATE: dict = {"running": False, "code": "", "done": False, "ok": None, "msg": ""}


def connect() -> str:
    """Resmi `gh auth login --web` GERCEK cihaz-kodu (device code) akisini baslatir. SENKRON
    olarak sadece ekrana cikan tek-seferlik KODU yakalayip dondurur (en fazla ~15 sn bekler);
    kullanicinin GERCEK onayini (tarayicida) ARKA PLANDA, ayri bir thread'de bekler."""
    if not shutil.which("git"):
        return "git kurulu degil ('winget install Git.Git' kurulumu gerekir)."
    if not shutil.which("gh"):
        return "GitHub CLI (gh) kurulu degil ('winget install GitHub.cli' kurulumu gerekir)."
    if _LOGIN_STATE["running"]:
        return "Zaten bir GitHub giris islemi surüyor; tarayicidaki kodu onayla."

    _LOGIN_STATE.update(running=True, code="", done=False, ok=None, msg="")

    def worker():
        try:
            p = subprocess.Popen(["gh", "auth", "login", "--web", "--git-protocol", "https", "-h", "github.com"],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0)
            lines: list[str] = []
            for line in p.stdout:  # type: ignore[union-attr]
                lines.append(line)
                m = re.search(r"([A-Z0-9]{4}-[A-Z0-9]{4})", line)
                if m and not _LOGIN_STATE["code"]:
                    _LOGIN_STATE["code"] = m.group(1)
            code = p.wait(timeout=240)
            _LOGIN_STATE.update(done=True, ok=(code == 0), msg="".join(lines)[-400:])
        except Exception as e:  # noqa: BLE001
            _LOGIN_STATE.update(done=True, ok=False, msg=f"{type(e).__name__}: {e}")
        finally:
            _LOGIN_STATE["running"] = False

    threading.Thread(target=worker, daemon=True, name="sari-gh-login").start()
    t0 = time.time()
    while time.time() - t0 < 15 and not _LOGIN_STATE["code"] and not _LOGIN_STATE["done"]:
        time.sleep(0.3)
    if _LOGIN_STATE["code"]:
        return (f"GitHub'a baglanmak icin: https://github.com/login/device adresine git ve su kodu GIR: "
                f"{_LOGIN_STATE['code']}  (tarayici otomatik acilmis olabilir). Onayladiktan sonra "
                "'github baglantimi kontrol et' diyebilirsin.")
    if _LOGIN_STATE["done"]:
        return ("GitHub girisi baslatilamadi: " + (_LOGIN_STATE["msg"] or "bilinmeyen hata"))
    return "GitHub girisi baslatildi ama kod henuz gorunmedi; birkac saniye sonra 'github baglantimi kontrol et' diyebilirsin."


def list_repos(limit: int = 20) -> str:
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    code, out = _run(["gh", "repo", "list", "--limit", str(max(1, min(limit, 100))),
                       "--json", "nameWithOwner,description,visibility,updatedAt,url"], timeout=30)
    if code != 0:
        return f"Depo listesi alinamadi: {out[-300:]}"
    try:
        rows = json.loads(out)
    except Exception:
        return f"Depo listesi okunamadi: {out[-300:]}"
    if not rows:
        return "Hic deponuz yok (veya goruntuleme izni yok)."
    lines = [f"- {r.get('nameWithOwner')} [{r.get('visibility')}] {r.get('description') or ''}".strip() for r in rows]
    return "\n".join(lines)


def repo_info(repo: str) -> str:
    repo = (repo or "").strip()
    if not repo:
        return "Hata: depo adi (owner/repo) bos."
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    code, out = _run(["gh", "repo", "view", repo, "--json", "nameWithOwner,description,visibility,defaultBranchRef,url,pushedAt,licenseInfo"], timeout=30)
    if code != 0:
        return f"Depo bilgisi alinamadi ('{repo}'): {out[-300:]}"
    try:
        d = json.loads(out)
    except Exception:
        return f"Depo bilgisi okunamadi: {out[-300:]}"
    lic = (d.get("licenseInfo") or {}).get("name") or "(lisans belirtilmemis)"
    return (f"{d.get('nameWithOwner')} — {d.get('visibility')}\n{d.get('description') or '(aciklama yok)'}\n"
            f"Varsayilan dal: {(d.get('defaultBranchRef') or {}).get('name') or '?'}\nLisans: {lic}\nURL: {d.get('url')}")


def create_repo(ctx, name: str, private: bool = True, description: str = "") -> str:
    name = (name or "").strip()
    if not name:
        return "Hata: depo adi bos."
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    vis = "OZEL (private)" if private else "GENEL (public) — herkes gorebilir"
    tid = getattr(ctx, "task_id", None)
    try:
        safety.gate(tid, "github_connector", {"kind": "create_repo", "name": name, "private": private},
                    safety.Risk(safety.CONFIRM, "GitHub'da yeni depo olusturuluyor"),
                    f"GitHub'da yeni depo olusturulacak:\nAd: {name}\nGorunurluk: {vis}")
    except safety.Denied:
        return f"Depo olusturma onaylanmadi: {name}."
    args = ["gh", "repo", "create", name, "--private" if private else "--public"]
    if description:
        args += ["--description", description[:300]]
    code, out = _run(args, timeout=60)
    if code != 0:
        return f"Depo olusturulamadi: {out[-300:]}"
    m = re.search(r"https://github\.com/\S+", out)
    return f"Depo olusturuldu: {m.group(0) if m else name}"


def clone_repo(ctx, repo: str, dest_name: str = "") -> str:
    repo = (repo or "").strip()
    if not repo:
        return "Hata: depo adi (owner/repo) bos."
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    ws = getattr(ctx, "workspace", None) or Path.cwd()
    dest = Path(ws) / (dest_name.strip() or repo.split("/")[-1])
    if dest.exists():
        return f"Hata: '{dest.name}' klasoru zaten var ({dest})."
    tid = getattr(ctx, "task_id", None)
    try:
        safety.gate(tid, "github_connector", {"kind": "clone", "repo": repo}, safety.Risk(safety.CONFIRM, "GitHub'dan kod indiriliyor"),
                    f"'{repo}' deposu bilgisayara indirilecek: {dest}")
    except safety.Denied:
        return f"Klonlama onaylanmadi: {repo}."
    code, out = _run(["gh", "repo", "clone", repo, str(dest)], timeout=180)
    if code != 0:
        return f"Klonlanamadi: {out[-300:]}"
    return f"'{repo}' klonlandi: {dest}"


def _scan_text_secrets(text: str) -> list[str]:
    from . import publish_tools

    found = []
    for rx, label in publish_tools._SECRET_PATTERNS:
        if rx.search(text or ""):
            found.append(label)
    return found


def _contents_get_sha(repo: str, path: str, branch: str = "") -> str:
    args = ["gh", "api", f"repos/{repo}/contents/{path}"]
    if branch:
        args += ["-f", f"ref={branch}"]
    code, out = _run(args, timeout=30)
    if code != 0:
        return ""
    try:
        return json.loads(out).get("sha", "")
    except Exception:
        return ""


def update_file(ctx, repo: str, path: str, content: str, message: str = "", branch: str = "") -> str:
    import base64

    repo = (repo or "").strip()
    path = (path or "").strip().lstrip("/")
    if not repo or not path:
        return "Hata: depo veya dosya yolu bos."
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    hits = _scan_text_secrets(content)
    if hits:
        return ("DURDURULDU: Icerikte gizli bilgi deseni bulundu ({}) — GitHub'a YUKLENMEDI. "
                "Gercek anahtarlari/sifreleri koddan cikarip tekrar dene.").format(", ".join(sorted(set(hits))))
    tid = getattr(ctx, "task_id", None)
    try:
        safety.gate(tid, "github_connector", {"kind": "update_file", "repo": repo, "path": path},
                    safety.Risk(safety.CONFIRM, "GitHub deposuna dosya yazilacak"),
                    f"'{repo}' deposunda '{path}' GUNCELLENECEK (gercek bir commit olarak).")
    except safety.Denied:
        return f"Dosya guncelleme onaylanmadi: {repo}/{path}."
    sha = _contents_get_sha(repo, path, branch)
    b64 = base64.b64encode(content.encode("utf-8")).decode("ascii")
    args = ["gh", "api", "-X", "PUT", f"repos/{repo}/contents/{path}",
             "-f", f"message={message or ('SARI: ' + path + ' guncellendi')}", "-f", f"content={b64}"]
    if sha:
        args += ["-f", f"sha={sha}"]
    if branch:
        args += ["-f", f"branch={branch}"]
    code, out = _run(args, timeout=60)
    if code != 0:
        return f"Dosya guncellenemedi: {out[-300:]}"
    return f"'{path}' guncellendi (gercek commit atildi): {repo}"


def delete_file(ctx, repo: str, path: str, message: str = "", branch: str = "") -> str:
    repo = (repo or "").strip()
    path = (path or "").strip().lstrip("/")
    if not repo or not path:
        return "Hata: depo veya dosya yolu bos."
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    sha = _contents_get_sha(repo, path, branch)
    if not sha:
        return f"'{path}' dosyasi '{repo}' deposunda bulunamadi (zaten yok olabilir)."
    tid = getattr(ctx, "task_id", None)
    try:
        safety.gate(tid, "github_connector", {"kind": "delete_file", "repo": repo, "path": path},
                    safety.Risk(safety.CONFIRM, "GitHub deposundan dosya KALICI SILINECEK"),
                    f"'{repo}' deposundan '{path}' KALICI SILINECEK.")
    except safety.Denied:
        return f"Dosya silme onaylanmadi: {repo}/{path}."
    args = ["gh", "api", "-X", "DELETE", f"repos/{repo}/contents/{path}",
             "-f", f"message={message or ('SARI: ' + path + ' silindi')}", "-f", f"sha={sha}"]
    if branch:
        args += ["-f", f"branch={branch}"]
    code, out = _run(args, timeout=60)
    if code != 0:
        return f"Dosya silinemedi: {out[-300:]}"
    return f"'{path}' silindi: {repo}"


def create_branch(ctx, repo: str, branch: str, from_branch: str = "") -> str:
    repo = (repo or "").strip()
    branch = (branch or "").strip()
    if not repo or not branch:
        return "Hata: depo veya dal adi bos."
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    base = from_branch.strip() if from_branch else ""
    if not base:
        code, out = _run(["gh", "repo", "view", repo, "--json", "defaultBranchRef"], timeout=30)
        try:
            base = (json.loads(out).get("defaultBranchRef") or {}).get("name", "main") if code == 0 else "main"
        except Exception:
            base = "main"
    code, out = _run(["gh", "api", f"repos/{repo}/git/ref/heads/{base}"], timeout=30)
    if code != 0:
        return f"Taban dal ('{base}') bulunamadi: {out[-300:]}"
    try:
        base_sha = json.loads(out)["object"]["sha"]
    except Exception:
        return "Taban dal SHA'si okunamadi."
    tid = getattr(ctx, "task_id", None)
    try:
        safety.gate(tid, "github_connector", {"kind": "create_branch", "repo": repo, "branch": branch},
                    safety.Risk(safety.CONFIRM, "GitHub deposunda yeni dal olusturuluyor"),
                    f"'{repo}' deposunda '{base}' dalindan '{branch}' adinda yeni bir dal olusturulacak.")
    except safety.Denied:
        return f"Dal olusturma onaylanmadi: {repo}/{branch}."
    code, out = _run(["gh", "api", f"repos/{repo}/git/refs", "-f", f"ref=refs/heads/{branch}", "-f", f"sha={base_sha}"], timeout=30)
    if code != 0:
        return f"Dal olusturulamadi: {out[-300:]}"
    return f"'{branch}' dali olusturuldu ('{base}' tabanindan): {repo}"


def create_pr(ctx, repo: str, title: str, body: str = "", base: str = "", head: str = "") -> str:
    repo = (repo or "").strip()
    title = (title or "").strip()
    head = (head or "").strip()
    if not repo or not title or not head:
        return "Hata: depo, baslik veya kaynak dal (head) bos."
    msg = _ready()
    if msg:
        return "Hazir degil: " + msg
    tid = getattr(ctx, "task_id", None)
    try:
        safety.gate(tid, "github_connector", {"kind": "create_pr", "repo": repo, "head": head},
                    safety.Risk(safety.CONFIRM, "GitHub'da herkese acik bir Pull Request aciliyor"),
                    f"'{repo}' deposunda '{head}' dalindan bir Pull Request acilacak: \"{title}\"")
    except safety.Denied:
        return f"Pull Request acma onaylanmadi: {repo}."
    args = ["gh", "pr", "create", "--repo", repo, "--title", title, "--head", head,
             "--body", body or "(SARI tarafindan olusturuldu)"]
    if base:
        args += ["--base", base]
    code, out = _run(args, timeout=60)
    if code != 0:
        return f"Pull Request acilamadi: {out[-400:]}"
    m = re.search(r"https://github\.com/\S+", out)
    return f"Pull Request acildi: {m.group(0) if m else out[-200:]}"


def run(ctx: ToolContext, kind: str, a: dict) -> str:
    k = (kind or "").strip().lower()
    if k == "durum":
        return status()
    if k == "bagla":
        return connect()
    if k == "depolar":
        return list_repos(int(a.get("limit") or 20))
    if k == "depo_bilgisi":
        return repo_info(str(a.get("repo", "")))
    if k == "depo_olustur":
        return create_repo(ctx, str(a.get("name", "")), bool(a.get("private", True)), str(a.get("description", "")))
    if k == "klonla":
        return clone_repo(ctx, str(a.get("repo", "")), str(a.get("dest", "")))
    if k == "dosya_guncelle":
        return update_file(ctx, str(a.get("repo", "")), str(a.get("path", "")), str(a.get("content", "")),
                           str(a.get("message", "")), str(a.get("branch", "")))
    if k == "dosya_sil":
        return delete_file(ctx, str(a.get("repo", "")), str(a.get("path", "")), str(a.get("message", "")), str(a.get("branch", "")))
    if k == "dal_olustur":
        return create_branch(ctx, str(a.get("repo", "")), str(a.get("branch", "")), str(a.get("from_branch", "")))
    if k == "pr_ac":
        return create_pr(ctx, str(a.get("repo", "")), str(a.get("title", "")), str(a.get("body", "")),
                         str(a.get("base", "")), str(a.get("head", "")))
    return f"Bilinmeyen islem: {kind}"
