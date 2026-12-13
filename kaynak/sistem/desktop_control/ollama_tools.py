"""KODLAMA icin YEREL, UCRETSIZ, SINIRSIZ yapay zeka: Ollama. Gemini'nin kota/hiz siniri yedigi veya
kullanicinin kendi bilgisayarinda, internetsiz calismasini istedigi agir kodlama isleri icin kullanilir.
Donanima gore (hw_profile) uygun ACIK KAYNAK kod modeli (Qwen2.5-Coder vb.) secilir; zayif bilgisayarda
hicbir sey kurulmaz, Gemini kullanilmaya devam eder. SARI ses/sistem davranisina DOKUNMAZ, yalniz
KOD URETIMINI bu yerel modele yonlendirebilir."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

IS_WIN = sys.platform == "win32"
BASE_URL = "http://127.0.0.1:11434"


def installed() -> bool:
    return bool(shutil.which("ollama"))


def _get(path: str, timeout: int = 5):
    with urllib.request.urlopen(BASE_URL + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def running() -> bool:
    try:
        _get("/api/tags", 3)
        return True
    except Exception:
        return False


def _run(args: list[str], timeout: int = 900) -> tuple[int, str]:
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0)
    return p.returncode, (p.stdout + p.stderr).strip()


def installed_models() -> list[str]:
    try:
        d = _get("/api/tags", 5)
        return [m.get("name", "") for m in d.get("models", [])]
    except Exception:
        return []


def install(ctx) -> str:
    from . import safety

    if installed():
        return "Ollama zaten kurulu."
    if not IS_WIN:
        return "Bu bilgisayarda (Windows disi) otomatik kurulum desteklenmiyor; ollama.com adresinden elle kurulabilir."
    safety.gate(getattr(ctx, "task_id", None), "ollama_setup", {"kind": "install"},
                safety.Risk(safety.CONFIRM, "program kurulumu (winget Ollama.Ollama)"),
                "Ollama (ucretsiz, acik kaynak YEREL yapay zeka motoru) RESMI winget kaynagindan kurulacak. "
                "Sadece kod/bilgi modeli calistirir; SARI'nin ses/sistem davranisina dokunmaz.")
    code, out = _run(["winget", "install", "--id", "Ollama.Ollama", "-e", "--silent",
                      "--accept-package-agreements", "--accept-source-agreements"], timeout=600)
    if not installed():
        return f"Ollama kurulamadi (winget kodu {code}): {out[-300:]}"
    return "Ollama kuruldu. Model indirmek icin 'code_ai' aracini kind=hazirla ile cagir."


def ensure_model(ctx, kind: str = "kod") -> str:
    """Donanima uygun modeli secer, kurulu degilse indirir (ilk seferde birkac GB, zaman alabilir)."""
    from . import hw_profile

    if not installed():
        return install(ctx)
    if not running():
        return "Ollama kurulu ama servis calismiyor; bilgisayari yeniden baslatmak gerekebilir."
    rec = hw_profile.recommend()
    model = rec.get("kod") if kind == "kod" else rec.get("bilgi")
    if not model:
        return f"Bu bilgisayarin donanimi ({rec.get('seviye')}) yerel model icin yetersiz; Gemini (bulut) kullanilmaya devam edecek."
    if model in installed_models() or any(m.split(":")[0] == model.split(":")[0] for m in installed_models()):
        return f"Hazir: '{model}' zaten kurulu."
    code, out = _run(["ollama", "pull", model], timeout=1800)
    if code != 0:
        return f"'{model}' indirilemedi: {out[-300:]}"
    return f"'{model}' indirildi ve hazir ({rec.get('seviye')} seviye donanim icin secildi)."


def generate(prompt: str, system: str = "", model: str = "") -> str:
    """Yerel modelden metin/kod uretir. Kurulu/calisir degilse ValueError firlatir (cagiran Gemini'ye donmeli)."""
    if not running():
        raise ValueError("Ollama calismiyor (kurulu degil veya servis kapali).")
    if not model:
        from . import hw_profile

        model = hw_profile.recommend().get("kod") or ""
        if not model:
            raise ValueError("Bu donanim icin yerel kod modeli onerilmiyor.")
    payload = {"model": model, "prompt": prompt, "system": system, "stream": False,
               "options": {"temperature": 0.2}}
    req = urllib.request.Request(BASE_URL + "/api/generate", data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raise ValueError(f"Ollama hata: {e.code} {e.reason}") from e
    return (d.get("response") or "").strip()


def status() -> str:
    from . import hw_profile

    if not installed():
        return "Ollama kurulu degil. kind=kur ile RESMI winget kaynagindan kurulabilir (onay ister)."
    rec = hw_profile.recommend()
    models = installed_models()
    if not running():
        return "Ollama kurulu ama su an calismiyor."
    hedef = rec.get("kod")
    hazir = bool(hedef) and (hedef in models or any(m.split(":")[0] == hedef.split(":")[0] for m in models))
    return (f"Ollama calisiyor. Donanim seviyesi: {rec.get('seviye')}. Onerilen kod modeli: {hedef or '-'} "
            f"({'KURULU, kullanima hazir' if hazir else 'henuz kurulu degil, kind=hazirla ile indirilebilir'}). "
            f"Kurulu modeller: {', '.join(models) or 'yok'}.")


_STRIP_MD = ("```python", "```py", "```javascript", "```js", "```html", "```css", "```json", "```bash", "```sh", "```")


def _clean_code(text: str) -> str:
    t = text.strip()
    for tag in _STRIP_MD:
        if t.startswith(tag):
            t = t[len(tag):]
            break
    if t.endswith("```"):
        t = t[:-3]
    return t.strip()


def write_code(ctx, path: str, instructions: str) -> str:
    """Bir dosyanin TAM icerigini yerel Ollama kod modeliyle uretir ve yazar. Ollama yoksa/basarisizsa
    cagiran (agent/Gemini) kendisi yazmaya devam etmeli diye acik hata doner (sessizce kod uretmis gibi
    yapmaz)."""
    from . import fs_tools

    sys_prompt = ("Sen uzman bir yazilim gelistiricisisin. Sadece istenen dosyanin TAM, CALISAN kodunu uret. "
                  "Aciklama, sohbet, markdown kod bloğu isareti YAZMA — yalniz ham kod.")
    try:
        code = generate(instructions, system=sys_prompt)
    except ValueError as e:
        return f"HATA: Yerel kod modeli kullanilamadi ({e}); dosyayi SEN (Gemini) yaz."
    code = _clean_code(code)
    if not code:
        return "HATA: Yerel model bos yanit verdi; dosyayi SEN (Gemini) yaz."
    msg = fs_tools.write_file(ctx, path, code, "overwrite")
    return f"'{path}' yerel Ollama modeliyle uretildi ve yazildi ({len(code)} karakter). {msg}"


def run(kind: str, a: dict, ctx) -> str:
    kind = (kind or "durum").strip().lower()
    if kind in ("durum", "status"):
        return status()
    if kind in ("kur", "kurulum", "install"):
        return install(ctx)
    if kind in ("hazirla", "indir", "model"):
        return ensure_model(ctx, str(a.get("tur", "kod")))
    if kind in ("yaz", "write"):
        path = str(a.get("path", "")).strip()
        instr = str(a.get("instructions", "") or a.get("text", "")).strip()
        if not path or not instr:
            return "Hata: path ve instructions gerekli."
        return write_code(ctx, path, instr)
    return "Gecerli kind: durum | kur | hazirla | yaz."
