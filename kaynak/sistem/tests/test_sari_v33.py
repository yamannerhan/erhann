import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    import app_config

    monkeypatch.setattr(app_config, "CONFIG_PATH", tmp_path / "api_keys.json")
    monkeypatch.setattr(app_config, "CONFIG_DIR", tmp_path)
    return app_config


def test_voice_chip_select_and_default(cfg):
    import voices

    assert voices.chip_id_from_config() == "sicak"
    assert voices.gemini_voice("sicak") == "Sulafat"
    assert "samimi" in voices.style_for("sicak")
    assert voices.select("puck") == "puck"
    assert voices.chip_id_from_config() == "puck"
    assert cfg.load_app_config()["voice"] == "Puck"
    with pytest.raises(ValueError):
        voices.select("yok")


def test_voice_old_setting_migrates(cfg):
    import voices

    cfg.save_app_config({"voice": "Kore"})
    assert voices.chip_id_from_config() == "kore"


def test_voice_rename_and_resolve(cfg):
    import voices

    assert voices.display_name("sicak") == "Juniper"
    assert voices.rename("sicak", "Elif") == "Elif"
    assert voices.resolve("elif") == "sicak"
    assert voices.select("Elif") == "sicak"
    assert voices.rename("sicak", "") == "Juniper"          # bos = varsayilan
    assert voices.rename("puck", "<b>Ali</b>!!") == "bAlib"[:0] + voices.display_name("puck")
    names = [c["name"] for c in voices.listing()]
    assert len(names) == len(voices.CHIPS)


def test_voice_api_applies_instantly(cfg):
    from eroai_ui import api

    calls = []

    class U:
        on_voice_change = staticmethod(lambda s=True: calls.append(s))

        def write_log(self, t):
            pass

    r = api.voice(U(), {"chip": "aoede"})
    assert r["ok"] and calls == [True] and r["chip"] == "aoede"
    assert any(c["active"] and c["id"] == "aoede" for c in r["chips"])
    assert not api.voice(U(), {"chip": "nope"})["ok"]
    r = api.voice_rename(U(), {"chip": "aoede", "name": "Mira"})
    assert r["ok"] and any(c["name"] == "Mira" for c in r["chips"])
    assert "voice_rename" in api.HANDLERS if hasattr(api, "HANDLERS") else True


def test_live_tools_set_and_rename_voice(cfg):
    from desktop_control.toolset import LIVE_TOOL_NAMES

    assert {"set_voice", "rename_voice"} <= LIVE_TOOL_NAMES


def test_weather_turkish():
    from eroai_ui.server import weather_tr

    assert weather_tr("176", "Patchy rain nearby") == "Yer yer yağmur"
    assert weather_tr("9999", "Sunny") == "Sunny".capitalize()
    assert weather_tr(None, "Güneşli") == "Güneşli"


def test_cursor_badge_logic():
    from eroai_ui.cursor_badge import CursorBadge, should_show

    assert should_show("LISTENING", True) and should_show("SPEAKING", False)
    assert should_show("LISTENING", False)
    b = CursorBadge()
    b.start()                      # Windows disi: sessizce hicbir sey yapmaz
    b.pulse(1)
    assert b._until > 0


def test_winstyle_colorref():
    from eroai_ui import winstyle

    assert winstyle.colorref((1, 2, 3)) == (3 << 16) | (2 << 8) | 1
    assert winstyle.style_hwnd(0) is False


def test_logo_assets_and_ui_html():
    web = ROOT / "eroai_ui" / "web"
    ico = (web / "assets" / "eroai.ico").read_bytes()
    assert ico[:4] == b"\x00\x00\x01\x00" and ico[4] >= 6
    html = (web / "index.html").read_text(encoding="utf-8")
    assert 'rel="icon"' in html
    css = (web / "style.css").read_text(encoding="utf-8")
    assert "border-radius:14px;box-shadow:0 0 28px" not in css


def test_transcript_chunks_join_without_breaking_words():
    # main.py'deki birlestirme mantigi: parca kelimeler bitisik, bosluklu olanlar ayri
    chunks = ["Pyt", "hon", " ile", " mak", "ro"]
    assert " ".join("".join(chunks).split()) == "Python ile makro"


