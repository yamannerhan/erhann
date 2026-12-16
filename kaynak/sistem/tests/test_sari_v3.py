"""SARI v3.0 PRO: Tam Kontrol, temizlik, YouTube URL, uygulama ogrenme, web arayuzu ve API."""
import http.client
import json
import re
import sys
from pathlib import Path

import pytest

from desktop_control import power_tools, safety, settings, store, toolset
from desktop_control.context import ToolContext

WEB = Path(__file__).resolve().parent.parent / "eroai_ui" / "web"


# ── Tam Kontrol ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("reason,allowed", [
    ("program kurma/kaldirma", True),
    ("kayit defteri degisikligi", True),
    ("sistem temizligi (beyaz liste)", True),
    ("islem sonlandirma", True),
    ("dosya/klasor silme", False),
    ("silme", False),
    ("guvenlik ayarini degistirebilir", False),
    ("sifre/odeme/dogrulama alani", False),
    ("bilgisayari kapatma/yeniden baslatma", False),
    ("yonetici yetkisi (UAC)", False),
    ("mevcut dosyanin uzerine yazma/degistirme", False),
    ("calistirilabilir dosya indirme", False),
    ("kod internete yuklenecek ve herkese acik olacak", False),
    ("program/betik calistirma", False),
])
def test_full_control_allowlist(reason, allowed):
    settings.set_value("full_control", True)
    assert safety.full_control_allows(reason) is allowed


def test_full_control_off_asks_everything():
    settings.set_value("full_control", False)
    assert safety.full_control_allows("program kurma/kaldirma") is False
    with pytest.raises(safety.Denied):          # onay mekanizmasi yok → reddedilir
        safety.gate(1, "x", {}, safety.Risk(safety.CONFIRM, "program kurma/kaldirma"), "d")


def test_full_control_gate_auto_approves_and_logs():
    settings.set_value("full_control", True)
    assert safety.gate(1, "registry_set", {}, safety.Risk(safety.CONFIRM, "kayit defteri degisikligi"), "d") is True
    assert any("OTOMATIK ONAY" in (r["result"] or "") for r in store.recent_audit(5))
    with pytest.raises(safety.Denied):
        safety.gate(1, "delete_path", {}, safety.Risk(safety.CONFIRM, "silme"), "d")
    with pytest.raises(safety.Denied):          # BLOCKED hicbir modda gecmez
        safety.gate(1, "x", {}, safety.Risk(safety.BLOCKED, "disk bicimlendirme"), "d")


# ── Klavye / fare ayari ─────────────────────────────────────────────────────
def test_mouse_keyboard_switches_block_tools(ctx):
    settings.set_value("mouse", False)
    assert "KAPALI" in toolset.dispatch(ctx, "click", {"x": 500, "y": 500}).text
    settings.set_value("keyboard", False)
    assert "KAPALI" in toolset.dispatch(ctx, "type_text", {"text": "a"}).text
    assert "KAPALI" in toolset.dispatch(ctx, "press_keys", {"keys": "enter"}).text


# ── Temizlik ───────────────────────────────────────────────────────────────
def test_cleanup_scan_does_not_delete_then_apply_deletes(ctx, tmp_path, monkeypatch):
    t = tmp_path / "tmpdir"
    (t / "sub").mkdir(parents=True)
    f1, f2 = t / "a.tmp", t / "sub" / "b.log"
    f1.write_bytes(b"x" * 2048)
    f2.write_bytes(b"y" * 1024)
    keep = tmp_path / "belge.docx"
    keep.write_text("onemli")
    monkeypatch.setattr(power_tools, "cleanup_targets", lambda: {"temp": [t]})
    monkeypatch.setattr(power_tools, "_recycle_bin_size", lambda: 0)
    rep = power_tools.system_cleanup(ctx, "temp", apply=False)
    assert "hicbir sey silinmedi" in rep and f1.exists() and f2.exists()
    settings.set_value("full_control", True)
    out = power_tools.system_cleanup(ctx, "temp", apply=True)
    assert "TEMIZLIK TAMAM" in out and not f1.exists() and not f2.exists()
    assert t.exists() and keep.exists()          # kok klasor ve baska dosyalar yerinde


