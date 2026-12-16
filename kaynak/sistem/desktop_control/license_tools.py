"""Lisans: imzali seri anahtar (gunluk / haftalik / yillik / sinirsiz). Anahtarlari yalniz sahibin gizli anahtari uretebilir (Ed25519);
uygulamada yalnizca DOGRULAMA (acik) anahtari vardir. GitHub'daki licenses.json kayit defteridir: anahtar orada silinir/iptal edilirse gecersiz olur.

Durust sinirlar: gunluk/haftalik/yillik sure ilk etkinlestirmeden itibaren BU bilgisayarda sayilir (sunucu yok); sistem saati geri alinirsa
son gorulen zaman kaydi bunu yakalar. Cevrimdisiyken son basarili GitHub denetimi 7 gun gecerlidir.
"""
from __future__ import annotations

import base64
import json
import re
import time

from . import ed25519, secrets_store, settings

PUBLIC_KEY = bytes.fromhex("c099eedace20dbbec201cce9b388b90fdc764f9c2719f920fb3de0a91a8fe4cb")
PLANS = {1: ("gunluk", 1), 2: ("haftalik", 7), 3: ("yillik", 365), 4: ("sinirsiz", 0)}
PLAN_BY_NAME = {v[0]: k for k, v in PLANS.items()}
TIER = {"gunluk": "Misafir", "haftalik": "Pro", "yillik": "Pro", "sinirsiz": "Sınırsız"}
_cache = {"at": 0.0, "val": None}
OFFLINE_GRACE = 7 * 86400
PREFIX = "SARI"


def decode(key: str):
    """-> (plan_kodu, id_hex, activate_by_ts) veya None (imza gecersiz)."""
    raw = re.sub(r"[^A-Za-z2-7]", "", (key or "").upper())
    if raw.startswith(PREFIX):
        raw = raw[len(PREFIX):]
    try:
        b = base64.b32decode(raw + "=" * (-len(raw) % 8))
    except Exception:
        return None
    if len(b) != 12 + 64 or b[0] != 1:
        return None
    payload, sig = b[:12], b[12:]
    if not ed25519.verify(PUBLIC_KEY, payload, sig):
        return None
    plan = payload[1]
    if plan not in PLANS:
        return None
    return plan, payload[2:8].hex(), int.from_bytes(payload[8:12], "big")


def make_key(secret: bytes, plan: str, activate_days: int = 365) -> tuple[str, str]:
    """YALNIZ sahibin aracinda: (anahtar_metni, id)."""
    import os

    pid = os.urandom(6)
    by = int(time.time()) + activate_days * 86400 if activate_days else 0
    payload = bytes([1, PLAN_BY_NAME[plan]]) + pid + by.to_bytes(4, "big")
    raw = base64.b32encode(payload + ed25519.sign(secret, payload)).decode().rstrip("=")
    groups = [raw[i:i + 5] for i in range(0, len(raw), 5)]
    return PREFIX + "-" + "-".join(groups), pid.hex()


def _load_json(name: str, default):
    try:
        return json.loads(secrets_store.get(name) or "") or default
    except Exception:
        return default


def _now() -> float:
    """Saat geri alinmasina karsi: gorulen en buyuk zamani sakla."""
    t = time.time()
    seen = float(secrets_store.get("lisans_gorulen") or 0)
    if seen - t > 3600:
        return seen
    if t > seen:
        try:
            secrets_store.put("lisans_gorulen", str(int(t)))
        except Exception:
            pass
    return t


