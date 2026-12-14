"""ChatGPT (OpenAI) baglantisi: "Sign in with ChatGPT" OAuth2+PKCE (plan kullanimi) + API anahtari yedegi.

KAYNAK/DOGRULAMA: Bu modul, OpenAI'nin resmi gelistirici dokumantasyonundaki
("developers.openai.com/cookbook/articles/sign-in-with-chatgpt" ve ilgili
uc nokta/parametre bilgileri) ACIK KAYNAK/YEREL UYGULAMALAR icin tanimladigi
akisa gore yazildi (2026-12). Ozet:
  - OAuth2 + PKCE (S256), client secret GEREKMEZ (public client).
  - Acik kaynak/yerel uygulamalar icin client_id="dynamic_agent_client" ile
    baslanir; OpenAI girisi tamamlayinca bir client_id dondurebilir, o zaman
    sonraki girislerde o kullanilir.
  - Plan kullanimi (ChatGPT Plus/Pro aboneligi) icin ek izin kapsamlari
    (scope) ve resource parametresi gerekir; SADECE Plus/Pro abonelerinde
    calisir (dogrulanmis), Go aboneliginin desteklendigi RESMI KAYNAKTA
    DOGRULANAMADI — baglanti sirasinda OpenAI'nin kendisi uygunlugu
    kontrol eder, SARI bunu TAHMIN ETMEZ.
  - Plan kullaniminda bazi ozellikler (temperature, max_output_tokens,
    file search, Code Interpreter) DESTEKLENMEZ; bu SARI'nin kisitlamasi
    DEGIL, OpenAI'nin kendi kisitlamasidir.

DURUSTLUK NOTU: Bu akis bu gelistirme ortaminda (sandbox) tarayici/gercek
bir OpenAI hesabi olmadigi icin UCTAN UCA CANLI TEST EDILEMEDI. Mantik
(PKCE uretimi, callback sunucusu, token saklama/yenileme, hata ayirt etme)
birim testleriyle dogrulandi; GERCEK girisin calisip calismadigi yalnizca
gercek bir Windows makinesinde, gercek bir ChatGPT hesabiyla denenince
kesinlesir. Bir hata olursa GERCEK hata metnini goster, sahte basari verme.

ONEMLI BULGU (kullanicinin GERCEK hesabiyla test edilince ortaya cikti): bu OAuth akisi
('dynamic_agent_client' ile baslayan 'Sign in with ChatGPT'), OpenAI'nin KENDI resmi
belgelerine gore ('learn.chatgpt.com/docs/auth') aslinda CODEX (kodlama araclari) icin
tasarlanmis bir baglanti — "genel API cagrilari icin Platform API anahtarlarini kullanmaya
devam edin" diyor. Bu yuzden bu token ile erisilebilen model kataloğu SINIRLI (sadece
kodlama modelleri) ve genel sohbet modeli denemesi 'model_not_in_accessible_catalog'
hatasi verir (kullanicinin gercek hesabinda boyle oldu, eski model adi 'gpt-6.1-sol' da
zaten GECERSIZDI). DEFAULT_MODEL burada 'gpt-6.2-sol' (OpenAI'nin 'gunluk kodlama' icin
onerdigi model, 2026-12 itibariyla); OpenAI'nin ROLLING/kalici bir alias'i (orn. 'latest')
YOK, surum numarali isimler zamanla GECERSIZ olabilir — boyle bir hata gelirse kod sahte
basari UYDURMAZ, OpenAI'nin GERCEK hata metnini oldugu gibi gosterir.

BUILD -64 DUZELTME (kullanicinin GERCEK hesabinda dogrulandi): 'gpt-6.2-sol' sabit adi da
GECERSIZ hale geldi ("...is not supported when using Codex with a ChatGPT account"). Artik
sabit bir model adina GUVENILMIYOR: plan/OAuth baglantisinda her istekten once GET /v1/models
ile hesaba GERCEKTEN acik olan modeller okunur ve oradan secilir (bkz. _pick_model).
DEFAULT_MODEL yalnizca bu liste de basarisiz olursa SON CARE olarak kalir.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets as _secrets
import threading
import time
import webbrowser
from urllib.parse import urlencode, urlparse, parse_qs

AUTH_BASE = "https://auth.openai.com"
AUTHORIZE_URL = AUTH_BASE + "/api/accounts/authorize"
TOKEN_URL = AUTH_BASE + "/api/accounts/oauth/token"
JWKS_URL = AUTH_BASE + "/.well-known/jwks.json"
API_BASE = "https://api.openai.com/v1"
DEFAULT_CLIENT_ID = "dynamic_agent_client"
PLAN_SCOPE = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
DEFAULT_MODEL = "gpt-6.2-sol"
DEFAULT_IMAGE_MODEL = "gpt-image-2"

_ERROR_HUMAN = {
    "subscription_sharing_usage_limit_exceeded": "ChatGPT planindaki haftalik SARI payi doldu (kota asildi); haftalik pay Ayarlar'dan ChatGPT tarafinda yonetilir.",
    "subscription_sharing_user_not_eligible": "Bu ChatGPT hesabi plan paylasimina uygun degil (Plus/Pro gerekebilir, Go icin dogrulanmadi).",
    "subscription_sharing_invalid_user": "ChatGPT oturumu gecersiz goruldu; yeniden baglanman gerekiyor.",
    "invalid_grant": "ChatGPT baglantisi kesilmis (hesaptan baska bir yerden cikis yapilmis olabilir); yeniden baglanman gerekiyor.",
}


class _CallbackHandler(http.server.BaseHTTPRequestHandler):
    """DUZELTME (kullanici bildirimi): tarayici bazen ASIL callback'ten ONCE/SONRA ikincil bir
    istek atar (orn. /favicon.ico) — eski kod BU istegi 'sonuc' sanip bos bir sozluk kaydediyor,
    connect() de 'kod alinamadi' diyerek basarisiz oluyordu; GERCEKTE kullanici girisi tamamlamis
    oluyordu ama SARI bunu GORMEDEN vazgeciyordu. Artik sadece /callback yoluna (redirect_uri) gelen
    ve en az bir sorgu parametresi (code/error/state) tasiyan istek GERCEK sonuc sayilir; digerleri
    (favicon vb.) sessizce 404 donup sunucuyu bir sonraki GERCEK istegi beklemeye birakir."""

    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        q = parse_qs(urlparse(self.path).query)
        if not path.startswith("/callback") or not q:
            self.send_response(404)
            self.end_headers()
            return
        self.server.result = {k: v[0] for k, v in q.items()}  # type: ignore[attr-defined]
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("<html><body><h3>SARI ChatGPT baglantisi tamamlandi. Bu sekmeyi kapatabilirsin.</h3></body></html>".encode("utf-8"))

    def log_message(self, *args):  # sessiz
        pass


def _pkce() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(os.urandom(40)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _host_id() -> str:
    """ext_agent_host_id icin OpenAI'nin resmi bicimine (developers.openai.com/siwc)
    uygun, kalici bir deger uretir: 'urn:uuid:<uuidv4>'. Onceki surumlerde 'sari_...'
    gibi bicim-disi bir deger uretiliyordu; bu, OpenAI'nin yetkilendirme ucundan
    'invalid_authorize_request' / param=ext_agent_host_id hatasina yol aciyordu.
    Eski (gecersiz bicimli) bir deger bulunursa otomatik olarak yenisiyle degistirilir."""
    from . import secrets_store

    hid = secrets_store.get("chatgpt_host_id")
    if hid and hid.startswith(("urn:uuid:", "urn:ietf:params:oauth:jwk-thumbprint:", "did:key:")):
        return hid
    import uuid

    hid = "urn:uuid:" + str(uuid.uuid4())
    secrets_store.put("chatgpt_host_id", hid)
    return hid


def _inspect_id_token(id_token: str, nonce: str) -> str:
    """Mumkunse ID token imzasini JWKS ile dogrular (best-effort). Donus: kullaniciya gosterilecek NOT metni."""
    if not id_token:
        return "(kimlik dogrulama belirteci alinamadi)"
    try:
        import jwt
    except Exception:
        return "(jwt kutuphanesi yok, dogrulama atlandi)"
    try:
        header = jwt.get_unverified_header(id_token)
        claims = jwt.decode(id_token, options={"verify_signature": False})
    except Exception:
        return "(kimlik belirteci okunamadi)"
    if nonce and claims.get("nonce") and claims.get("nonce") != nonce:
        return "(UYARI: nonce eslesmedi, baglanti supheli — tekrar dene)"
    try:
        import requests

        jwks = requests.get(JWKS_URL, timeout=10).json()
        key = None
        for k in jwks.get("keys", []):
            if k.get("kid") == header.get("kid"):
                key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(k))
                break
        if key is None:
            return "(imza anahtari bulunamadi, dogrulanamadi)"
        jwt.decode(id_token, key=key, algorithms=[header.get("alg", "RS256")],
                   issuer=AUTH_BASE, options={"verify_aud": False})
        return "(kimlik imzasi dogrulandi)"
    except Exception as e:  # noqa: BLE001
        return f"(imza dogrulanamadi: {type(e).__name__})"


def connect(timeout: float = 180.0) -> str:
    """Sign in with ChatGPT akisini baslatir: sistem tarayicisini acar, yerel bir
    127.0.0.1 geri cagrisi (callback) sunucusuyla yetkilendirme kodunu bekler."""
    import requests
    from . import secrets_store

    verifier, challenge = _pkce()
    state = _secrets.token_urlsafe(24)
    nonce = _secrets.token_urlsafe(24)
    host_id = _host_id()
    client_id = secrets_store.get("chatgpt_client_id") or DEFAULT_CLIENT_ID

    try:
        srv = http.server.HTTPServer(("127.0.0.1", 0), _CallbackHandler)
    except Exception as e:  # noqa: BLE001
        return f"Yerel baglanti sunucusu baslatilamadi: {type(e).__name__}: {e}"
    srv.result = None  # type: ignore[attr-defined]
    port = srv.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}/callback"

    def _serve_until_real_callback():
        """DUZELTME: tek bir handle_request() cagrisi, GERCEK callback'ten ONCE gelen ikincil
        bir istegi (orn. /favicon.ico) 'sonuc' sanip vazgecebiliyordu. Artik GERCEK bir sonuc
        (srv.result dolana kadar — _CallbackHandler artik yalnizca /callback + parametreli
        istekleri kabul ediyor) gelene veya sure dolana kadar istekleri kabul etmeye devam eder."""
        srv.timeout = 1.0
        deadline = time.time() + timeout
        while time.time() < deadline and getattr(srv, "result", None) is None:
            try:
                srv.handle_request()
            except Exception:
                break

    th = threading.Thread(target=_serve_until_real_callback, daemon=True, name="sari-chatgpt-oauth-callback")
    th.start()

    params = {
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
        "scope": PLAN_SCOPE, "state": state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256",
        "resource": API_BASE, "ext_agent_host_id": host_id,
    }
    if client_id == DEFAULT_CLIENT_ID:
        # agent_name_hint yalnizca ILK kayitta gonderilir (OpenAI resmi dokumantasyonu);
        # bir client_id zaten verilmisse (yeniden yetkilendirme) GONDERILMEZ.
        params["agent_name_hint"] = "SARI"
    url = AUTHORIZE_URL + "?" + urlencode(params)
    opened = False
    try:
        opened = webbrowser.open(url)
    except Exception:
        opened = False

    th.join(timeout)
    result = getattr(srv, "result", None)
    try:
        srv.server_close()
    except Exception:
        pass

    if result is None:
        hint = "" if opened else " Tarayici otomatik acilamadi, su adresi elle acabilirsin: " + url
        return "ChatGPT girisi zaman asimina ugradi (tarayicida giris tamamlanmadi)." + hint

    if result.get("error"):
        return f"ChatGPT baglantisi reddedildi: {result.get('error_description', result.get('error'))}"
    if result.get("state") != state:
        return "Guvenlik hatasi: durum (state) degeri eslesmedi, baglanti GUVENLIK GEREGI iptal edildi. Tekrar dene."
    code = result.get("code")
    if not code:
        return "Yetkilendirme kodu alinamadi; baglanti basarisiz."

    # DUZELTME (kullanici bildirimi: tarayicida 'baglanti tamamlandi' goruluyor ama Ayarlar'da
    # hala 'bagli degil' kaliyordu): 'dynamic_agent_client' SADECE ilk kayit icin giris noktasidir;
    # OpenAI resmi dokumantasyonuna gore ILK (yeni) kayitta callback'e GERCEK/kalici bir client_id
    # (orn. 'oaiapp_...') DONER ve token degisiminde BU kullanilmalidir — 'dynamic_agent_client' ile
    # token istemek BASARISIZ olur. Eski kod callback'teki bu client_id'yi hic okumuyordu, bu yuzden
    # ilk baglantida token degisimi SESSIZCE basarisiz oluyordu (kullaniciya sadece arka plandaki
    # 'SYS:' mesaji ile bildiriliyordu, Ayarlar sayfasi guncellenmemis gibi kaliyordu).
    issued_client_id = result.get("client_id")
    token_client_id = issued_client_id or client_id
    if client_id == DEFAULT_CLIENT_ID and not issued_client_id:
        return ("ChatGPT kaydi tamamlanamadi: OpenAI ilk kayit icin gereken kalici client_id'yi "
                "geri dondurmedi (kayit yarim kalmis olabilir). Tekrar 'ChatGPT Hesabini Bagla' dene.")

    try:
        tok = requests.post(TOKEN_URL, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
            "client_id": token_client_id, "code_verifier": verifier, "resource": API_BASE,
        }, timeout=20)
    except Exception as e:  # noqa: BLE001
        return f"Token alinamadi (ag hatasi): {type(e).__name__}: {e}"
    if tok.status_code != 200:
        return f"Token alinamadi (kod {tok.status_code}): {tok.text[:300]}"
    try:
        data = tok.json()
    except Exception:
        return "Token yaniti okunamadi (gecersiz JSON)."

    access = data.get("access_token", "")
    refresh = data.get("refresh_token", "")
    id_token = data.get("id_token", "")
    # Token yaniti kendi client_id'sini eko ederse ONA guven, etmezse callback'ten zaten
    # bildigimiz GERCEK (dynamic_agent_client OLMAYAN) client_id'yi kullan (yukarida bulundu).
    resp_client_id = data.get("client_id") or data.get("issued_client_id") or token_client_id
    try:
        expires_in = int(data.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600
    if not access:
        return "Token yanitinda access_token yok; baglanti basarisiz."

    note = _inspect_id_token(id_token, nonce)

    secrets_store.put("chatgpt_access_token", access)
    if refresh:
        secrets_store.put("chatgpt_refresh_token", refresh)
    if id_token:
        secrets_store.put("chatgpt_id_token", id_token)
    secrets_store.put("chatgpt_expiry", str(time.time() + expires_in))
    if resp_client_id and resp_client_id != DEFAULT_CLIENT_ID:
        secrets_store.put("chatgpt_client_id", str(resp_client_id))
    secrets_store.put("chatgpt_connected_at", str(time.time()))

    return f"ChatGPT hesabi baglandi {note}. Plan kullanimiyla calisacak; esitsizlik/kota hatasi gelirse ayrica bildirilir."


def disconnect() -> str:
    from . import secrets_store

    for k in ("chatgpt_access_token", "chatgpt_refresh_token", "chatgpt_id_token", "chatgpt_expiry", "chatgpt_connected_at"):
        secrets_store.delete(k)
    return "ChatGPT hesap baglantisi kesildi."


def set_api_key(key: str) -> str:
    from . import secrets_store

    key = (key or "").strip()
    if not key:
        return "Hata: anahtar bos."
    secrets_store.put("chatgpt_api_key", key)
    return "OpenAI API anahtari kaydedildi. Bu UCRETLI, dogrudan API kullanimidir (ChatGPT plan paylasimi DEGILDIR); kullanim OpenAI faturana yansir."


def clear_api_key() -> str:
    from . import secrets_store

    secrets_store.delete("chatgpt_api_key")
    return "API anahtari silindi."


def status() -> dict:
    from . import secrets_store

    connected = bool(secrets_store.get("chatgpt_access_token"))
    has_key = bool(secrets_store.get("chatgpt_api_key"))
    connected_at = secrets_store.get("chatgpt_connected_at")
    try:
        since = float(connected_at) if connected_at else 0.0
    except ValueError:
        since = 0.0
    return {
        "connected": connected,
        "has_api_key": has_key,
        "connected_since": since,
        "mode": "plan" if connected else ("api_key" if has_key else "none"),
    }


def _ensure_access_token() -> tuple[str, str, bool]:
    """Donus: (token, hata, is_plan_oauth). Token bossa hata doludur."""
    from . import secrets_store

    access = secrets_store.get("chatgpt_access_token")
    if access:
        try:
            exp = float(secrets_store.get("chatgpt_expiry") or 0)
        except ValueError:
            exp = 0
        if time.time() < exp - 30:
            return access, "", True
        refresh = secrets_store.get("chatgpt_refresh_token")
        if not refresh:
            return "", "Oturum suresi dolmus; yeniden baglanman gerekiyor.", True
        client_id = secrets_store.get("chatgpt_client_id") or DEFAULT_CLIENT_ID
        try:
            import requests

            r = requests.post(TOKEN_URL, data={"grant_type": "refresh_token", "refresh_token": refresh,
                                                 "client_id": client_id, "resource": API_BASE}, timeout=20)
        except Exception as e:  # noqa: BLE001
            return "", f"Token yenilenemedi (ag hatasi): {type(e).__name__}: {e}", True
        if r.status_code != 200:
            if "invalid_grant" in r.text.lower():
                secrets_store.delete("chatgpt_access_token")
                secrets_store.delete("chatgpt_refresh_token")
                return "", _ERROR_HUMAN["invalid_grant"], True
            return "", f"Token yenilenemedi (kod {r.status_code}): {r.text[:200]}", True
        try:
            data = r.json()
        except Exception:
            return "", "Token yenileme yaniti okunamadi.", True
        new_access = data.get("access_token", "")
        new_refresh = data.get("refresh_token") or refresh
        try:
            expires_in = int(data.get("expires_in") or 3600)
        except (TypeError, ValueError):
            expires_in = 3600
        if not new_access:
            return "", "Token yenileme yaniti gecersiz.", True
        secrets_store.put("chatgpt_access_token", new_access)
        secrets_store.put("chatgpt_refresh_token", new_refresh)
        secrets_store.put("chatgpt_expiry", str(time.time() + expires_in))
        return new_access, "", True

    key = secrets_store.get("chatgpt_api_key")
    if key:
        return key, "", False
    return "", "ChatGPT baglantisi yok (ne hesap bagli ne de API anahtari girilmis).", False


_MODEL_CACHE: dict[str, tuple[str, float]] = {}
_MODEL_CACHE_TTL = 600.0


def _list_accessible_models(token: str) -> tuple[list[str], str]:
    """GET /v1/models ile hesaba GERCEKTEN acik olan model kimliklerini doner (OpenAI'nin
    resmi SIWC dokumantasyonunun -- developers.openai.com/siwc/token-sharing-open-source/
    models-and-inference -- onerdigi yontem: 'visibility' alani 'list' olanlari al, slug'i
    kullan). Donus: (model_id listesi, hata_metni)."""
    import requests

    try:
        r = requests.get(f"{API_BASE}/models", headers={"Authorization": f"Bearer {token}"}, timeout=20)
    except Exception as e:  # noqa: BLE001
        return [], f"Model listesi alinamadi (ag hatasi): {type(e).__name__}: {e}"
    if r.status_code != 200:
        return [], f"Model listesi alinamadi (kod {r.status_code}): {r.text[:200]}"
    try:
        d = r.json()
    except Exception:
        return [], "Model listesi okunamadi (gecersiz JSON)."
    ids: list[str] = []
    for m in d.get("data", []) or []:
        if m.get("visibility", "list") != "list":
            continue
        mid = m.get("id") or m.get("slug")
        if mid:
            ids.append(str(mid))
    if not ids:
        return [], "Hesaba acik hicbir model bulunamadi (katalog bos dondu)."
    return ids, ""


def _pick_model(token: str) -> tuple[str, str]:
    """Build -64 DUZELTME (kullanicinin GERCEK hesabinda dogrulandi): plan paylasimi
    ('Sign in with ChatGPT') tokeni ile sabit kodlanmis bir model adi (eski DEFAULT_MODEL)
    kullanmak, bu token SADECE Codex'e acik belirli modellerle calistigi ve OpenAI surum
    numarali model adlarini SIK degistirdigi icin 'model_not_in_accessible_catalog' / "model
    is not supported when using Codex with a ChatGPT account" hatasina yol aciyordu (gercek
    hata: "The 'gpt-6.2-sol' model is not supported when using Codex with a ChatGPT account").
    OpenAI'nin resmi onerisi hesaba GERCEKTEN acik modelleri /v1/models'tan okuyup oradan
    secmek -- sabit bir isim UYDURULMAZ. Secilen model 10 dakika onbelleklenir (her istekte
    ayrica bir /v1/models cagrisi yapmamak icin); listeleme basarisiz olursa eski sabit
    DEFAULT_MODEL'e GERI DUSULUR (asil istekte zaten gercek hata gorulecektir, sessizce
    basarili gibi davranilmaz)."""
    cached = _MODEL_CACHE.get(token)
    if cached and time.time() - cached[1] < _MODEL_CACHE_TTL:
        return cached[0], ""
    ids, err = _list_accessible_models(token)
    if err:
        return DEFAULT_MODEL, err
    codex_ids = [m for m in ids if "codex" in m.lower()]
    chosen = codex_ids[0] if codex_ids else ids[0]
    _MODEL_CACHE[token] = (chosen, time.time())
    return chosen, ""


def _extract_text(d: dict) -> str:
    try:
        for item in d.get("output", []):
            for c in item.get("content", []) or []:
                if c.get("type") == "output_text":
                    return c.get("text", "")
    except Exception:
        pass
    return ""


def _humanize_error(raw: str) -> str:
    low = (raw or "").lower()
    for code, human in _ERROR_HUMAN.items():
        if code in low:
            return human
    return raw[:300]


def text_chat(text: str, model: str = DEFAULT_MODEL) -> str:
    token, err, is_plan = _ensure_access_token()
    if err:
        return f"ChatGPT'den cevap alinamadi: {err}"
    import requests

    if is_plan:
        picked, perr = _pick_model(token)
        if not perr:
            model = picked
        # perr doluysa (liste alinamadi) eski sabit 'model' ile devam edilir; asil istek
        # basarisiz olursa hatasi zaten asagida kullaniciya AYNEN iletilir.

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {"model": model, "input": text, "store": False}
    try:
        if is_plan:
            body["stream"] = True
            r = requests.post(f"{API_BASE}/responses", headers=headers, json=body, timeout=60, stream=True)
            if r.status_code != 200:
                return f"ChatGPT'den cevap alinamadi: {_humanize_error(r.text)}"
            out: list[str] = []
            failed = None
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                payload = line[len("data:"):].strip()
                if payload == "[DONE]":
                    break
                try:
                    ev = json.loads(payload)
                except Exception:
                    continue
                etype = ev.get("type", "")
                if etype == "response.output_text.delta":
                    out.append(ev.get("delta", ""))
                elif etype == "response.failed":
                    failed = ev
                elif etype == "response.completed":
                    break
            if failed:
                return f"ChatGPT'den cevap alinamadi: {_humanize_error(json.dumps(failed))}"
            return "".join(out).strip() or "(ChatGPT bos yanit dondurdu)"
        r = requests.post(f"{API_BASE}/responses", headers=headers, json=body, timeout=60)
        if r.status_code != 200:
            return f"ChatGPT API hatasi (kod {r.status_code}): {_humanize_error(r.text)}"
        try:
            d = r.json()
        except Exception:
            return "ChatGPT yaniti okunamadi (gecersiz JSON)."
        return _extract_text(d) or "(ChatGPT bos yanit dondurdu)"
    except Exception as e:  # noqa: BLE001
        return f"ChatGPT'ye baglanilamadi: {type(e).__name__}: {e}"


def make_image(prompt: str) -> tuple[bytes | None, str]:
    """Build -59: ChatGPT/OpenAI uzerinden gorsel uretir. Hesap baglantisi (plan/OAuth) varsa
    Responses API'nin resmi 'image_generation' aracini (OpenAI'nin kendi dokumantasyonundaki
    format), API anahtari ile baglanmissa daha basit /v1/images/generations ucunu kullanir.

    DURUSTLUK NOTU: OpenAI'nin SIWC (Sign in with ChatGPT / plan paylasimi) belgeleri, plan
    paylasimli erisimde goruntu uretiminin desteklenip desteklenmedigini ACIKCA yazmiyor (yalniz
    bazi ozelliklerin -- orn. Code Interpreter -- desteklenmedigini sayiyor). Bu fonksiyon GERCEK
    bir istek atar; OpenAI bu aracı reddederse (orn. 'desteklenmiyor' hatasi) GERCEK hata metni
    oldugu gibi dondurulur, sahte basari veya uydurma bir kisitlama ANLATILMAZ."""
    token, err, is_plan = _ensure_access_token()
    if err:
        return None, err
    import base64

    import requests

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    try:
        if is_plan:
            chat_model, perr = _pick_model(token)
            if perr:
                chat_model = DEFAULT_MODEL
            body = {"model": chat_model, "input": prompt,
                     "tools": [{"type": "image_generation", "model": DEFAULT_IMAGE_MODEL}]}
            r = requests.post(f"{API_BASE}/responses", headers=headers, json=body, timeout=90)
            if r.status_code != 200:
                return None, _humanize_error(r.text)
            try:
                d = r.json()
            except Exception:
                return None, "Yanit okunamadi (gecersiz JSON)."
            for item in d.get("output", []):
                if item.get("type") == "image_generation_call" and item.get("result"):
                    try:
                        return base64.b64decode(item["result"]), ""
                    except Exception as e:  # noqa: BLE001
                        return None, f"Gorsel verisi cozulemedi: {type(e).__name__}: {e}"
            return None, "Yanitta gorsel uretim sonucu bulunamadi (hesap bu araci desteklemiyor olabilir)."
        body = {"model": DEFAULT_IMAGE_MODEL, "prompt": prompt, "n": 1, "size": "1024x1024"}
        r = requests.post(f"{API_BASE}/images/generations", headers=headers, json=body, timeout=90)
        if r.status_code != 200:
            return None, _humanize_error(r.text)
        try:
            d = r.json()
        except Exception:
            return None, "Yanit okunamadi (gecersiz JSON)."
        data = d.get("data") or []
        if not data or not data[0].get("b64_json"):
            return None, "Yanitta gorsel verisi yok."
        try:
            return base64.b64decode(data[0]["b64_json"]), ""
        except Exception as e:  # noqa: BLE001
            return None, f"Gorsel verisi cozulemedi: {type(e).__name__}: {e}"
    except Exception as e:  # noqa: BLE001
        return None, f"ChatGPT'ye baglanilamadi: {type(e).__name__}: {e}"


def test() -> str:
    s = status()
    if not s["connected"] and not s["has_api_key"]:
        return "Baglanti testi basarisiz: ChatGPT bagli degil (ne hesap ne de API anahtari var)."
    reply = text_chat("Bu bir baglanti testidir. Sadece 'OK' yaz, baska bir sey ekleme.")
    if reply.startswith("ChatGPT'den cevap alinamadi") or reply.startswith("ChatGPT'ye baglanilamadi") or reply.startswith("ChatGPT API hatasi"):
        return reply
    return f"Baglanti calisiyor. Ornek yanit: {reply[:150]}"


def run(ctx, kind: str, a: dict) -> str:
    k = (kind or "").strip().lower()
    if k in ("bagla", "connect"):
        return connect()
    if k in ("baglantiyi_kes", "disconnect"):
        return disconnect()
    if k == "durum":
        s = status()
        if s["connected"]:
            return "ChatGPT hesabi bagli (plan kullanimi)."
        if s["has_api_key"]:
            return "ChatGPT API anahtari kayitli (ucretli API kullanimi); hesap baglantisi (OAuth) yok."
        return "ChatGPT baglantisi yok."
    if k == "test":
        return test()
    if k == "anahtar_kaydet":
        return set_api_key(str(a.get("key", "") or ""))
    if k == "anahtar_sil":
        return clear_api_key()
    return "Gecersiz tur. Kullanilabilir: bagla, baglantiyi_kes, durum, test, anahtar_kaydet (key), anahtar_sil."