def test_cleanup_requires_consent_when_full_control_off(ctx, tmp_path, monkeypatch):
    t = tmp_path / "tmpdir"
    t.mkdir()
    (t / "a.tmp").write_text("x")
    monkeypatch.setattr(power_tools, "cleanup_targets", lambda: {"temp": [t]})
    monkeypatch.setattr(power_tools, "_recycle_bin_size", lambda: 0)
    settings.set_value("full_control", False)
    with pytest.raises(safety.Denied):
        power_tools.system_cleanup(ctx, "temp", apply=True)
    assert (t / "a.tmp").exists()


def test_cleanup_unknown_category(ctx):
    assert "Bilinmeyen kategori" in power_tools.system_cleanup(ctx, "windows_klasoru", apply=True)


def test_cleanup_targets_are_allowlisted_only():
    names = set(power_tools.cleanup_targets())
    assert {"temp", "prefetch", "tarayici"} <= names
    flat = " ".join(str(p).lower() for v in power_tools.cleanup_targets().values() for p in v)
    assert "system32" not in flat and "documents" not in flat and "desktop" not in flat


# ── YouTube / Chrome ───────────────────────────────────────────────────────
def test_youtube_url_is_direct_and_encoded():
    u = power_tools.youtube_results_url("lofi hip hop çalışma müziği")
    assert u.startswith("https://www.youtube.com/results?search_query=")
    assert " " not in u and "%C3%A7" in u


def test_youtube_search_does_not_click(ctx, monkeypatch):
    seen = {}
    def fake(c, url, new_window=True):
        seen["u"] = url
        return "Chrome'da acildi: " + url

    monkeypatch.setattr(power_tools, "chrome_open_url", fake)
    res = power_tools.youtube_search(ctx, "tarkan")
    assert seen["u"].endswith("search_query=tarkan") and "YouTube" in res


def test_agent_prompt_forbids_clicking_search_button():
    from desktop_control.agent import SYSTEM_PROMPT

    assert "youtube_search" in SYSTEM_PROMPT and "ASLA arama kutusuna" in SYSTEM_PROMPT
    assert "CMD" in SYSTEM_PROMPT and "ARAYUZLU" in SYSTEM_PROMPT


# ── Gelistirici araclari ───────────────────────────────────────────────────
def test_dev_tool_aliases_and_official_ids():
    assert power_tools._canon("Visual Studio") == "visualstudio"
    assert power_tools._canon("VS Code") == "vscode"
    assert all(re.match(r"^[A-Za-z0-9.+\-]+$", wid) for wid, _ in power_tools.DEV_TOOLS.values())
    assert power_tools.DEV_TOOLS["visualstudio"][0].startswith("Microsoft.VisualStudio")


def test_install_unknown_tool(ctx):
    assert "Bilinmeyen" in power_tools.install_dev_tool(ctx, "hack-tool")


# ── Uygulama ogrenme / senaryolar ──────────────────────────────────────────
def test_app_learning_counts_and_orders():
    store.learn_app("Chrome", "C:\\a\\chrome.exe")
    store.learn_app("Chrome")
    store.learn_app("Spotify")
    apps = store.list_apps()
    assert apps[0]["name"] == "Chrome" and apps[0]["opens"] == 2 and apps[0]["path"].endswith("chrome.exe")
    assert store.forget_app("Spotify") == 1


def test_scenarios_roundtrip():
    store.add_scenario("Sabah", "Chrome ac")
    store.add_scenario("Sabah", "Chrome ve Spotify ac")        # ayni ad guncellenir
    sc = store.list_scenarios()
    assert len(sc) == 1 and "Spotify" in sc[0]["goal"]
    store.mark_scenario_run(sc[0]["id"])
    assert store.list_scenarios()[0]["runs"] == 1
    store.delete_scenario(sc[0]["id"])
    assert store.list_scenarios() == []


# ── Gizli mod yardimcilari ─────────────────────────────────────────────────
def test_hide_functions_safe_off_windows():
    if sys.platform != "win32":
        assert power_tools.hide_windows() == 0 and power_tools.show_windows() == 0
        assert power_tools.foreground_is_elevated_blocking() is False


# ── Web arayuzu: statik denetim ────────────────────────────────────────────
def _web_text():
    return "\n".join((WEB / f).read_text(encoding="utf-8") for f in ("index.html", "app.js", "pages.js", "style.css", "icons.js"))