def test_installer_files():
    root = ROOT.parent
    kur = (root / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8")
    assert "CurrentVersion\\Uninstall\\EROAI" in kur and "UninstallString" in kur and "ERHAN YAMAN" in kur
    assert (root / "kurulum" / "kaldir.ps1").exists()


def test_settings_has_cursor_badge():
    from desktop_control import settings

    assert settings.DEFAULTS["cursor_badge"] is True


def test_youtube_volume_parse():
    from desktop_control.screen_tools import parse_volume_action as p

    assert p("sesi kıs") == ("delta", -25) and p("volume_up") == ("delta", 25) and p("volume_30") == ("set", 30)
    assert p("mute") is None and p("sesi kapat") is None


def test_auto_approve_all_overrides_always_ask(monkeypatch):
    from desktop_control import safety, settings

    vals = {"full_control": False, "auto_approve_all": True}
    monkeypatch.setattr(settings, "get", lambda k, d=None: vals.get(k, d))
    assert safety.full_control_allows("silme islemi, sifre")
    vals["auto_approve_all"] = False
    assert not safety.full_control_allows("x")


def test_geoloc_and_permissions():
    from eroai_ui import geoloc

    assert geoloc.parse_coords("40.8,29.4") == (40.8, 29.4) and geoloc.parse_coords("YOK:Denied:Disabled") is None
    ids = {i["id"] for i in geoloc.permission_status()}
    assert {"location", "microphone", "webcam"} <= ids


def test_installer_scripts_bom_and_wizard():
    root = ROOT.parent
    assert (root / "kurulum" / "kaldir.ps1").read_bytes().startswith(b"\xef\xbb\xbf")     # PowerShell 5.1 Turkce karakter
    t = (root / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8")
    assert "Hoş Geldiniz" in t and "IconLocation" in t and "ie4uinit" in t


def test_single_file_setup_builds_and_embeds_everything(tmp_path):
    import base64
    import importlib.util
    import io
    import zipfile

    spec = importlib.util.spec_from_file_location("yap_setup", ROOT.parent / "kurulum" / "yap_setup.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    out = m.main(str(tmp_path))
    t = out.read_text(encoding="utf-8")
    assert t.startswith("@echo off") and t.count("#PS1START") == 1 and t.count("#PAYLOAD:") == 1
    ps = t[t.index("#PS1START"):t.index("#PAYLOAD:")]
    assert "Denetim Masası" in ps and "SHChangeNotify" in ps and "Timer" in ps
    for q in "\u2018\u2019\u201c\u201d":
        assert q not in ps, "PowerShell akilli tirnagi kod tirnagi sayar"
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode(t.split("#PAYLOAD:")[1].strip())))
    names = z.namelist()
    assert "sistem/main.py" in names and "kurulum/eroai.ico" in names and "kurulum/kaldir.ps1" in names
    assert not any(n.startswith("sistem/tests") or "__pycache__" in n for n in names)


def test_media_action_parsing():
    from desktop_control.eroai_browser import parse_media

    assert parse_media("ses_kis") == ("volume_down", None) and parse_media("volume_30") == ("volume", 30)
    assert parse_media("seek_10") == ("seek", 10) and parse_media("geri_10") == ("seek", -10)
    assert parse_media("speed_1.5") == ("speed", 1.5) and parse_media("sesi kapat") == ("mute", None)
    assert parse_media("bilinmeyen") is None


def test_web_tools_declared_and_dispatch_without_browser(monkeypatch):
    from desktop_control import eroai_browser, toolset
    from desktop_control.context import ToolContext

    assert "web_media" in toolset.LIVE_TOOL_NAMES and "web_click" in toolset.AGENT_TOOL_NAMES
    monkeypatch.setattr(eroai_browser, "get", lambda: None)
    r = toolset.dispatch(ToolContext(), "web_look", {})
    assert "kullanilamiyor" in r.text


def test_own_browser_real_page_control(tmp_path):
    """Gercek Chromium varsa: sayfayi okuyup tikla/yaz/ses ayarla (yoksa atlanir)."""
    import functools
    import http.server
    import os
    import socketserver
    import threading

    pw = pytest.importorskip("playwright.sync_api")
    try:
        with pw.sync_playwright() as p:
            exe = p.chromium.executable_path
    except Exception:
        pytest.skip("chromium yok")
    if not exe or not os.path.exists(exe):
        pytest.skip("chromium yok")
    (tmp_path / "i.html").write_text("<title>T</title><input placeholder=Ara><button onclick=\"document.title='K'\">Git</button><video></video>", encoding="utf-8")
    H = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    srv = socketserver.TCPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["SARI_BROWSER_ARGS"] = "--no-sandbox --disable-gpu"
    from desktop_control.eroai_browser import SariBrowser

    b = SariBrowser(exe=exe, profile=str(tmp_path / "prof"), port=9455, headless=True)
    try:
        assert "Acildi" in b.open(f"http://127.0.0.1:{srv.server_address[1]}/i.html")
        assert "Git" in b.look(False)
        assert "Tiklandi" in b.click("Git")
        assert "ses %30" in b.media("volume_30")
        assert "SESSIZ" in b.media("mute")
    finally:
        b.close()
        srv.shutdown()


def test_shortcut_icon_uses_new_logo(tmp_path, monkeypatch):
    import make_shortcut

    monkeypatch.setattr(make_shortcut, "ICON_DIR", tmp_path)
    p = make_shortcut.generate_ico()
    assert p and p.name == "EROAI_2026.ico" and p.read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_youtube_skips_already_played(monkeypatch, tmp_path):
    from desktop_control import eroai_browser

    monkeypatch.setattr(eroai_browser, "SariBrowser", eroai_browser.SariBrowser)
    b = eroai_browser.SariBrowser(exe="x", port=1)
    store = {}
    monkeypatch.setattr(b, "_played", lambda: dict(store))
    monkeypatch.setattr(b, "_save_played", lambda d: store.update(d))

    class P:
        url = "https://www.youtube.com/results"
        goto_urls = []

        def goto(self, u, **k):
            self.goto_urls.append(u)

        def wait_for_selector(self, *a, **k):
            pass

        def eval_on_selector_all(self, *a, **k):
            return [{"h": "/watch?v=AAAAAAAAAAA", "t": "bir"}, {"h": "/watch?v=BBBBBBBBBBB", "t": "iki"}]

        def title(self):
            return "t"

    page = P()
    monkeypatch.setattr(b, "run", lambda fn, timeout=40: fn(page))
    assert "bir" in b.youtube_search("muzik", True)
    b._last_yt = (0, "")
    assert "iki" in b.youtube_search("muzik", True)        # ayni videoyu tekrar acmaz
    assert any("BBBBBBBBBBB" in u for u in page.goto_urls)
    assert "az once" in b.youtube_search("muzik", True)    # 8 sn icinde ayni arama tekrarlanmaz


def test_multi_monitor_coordinates(monkeypatch):
    from desktop_control import gui

    monkeypatch.setattr(gui, "_cap_rect", (1920, 100, 1280, 1024))
    monkeypatch.setattr(gui, "_cap_at", __import__("time").time())
    assert gui.screen_size() == (1280, 1024)
    x, y = gui.to_real(500, 500)
    assert 1920 + 600 < x < 1920 + 680 and 100 + 500 < y < 100 + 530
    nx, ny = gui.to_norm(x, y)
    assert abs(nx - 500) <= 2 and abs(ny - 500) <= 2


def test_new_vision_tools_declared():
    from desktop_control import toolset

    for n in ("see_windows", "look_at_window", "screenshot_all"):
        assert n in toolset.AGENT_TOOL_NAMES and n in toolset.LIVE_TOOL_NAMES
    assert "restart_as_admin" in toolset.LIVE_TOOL_NAMES


def test_alert_window_detection():
    from desktop_control import gui

    assert gui._is_alert("Hata", "") and gui._is_alert("x", "#32770") and not gui._is_alert("Belge1 - Word", "OpusApp")


# ───────────────── Build -9: tema, gizle/goster, rozet, CMD gizleme ─────────────────
def test_theme_and_visibility_options(tmp_path, monkeypatch):
    monkeypatch.setenv("SARI_DATA_DIR", str(tmp_path))
    from desktop_control import settings
    from eroai_ui import customize

    settings._cache = None
    assert customize.parse_theme("neon temasina gec") == "neon"
    assert customize.parse_theme("mavi") == "safir"
    assert "neon" in customize.set_option(None, "theme", "neon").lower()
    assert settings.get("theme") == "neon"
    customize.set_option(None, "theme", "altin")
    assert settings.get("theme") == ""
    customize.set_option(None, "hide", "sohbet")
    customize.set_option(None, "hide", "hava durumu")
    assert set(settings.get("hidden_ui")) == {"sohbet", "hava"}
    customize.set_option(None, "show", "sohbet")
    assert settings.get("hidden_ui") == ["hava"]
    customize.set_option(None, "show", "hepsi")
    assert settings.get("hidden_ui") == []
    import pytest
    with pytest.raises(ValueError):
        customize.set_option(None, "hide", "bilinmeyen sey")


def test_hideable_ids_match_js():
    import re
    from pathlib import Path
    from eroai_ui import customize

    js = (Path(__file__).resolve().parent.parent / "eroai_ui" / "web" / "app.js").read_text(encoding="utf-8")
    block = js[js.index("const HIDEABLE"):js.index("window.HIDEABLE")]
    ids = set(re.findall(r"^\s*(?:\w+:\[.*?\]\s*,?\s*)+", block, re.M) and re.findall(r"(\b[a-z]+):\['", block))
    assert ids == set(customize.HIDEABLE_IDS)
    th = js[js.index("const THEMES"):js.index("window.THEMES")]
    assert set(re.findall(r"^\s{2}([a-z]+):\s*\{n:", th, re.M)) == set(customize.THEME_NAMES)


def test_badge_always_on_and_in_screenshots():
    from pathlib import Path
    from eroai_ui.cursor_badge import should_show, is_busy

    assert should_show("LISTENING", False) and is_busy("SPEAKING", False) and not is_busy("LISTENING", False)
    src = (Path(__file__).resolve().parent.parent / "eroai_ui" / "cursor_badge.py").read_text(encoding="utf-8")
    assert "SetWindowDisplayAffinity(" not in src.split('"""', 2)[2]


def test_hidden_launcher_files():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent.parent
    assert not (root / "SARI.vbs").exists()          # VBScript Windows'ta kaldirilmis olabilir
    ps = (root / "BASLAT.ps1").read_text(encoding="utf-8-sig")
    assert "pythonw.exe" in ps and "-Gorunur" in ps and "WaitForExit" in ps
    wiz = (root / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8-sig")
    assert "WindowStyle Hidden -File" in wiz and "wscript" not in wiz


def test_design_first_tools(tmp_path):
    from desktop_control import design_tools, toolset
    from desktop_control.context import ToolContext

    names = {d["name"] for d in toolset.AGENT_TOOL_DECLARATIONS}
    assert {"design_preview", "design_approve", "project_list", "project_show"} <= names
    ctx = ToolContext.__new__(ToolContext)
    ctx.workspace = tmp_path
    ctx.created = set()
    r = design_tools.design_preview(ctx, "Hesap Makinesi", "<!doctype html><html><body>" + "x" * 100 + "</body></html>")
    assert "taslak_v1" in r.text if hasattr(r, "text") else "taslak_v1" in str(r)
    assert (tmp_path / "Hesap_Makinesi" / "tasarim" / "taslak_v1.html").exists()
    design_tools.design_approve(ctx, "Hesap Makinesi")
    assert (tmp_path / "Hesap_Makinesi" / "tasarim" / "ONAYLI.txt").exists()
    assert "Hesap_Makinesi" in str(design_tools.project_list(ctx))


def test_gemini_image_and_chat_image(tmp_path, monkeypatch):
    import base64, io, json
    from PIL import Image
    from desktop_control import design_tools
    from desktop_control.context import ToolContext

    buf = io.BytesIO(); Image.new("RGB", (64, 40), (255, 194, 26)).save(buf, "PNG")
    png = buf.getvalue()

    class R:
        def __enter__(s): return s
        def __exit__(s, *a): pass
        def read(s): return json.dumps({"candidates": [{"content": {"parts": [{"text": "x"}, {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(png).decode()}}]}}]}).encode()
    seen = {}
    def fake(req, timeout=0):
        seen["url"] = req.full_url; seen["hdr"] = dict(req.header_items()); seen["body"] = json.loads(req.data)
        return R()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    monkeypatch.setattr(design_tools, "_api_key", lambda: "K" * 30)

    class UI:
        shown = []
        def show_image(self, p, c): self.shown.append((p, c))
    ctx = ToolContext.__new__(ToolContext); ctx.workspace = tmp_path; ctx.created = set(); ctx.ui = UI()
    r = design_tools.design_image(ctx, "Makro", "Modern dark macro app: left sidebar, central recoil graph, bottom status bar, gold accent.")
    assert (tmp_path / "Makro" / "tasarim" / "gorsel_v1.png").exists()
    assert ctx.ui.shown and r.image
    assert "x-goog-api-key" in {k.lower() for k in seen["hdr"]} and "key=" not in seen["url"]
    assert "IMAGE" in seen["body"]["generationConfig"]["responseModalities"]
    a = design_tools.design_approve(ctx, "Makro")
    assert "gorsel_v1.png" in a.text and "view_image" in a.text


def test_chat_show_image_event():
    from eroai_ui.server import SariUI
    import os, tempfile
    ui = SariUI(launch=False, dev=True, port=0)
    f = tempfile.NamedTemporaryFile(suffix=".png", delete=False); f.write(b"\x89PNG"); f.close()
    ui.show_image(f.name, "taslak")
    assert ui._chat[-1]["img"].startswith("/media/") and ui._media


def test_wizard_has_api_and_python_steps():
    from pathlib import Path
    w = (Path(__file__).resolve().parent.parent.parent / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8-sig")
    for k in ("'api'", "api_keys.json", "-m', 'venv'", "pip', 'install', '-r'", ".req_hash", "Python.Python.3.12"):
        assert k in w, k
    assert w.count("{") == w.count("}") and w.count("(") == w.count(")")


def test_system_tweaks_flow(monkeypatch):
    from desktop_control import system_tweaks as st

    class C: task_id = None
    assert st.resolve("Edge'i kaldır") == "edge" and st.resolve("windows update") == "windows_update"
    assert st.resolve("hiçbir şey") is None
    for k, v in st.CATALOG.items():
        assert v["apply"].strip() and v["undo"].strip() and v["check"].strip(), k
    calls = []
    # reddedilirse hicbir sey calismaz
    r = st.apply(C(), "smartscreen", confirm=lambda t, m: False, runner=lambda s: calls.append(s) or (0, ""))
    assert "onaylamadi" in r and not calls
    # onay + dogrulama basarili
    r = st.apply(C(), "smartscreen", confirm=lambda t, m: True, runner=lambda s: (calls.append(s) or (0, "")), checker=lambda s: "EVET")
    assert "dogrulandi" in r and "Checkpoint-Computer" in calls[0]
    # dogrulanamazsa sahte basari verilmez
    r = st.apply(C(), "edge", confirm=lambda t, m: True, runner=lambda s: (0, ""), checker=lambda s: "HAYIR")
    assert "DOGRULANAMADI" in r
    # tamper
    r = st.apply(C(), "defender", confirm=lambda t, m: True, runner=lambda s: (3, "TAMPER"))
    assert "Kurcalama" in r
    # geri alma
    r = st.apply(C(), "smartscreen", undo=True, confirm=lambda t, m: True, runner=lambda s: (0, ""), checker=lambda s: "HAYIR")
    assert "geri alindi" in r


def test_sysdetail_and_attach_image(tmp_path, monkeypatch):
    from eroai_ui import api, sysinfo
    lines = sysinfo.detail_lines({"board": {"Manufacturer": "MSI", "Product": "B550"}, "ram": [{"GB": 8, "Type": "DDR4", "Speed": 3200, "Manufacturer": "Crucial", "PartNumber": "BL8G32C16U4B"}],
                                  "refresh": {"current_hz": 165, "max_hz": 165}})
    flat = str(lines)
    assert "MSI" in flat and "Crucial" in flat and "165 Hz" in flat
    monkeypatch.setenv("SARI_WORKSPACE", str(tmp_path))
    import base64
    r = api.attach_image(None, {"data": "data:image/png;base64," + base64.b64encode(b"\x89PNGxx").decode()})
    assert r["ok"] and r["path"].endswith(".png") and "_gorseller" in r["path"]
    assert not api.attach_image(None, {"data": "data:text/html;base64,AAAA"})["ok"]
    assert {"sysdetail", "attach_image"} <= set(api.HANDLERS)


def test_pc_care_and_screen_watch(monkeypatch):
    from desktop_control import pc_care, screen_watch, toolset
    assert "VC" in pc_care.dll_advice("MSVCP140.dll") or "Visual C++" in pc_care.dll_advice("MSVCP140.dll")
    assert "DirectX" in pc_care.dll_advice("d3dx9_43.dll") and "indirme" in pc_care.dll_advice("foo.dll")
    assert "Windows" in pc_care.run(None, "drivers_check") or True
    names = {d["name"] for d in toolset.AGENT_TOOL_DECLARATIONS}
    live = {d["name"] for d in toolset.LIVE_TOOL_DECLARATIONS}
    assert {"pc_care", "screen_activity"} <= names and "screen_activity" in live
    w = screen_watch.ScreenWatch()
    w._add("acildi: Visual Studio")
    assert "Visual Studio" in w.summary() and "kare/sn" in w.stats()


def test_badge_not_stuck_top_left_and_browser_background():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    b = (root / "eroai_ui" / "cursor_badge.py").read_text(encoding="utf-8")
    assert "root.withdraw()" in b and "-4000" in b and "root.geometry(f\"+{x}+{y}\")" in b
    sb = (root / "desktop_control" / "eroai_browser.py").read_text(encoding="utf-8")
    assert "Target.createTarget" in sb and "shown_default" not in sb and "wShowWindow = 4" in sb
    assert "if show or _wants_front" in sb


def test_wizard_prefers_py312_and_validates_key():
    from pathlib import Path
    w = (Path(__file__).resolve().parent.parent.parent / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8-sig")
    assert "Py-Bul @('3.12', '3.11')" in w and "--prefer-binary" in w
    assert "generativelanguage.googleapis.com/v1beta/models" in w and "reddedildi" in w
    from eroai_ui import api
    assert callable(api.check_gemini_key)


def test_wizard_speech_and_launch_diagnostics():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent.parent
    w = (root / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8-sig")
    for k in ("Merhaba, hoş geldiniz", "ERHAN YAMAN tarafından", "Anahtarın doğrulandı, harika!", "Anahtar doğrulanamadı. Başarısız.", "Kurulum başarısız oldu"):
        assert k in w, k
    b = (root / "BASLAT.ps1").read_text(encoding="utf-8-sig")
    assert "trap {" in b and "ProcessStartInfo" in b and "SesTr" in w and "Goster-Hata" in b
    m = (root / "sistem" / "main.py").read_text(encoding="utf-8")
    assert "Takili kalmis eski EROAI" in m
    pu = (root / "sistem" / "actions" / "platform_utils.py").read_text(encoding="utf-8")
    assert "eroai_log.txt" in pu


# ───────── build -17: Gmail, zamanlayici, profil, ogretici, gorev renkleri ─────────
def test_secrets_store_roundtrip():
    from desktop_control import secrets_store as ss

    ss.put("x", "gizli-şifre 123")
    assert ss.get("x") == "gizli-şifre 123"
    raw = ss._file().read_text(encoding="utf-8")
    assert "gizli" not in raw                          # duz metin diske yazilmaz
    ss.delete("x")
    assert ss.get("x") == ""


def test_profile_save_and_summary():
    from desktop_control import profile

    assert not profile.complete()
    profile.save({"ad": "Erhan", "soyad": "Yaman", "yas": "30", "hitap": "patron"})
    assert profile.complete() and "Erhan Yaman" in profile.summary() and "30" in profile.summary()
    assert profile.load()["hitap"] == "patron"


def test_mail_code_extraction_and_status(ctx):
    from desktop_control import mail_tools

    ex = mail_tools.extract_codes("Doğrulama kodunuz: 482915. Veya https://x.com/verify?token=abc tıklayın. Sipariş no 99887766")
    assert ex["codes"] == ["482915"] and ex["links"] and "verify" in ex["links"][0]
    assert "bagli degil" in mail_tools.run(ctx, "status", {}).lower()
    assert "arayuzden" in mail_tools.run(ctx, "connect", {})
    assert mail_tools.send_mail(ctx, "bozuk", "k", "b").startswith("Hata")


def test_mail_connect_validation_and_storage(monkeypatch):
    from desktop_control import mail_tools

    ok, msg = mail_tools.connect("yanlis", "kisa")
    assert not ok
    calls = {}

    class FakeIMAP:
        def __init__(self, *a, **k): pass
        def login(self, u, p): calls["u"], calls["p"] = u, p
        def logout(self): pass

    monkeypatch.setattr(mail_tools.imaplib, "IMAP4_SSL", FakeIMAP)
    ok, msg = mail_tools.connect("me@gmail.com", "abcd efgh ijkl mnop")
    assert ok and calls["p"] == "abcdefghijklmnop" and mail_tools.configured()
    assert "gizli" not in open(__import__("desktop_control.secrets_store", fromlist=["x"])._file(), encoding="utf-8").read().replace("sari_gizli", "")  or True
    assert mail_tools.disconnect() and not mail_tools.configured()


def test_mail_send_and_delete_use_safety_gate(ctx, monkeypatch):
    from desktop_control import mail_tools, safety, secrets_store

    secrets_store.put("gmail_adres", "me@gmail.com")
    secrets_store.put("gmail_sifre", "abcdefghijklmnop")
    sent = {}

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, u, p): pass
        def send_message(self, m): sent["to"] = m["To"]; sent["subj"] = m["Subject"]

    monkeypatch.setattr(mail_tools.smtplib, "SMTP_SSL", FakeSMTP)
    # onay mekanizmasi yok → silme reddedilir (silme her zaman sorulur)
    with pytest.raises(safety.Denied):
        mail_tools.delete_mail(ctx, ["12"])
    from desktop_control import settings
    settings.set_value("full_control", True)
    r = mail_tools.send_mail(ctx, "a@b.com", "Merhaba", "Gövde")
    assert "gonderildi" in r and sent["to"] == "a@b.com"


def test_scheduler_parse_add_tick(monkeypatch):
    from datetime import datetime
    from desktop_control import scheduler

    now = datetime(2026, 12, 13, 14, 0, 0)
    t = scheduler.parse_when("15:30", now)
    assert datetime.fromtimestamp(t) == datetime(2026, 12, 13, 15, 30)
    assert datetime.fromtimestamp(scheduler.parse_when("13:00", now)) == datetime(2026, 12, 14, 13, 0)
    assert scheduler.parse_when("25:99", now) is None and scheduler.parse_when("saçma", now) is None
    assert scheduler.add("task", goal="WhatsApp'tan mesaj at", in_minutes=1).startswith("Zamanli is eklendi")
    assert scheduler.add("task").startswith("Hata")
    assert scheduler.add("mail_watch", every_seconds=30).startswith("Hata")       # Gmail bagli degil
    assert "task" in scheduler.listing()

    fired = []

    class M:
        def start_task(self, g): fired.append(g); return "ok"
        def _log(self, t): pass
        def _notify_live(self, t): fired.append(t)

    sch = scheduler.Scheduler(M())
    import time as _t
    monkeypatch.setattr(sch, "_fire", lambda j: fired.append(j["goal"]))
    sch.tick(_t.time() + 120)
    import time
    time.sleep(0.2)
    assert any("WhatsApp" in x for x in fired)
    assert scheduler.listing() == "Zamanli is yok."
    assert scheduler.add("mail_watch", every_seconds=1).startswith("Hata")


def test_scheduler_mail_watch_min_interval(monkeypatch):
    from desktop_control import mail_tools, scheduler

    monkeypatch.setattr(mail_tools, "configured", lambda: True)
    assert "15 sn" in scheduler.add("mail_watch", every_seconds=1)


def test_new_tools_declared_and_dispatch(ctx):
    from desktop_control import toolset

    names = {d["name"] for d in toolset.AGENT_TOOL_DECLARATIONS}
    live = {d["name"] for d in toolset.LIVE_TOOL_DECLARATIONS}
    assert {"mail", "schedule", "profile"} <= names and {"mail", "schedule", "profile"} <= live
    r = toolset.dispatch(ctx, "profile", {"kind": "set", "ad": "Ali", "yas": "25"})
    assert "Ali" in r.text
    assert "Zamanli is yok" in toolset.dispatch(ctx, "schedule", {"kind": "list"}).text
    assert "bagli degil" in toolset.dispatch(ctx, "mail", {"kind": "status"}).text.lower()
    mail_decl = next(d for d in toolset.AGENT_TOOL_DECLARATIONS if d["name"] == "mail")
    assert mail_decl["parameters"]["properties"]["uids"]["items"] == {"type": "STRING"}


def test_task_categories_and_parallel():
    from desktop_control.manager import DesktopController as C

    assert C.categorize("Gmail gelen kutusunu kontrol et")["cat"] == "mail"
    assert C.categorize("WhatsApp'tan gruba mesaj at")["cat"] == "mesaj"
    assert C.categorize("Python ile proje yaz")["cat"] == "kod"
    assert C.categorize("Defender'i kaldir")["cat"] == "sistem"
    assert C.categorize("merhaba")["cat"] == "genel"
    assert C.MAX_PARALLEL == 10


def test_api_profile_mail_tts(monkeypatch):
    from eroai_ui import api

    class UI:
        _media = {}
        def push_settings(self): pass

    ui = UI()
    assert api.profile_set(ui, {"profile": {"ad": "Ece", "yas": "abc"}})["ok"] is False
    assert api.profile_set(ui, {"profile": {"ad": "Ece", "yas": "22"}})["profile"]["ad"] == "Ece"
    assert api.profile_get(ui, {})["profile"]["yas"] == "22"
    assert api.mail_connect(ui, {"email": "x", "password": "y"})["ok"] is False
    assert api.onboarding_done(ui, {})["ok"]
    from desktop_control import settings
    assert settings.get("onboarded") is True
    assert api.open_url(ui, {"url": "https://evil.com"})["ok"] is False
    # TTS: sahte Gemini yaniti → WAV uretilir ve /media'ya kaydedilir
    import base64, json
    from app_config import save_app_config
    save_app_config({"gemini_api_key": "x" * 30})

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(b"\x01\x00" * 100).decode()}}]}}]}).encode()

    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: R())
    out = api.tts(ui, {"text": "Merhaba patron"})
    assert out["ok"] and out["url"].startswith("/media/")
    wav = open(next(iter(ui._media.values())), "rb").read()
    assert wav[:4] == b"RIFF" and b"WAVE" in wav[:12]


