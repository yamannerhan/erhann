"""Telefon baglantisi: ayni Wi-Fi'deki telefondan EROAI'yi izle ve komut ver (yazili / telefonun klavye mikrofonu).

Guvenlik:
 * Varsayilan KAPALI; yalnizca Ayarlar'dan acilinca dinler.
 * Her bilgisayarin kendine ozgu adresi ve rastgele anahtari vardir (settings.remote_token); "Yenile" ile degisir.
 * Anahtar yoksa/yanlissa 403. Yeni bir telefon (IP) ilk baglandiginda bilgisayarda ONAY penceresi cikar.
 * Komutlar normal yoldan gider: tum guvenlik onaylari (silme, odeme...) yine bilgisayarda sorulur.
 * Yalniz yerel aga (LAN) dinler; internete acmak icin bir sey yapilmaz. Windows guvenlik duvari izin sorabilir.
"""
from __future__ import annotations

import hmac
import io
import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

_state: dict = {"srv": None, "port": 0, "approved": set(), "denied": {}}
_lock = threading.Lock()

PAGE = """<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EROAI Uzaktan</title><style>
:root{color-scheme:dark}body{margin:0;background:#0d0b07;color:#f4e9c8;font:15px system-ui,sans-serif;display:flex;flex-direction:column;height:100dvh}
header{padding:10px 14px;display:flex;justify-content:space-between;align-items:center;color:#ffc933;font-weight:700}
#scr{flex:1;min-height:0;display:flex;justify-content:center;align-items:center;background:#000}#scr img{max-width:100%;max-height:100%;object-fit:contain}
#log{max-height:22vh;overflow:auto;padding:6px 12px;font-size:13px;background:#14110a}#log div{margin:2px 0}.u{color:#ffc933}.e{color:#ff7a7a}
form{display:flex;gap:8px;padding:10px;background:#1a160c}input{flex:1;padding:12px;border-radius:12px;border:1px solid #4a3d16;background:#0d0b07;color:#fff;font-size:16px}
button{padding:12px 16px;border:0;border-radius:12px;background:#ffc933;color:#241b00;font-weight:700;font-size:15px}button.s{background:#c0392b;color:#fff}
</style></head><body><header><span>EROAI · uzaktan</span><button class="s" id="stop">⏹ Dur</button></header>
<div id="scr"><img id="im" alt="ekran"></div><div id="log"></div>
<form id="f"><input id="t" placeholder="Komut yaz veya klavyenin 🎤 tuşuyla söyle" autocomplete="off"><button>Gönder</button></form>
<script>
const K=new URLSearchParams(location.search).get('k')||'';
const q=p=>p+(p.includes('?')?'&':'?')+'k='+encodeURIComponent(K);
let busy=false;
async function shot(){if(busy||document.hidden)return;busy=true;try{const r=await fetch(q('/shot?t='+Date.now()));if(r.ok){const b=await r.blob();const u=URL.createObjectURL(b);const im=document.getElementById('im');const o=im.src;im.src=u;if(o.startsWith('blob:'))URL.revokeObjectURL(o)}}catch(e){}busy=false}
async function logs(){try{const r=await fetch(q('/state'));if(!r.ok)return;const j=await r.json();const l=document.getElementById('log');l.innerHTML=j.log.map(x=>'<div class="'+(x.who=='u'?'u':x.who=='err'?'e':'')+'">'+(x.who=='u'?'Sen: ':x.who=='s'?'EROAI: ':'')+x.text.replace(/[<>&]/g,c=>({'<':'&lt;','>':'&gt;','&':'&amp;'}[c]))+'</div>').join('');l.scrollTop=1e9}catch(e){}}
setInterval(shot,1000);setInterval(logs,2000);shot();logs();
document.getElementById('f').onsubmit=async e=>{e.preventDefault();const t=document.getElementById('t');const v=t.value.trim();if(!v)return;t.value='';await fetch(q('/cmd'),{method:'POST',body:JSON.stringify({text:v})});logs()};
document.getElementById('stop').onclick=()=>fetch(q('/stop'),{method:'POST'});
</script></body></html>"""


def lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def token() -> str:
    from desktop_control import settings

    t = str(settings.get("remote_token") or "")
    if len(t) < 16:
        t = secrets.token_urlsafe(18)
        settings.set_value("remote_token", t)
    return t


def regen_token() -> str:
    from desktop_control import settings

    settings.set_value("remote_token", secrets.token_urlsafe(18))
    with _lock:
        _state["approved"] = set()
    return token()


def token_ok(given: str) -> bool:
    return bool(given) and hmac.compare_digest(str(given), token())


def address() -> str:
    return f"http://{lan_ip()}:{_state['port']}/?k={token()}" if _state["srv"] else ""


def running() -> bool:
    return _state["srv"] is not None


def _make_handler(ui):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _auth(self) -> bool:
            q = parse_qs(urlparse(self.path).query)
            if not token_ok((q.get("k") or [""])[0]):
                self.send_error(403)
                return False
            ip = self.client_address[0]
            with _lock:
                if ip in _state["approved"]:
                    return True
                if time.time() - _state["denied"].get(ip, 0) < 60:
                    self.send_error(403)
                    return False
            try:
                from desktop_control import safety

                ok = safety.confirm("EROAI — Telefon bağlantısı", f"Bir telefon ({ip}) EROAI'ya bağlanmak istiyor. Ekranını görebilecek ve komut verebilecek.\n\nİzin veriyor musun?")
            except Exception:
                ok = False
            with _lock:
                if ok:
                    _state["approved"].add(ip)
                else:
                    _state["denied"][ip] = time.time()
            if not ok:
                self.send_error(403)
            return ok

        def _send(self, code, ctype, body: bytes):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if not self._auth():
                return
            if path == "/":
                return self._send(200, "text/html; charset=utf-8", PAGE.encode("utf-8"))
            if path == "/shot":
                return self._send(200, "image/jpeg", screenshot_jpeg())
            if path == "/state":
                log = list(getattr(ui, "_chat", []))[-12:]
                return self._send(200, "application/json", json.dumps({"log": [{"who": e.get("who"), "text": str(e.get("text", ""))[:300]} for e in log]}).encode("utf-8"))
            self.send_error(404)

        def do_POST(self):
            path = urlparse(self.path).path
            if not self._auth():
                return
            n = int(self.headers.get("Content-Length") or 0)
            try:
                d = json.loads(self.rfile.read(min(n, 8000)).decode("utf-8") or "{}")
            except Exception:
                d = {}
            from . import api

            if path == "/cmd":
                r = api.text(ui, {"text": str(d.get("text", ""))[:500]}) if hasattr(api, "text") else {"ok": False}
                return self._send(200, "application/json", json.dumps({"ok": bool(r.get("ok"))}).encode())
            if path == "/stop":
                api.stop(ui, {})
                return self._send(200, "application/json", b'{"ok":true}')
            self.send_error(404)
    return H


def screenshot_jpeg(width: int = 960, quality: int = 55) -> bytes:
    import mss
    from PIL import Image

    with mss.mss() as sct:
        m = sct.monitors[1]
        raw = sct.grab(m)
        im = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    if im.width > width:
        im = im.resize((width, int(im.height * width / im.width)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def start(ui) -> str:
    if _state["srv"]:
        return address()
    from desktop_control import settings

    port = int(settings.get("remote_port") or 0) or 8765
    srv = None
    for p in (port, port + 1, port + 2, 0):
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", p), _make_handler(ui))
            break
        except OSError:
            continue
    if srv is None:
        raise OSError("Telefon bağlantısı için boş port bulunamadı.")
    _state.update(srv=srv, port=srv.server_address[1])
    threading.Thread(target=srv.serve_forever, daemon=True, name="sari-remote").start()
    return address()


def stop() -> None:
    srv = _state.get("srv")
    if srv:
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:
            pass
    _state.update(srv=None, port=0)
    with _lock:
        _state["approved"] = set()