def registry(repo: str):
    """GitHub licenses.json: ('ok', {id: durum}, mode) | ('yok', None, {}) kayit defteri yok |
    ('cevrimdisi', None, {}). mode = {"serbest": bool, "whatsapp": str} (yonetici panelinden
    kontrol edilen "kullanim serbest modu"; alan yoksa/eski kayit defterinde guvenli varsayilan
    serbest=False doner)."""
    import requests

    if not repo:
        return "yok", None, {}
    for br in ("main", "master"):
        try:
            r = requests.get(f"https://raw.githubusercontent.com/{repo}/{br}/licenses.json", timeout=10, headers=_auth_headers())
        except Exception:
            return "cevrimdisi", None, {}
        if r.status_code == 200:
            try:
                j = r.json()
                keys = j.get("keys", [])
                mode = parse_mode(j.get("mode") or {})
                return "ok", {str(k.get("id")): str(k.get("status", "active")).lower() for k in keys}, mode
            except Exception:
                return "cevrimdisi", None, {}
        if r.status_code != 404:
            return "cevrimdisi", None, {}
    return "yok", None, {}


def parse_mode(m: dict, now: float | None = None) -> dict:
    """licenses.json "mode" alanini PC icin cozer. Yeni yapi (EROAI Yonetici):
    {"pc": {"serbest": bool, "until": ms}, "android": {...}, "whatsapp": str, "serbest": eski alan}.
    "pc" varsa PC icin o gecerlidir: serbest acik VE (until 0 ya da henuz gelmedi) ise anahtar istenmez;
    sure dolunca kendiliginden lisans istenir. "pc" yoksa eski "serbest" alani kullanilir."""
    now = time.time() if now is None else now
    wa = str(m.get("whatsapp") or "")
    pc = m.get("pc")
    if isinstance(pc, dict):
        until = int(pc.get("until") or 0)
        on = bool(pc.get("serbest")) and (until <= 0 or now * 1000 < until)
        out = {"serbest": on, "whatsapp": wa}
        if on and until > 0:
            out["until"] = until
        return out
    return {"serbest": bool(m.get("serbest")), "whatsapp": wa}


def _still_free(m: dict) -> dict:
    """Onbellekteki serbest mod suresi dolduysa (cevrimdisiyken bile) kapali say."""
    until = int(m.get("until") or 0)
    if m.get("serbest") and until > 0 and time.time() * 1000 >= until:
        return {"serbest": False, "whatsapp": m.get("whatsapp", "")}
    return m


def free_mode() -> dict:
    """Yonetici panelinden ("kullanim serbest modu") kontrol edilen GERCEK, uzaktan durum:
    {"serbest": bool, "whatsapp": str}. Sik cagirilabildigi icin (her izin kontrolunde) kisa
    sureli onbellekli; cevrimdisiyken son bilinen deger 7 gun gecerlidir, hic bilinmiyorsa
    GUVENLI varsayilan serbest=False (herkesten anahtar istenir) doner -- panelden ACIKCA
    acilmadan hicbir kullanici atlanmaz."""
    now = time.time()
    c = free_mode._cache
    if c["val"] is not None and now - c["at"] < 600:
        return _still_free(c["val"])
    repo = str(settings.get("update_repo") or "").strip()
    st, _keys, mode = registry(repo)
    if st == "ok":
        last = {"ts": now, "mode": mode}
        secrets_store.put("erisim_modu", json.dumps(last))
        c.update(at=now, val=mode)
        return mode
    last = _load_json("erisim_modu", None)
    if last and now - float(last.get("ts", 0)) < OFFLINE_GRACE:
        m = _still_free(last.get("mode") or {"serbest": False, "whatsapp": ""})
        c.update(at=now, val=m)
        return m
    m = {"serbest": False, "whatsapp": ""}
    c.update(at=now, val=m)
    return m


free_mode._cache = {"at": 0.0, "val": None}


def _auth_headers() -> dict:
    h = {"User-Agent": "SARI"}
    tok = secrets_store.get("github_token")
    if tok:
        h["Authorization"] = "Bearer " + tok
    return h


def status(check_online: bool = False) -> dict:
    s = _status(check_online)
    s["tier"] = TIER.get(s.get("plan", ""), "")
    _cache.update(at=time.time(), val=s)
    return s


def cached_status(max_age: float = 30.0) -> dict:
    if _cache["val"] is not None and time.time() - _cache["at"] < max_age:
        return _cache["val"]
    return status()