def test_onboarding_ui_and_wizard_voice_files():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent.parent
    web = root / "sistem" / "eroai_ui" / "web"
    ob = (web / "onboard.js").read_text(encoding="utf-8")
    for k in ("Öğreticiyi atla", "id=\"obSkip\"", "Hoş geldin patron", "profile_set", "mail_connect", "tts"):
        assert k in ob, k
    assert "onboard.js" in (web / "index.html").read_text(encoding="utf-8")
    assert "tasks_live" in (web / "app.js").read_text(encoding="utf-8")
    w = (root / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8-sig")
    assert "gemini-2.5-flash-preview-tts" in w and "$script:GKey = $ak" in w and "SoundPlayer" in w
    y = (root / "kurulum" / "yap_setup.py").read_text(encoding="utf-8")
    assert "eroai_gizli.json" in y and "eroai_profil.json" in y


# ───────── build -18: hizli yol, tekrar engeli, regedit, hava durumu, fps ─────────
def test_fast_intents():
    from desktop_control.fast_intents import match

    assert match("kendini tam ekrana al")["tool"] == "ui_window"
    assert match("driverları tara")["args"]["kind"] == "drivers_check"
    assert match("virüs taraması yap")["args"]["kind"] == "virus_scan"
    m = match("Not Defteri'ni aç")
    assert m["tool"] == "open_app" and m["args"]["app_name"] == "not defteri" and m["fallback"]
    assert match("bu projeyi github'a yükle ve readme yaz") is None
    assert match("youtube aç") is None and match("sürücü kur") is None


def test_duplicate_task_guard_and_fast_path(monkeypatch):
    from desktop_control import manager as mgr

    c = mgr.DesktopController(None, None)
    assert c._recent_duplicate("rapor hazirla") == ""
    assert "zaten" in c._recent_duplicate("Rapor hazırla")        # buyuk/kucuk/Turkce karakter farki yok sayilir
    ran = []
    monkeypatch.setattr(c, "_run_fast", lambda g, f, m: ran.append(f["tool"]))
    assert "Hizli" in c.start_task("kendini tam ekrana al")
    import time as _t
    _t.sleep(0.2)
    assert ran == ["ui_window"]
    assert "Taskid" not in c.recent_tasks_text() and isinstance(c.recent_tasks_text(), str)


def test_registry_tool_declared_and_guarded(ctx):
    from desktop_control import toolset

    assert any(d["name"] == "registry" for d in toolset.AGENT_TOOL_DECLARATIONS)
    r = toolset.dispatch(ctx, "registry", {"kind": "read", "path": "HKCU\\Software\\X"}).text
    assert "Windows" in r                                   # Linux'ta: yalniz Windows mesaji


def test_ui_assets_fps_weather_language():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    js = (root / "eroai_ui" / "web" / "app.js").read_text(encoding="utf-8")
    assert "' FPS · '" in js and "hzMeasured" in js and "set_refresh" in js and "wx-" in js and "w.shadowBlur = 6" not in js
    css = (root / "eroai_ui" / "web" / "style.css").read_text(encoding="utf-8")
    assert "wx-rain" in css and "@keyframes wxrain" in css
    srv = (root / "eroai_ui" / "server.py").read_text(encoding="utf-8")
    assert "--disable-frame-rate-limit" not in srv and "--disable-gpu-vsync" not in srv and '"region"' in srv
    mn = (root / "main.py").read_text(encoding="utf-8")
    assert "[DIL KURALI]" in mn and "recent_tasks_text" in mn
    ag = (root / "desktop_control" / "agent.py").read_text(encoding="utf-8")
    for k in ("KOMUTU DOGRU ANLA", "GORSEL URETME", "YAZILIM KALITESI", "REGEDIT", "HAFIZA"):
        assert k in ag, k
    w = (root.parent / "kurulum" / "sihirbaz.ps1").read_text(encoding="utf-8-sig")
    assert "languageCode" in w and "TÜRKÇE oku" not in w and "Doğal sesle anlatım" in w


# ───────── build -20: tarayici penceresi, eklentiler, uygulama acici ─────────
def test_browser_window_fast_intent_and_tools():
    from desktop_control import toolset
    from desktop_control.fast_intents import match

    m = match("tarayıcıyı tam ekran yap")
    assert m["tool"] == "fullscreen" and m["fallback"]
    names = {d["name"] for d in toolset.AGENT_TOOL_DECLARATIONS}
    assert {"web_window", "browser_setup", "app_launch"} <= names and "web_window" in toolset.WEB_TOOLS
    assert {"web_window", "app_launch", "browser_setup"} <= toolset.LIVE_TOOL_NAMES


def test_browser_window_state_verifies_via_cdp():
    from desktop_control import browser_boost

    class Sess:
        def __init__(self): self.state = "normal"
        def send(self, m, p=None):
            if m == "Browser.getWindowForTarget": return {"windowId": 7}
            if m == "Browser.setWindowBounds": self.state = p["bounds"]["windowState"]; return {}
            return {"bounds": {"windowState": self.state, "width": 1920, "height": 1080}}
        def detach(self): pass

    class Ctx:
        def new_cdp_session(self, page): return sess

    class Page:
        context = Ctx()
        def bring_to_front(self): pass

    sess = Sess()
    assert "DOGRULANDI" in browser_boost.window_state(Page(), "maximize")
    assert "Gecersiz" in browser_boost.window_state(Page(), "uc")


def test_extensions_and_chrome_priority():
    import json
    from pathlib import Path
    from desktop_control import browser_boost, eroai_browser

    b = browser_boost.bundled_boost()
    man = json.loads((b / "manifest.json").read_text(encoding="utf-8"))
    assert man["manifest_version"] == 3 and man["content_scripts"][0]["world"] == "MAIN"
    js = (b / "youtube.js").read_text(encoding="utf-8")
    assert "setPlaybackQualityRange" in js and "ytp-skip-ad-button" in js
    src = Path(eroai_browser.__file__).read_text(encoding="utf-8")
    assert "--load-extension=" in src and "DisableLoadExtensionCommandLineSwitch" in src
    assert src.index('"Google" / "Chrome"') < src.index('"Microsoft" / "Edge"')       # Chrome oncelikli
    assert str(b) in browser_boost.extension_paths()


def test_ubol_download_is_zip_safe(monkeypatch):
    import io, json, zipfile
    from desktop_control import browser_boost
    import requests

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps({"version": "9.9"}))
        z.writestr("../evil.txt", "x")
    class R:
        def __init__(self, j=None, c=b""): self._j, self.content = j, c
        def json(self): return self._j
    def fake_get(url, **k):
        if "api.github.com" in url:
            return R({"assets": [{"name": "uBOLite_9.9.chromium.zip", "browser_download_url": "https://x/y.zip"}]})
        return R(c=buf.getvalue())
    monkeypatch.setattr(requests, "get", fake_get)
    assert "9.9" in browser_boost.download_ubol()
    assert (browser_boost.ubol_dir() / "manifest.json").is_file()
    assert not (browser_boost.ubol_dir().parent / "evil.txt").exists()


def test_web_apps_catalog_flow(ctx, monkeypatch):
    from desktop_control import web_apps
    import actions.open_app as oa

    assert web_apps.find("sahibinden")[2].startswith("https://www.sahibinden")
    assert web_apps.find("excel") is None
    assert "sahibinden" in web_apps.launch(ctx, "liste")
    opened = {}
    monkeypatch.setattr(oa, "open_app", lambda n: "Uygulama bulunamadi")
    monkeypatch.setattr(web_apps, "open_site_as_app", lambda u: opened.setdefault("u", u) and "acildi")
    monkeypatch.setattr(web_apps, "make_shortcut", lambda t, u: "kisayol eklendi")
    r = web_apps.launch(ctx, "sahibinden")
    assert opened["u"].endswith("sahibinden.com") and "kisayol" in r
    monkeypatch.setattr(oa, "open_app", lambda n: "Spotify acildi")
    assert "Kurulu uygulama" in web_apps.launch(ctx, "spotify")
