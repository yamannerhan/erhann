"""Gemini REST istemcisi (JSON çıktı) + otomatik model bulma.

Ayarlardaki model hesabında yoksa (404), hesabın erişebildiği modeller listelenir ve
en uygun 'flash' modeli otomatik seçilip .env dosyasına kaydedilir.
"""
import json
import re
import threading
import requests
from . import config

BASE = "https://generativelanguage.googleapis.com/v1beta"
_lock = threading.Lock()
_secili_model = None


class GeminiError(Exception):
    pass


def available() -> bool:
    k = config.get("GEMINI_API_KEY").strip()
    return bool(k) and k.isascii()


def _key() -> str:
    key = config.get("GEMINI_API_KEY").strip()
    if not key:
        raise GeminiError("Gemini API anahtarı yok")
    if not key.isascii():
        raise GeminiError("Gemini anahtarında geçersiz karakter var")
    return key


def list_models() -> list[str]:
    """Anahtarın generateContent ile kullanabildiği modeller."""
    r = requests.get(f"{BASE}/models", params={"pageSize": 200},
                     headers={"x-goog-api-key": _key()}, timeout=20)
    if r.status_code != 200:
        raise GeminiError(f"Model listesi alınamadı ({r.status_code})")
    out = []
    for m in r.json().get("models", []):
        if "generateContent" in (m.get("supportedGenerationMethods") or []):
            out.append(m["name"].split("/", 1)[-1])
    return out


def _sirala(models: list[str]) -> list[str]:
    """Sadece ÜCRETSİZ katmanda kullanılabilen Flash / Flash-Lite modelleri.
    Pro modeller ücretli olduğu için hiç seçilmez. Önce kararlı Flash, sonra Flash-Lite."""
    def puan(n):
        n = n.lower()
        if "flash" not in n or "pro" in n or any(x in n for x in (
                "image", "tts", "audio", "live", "thinking", "exp", "8b")):
            return None
        ver = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        v = float(ver.group(1)) if ver else 99  # gemini-flash-latest gibi takma adlar en yeni sayılır
        tur = 1 if "lite" in n else 2
        kararli = 0 if "preview" in n else 1
        return (kararli, tur, v)
    uygun = [m for m in models if puan(m)]
    return sorted(uygun, key=puan, reverse=True)


FREE_YEDEK = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-2.5-flash", "gemini-2.5-flash-lite"]


def _model() -> str:
    m = _secili_model or config.get("GEMINI_MODEL") or "gemini-flash-latest"
    return m if "pro" not in m.lower() else "gemini-flash-latest"  # ücretli Pro yerine ücretsiz Flash


def _post(model: str, body: dict, timeout: int):
    return requests.post(f"{BASE}/models/{model}:generateContent", json=body,
                         headers={"x-goog-api-key": _key()}, timeout=timeout)


def ask_json(prompt: str, timeout: int = 40):
    global _secili_model
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    model = _model()
    r = _post(model, body, timeout)
    if r.status_code in (404, 429):  # model yok veya ücretsiz kota doldu: diğer ücretsiz modele geç
        with _lock:
            try:
                adaylar = _sirala(list_models())
            except GeminiError:
                adaylar = []
            adaylar = [m for m in dict.fromkeys(adaylar + FREE_YEDEK) if m != model]
            for aday in adaylar[:5]:
                r = _post(aday, body, timeout)
                if r.status_code == 200:
                    _secili_model = aday
                    try:
                        config.save_env({"GEMINI_MODEL": aday})
                    except OSError:
                        pass
                    break
    if r.status_code != 200:
        kod = {400: "istek/anahtar hatalı", 401: "anahtar geçersiz", 403: "anahtar yetkisiz",
               404: "model bulunamadı", 429: "kota doldu"}.get(r.status_code, "sunucu hatası")
        raise GeminiError(f"Gemini {r.status_code}: {kod}")
    try:
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, ValueError):
        raise GeminiError("Gemini yanıtı okunamadı")
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except ValueError:
        raise GeminiError("Gemini JSON bozuk")