def _status(check_online: bool = False) -> dict:
    key = secrets_store.get("lisans_anahtar")
    if not key:
        return {"valid": False, "text": "Lisans yok. Ayarlar > Lisans ve güncelleme bölümünden seri anahtarı gir.", "plan": ""}
    d = decode(key)
    if not d:
        return {"valid": False, "text": "Seri anahtar geçersiz (imza doğrulanamadı).", "plan": ""}
    plan_code, kid, by = d
    name, days = PLANS[plan_code]
    now = _now()
    act = _load_json("lisans_etkin", {})
    if kid not in act:
        if by and now > by:
            return {"valid": False, "text": "Bu anahtarın etkinleştirme süresi geçmiş.", "plan": name, "id": kid}
        act[kid] = int(now)
        secrets_store.put("lisans_etkin", json.dumps(act))
    exp = act[kid] + days * 86400 if days else 0
    if exp and now > exp:
        return {"valid": False, "text": f"{name.capitalize()} lisansın süresi doldu.", "plan": name, "id": kid, "expires": exp}
    repo = str(settings.get("update_repo") or "").strip()
    last = _load_json("lisans_son", {})
    if check_online or time.time() - float(last.get("ts", 0)) > 6 * 3600:
        st, reg, _mode = registry(repo)
        if st == "ok":
            ok = reg.get(kid) == "active"
            last = {"ts": time.time(), "ok": ok}
            secrets_store.put("lisans_son", json.dumps(last))
            if not ok:
                return {"valid": False, "text": "Bu anahtar GitHub kayıt defterinde yok veya iptal edilmiş.", "plan": name, "id": kid}
        elif st == "yok":
            last = {"ts": time.time(), "ok": True}
            secrets_store.put("lisans_son", json.dumps(last))
        elif last and time.time() - float(last.get("ts", 0)) > OFFLINE_GRACE:
            return {"valid": False, "text": "Lisans 7 gündür doğrulanamadı; internete bağlanıp tekrar dene.", "plan": name, "id": kid}
    if last and last.get("ok") is False:
        return {"valid": False, "text": "Bu anahtar iptal edilmiş.", "plan": name, "id": kid}
    left = "sınırsız" if not exp else f"{max(0, int((exp - now) // 86400))} gün {int((exp - now) % 86400 // 3600)} saat kaldı"
    return {"valid": True, "text": f"{TIER.get(name, name)} lisansı ({name}): {left}.", "plan": name, "id": kid, "expires": exp}


def activate(key: str) -> tuple[bool, str]:
    if not decode(key):
        return False, "Seri anahtar geçersiz (imza doğrulanamadı). Anahtarı eksiksiz yapıştır."
    secrets_store.put("lisans_anahtar", key.strip())
    secrets_store.delete("lisans_son")
    s = status(check_online=True)
    if not s["valid"]:
        secrets_store.delete("lisans_anahtar")
    return s["valid"], s["text"]


def remove() -> str:
    for n in ("lisans_anahtar", "lisans_son"):
        secrets_store.delete(n)
    _cache.update(at=0.0, val=None)
    return "Lisans anahtarı bu bilgisayardan silindi."


def require() -> tuple[bool, str]:
    """Bilgisayar kontrolu gibi ana ozellikler icin: (izin, mesaj).
    Yonetici panelindeki "kullanim serbest modu" uzaktan HERKES icin GECERLIDIR: aciksa (True)
    hicbir kullanicidan anahtar istenmez, bu bilgisayardaki yerel license_enforced ayarindan
    BAGIMSIZ olarak gecerlidir (sahip kapatirsa yeniden herkesten anahtar istenmeye baslar)."""
    if free_mode().get("serbest"):
        return True, ""
    if not settings.get("license_enforced"):
        return True, ""
    s = cached_status()
    return (True, "") if s["valid"] else (False, "Lisans gerekli: " + s["text"])