def test_ui_has_no_emoji_no_alp_no_jarvis():
    t = _web_text()
    assert not re.search("[\U0001F300-\U0001FAFF\u2600-\u27BF]", t.replace("✓", "")), "emoji kullanilmamali"
    assert "JARVIS" not in t and "Alp Ünlü" not in t and "alppunlu" not in t.lower()


def test_ui_matches_reference_labels():
    t = _web_text()
    for s in ["EROAI", "v3.0 PRO", "Kişisel Yapay Zekâ Asistanı", "Tasarım: ", "ERHAN YAMAN", "Yönetici (Trusted)",
              "Ana Ekran", "Bilgisayar Kontrolü", "Otomasyon", "Uygulamalar", "Dosya Yönetimi", "Ayarlar",
              "Kontrol Merkezi", "Sohbet / Yapay Zekâ", "Sesli Asistan", "Sistem İzleme", "Program Yönetimi",
              "Otomasyon Senaryoları", "İnternet &amp; Ağ", "Güvenlik", "Eklentiler / Modüller", "Hakkında",
              "SİSTEM DURUMU", "DİSK (C:)", "AĞ (internet)", "Program Aç", "Oyun Başlat", "Dosya Bul", "Ekran Kaydı",
              "Komut Çalıştır", "Komut Geçmişi", "Görevler", "Bir komut yazın veya konuşun...", "Sistem Hazır",
              "Tam Kontrol", "Sesli Mod", "Gemini API", "Dinliyorum...", "FPS", "Ping", "Çevrimiçi"]:
        assert s in t, s


def test_every_nav_target_has_a_view():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    pages = (WEB / "pages.js").read_text(encoding="utf-8")
    targets = set(re.findall(r'data-nav="(\w+)"', html))
    defs = re.search(r"const defs = \{([^}]*)\}", pages).group(1)
    have = {x.strip() for x in defs.split(",")} | {"home", "chat"}
    assert targets <= have, targets - have
    assert len(re.findall(r"class=\"tn\"", html)) == 6 and len(re.findall(r"<li data-nav", html)) == 11
    for q in ("open", "game", "find", "rec", "auto", "cmd"):
        assert f'data-q="{q}"' in html and f"{q}(" in (WEB / "app.js").read_text(encoding="utf-8")


def test_every_icon_used_exists():
    t = "\n".join((WEB / f).read_text(encoding="utf-8") for f in ("index.html", "app.js", "pages.js"))
    used = set(re.findall(r'data-i="([\w]+)"', t)) | set(re.findall(r"icon\('([\w]+)'", t)) | set(re.findall(r"icon\(ic\)", t) and [])
    have = set(re.findall(r"^\s{2}(\w+):'", (WEB / "icons.js").read_text(encoding="utf-8"), re.M))
    assert used <= have, used - have


def test_js_node_syntax():
    import shutil, subprocess
    if not shutil.which("node"):
        pytest.skip("node yok")
    for f in ("app.js", "pages.js", "icons.js"):
        r = subprocess.run(["node", "--check", str(WEB / f)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


# ── Web arayuzu: sunucu ve guvenlik ────────────────────────────────────────
@pytest.fixture
def ui():
    from eroai_ui.server import SariUI

    u = SariUI(launch=False, dev=False)
    u.api_key_ready = True
    yield u
    u._quit.set()
    u._srv.shutdown()


def _req(u, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", u.port, timeout=5)
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers or {})
    r = c.getresponse()
    data = r.read()
    return r.status, data, r.getheader("Set-Cookie")


def test_server_requires_token_and_host(ui):
    assert _req(ui, "GET", "/")[0] == 403                                    # belirteç yok
    st, body, cookie = _req(ui, "GET", f"/?k={ui.token}")
    assert st == 200 and b"v3.0 PRO" in body and b"<title>EROAI</title>" in body and "eroai_k=" in cookie and "HttpOnly" in cookie
    ck = {"Cookie": f"eroai_k={ui.token}"}
    assert _req(ui, "POST", "/api/about", {}, {})[0] == 403                  # cerezsiz API
    assert _req(ui, "POST", "/api/about", {}, ck)[0] == 200
    assert _req(ui, "POST", "/api/about", {}, {**ck, "Origin": "http://evil.example"})[0] == 403
    assert _req(ui, "POST", "/api/about", {}, {**ck, "Host": "evil.example"})[0] == 403   # DNS rebinding
    assert _req(ui, "GET", "/../main.py")[0] in (403, 404)
    assert _req(ui, "GET", "/%2e%2e/main.py", None, {"Host": f"127.0.0.1:{ui.port}"})[0] in (403, 404)


def test_server_api_flow(ui):
    ck = {"Cookie": f"eroai_k={ui.token}"}
    call = lambda n, d=None: json.loads(_req(ui, "POST", f"/api/{n}", d or {}, ck)[1])
    assert call("nonexistent")["ok"] is False
    assert call("scenarios", {"action": "add", "name": "T", "goal": "G"})["ok"]
    assert call("scenarios", {"action": "list"})["items"][0]["name"] == "T"
    assert call("cmd", {"command": "format c: /q"})["ok"] is False           # engel
    assert "engellendi" in call("cmd", {"command": "diskpart"})["error"]
    r = call("cmd", {"command": "Remove-Item x.txt"})
    assert r.get("needs_confirm") is True                                    # onaysiz calismaz
    assert call("setting", {"key": "full_control", "value": False})["settings"]["full_control"] is False
    assert call("setting", {"key": "bogus", "value": 1})["ok"] is False
    assert call("apikey", {"key": "kisa"})["ok"] is False
    assert call("text", {"text": ""})["ok"] is False
    got = []
    ui.on_text_command = got.append
    assert call("text", {"text": "merhaba"})["ok"]
    import time
    time.sleep(0.3)
    assert got == ["merhaba"]
    assert call("procs_kill", {"pid": 0})["ok"] is False
    import os
    assert call("procs_kill", {"pid": os.getpid()})["ok"] is False           # kendini oldurmez


def test_files_api_and_find(ui, tmp_path):
    ck = {"Cookie": f"eroai_k={ui.token}"}
    d = tmp_path / "klasor"
    d.mkdir()
    (d / "rapor.txt").write_text("x")
    (d / "calis.exe").write_bytes(b"MZ")
    r = json.loads(_req(ui, "POST", "/api/files_list", {"path": str(d)}, ck)[1])
    assert r["ok"] and {i["name"] for i in r["items"]} == {"rapor.txt", "calis.exe"}
    r = json.loads(_req(ui, "POST", "/api/files_open", {"path": str(d / "calis.exe")}, ck)[1])
    assert r.get("needs_confirm") is True                                    # exe onaysiz acilmaz


def test_write_log_parsing_and_history(ui):
    ui.write_log("Siz: merhaba")
    ui.write_log("EROAI: selam")
    ui.write_log("ERR: patladi")
    ui.write_log("SYS: bilgi")
    assert [m["who"] for m in ui._chat] == ["u", "s", "err", "sys"]
    assert ui._chat[0]["text"] == "merhaba"
    assert json.loads(ui._hello().split("data: ", 1)[1])["d"]["chat"][1]["text"] == "selam"


def test_confirm_roundtrip(ui):
    import threading
    q = ui.bus.add()
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("v", ui.ask_confirm("t", "m", 5)))
    t.start()
    msg = json.loads(q.get(timeout=3))
    assert msg["t"] == "confirm"
    ui._resolve(msg["d"]["id"], True)
    t.join(3)
    assert out["v"] is True
    ui.bus.remove(q)


def test_confirm_without_client_is_denied(ui):
    assert ui.ask_confirm("t", "m", 1) is False          # baglanti yoksa REDDET


def test_ui_shim_matches_tk_surface(ui):
    for n in ("set_state", "write_log", "set_webcam_active", "update_webcam_preview", "focus_panel", "mark_user_activity",
              "play_success_sfx", "wait_for_api_key", "write_debug"):
        assert callable(getattr(ui, n))
    for n in ("mainloop", "after", "iconify", "deiconify", "lift", "attributes", "withdraw"):
        assert callable(getattr(ui.root, n))
    for n in ("on_text_command", "on_pause_toggle", "on_effects_state_change", "on_webcam_toggle", "on_stop_command", "muted", "paused"):
        assert hasattr(ui, n)
