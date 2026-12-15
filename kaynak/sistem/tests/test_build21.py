from desktop_control import download_tools as d, window_tools as w, fast_intents


def test_classify():
    assert d.classify("https://example.com/a.zip") == "direct"
    assert d.classify("https://drive.google.com/file/d/" + "a" * 28 + "/view") == "gdrive"
    assert d.classify("https://mega.nz/file/x#y") == "browser"
    assert d.classify("ftp://x") == "blocked"


def test_crack_refused():
    assert d.looks_pirated("photoshop crack keygen")
    assert "indirmem" in d.download(None, "https://x.com/photoshop_crack.zip")


def test_safe_name():
    assert "/" not in d._safe_name("a/b:c.zip")


def test_covers():
    assert w.covers((0, 0, 1920, 1080), (0, 0, 1920, 1080))


def test_fullscreen_intent():
    r = fast_intents.match("chromu tam ekran yap")
    assert r and r["tool"] == "fullscreen"


def test_tts_models_fallback(monkeypatch):
    from sari_ui import api
    api._TTS_MODELS.clear()
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    assert any("tts" in m for m in api._tts_models("k"))


def test_wizard_no_english_fallback():
    t = open("../kurulum/sihirbaz.ps1", encoding="utf-8-sig").read()
    assert "Yedek" not in t and "System.Speech" not in t


def test_voice_dsp_gate_and_hum():
    import math, struct
    from voice_dsp import MicProcessor
    ch = lambda a, f: struct.pack("<512h", *[int(a * math.sin(2 * math.pi * f * i / 16000)) for i in range(512)])
    p = MicProcessor(False)
    p.gate = True
    for _ in range(30):
        o, _, _ = p.process(ch(60, 50), False)
    assert not any(o)
    for _ in range(3):
        o, _, _ = p.process(ch(5000, 300), False)
    assert any(o)


def test_close_intent_and_badge_intent():
    r = fast_intents.match("tarayiciyi kapat")
    assert r["tool"] == "fullscreen" and r["args"]["mode"] == "close"
    r = fast_intents.match("fare simgesini kapat")
    assert r["tool"] == "set_ui_option" and r["args"]["value"] == "kapat"
    assert fast_intents.match("youtube sesini kapat") is None or fast_intents.match("youtube sesini kapat")["tool"] != "fullscreen"


def test_persona_for_every_chip():
    import voices
    for c in voices.CHIPS:
        s = voices.style_for(c)
        assert "GERCEK BIR INSAN" in s and ("KADIN" in s or "ERKEK" in s)


def test_geoloc_ip_fallback_and_gate_off(monkeypatch):
    from sari_ui import geoloc
    from voice_dsp import MicProcessor
    geoloc._cache.update(coords=None, at=0.0)
    monkeypatch.setattr(geoloc, "_ip_coords", lambda: (41.0, 29.0))
    assert geoloc.coords(max_age=0) == (41.0, 29.0)
    assert MicProcessor().gate is False


def test_remote_phone_server(monkeypatch):
    import json, urllib.request, urllib.error
    from sari_ui import remote
    from desktop_control import safety, settings
    monkeypatch.setattr(remote, "screenshot_jpeg", lambda *a, **k: b"\xff\xd8jpeg")
    monkeypatch.setattr(settings, "set_value", lambda *a, **k: {})
    monkeypatch.setattr(settings, "get", lambda k: "tok" * 8 if k == "remote_token" else 0)
    safety.set_confirm_handler(lambda t, m: True)
    got = []

    class UI:
        _chat = [{"who": "s", "text": "merhaba"}]
        paused = False
        on_text_command = staticmethod(lambda t: got.append(t))
        on_stop_command = None
        def write_log(self, *a): pass
        def mark_user_activity(self, *a): pass
    remote._state.update(srv=None, approved=set(), denied={})
    remote.start(UI())
    try:
        port = remote._state["port"]
        base = f"http://127.0.0.1:{port}"
        try:
            urllib.request.urlopen(base + "/?k=yanlis")
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 403
        assert b"SARI" in urllib.request.urlopen(base + "/?k=" + "tok" * 8).read()
        assert urllib.request.urlopen(base + "/shot?k=" + "tok" * 8).read().startswith(b"\xff\xd8")
        req = urllib.request.Request(base + "/cmd?k=" + "tok" * 8, data=json.dumps({"text": "merhaba"}).encode(), method="POST")
        assert json.loads(urllib.request.urlopen(req).read())["ok"]
        import time; time.sleep(0.3)
        assert got == ["merhaba"]
    finally:
        remote.stop()
        safety.set_confirm_handler(None)


def test_media_intents_and_tool():
    from desktop_control import toolset
    r = fast_intents.match("spotify sesini kıs")
    assert r["tool"] == "media_control" and r["args"]["app"] == "spotify"
    assert fast_intents.match("youtube sesini kapat") is None
    assert fast_intents.match("performans modunu aç")["args"]["option"] == "perf"
    assert "media_control" in {d["name"] for d in toolset.AGENT_TOOL_DECLARATIONS}


def test_qr_and_weather_assets():
    from pathlib import Path
    w = Path(__file__).resolve().parent.parent / "sari_ui" / "web"
    assert "SariQR" in (w / "qr.js").read_text(encoding="utf-8")
    assert "cwil" in (w / "app.js").read_text(encoding="utf-8") and "body.perf" in (w / "style.css").read_text(encoding="utf-8")


def test_ed25519_rfc_vector():
    from desktop_control import ed25519 as e
    sk = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    assert e.public_key(sk).hex() == "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    assert e.sign(sk, b"").hex().startswith("e5564300c360ac729086e2cc806e828a")


def test_license_keys_and_updater(monkeypatch, tmp_path):
    import os
    from desktop_control import license_tools as L, updater
    # gecersiz anahtar reddedilir; farkli gizli anahtarla uretilen kabul EDILMEZ
    k, _ = L.make_key(os.urandom(32), "yillik")
    assert L.decode(k) is None and L.decode("SARI-AAAA") is None
    assert updater.parse_build("v2026.12.13-26") == (2026, 12, 13, 26)
    assert updater.parse_build("2026.12.13-26") > updater.parse_build("2026.12.13-25")
    assert updater.valid_repo("erhan/sari") and not updater.valid_repo("https://evil.com/x")
    import zipfile
    zp = tmp_path / "z.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("../evil.txt", "x")
    import pytest
    with zipfile.ZipFile(zp) as z, pytest.raises(ValueError):
        list(updater._safe_members(z, tmp_path / "x"))


def test_tier_names():
    from desktop_control import license_tools as L
    assert L.TIER["gunluk"] == "Misafir" and L.TIER["haftalik"] == "Pro" and L.TIER["sinirsiz"] == "Sınırsız"


def test_default_repo_hardcoded():
    from desktop_control import settings
    assert settings.DEFAULTS["update_repo"] == "yamannerhan/erhann"


def test_locked_handlers_block_without_license(monkeypatch):
    from desktop_control import license_tools as L
    from sari_ui import api
    monkeypatch.setattr(L, "require", lambda: (False, "yok"))
    r = api.HANDLERS["setting"](None, {"key": "theme", "value": "x"})
    assert not r["ok"] and "kilitli" in r["error"]
    assert "license_set" in api.HANDLERS and "update_apply" in api.HANDLERS


def test_updater_picks_repo_file(monkeypatch):
    from desktop_control import updater as u
    monkeypatch.setattr(u, "_check_release", lambda r: {"ok": False, "error": "x"})
    monkeypatch.setattr(u, "_check_repo_files", lambda r: {"ok": True, "build": "2099.1.1-1", "newer": True, "asset_url": "a", "sha_url": "b"})
    assert u.check("a/b")["newer"] is True


def test_brain_dedup(tmp_path, monkeypatch):
    from desktop_control import brain
    monkeypatch.setattr(brain, "_local_file", lambda: tmp_path / "b.json")
    monkeypatch.setattr(brain, "SHARED_DIR", tmp_path / "yok")
    assert brain.learn("Kantar giris", "Firma ve plaka girilir, kaydet basilir.", ["kantar"])[0] == "yeni"
    assert brain.learn("Kantar giris", "Firma ve plaka girilir, kaydet basilir.")[0] == "ayni"
    assert brain.learn("kantar GIRIS", "Firma ve plaka girilir, kaydet basilir. Sonra arac iceride yazilir.")[0] in ("birlesti", "ayni")
    assert len(brain._read(tmp_path / "b.json")) == 1
    assert brain.recall("kantar nasil")[0]["konu"] == "Kantar giris"
    assert brain.learn("Mail", "sifre: 12345")[0] == "reddedildi"


def test_brain_shared_seed_and_tool():
    from desktop_control import brain
    r = brain.recall("youtube ses nasil acilir")
    assert r and "YouTube" in r[0]["konu"]
    from desktop_control import toolset
    assert "brain" in toolset.AGENT_TOOL_NAMES and "brain" in toolset.LIVE_TOOL_NAMES


def test_hw_recommend():
    from desktop_control import hw_profile as h
    assert h.recommend({"ram_gb": 4, "vram_gb": 0, "gpu": "", "cpu": 2})["ollama"] is False
    assert h.recommend({"ram_gb": 16, "vram_gb": 8, "gpu": "", "cpu": 8})["kod"].startswith("qwen")


def test_make_document_docx_pdf(tmp_path, monkeypatch):
    from desktop_control import media_out as m
    from desktop_control.context import ToolContext
    monkeypatch.setattr(m, "out_dir", lambda sub: tmp_path)
    shown = []

    class UI:
        def show_file(self, p, c=""):
            shown.append(p)
    ctx = ToolContext(task_id=None, say=lambda x: None, before_gui=lambda: None, log=lambda *a, **k: None, vision_ask=None, ui=UI())
    body = "# Kaza Tutanağı\n\n**Tarih:** 13.12.2026\n\n- 34 ABC 123 plakalı araç\n- Hasar: ön tampon\n\n| Ad | Plaka |\n|---|---|\n| Ali | 34 ABC 123 |\n\nOlayın anlatımı: şöyle oldu çğış."
    for fmt in ("docx", "pdf"):
        r = m.make_document(ctx, fmt, "Kaza Tutanağı", body, "kaza")
        assert "indirilebilir" in r.text, r.text
    assert len(shown) == 2 and all(__import__("os").path.getsize(p) > 500 for p in shown)
    assert "boş" in m.make_document(ctx, "pdf", "x", "kısa").text


def test_update_keeps_api_key():
    from desktop_control import updater
    assert "api_keys.json" in updater.KEEP_FILES and ".env" in updater.KEEP_FILES


def test_key_recovery(tmp_path, monkeypatch):
    import json, app_config as c
    cfg = tmp_path / "sistem" / "config"; cfg.mkdir(parents=True)
    (cfg / "api_keys.json").write_text(json.dumps({"gemini_api_key": "", "voice": "Charon"}))
    bk = tmp_path / "_yedekler" / "guncelleme_x" / "sistem" / "config"; bk.mkdir(parents=True)
    (bk / "api_keys.json").write_text(json.dumps({"gemini_api_key": "ABC123", "voice": "Puck"}))
    monkeypatch.setattr(c, "CONFIG_PATH", cfg / "api_keys.json"); monkeypatch.setattr(c, "BASE_DIR", tmp_path / "sistem")
    monkeypatch.setattr(c, "_recovered", False)
    try:
        assert c.load_app_config()["gemini_api_key"] == "ABC123"
    finally:
        import shutil
        shutil.rmtree(tmp_path / "_yedekler", ignore_errors=True)


def test_appjs_no_undefined_E():
    import re
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "sari_ui" / "web" / "app.js").read_text(encoding="utf-8")
    assert not re.search(r"(?<![\w$.])E\(", js), "app.js'de tanimsiz E() cagrisi var"


def test_brain_game_knowledge():
    from desktop_control import brain
    r = brain.recall("araba yarisi oyun yap")
    assert any("oyun" in e["konu"].lower() or "araba" in e["konu"].lower() for e in r)


def test_make_image_fallback(tmp_path, monkeypatch):
    from desktop_control import media_out as m, design_tools as d
    monkeypatch.setattr(m, "out_dir", lambda s: tmp_path)
    monkeypatch.setattr(d, "_gemini_image", lambda p, b=None: (None, "HTTP 429"))
    monkeypatch.setattr(m, "_pollinations", lambda p: (b"\xff\xd8\xff" + b"0" * 600, "x"))
    shown = []
    ctx = type("C", (), {"ui": type("U", (), {"show_file": lambda s, p, c="": shown.append(p)})()})()
    assert "Pollinations" in m.make_image(ctx, "a red racing car on track", "car").text
    assert shown and shown[0].endswith(".jpg")


def test_teach_mode_cycle(tmp_path, monkeypatch):
    from desktop_control import brain, teach_mode as tm
    monkeypatch.setattr(brain, "_local_file", lambda: tmp_path / "b.json")
    monkeypatch.setattr(brain, "SHARED_DIR", tmp_path / "yok")
    tm._state.update(on=False, app="", since=0.0, notes=0)
    assert "açık" in tm.start("Tunaylar Kantar")
    assert "eklendi" in tm.learn_note("", "çıkış için plaka alanı üstte") or "Beyne" in tm.learn_note("", "çıkış için plaka alanı üstte")
    assert "şifre" in tm.learn_note("", "şifre: 1234").lower() or "kaydedilmedi" in tm.learn_note("", "şifre: 1234")
    assert tm._state["notes"] >= 1
    s = tm.stop()
    assert "kapatıldı" in s
    r = brain.recall("Tunaylar plaka")
    assert r and "Tunaylar" in r[0]["konu"]


def test_exit_button_and_splash_present():
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "sari_ui" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'id="btnExit"' in html and 'id="splash"' in html


def test_agent_timeout_and_progress(monkeypatch):
    from desktop_control import agent
    from desktop_control.context import ToolContext

    said = []
    ctx = ToolContext(task_id=None, say=lambda m: said.append(m), before_gui=lambda: None, log=lambda *a, **k: None, vision_ask=None, ui=None)

    class FakeAdapter:
        def generate(self, *a, **k):
            class T:
                text = ""
                calls = [type("C", (), {"name": "wait", "args": {"seconds": 0}, "id": "1"})()]
                raw = {}
            return T()

    eng = agent.AgentEngine(FakeAdapter())
    monkeypatch.setattr(eng, "dispatch", lambda ctx, name, args: __import__("desktop_control.context", fromlist=["ToolResult"]).ToolResult("Tamam."))
    monkeypatch.setattr(eng, "_shot", lambda: None)
    monkeypatch.setattr(agent.time, "time", __import__("itertools").count(0, 200).__next__)
    r = eng.run("test", ctx, max_steps=50, max_seconds=100)
    assert r.status == "timeout"
    assert said, "ilerleme sesli bildirilmedi"


def test_listing_finder_sorts_by_price(monkeypatch):
    from desktop_control import listing_finder, sari_browser

    class FakeB:
        def available(self):
            return True

        def collect_listings(self, max_pages=3):
            return [{"href": "https://x/1", "text": "2+1 satılık 3.200.000 TL"},
                    {"href": "https://x/2", "text": "1+1 kiralık 12.500 TL"},
                    {"href": "https://x/3", "text": "reklam ilgisiz"}]
    monkeypatch.setattr(sari_browser, "get", lambda: FakeB())
    out = listing_finder.run(None, 2, 0, "")
    assert out.index("12.500") < out.index("3.200.000")


def test_compare_listings_tool_registered():
    from desktop_control import toolset
    assert "compare_listings" in toolset.AGENT_TOOL_NAMES and "compare_listings" in toolset.LIVE_TOOL_NAMES


def test_web_research_no_keys_message(monkeypatch):
    from desktop_control import web_research

    monkeypatch.setattr(web_research, "_key", lambda name: "")
    out = web_research.run(None, "iphone 15", "telefon")
    assert "anahtar" in out.lower() and "compare_listings" in out


def test_web_research_merges_and_sorts(monkeypatch):
    from desktop_control import web_research

    monkeypatch.setattr(web_research, "_key", lambda name: "x" if name == "tavily_api_key" else "")

    def fake_tavily(q, n=8):
        return [{"title": "Telefon A 25.000 TL", "url": "https://a", "snippet": "", "source": "Tavily"},
                {"title": "Telefon B 19.900 TL", "url": "https://b", "snippet": "", "source": "Tavily"}]
    monkeypatch.setattr(web_research, "_PROVIDERS", (("tavily_api_key", fake_tavily),))
    out = web_research.run(None, "telefon", "telefon", 0)
    assert out.index("19.900") < out.index("25.000")
    assert "Tavily" in out


def test_apikey_extra_providers(monkeypatch, tmp_path):
    import app_config
    from sari_ui import api as sari_api

    monkeypatch.setattr(app_config, "CONFIG_PATH", tmp_path / "api_keys.json")
    r = sari_api.apikey(None, {"name": "tavily", "key": "a_valid_test_key_123"})
    assert r["ok"]
    assert app_config.get_app_config_value("tavily_api_key") == "a_valid_test_key_123"
    r2 = sari_api.research_keys(None, {})
    assert r2["ok"] and r2["keys"]["tavily"] is True and r2["keys"]["brave"] is False


def test_listing_finder_multi_site_summary(monkeypatch):
    from desktop_control import listing_finder, sari_browser

    class FakeB:
        def available(self):
            return True

        def collect_listings(self, max_pages=3):
            return [{"href": "https://s1/1", "text": "iPhone 15.000 TL"}]
    monkeypatch.setattr(sari_browser, "get", lambda: FakeB())
    listing_finder._buckets.clear()
    listing_finder.run(None, 1, 0, "", "tara", "siteA")
    out = listing_finder.run(None, 1, 0, "", "ozet")
    assert "siteA" in out and "15.000" in out


def test_price_research_tool_registered():
    from desktop_control import toolset
    assert "price_research" in toolset.AGENT_TOOL_NAMES


def _sine_pcm(amp, n=512, freq=800, rate=16000):
    import math
    import struct
    return struct.pack(f"<{n}h", *[int(amp * math.sin(2 * math.pi * freq * i / rate)) for i in range(n)])


def test_barge_in_suppressed_by_own_echo():
    """SARI yuksek sesle konusurken (out_rms yuksek) mikrofona sizan orta seviyeli bir yanki, yanlislikla
    soz kesme (barge) tetiklememeli; ayni seviye out_rms dusukken (sessiz/kulaklik) gercek konusma olarak
    barge tetiklemeli."""
    from voice_dsp import MicProcessor

    echo_amp = 3200  # mikrofona sizan orta seviyeli bir sinyal (yuksek frekans: HPF'den gecer)

    p1 = MicProcessor(barge_in=True)
    barged = False
    for _ in range(8):
        _, b, _ = p1.process(_sine_pcm(echo_amp), speaking=True, out_rms=6000.0)
        barged = barged or b
    assert not barged, "yuksek sesli SARI cikisindayken orta seviyeli yanki soz kesme saymamali"

    p2 = MicProcessor(barge_in=True)
    barged2 = False
    for _ in range(8):
        _, b, _ = p2.process(_sine_pcm(echo_amp), speaking=True, out_rms=0.0)
        barged2 = barged2 or b
    assert barged2, "cikis sessizken (ornek kulaklik) ayni seviye gercek konusma sayilip soz kesmeli"


def test_code_ai_and_save_api_key_registered():
    from desktop_control import toolset
    assert "code_ai" in toolset.AGENT_TOOL_NAMES and "code_ai" in toolset.LIVE_TOOL_NAMES
    assert "save_api_key" in toolset.AGENT_TOOL_NAMES and "save_api_key" in toolset.LIVE_TOOL_NAMES


def test_save_api_key_dispatch(tmp_path, monkeypatch):
    import app_config
    from desktop_control import toolset
    from desktop_control.context import ToolContext

    monkeypatch.setattr(app_config, "CONFIG_PATH", tmp_path / "api_keys.json")
    ctx = ToolContext(task_id=None, say=lambda m: None, before_gui=lambda: None, log=lambda t: None)
    r = toolset.dispatch(ctx, "save_api_key", {"service": "tavily", "api_key": "test_key_12345"})
    assert "kaydedildi" in r.text
    assert app_config.get_app_config_value("tavily_api_key") == "test_key_12345"


def test_ollama_status_without_install(monkeypatch):
    from desktop_control import ollama_tools

    monkeypatch.setattr(ollama_tools, "installed", lambda: False)
    out = ollama_tools.status()
    assert "kurulu degil" in out.lower()


def test_ollama_write_code_falls_back_when_unavailable(monkeypatch):
    from desktop_control import ollama_tools

    monkeypatch.setattr(ollama_tools, "running", lambda: False)
    out = ollama_tools.write_code(None, "x.py", "bir test dosyasi yaz")
    assert out.startswith("HATA")


def test_ollama_quick_chat_none_when_not_running(monkeypatch):
    from desktop_control import ollama_tools

    monkeypatch.setattr(ollama_tools, "running", lambda: False)
    assert ollama_tools.quick_chat("merhaba") is None


def test_ollama_auto_setup_skips_weak_hardware(monkeypatch):
    from desktop_control import hw_profile, ollama_tools, settings

    monkeypatch.setattr(settings, "get", lambda k: False)
    monkeypatch.setattr(settings, "set_value", lambda k, v: None)
    monkeypatch.setattr(hw_profile, "recommend", lambda: {"seviye": "zayif", "ollama": False})
    logs = []
    ollama_tools.auto_setup(logs.append)
    assert any("yetersiz" in m for m in logs)


def test_ollama_auto_setup_runs_once(monkeypatch):
    from desktop_control import ollama_tools, settings

    monkeypatch.setattr(settings, "get", lambda k: True)   # zaten denendi
    called = []
    monkeypatch.setattr(settings, "set_value", lambda k, v: called.append((k, v)))
    logs = []
    ollama_tools.auto_setup(logs.append)
    assert not logs and not called


def test_candidates_includes_latest_aliases_first(monkeypatch):
    from desktop_control import agent

    ad = agent.GeminiAdapter(lambda: "fake-key")
    monkeypatch.setattr(ad, "_get_client", lambda: object())

    class FakeGM:
        @staticmethod
        def list_usable(client, kind):
            return ["gemini-3.5-flash-lite", "gemini-3.8-flash"]

    import sys
    monkeypatch.setitem(sys.modules, "gemini_models", FakeGM)
    cands = ad._candidates()
    # stabil '-latest' takma adlari HER ZAMAN once gelmeli (kesif edilen ozel-surumler 404 verse bile denensinler)
    assert cands[:3] == list(agent.DEFAULT_MODELS)
    assert "gemini-3.5-flash-lite" in cands


def test_ai_providers_tool_registered():
    from desktop_control import toolset
    assert "ai_providers" in toolset.AGENT_TOOL_NAMES and "ai_providers" in toolset.LIVE_TOOL_NAMES


def test_ui_mode_tool_toggles_setting():
    from desktop_control import toolset, settings
    from desktop_control.context import ToolContext

    class FakeUI:
        pushed = []
        def push_settings(self):
            FakeUI.pushed.append(True)

    ctx = ToolContext(ui=FakeUI())
    try:
        r = toolset.dispatch(ctx, "ui_mode", {"kind": "sade"})
        assert "sade" in r.text.lower() or "Sade" in r.text
        assert settings.get("ui_simple_mode") is True
        assert FakeUI.pushed
        r2 = toolset.dispatch(ctx, "ui_mode", {"kind": "normal"})
        assert settings.get("ui_simple_mode") is False
    finally:
        settings.set_value("ui_simple_mode", False)


def test_ui_mode_registered_agent_and_live():
    from desktop_control import toolset
    assert "ui_mode" in toolset.AGENT_TOOL_NAMES and "ui_mode" in toolset.LIVE_TOOL_NAMES
    from desktop_control import manager
    import inspect
    assert "ui_mode" in inspect.getsource(manager.DesktopController.handle_live_tool)


def test_github_extension_registered_agent_and_live():
    from desktop_control import toolset
    assert "github_extension" in toolset.AGENT_TOOL_NAMES and "github_extension" in toolset.LIVE_TOOL_NAMES
    from desktop_control import manager
    import inspect
    assert "github_extension" in inspect.getsource(manager.DesktopController.handle_live_tool)


def test_gh_extensions_search_formats_results(monkeypatch):
    from desktop_control import gh_extensions

    class FakeResp:
        status_code = 200
        def json(self):
            return {"items": [{"full_name": "foo/bar", "stargazers_count": 42, "language": "Python",
                                "description": "Bir PDF donusturucu"}]}

    import requests as _requests
    monkeypatch.setattr(_requests, "get", lambda *a, **k: FakeResp())
    out = gh_extensions.search("pdf donusturucu")
    assert "foo/bar" in out and "42" in out


def test_gh_extensions_install_requires_confirmation_and_blocks_on_deny(tmp_path, monkeypatch):
    from desktop_control import gh_extensions, safety
    from desktop_control.context import ToolContext

    monkeypatch.setattr(gh_extensions, "_ext_root", lambda: tmp_path)

    class FakeMeta:
        status_code = 200
        def json(self):
            return {"description": "test repo", "default_branch": "main", "name": "bar",
                     "html_url": "https://github.com/foo/bar", "license": {"spdx_id": "MIT"}, "pushed_at": "2026"}

    import requests as _requests
    monkeypatch.setattr(_requests, "get", lambda *a, **k: FakeMeta())
    safety.set_confirm_handler(lambda t, m: False)   # kullanici REDDEDIYOR
    try:
        try:
            gh_extensions.install(ToolContext(), "foo/bar")
            assert False, "onay reddedilince Denied beklenirdi"
        except safety.Denied:
            pass
        assert not (tmp_path / "bar").exists()
    finally:
        safety.set_confirm_handler(None)


def test_gh_extensions_install_downloads_and_registers_on_confirm(tmp_path, monkeypatch):
    import io, zipfile
    from desktop_control import gh_extensions, safety
    from desktop_control.context import ToolContext

    monkeypatch.setattr(gh_extensions, "_ext_root", lambda: tmp_path)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("foo-bar-abc123/main.py", "print('merhaba')\n")
        z.writestr("foo-bar-abc123/requirements.txt", "requests\n")
    zip_bytes = buf.getvalue()

    class FakeMeta:
        status_code = 200
        def json(self):
            return {"description": "test repo", "default_branch": "main", "name": "bar",
                     "html_url": "https://github.com/foo/bar", "license": {"spdx_id": "MIT"}, "pushed_at": "2026"}

    class FakeZipResp:
        content = zip_bytes

    import requests as _requests
    def fake_get(url, *a, **k):
        if "zipball" in url:
            return FakeZipResp()
        return FakeMeta()
    monkeypatch.setattr(_requests, "get", fake_get)
    safety.set_confirm_handler(lambda t, m: True)
    try:
        msg = gh_extensions.install(ToolContext(), "https://github.com/foo/bar")
        assert "bar" in msg
        items = gh_extensions.list_installed()
        assert any(i["name"] == "bar" and i["runnable"] for i in items)
        assert (tmp_path / "bar" / "main.py").is_file()
        # kendi kayit dosyamiz "_sari_eklenti.json" adiyla ayrilir; repo'nun kendi manifest.json'u
        # varsa (orn. gercek bir Chrome uzantisiysa) UZERINE YAZILMAZ
        assert (tmp_path / "bar" / "_sari_eklenti.json").is_file()
    finally:
        safety.set_confirm_handler(None)


def test_gh_extensions_install_does_not_clobber_repo_own_manifest(tmp_path, monkeypatch):
    """Repo'nun KENDI manifest.json'u (orn. gercek bir Chrome uzantisi) kurulum sirasinda UZERINE YAZILMAMALI."""
    from desktop_control import gh_extensions, safety
    from desktop_control.context import ToolContext

    monkeypatch.setattr(gh_extensions, "_ext_root", lambda: tmp_path)

    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("repo-main/manifest.json", '{"manifest_version": 3, "name": "Real Chrome Ext"}')
        z.writestr("repo-main/background.js", "console.log('hi')")
    zip_bytes = buf.getvalue()

    class FakeMeta:
        status_code = 200
        def json(self):
            return {"description": "a chrome ext", "default_branch": "main", "name": "ext",
                     "html_url": "https://github.com/foo/ext", "license": {}, "pushed_at": "2026"}

    class FakeZipResp:
        content = zip_bytes

    import requests as _requests
    def fake_get(url, *a, **k):
        if "zipball" in url:
            return FakeZipResp()
        return FakeMeta()
    monkeypatch.setattr(_requests, "get", fake_get)
    safety.set_confirm_handler(lambda t, m: True)
    try:
        import json as _json

        msg = gh_extensions.install(ToolContext(), "foo/ext")
        assert "CHROME UZANTISI" in msg
        orig = _json.loads((tmp_path / "ext" / "manifest.json").read_text(encoding="utf-8"))
        assert orig.get("name") == "Real Chrome Ext"
        items = gh_extensions.list_installed()
        it = [i for i in items if i["name"] == "ext"][0]
        assert it["install_type"] == "chrome_uzantisi"
        assert it["runnable"] is False
    finally:
        safety.set_confirm_handler(None)


def test_gh_extensions_run_requires_confirmation(tmp_path, monkeypatch):
    from desktop_control import gh_extensions, safety
    from desktop_control.context import ToolContext

    monkeypatch.setattr(gh_extensions, "_ext_root", lambda: tmp_path)
    d = tmp_path / "foo"
    d.mkdir()
    (d / "main.py").write_text("print('hi')\n", encoding="utf-8")
    gh_extensions._save_registry({"foo": {"name": "foo", "full_name": "x/foo", "desc": "", "path": str(d),
                                           "url": "", "run_hint": "python main.py", "icon": "F"}})
    safety.set_confirm_handler(lambda t, m: False)
    try:
        try:
            gh_extensions.run_extension(ToolContext(), "foo")
            assert False, "onaysiz calistirmamasi beklenirdi"
        except safety.Denied:
            pass
    finally:
        safety.set_confirm_handler(None)


def test_ext_api_handlers_registered():
    from sari_ui import api
    for name in ("ext_list", "ext_search", "ext_install", "ext_run", "ext_remove"):
        assert name in api.HANDLERS


def test_gh_extensions_disable_enable_blocks_run(tmp_path, monkeypatch):
    from desktop_control import gh_extensions, safety
    from desktop_control.context import ToolContext

    monkeypatch.setattr(gh_extensions, "_ext_root", lambda: tmp_path)
    d = tmp_path / "foo"
    d.mkdir()
    (d / "main.py").write_text("print('hi')\n", encoding="utf-8")
    gh_extensions._save_registry({"foo": {"name": "foo", "full_name": "x/foo", "desc": "", "path": str(d),
                                           "url": "", "run_hint": "python main.py", "icon": "F", "status": "enabled"}})
    msg = gh_extensions.disable(ToolContext(), "foo")
    assert "devre disi" in msg.lower()
    assert gh_extensions.list_installed()[0]["status"] == "disabled"
    # devredeyken calistirma onay sormadan reddedilmeli (gate'e hic gidilmeden)
    r = gh_extensions.run_extension(ToolContext(), "foo")
    assert "devre disi" in r.lower()
    msg2 = gh_extensions.enable(ToolContext(), "foo")
    assert "etkinlestirildi" in msg2.lower()
    assert gh_extensions.list_installed()[0]["status"] == "enabled"


def test_gh_extensions_remove_backs_up_and_restore_works(tmp_path, monkeypatch):
    from desktop_control import gh_extensions, safety
    from desktop_control.context import ToolContext

    monkeypatch.setattr(gh_extensions, "_ext_root", lambda: tmp_path)
    d = tmp_path / "foo"
    d.mkdir()
    (d / "main.py").write_text("print('hi')\n", encoding="utf-8")
    gh_extensions._save_registry({"foo": {"name": "foo", "full_name": "x/foo", "desc": "", "path": str(d),
                                           "url": "", "run_hint": "python main.py", "icon": "F", "status": "enabled"}})
    safety.set_confirm_handler(lambda t, m: True)
    try:
        msg = gh_extensions.remove(ToolContext(), "foo")
        assert "kaldirildi" in msg.lower()
        assert not d.exists()
        # kaldirilan ana listede gorunmemeli
        assert not any(i["name"] == "foo" for i in gh_extensions.list_installed())
        restore_msg = gh_extensions.restore(ToolContext(), "foo")
        assert "geri yuklendi" in restore_msg.lower()
        assert (tmp_path / "foo" / "main.py").is_file()
        assert any(i["name"] == "foo" and i["status"] == "enabled" for i in gh_extensions.list_installed())
    finally:
        safety.set_confirm_handler(None)


def test_gh_extensions_heuristic_scan_flags_keylogger_pattern(tmp_path):
    from desktop_control import gh_extensions

    d = tmp_path / "x"
    d.mkdir()
    (d / "bad.py").write_text("from pynput.keyboard import Listener\n", encoding="utf-8")
    (d / "good.py").write_text("print('merhaba dunya')\n", encoding="utf-8")
    hits = gh_extensions._heuristic_scan(d)
    assert any("klavye" in h for h in hits)


def test_gh_extensions_search_items_structured(monkeypatch):
    from desktop_control import gh_extensions

    class FakeResp:
        status_code = 200
        def json(self):
            return {"items": [{"full_name": "foo/bar", "stargazers_count": 5, "language": "Python",
                                "description": "desc", "html_url": "https://github.com/foo/bar"}]}

    import requests as _requests
    monkeypatch.setattr(_requests, "get", lambda *a, **k: FakeResp())
    items = gh_extensions.search_items("x")
    assert items and items[0]["full_name"] == "foo/bar" and items[0]["stars"] == 5


def test_gh_extensions_search_items_includes_avatar_license_updated(monkeypatch):
    from desktop_control import gh_extensions

    class FakeResp:
        status_code = 200
        def json(self):
            return {"items": [{"full_name": "foo/bar", "stargazers_count": 5, "language": "Python",
                                "description": "desc", "html_url": "https://github.com/foo/bar",
                                "owner": {"avatar_url": "https://avatars.githubusercontent.com/u/1"},
                                "license": {"spdx_id": "MIT"}, "pushed_at": "2026-01-01T00:00:00Z"}]}

    import requests as _requests
    monkeypatch.setattr(_requests, "get", lambda *a, **k: FakeResp())
    items = gh_extensions.search_items("x")
    assert items[0]["avatar_url"] == "https://avatars.githubusercontent.com/u/1"
    assert items[0]["license"] == "MIT"
    assert items[0]["updated_at"] == "2026-01-01T00:00:00Z"


def test_ext_management_api_handlers_registered():
    from sari_ui import api
    for name in ("ext_disable", "ext_enable", "ext_update", "ext_restore", "ext_check_updates"):
        assert name in api.HANDLERS


def test_price_research_new_categories_present():
    from desktop_control import web_research
    for cat in ("market", "yemek", "emlak", "oto", "mobilya", "tekstil", "kozmetik", "insaat",
                "evcilhayvan", "kitap", "spor", "bebek", "uluslararasi"):
        assert cat in web_research.CATEGORY_SITES and web_research.CATEGORY_SITES[cat]


def test_ai_status_switch_invalid_mode():
    from desktop_control import ai_status
    ok, msg = ai_status.switch("uzay")
    assert ok is False
    assert "Gecersiz" in msg


def test_ai_status_switch_ollama_not_installed(monkeypatch):
    from desktop_control import ai_status, ollama_tools, settings
    monkeypatch.setattr(ollama_tools, "installed", lambda: False)
    settings.set_value("ai_provider_mode", "otomatik")
    ok, msg = ai_status.switch("ollama")
    assert ok is False
    assert "kurulu degil" in msg
    assert settings.get("ai_provider_mode") == "otomatik"


def test_ai_status_switch_ollama_not_running(monkeypatch):
    from desktop_control import ai_status, ollama_tools, settings
    monkeypatch.setattr(ollama_tools, "installed", lambda: True)
    monkeypatch.setattr(ollama_tools, "running", lambda: False)
    settings.set_value("ai_provider_mode", "otomatik")
    ok, msg = ai_status.switch("ollama")
    assert ok is False
    assert "calismiyor" in msg
    assert settings.get("ai_provider_mode") == "otomatik"


def test_ai_status_switch_ollama_no_models(monkeypatch):
    from desktop_control import ai_status, ollama_tools, settings
    monkeypatch.setattr(ollama_tools, "installed", lambda: True)
    monkeypatch.setattr(ollama_tools, "running", lambda: True)
    monkeypatch.setattr(ollama_tools, "installed_models", lambda: [])
    settings.set_value("ai_provider_mode", "otomatik")
    ok, msg = ai_status.switch("yerel")
    assert ok is False
    assert "model yok" in msg
    assert settings.get("ai_provider_mode") == "otomatik"


def test_ai_status_switch_ollama_success(monkeypatch):
    from desktop_control import ai_status, ollama_tools, settings
    monkeypatch.setattr(ollama_tools, "installed", lambda: True)
    monkeypatch.setattr(ollama_tools, "running", lambda: True)
    monkeypatch.setattr(ollama_tools, "installed_models", lambda: ["qwen2.5-coder:7b"])
    settings.set_value("ai_provider_mode", "otomatik")
    ok, msg = ai_status.switch("ollama")
    assert ok is True
    assert "Ollama gecisi yapildi" in msg
    assert "qwen2.5-coder:7b" in msg
    assert settings.get("ai_provider_mode") == "ollama"
    settings.set_value("ai_provider_mode", "otomatik")


def test_ai_status_switch_gemini_no_key(monkeypatch):
    from desktop_control import ai_status, settings
    import app_config
    monkeypatch.setattr(app_config, "has_gemini_api_key", lambda: False)
    from desktop_control import env_loader
    monkeypatch.setattr(env_loader, "env_api_key", lambda: "")
    settings.set_value("ai_provider_mode", "ollama")
    ok, msg = ai_status.switch("gemini")
    assert ok is False
    assert "anahtari kayitli degil" in msg
    assert settings.get("ai_provider_mode") == "ollama"
    settings.set_value("ai_provider_mode", "otomatik")


def test_ai_status_switch_gemini_success(monkeypatch):
    from desktop_control import ai_status, settings
    import app_config
    monkeypatch.setattr(app_config, "has_gemini_api_key", lambda: True)
    settings.set_value("ai_provider_mode", "ollama")
    ok, msg = ai_status.switch("gemini")
    assert ok is True
    assert msg == "Gemini gecisi yapildi."
    assert settings.get("ai_provider_mode") == "gemini"
    settings.set_value("ai_provider_mode", "otomatik")


def test_ai_providers_tool_switch_dispatch(monkeypatch):
    from desktop_control import toolset, ai_status
    from desktop_control.context import ToolContext

    monkeypatch.setattr(ai_status, "switch", lambda mode: (True, "Gemini gecisi yapildi."))
    ctx = ToolContext(ui=None)
    r = toolset.dispatch(ctx, "ai_providers", {"kind": "gec", "mode": "gemini"})
    assert r.text == "Gemini gecisi yapildi."


def test_setting_api_ai_provider_mode_writes_log_and_rejects_bad_switch(monkeypatch):
    from sari_ui import api
    from desktop_control import ai_status, settings

    class FakeUI:
        def __init__(self):
            self.logs = []
        def write_log(self, m):
            self.logs.append(m)
        def push_settings(self):
            pass
        def settings_payload(self):
            return {}
        muted = False

    monkeypatch.setattr(ai_status, "switch", lambda mode: (False, "Gecis yapilamadi; test nedeni."))
    ui = FakeUI()
    res = api.setting(ui, {"key": "ai_provider_mode", "value": "ollama"})
    assert res["ok"] is False
    assert any("Gecis yapilamadi" in m for m in ui.logs)

    monkeypatch.setattr(ai_status, "switch", lambda mode: (True, "Ollama gecisi yapildi. Su anda x kullaniliyor."))
    ui2 = FakeUI()
    res2 = api.setting(ui2, {"key": "ai_provider_mode", "value": "ollama"})
    assert res2["ok"] is True
    assert any("Ollama gecisi yapildi" in m for m in ui2.logs)


def test_ollama_text_chat_no_model_raises(monkeypatch):
    from desktop_control import ollama_tools
    import pytest

    monkeypatch.setattr(ollama_tools, "running", lambda: True)
    monkeypatch.setattr(ollama_tools, "installed_models", lambda: [])
    with pytest.raises(ValueError):
        ollama_tools.text_chat("merhaba")


def test_ollama_text_chat_not_running_raises(monkeypatch):
    from desktop_control import ollama_tools
    import pytest

    monkeypatch.setattr(ollama_tools, "running", lambda: False)
    with pytest.raises(ValueError):
        ollama_tools.text_chat("merhaba")


def test_provider_status_api_handler_registered_and_shape(monkeypatch):
    from sari_ui import api
    from desktop_control import ollama_tools, settings

    assert "provider_status" in api.HANDLERS
    monkeypatch.setattr(ollama_tools, "installed", lambda: True)
    monkeypatch.setattr(ollama_tools, "running", lambda: True)
    monkeypatch.setattr(ollama_tools, "installed_models", lambda: ["m1"])
    settings.set_value("ai_provider_mode", "otomatik")
    r = api.provider_status(None, {})
    assert r["ok"] is True
    assert r["mode"] == "otomatik"
    assert r["ollama_installed"] is True
    assert r["ollama_running"] is True
    assert r["ollama_models"] == ["m1"]


def test_gh_extensions_search_items_ex_distinguishes_error_from_empty(monkeypatch):
    from desktop_control import gh_extensions

    class FakeNoNet:
        def __call__(self, *a, **k):
            raise OSError("ag yok")

    import requests as _requests
    monkeypatch.setattr(_requests, "get", FakeNoNet())
    items, err = gh_extensions.search_items_ex("x")
    assert items == [] and err

    class FakeRate:
        status_code = 403
        def json(self):
            return {}
    monkeypatch.setattr(_requests, "get", lambda *a, **k: FakeRate())
    items2, err2 = gh_extensions.search_items_ex("x")
    assert items2 == [] and "rate-limit" in err2

    class FakeEmpty:
        status_code = 200
        def json(self):
            return {"items": []}
    monkeypatch.setattr(_requests, "get", lambda *a, **k: FakeEmpty())
    items3, err3 = gh_extensions.search_items_ex("nosuchthing12345")
    assert items3 == [] and "bulunamadi" in err3


def test_ext_search_api_surfaces_error_not_silent_empty(monkeypatch):
    from sari_ui import api
    from desktop_control import gh_extensions

    monkeypatch.setattr(gh_extensions, "search_items_ex", lambda q, limit=8: ([], "GitHub'a ulasilamadi: test"))
    r = api.ext_search(None, {"query": "x"})
    assert r["ok"] is False
    assert "ulasilamadi" in r["error"]


def test_gh_extensions_install_prefers_pinned_release_tag(tmp_path, monkeypatch):
    import io, zipfile
    from desktop_control import gh_extensions, safety
    from desktop_control.context import ToolContext

    monkeypatch.setattr(gh_extensions, "_ext_root", lambda: tmp_path)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("foo-bar-v2/main.py", "print('merhaba')\n")
    zip_bytes = buf.getvalue()

    class FakeMeta:
        status_code = 200
        def json(self):
            return {"description": "test", "default_branch": "main", "name": "bar",
                     "html_url": "https://github.com/foo/bar", "license": {}, "pushed_at": "2026"}

    class FakeRelease:
        status_code = 200
        def json(self):
            return {"tag_name": "v2.0.0"}

    class FakeZipResp:
        content = zip_bytes

    seen_refs = []
    import requests as _requests
    def fake_get(url, *a, **k):
        if "zipball" in url:
            seen_refs.append(url.rsplit("/", 1)[-1])
            return FakeZipResp()
        if "releases/latest" in url:
            return FakeRelease()
        return FakeMeta()
    monkeypatch.setattr(_requests, "get", fake_get)
    safety.set_confirm_handler(lambda t, m: True)
    try:
        msg = gh_extensions.install(ToolContext(), "foo/bar")
        assert "Sabit surum" not in msg  # confirm metni onaylama aninda gosterilir, mesajda degil
        assert seen_refs == ["v2.0.0"]
        reg = gh_extensions._load_registry()
        assert reg["bar"]["release_tag"] == "v2.0.0"
    finally:
        safety.set_confirm_handler(None)


def test_find_browser_prefers_chrome_even_when_edge_x86_exists_first(tmp_path, monkeypatch):
    """ESKI HATA: Edge genelde 'Program Files (x86)' altina, Chrome ise duz 'Program Files' altina kurulur;
    eski kod TEK klasor-sirali liste kullandigi icin Chrome kurulu olsa bile Edge'i buluyordu."""
    from desktop_control import sari_browser, settings

    x86 = tmp_path / "x86"; pf = tmp_path / "pf"; local = tmp_path / "local"
    for d in (x86, pf, local):
        d.mkdir()
    edge_exe = x86 / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    edge_exe.parent.mkdir(parents=True)
    edge_exe.write_text("x")
    chrome_exe = pf / "Google" / "Chrome" / "Application" / "chrome.exe"
    chrome_exe.parent.mkdir(parents=True)
    chrome_exe.write_text("x")

    monkeypatch.setattr(sari_browser, "IS_WIN", True)
    monkeypatch.setenv("ProgramFiles(x86)", str(x86))
    monkeypatch.setenv("ProgramFiles", str(pf))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    settings.set_value("browser_choice", "chrome")
    found = sari_browser.find_browser()
    assert found == str(chrome_exe)
    settings.set_value("browser_choice", "otomatik")


def test_find_browser_edge_preference_picks_edge(tmp_path, monkeypatch):
    from desktop_control import sari_browser

    x86 = tmp_path / "x86"; pf = tmp_path / "pf"
    x86.mkdir(); pf.mkdir()
    edge_exe = x86 / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    edge_exe.parent.mkdir(parents=True)
    edge_exe.write_text("x")
    chrome_exe = pf / "Google" / "Chrome" / "Application" / "chrome.exe"
    chrome_exe.parent.mkdir(parents=True)
    chrome_exe.write_text("x")

    monkeypatch.setattr(sari_browser, "IS_WIN", True)
    monkeypatch.setenv("ProgramFiles(x86)", str(x86))
    monkeypatch.setenv("ProgramFiles", str(pf))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    found = sari_browser.find_browser(preferred="edge")
    assert found == str(edge_exe)


def test_browser_setup_use_chrome_use_edge(monkeypatch):
    from desktop_control import browser_boost, settings
    from desktop_control.context import ToolContext

    monkeypatch.setattr(browser_boost, "sari_browser", __import__("desktop_control.sari_browser", fromlist=["x"]), raising=False)
    import desktop_control.sari_browser as sb
    monkeypatch.setattr(sb, "find_browser", lambda *a, **k: None)
    msg = browser_boost.setup(ToolContext(), "use_chrome")
    assert settings.get("browser_choice") == "chrome"
    assert "bulunamadi" in msg
    msg2 = browser_boost.setup(ToolContext(), "use_edge")
    assert settings.get("browser_choice") == "edge"
    settings.set_value("browser_choice", "otomatik")


def test_setting_api_browser_choice(monkeypatch):
    from sari_ui import api
    from desktop_control import settings

    class FakeUI:
        def write_log(self, m): pass
        def push_settings(self): pass
        def settings_payload(self): return {}
        muted = False

    res = api.setting(FakeUI(), {"key": "browser_choice", "value": "edge"})
    assert res["ok"] is True
    assert settings.get("browser_choice") == "edge"
    assert "Edge" in res["message"]
    settings.set_value("browser_choice", "chrome")


def test_web_store_search_declared_and_dispatch(monkeypatch):
    from desktop_control import sari_browser, toolset
    from desktop_control.context import ToolContext

    assert "web_store_search" in toolset.LIVE_TOOL_NAMES and "web_store_search" in toolset.AGENT_TOOL_NAMES

    class FakeBrowser:
        def chrome_store_search(self, query, limit=8):
            return [{"name": "Dark Reader", "desc": "Koyu tema", "url": "https://chromewebstore.google.com/detail/x", "icon": ""}]

    monkeypatch.setattr(sari_browser, "get", lambda: FakeBrowser())
    r = toolset.dispatch(ToolContext(), "web_store_search", {"query": "dark mode"})
    assert "Dark Reader" in r.text
    assert "GITHUB ACIK KAYNAK EKLENTILERI DEGIL" in r.text


def test_web_store_search_empty_result_is_explicit_not_silent(monkeypatch):
    from desktop_control import sari_browser, toolset
    from desktop_control.context import ToolContext

    class FakeBrowser:
        def chrome_store_search(self, query, limit=8):
            return []

    monkeypatch.setattr(sari_browser, "get", lambda: FakeBrowser())
    r = toolset.dispatch(ToolContext(), "web_store_search", {"query": "xyzzy123"})
    assert "sonuc bulunamadi" in r.text


def test_deliver_zip_tool_registered_and_dispatches(tmp_path, monkeypatch):
    from desktop_control import toolset, media_out
    from desktop_control.context import ToolContext

    assert "deliver_zip" in toolset.AGENT_TOOL_NAMES and "deliver_zip" in toolset.LIVE_TOOL_NAMES
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "main.py").write_text("print('hi')\n", encoding="utf-8")

    shown = []

    class FakeUI:
        def write_log(self, m): pass
        def show_file(self, path, caption="", who="s"):
            shown.append((path, caption, who))

    ctx = ToolContext(ui=FakeUI(), workspace=tmp_path)
    r = toolset.dispatch(ctx, "deliver_zip", {"source": str(proj), "name": "proj"})
    assert "ZIP" in r.text
    assert shown and shown[0][0].endswith(".zip")


def test_deliver_zip_missing_source():
    from desktop_control import media_out
    from desktop_control.context import ToolContext

    r = media_out.deliver_zip(ToolContext(), "/no/such/path/xyz")
    assert "yok" in r.text


def test_make_image_writes_generating_interim_log(monkeypatch):
    from desktop_control import media_out, design_tools
    from desktop_control.context import ToolContext

    monkeypatch.setattr(design_tools, "_gemini_image", lambda prompt, base=None: (None, "test-hata"))
    logs = []

    class FakeUI:
        def write_log(self, m): logs.append(m)

    r = media_out.make_image(ToolContext(ui=FakeUI()), "detaylı bir manzara tarifi")
    assert any("oluşturuluyor" in m for m in logs)
    assert "üretilemedi" in r.text


def test_attach_image_shows_in_user_bubble(monkeypatch, tmp_path):
    from sari_ui import api
    import base64

    shown = []

    class FakeUI:
        def show_image(self, path, caption="", who="s"):
            shown.append((path, caption, who))

    monkeypatch.setattr("desktop_control.context.default_workspace", lambda: tmp_path)
    png_1x1 = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    data_url = "data:image/png;base64," + base64.b64encode(png_1x1).decode()
    r = api.attach_image(FakeUI(), {"data": data_url})
    assert r["ok"] is True
    assert shown and shown[0][2] == "u"


def test_attach_doc_api_handler_shows_file_card(monkeypatch, tmp_path):
    from sari_ui import api

    shown = []

    class FakeUI:
        def show_file(self, path, caption="", who="s"):
            shown.append((path, caption, who))

    monkeypatch.setattr("desktop_control.context.default_workspace", lambda: tmp_path)
    assert "attach_doc" in api.HANDLERS
    r = api.attach_doc(FakeUI(), {"name": "notlar.txt", "text": "merhaba dunya"})
    assert r["ok"] is True
    assert shown and shown[0][2] == "u"
    from pathlib import Path as _P
    assert _P(r["path"]).read_text(encoding="utf-8") == "merhaba dunya"


def test_attach_doc_rejects_too_large():
    from sari_ui import api

    r = api.attach_doc(None, {"name": "x.txt", "text": "a" * (210 * 1024)})
    assert r["ok"] is False


def test_show_image_show_file_accept_who_param(tmp_path):
    from sari_ui.server import SariUI

    ui = SariUI.__new__(SariUI)
    ui._media = {}
    ui._chat = []

    class FakeBus:
        def __init__(self):
            self.events = []
        def publish(self, ch, payload):
            self.events.append((ch, payload))

    ui.bus = FakeBus()
    f = tmp_path / "x.png"
    f.write_bytes(b"\x89PNG\r\n")
    import time
    ui.show_image(str(f), "test", who="u")
    assert ui._chat[-1]["who"] == "u"
    f2 = tmp_path / "y.zip"
    f2.write_bytes(b"PK")
    ui.show_file(str(f2), "test2", who="u")
    assert ui._chat[-1]["who"] == "u"


def test_make_document_txt_format_supported(tmp_path, monkeypatch):
    """Build -45: toolset.py'nin make_document aciklamasi 'format=txt' sozu veriyordu ama kod
    bunu reddediyordu (kullanici 'metin belgesi istiyorum yine docx veriyor' sikayeti) - artik txt gercekten calisiyor."""
    from desktop_control import media_out as m
    from desktop_control.context import ToolContext
    monkeypatch.setattr(m, "out_dir", lambda sub: tmp_path)
    shown = []

    class UI:
        def write_log(self, t):
            pass

        def show_file(self, p, c=""):
            shown.append(p)
    ctx = ToolContext(task_id=None, say=lambda x: None, before_gui=lambda: None, log=lambda *a, **k: None, vision_ask=None, ui=UI())
    body = "# Başlık\n\nBu bir **şiir** denemesidir.\n\n- ilk mısra\n- ikinci mısra\n\nSon söz burada."
    for fmt in ("txt", "metin", "duz metin"):
        r = m.make_document(ctx, fmt, "Şiirim", body, "siir")
        assert "indirilebilir" in r.text, r.text
    assert len(shown) == 3
    p = shown[-1]
    assert p.endswith(".txt")
    text = open(p, encoding="utf-8").read()
    assert "Şiirim" in text and "**" not in text and "ilk mısra" in text
    # gecersiz bicim hala acikca reddediliyor (txt artik gecerli oldugu icin mesaj guncellendi)
    assert "txt" in m.make_document(ctx, "exe", "x", body).text.lower()


def test_main_py_ciktı_kurali_covers_text_vs_document_and_txt_format():
    """[CIKTI KURALI] artik toolset.py'nin make_document aciklamasinin atif yaptigi kurallari
    gercekten iceriyor: kisa metinler dosyaya cevrilmiyor, txt formati docx'e cevrilmiyor."""
    src = open("main.py", encoding="utf-8").read()
    assert "[METIN vs BELGE KURALI]" in src
    assert "format='txt'" in src
    assert "ASLA docx'e CEVIRME" in src


def test_voice_dsp_echo_threshold_raised_against_false_barge():
    """Build -45: kulaklik yokken SARI kendi sesini soz-kesme saniyor, cumle yarida kesiliyordu.
    Yanki esigi (ECHO_LEAK_COEF) ve ardisik kare sayisi (BARGE_FRAMES) yukseltilerek kisa yanki
    patlamalarinin artik yanlislikla soz kesme saymadigini dogrula."""
    from array import array

    import voice_dsp as vd
    assert vd.ECHO_LEAK_COEF >= 0.9
    assert vd.BARGE_FRAMES >= 7
    # SARI yuksek sesle konusurken (out_rms yuksek), mikrofona sizan orta duzey bir yanki
    # artik soz kesme olarak algilanmamali (eski 0.6 katsayida algilanirdi).
    p = vd.MicProcessor(barge_in=True)
    out_rms = 6000.0
    echo = array("h", [int(out_rms * 0.75)] * 800).tobytes()
    assert not any(p.process(echo, speaking=True, out_rms=out_rms)[1] for _ in range(20))


def test_sari_search_config_reads_sari_own_api_key(monkeypatch, tmp_path):
    """Build -46: eklenen SARI Smart Search paketi SARI'nin KENDI Ayarlar'ina girilmis
    anahtari kullanmali (ayri bir .env girisine gerek olmamali)."""
    import app_config
    monkeypatch.setattr(app_config, "CONFIG_PATH", tmp_path / "api_keys.json")
    app_config.save_app_config({"tavily_api_key": "sari_own_tavily_key"})
    from desktop_control.sari_search import config as sconf
    assert sconf.get("TAVILY_API_KEY") == "sari_own_tavily_key"


def test_smart_search_tool_registered_agent_only_and_honest_no_key(ctx):
    from desktop_control import toolset
    assert "smart_search" in toolset.AGENT_TOOL_NAMES
    assert "smart_search" not in toolset.LIVE_TOOL_NAMES   # price_research gibi: run_computer_task icinde kullanilir
    r = toolset.dispatch(ctx, "smart_search", {"text": "gebze 1+1 kiralik 10-20 bin"})
    assert "Tavily" in r.text or "tavily" in r.text.lower()


def test_indirim_takip_tool_registered_agent_and_live():
    from desktop_control import toolset
    assert "indirim_takip" in toolset.AGENT_TOOL_NAMES
    assert "indirim_takip" in toolset.LIVE_TOOL_NAMES


def test_discount_tracker_add_list_tag_crud_and_remove():
    from desktop_control import discount_tracker as dt
    r = dt.add("siyah spor ayakkabı", "tekstil")
    assert "takibine alindi" in r
    assert "zaten" in dt.add("siyah spor ayakkabı", "tekstil")
    items = dt.items()
    assert len(items) == 1 and items[0]["etiketler"] == ["tekstil"]
    iid = items[0]["id"]
    assert "henuz yok" in dt.listing()
    assert "eklendi" in dt.tag_add(iid, "elektronik")
    assert dt.items()[0]["etiketler"] == ["tekstil", "elektronik"]
    assert "zaten" in dt.tag_add(iid, "elektronik")
    assert "kaldirildi" in dt.tag_remove(iid, "elektronik")
    assert dt.items()[0]["etiketler"] == ["tekstil"]
    assert "yok" in dt.tag_remove(iid, "yokolan")
    assert "cikarildi" in dt.remove(iid)
    assert dt.items() == []
    assert "kimlikte" in dt.remove("yok_boyle_id")


def test_discount_tracker_run_dispatch_covers_all_kinds():
    from desktop_control import discount_tracker as dt
    assert dt.run("ekle", {"ad": "laptop", "tag": "elektronik"}).find("takibine") >= 0
    assert "Gecerli kind" in dt.run("bilinmeyen", {})
    iid = dt.items()[0]["id"]
    assert "laptop" in dt.run("liste", {})
    assert dt.run("etiket_ekle", {"id": iid, "tag": "oyun"}).find("eklendi") >= 0
    assert dt.run("etiket_sil", {"id": iid, "tag": "oyun"}).find("kaldirildi") >= 0


def test_discount_tracker_check_all_no_key_is_honest(monkeypatch):
    from desktop_control import discount_tracker as dt, web_research
    monkeypatch.setattr(web_research, "active_providers", lambda: [])
    dt.add("test urun")
    ozet, hits = dt.check_all()
    assert hits == []
    assert "anahtar" in ozet.lower()


def test_discount_tracker_check_all_detects_price_drop_not_on_first_check(monkeypatch):
    """Ilk taramada sadece referans fiyat kaydedilir (indirim SAYILMAZ); ikinci taramada fiyat
    belirgin dusunce (>=%12) gercek bir 'indirim bulundu' olayi tetiklenir."""
    from desktop_control import discount_tracker as dt, web_research

    monkeypatch.setattr(web_research, "active_providers", lambda: ["Tavily"])
    monkeypatch.setattr(web_research, "_key", lambda name: "fake" if name == "tavily_api_key" else "")

    price_box = {"v": 1000.0}

    def fake_tavily(query, n=8):
        return [{"title": f"Urun {int(price_box['v'])} TL", "url": "https://ornek.com/urun", "snippet": "", "source": "Tavily"}]

    monkeypatch.setattr(web_research, "_PROVIDERS", (("tavily_api_key", fake_tavily),))

    dt.add("test urun 2")
    ozet1, hits1 = dt.check_all()
    assert hits1 == [], "ilk taramada henuz karsilastirma yok, indirim sayilmamali"
    assert dt.items()[0]["en_dusuk_fiyat"] == 1000.0

    price_box["v"] = 800.0   # %20 dustu -> esigin (%12) uzerinde, indirim sayilmali
    ozet2, hits2 = dt.check_all()
    assert len(hits2) == 1 and "test urun 2" in hits2[0]["ad"]
    assert dt.items()[0]["en_dusuk_fiyat"] == 800.0


def test_scheduler_indirim_watch_self_removes_when_no_tracked_items():
    from desktop_control import scheduler

    class M:
        def _log(self, t): pass
        def _notify_live(self, t): pass

    sch = scheduler.Scheduler(M())
    job = {"id": "jX", "kind": "indirim_watch", "every": 1800.0, "next": 0}
    with scheduler._lock:
        scheduler._save([job])
    sch._watch_indirim(job)
    assert scheduler._load() == []


def test_scheduler_indirim_watch_notifies_on_hit(monkeypatch):
    from desktop_control import scheduler, discount_tracker as dt

    dt.add("izlenen urun")
    fired = []

    class M:
        def _log(self, t): fired.append(("log", t))
        def _notify_live(self, t): fired.append(("live", t))

    monkeypatch.setattr(dt, "check_all", lambda: ("ozet metni", [{"ad": "izlenen urun", "mesaj": "indirim var"}]))
    sch = scheduler.Scheduler(M())
    sch._watch_indirim({"id": "jY", "kind": "indirim_watch"})
    assert any(k == "live" and "INDIRIM BULUNDU" in t for k, t in fired)
    assert any(k == "log" for k, t in fired)


def test_api_indirim_handlers_registered_and_roundtrip():
    from sari_ui import api
    for name in ("indirim_list", "indirim_add", "indirim_remove", "indirim_tag_add", "indirim_tag_remove", "indirim_check_now"):
        assert name in api.HANDLERS

    class UI:
        pass
    r = api.indirim_add(UI(), {"ad": "api test urun", "tag": "market"})
    assert r["ok"] is True and len(r["items"]) == 1
    iid = r["items"][0]["id"]
    r2 = api.indirim_list(UI(), {})
    assert r2["ok"] is True and len(r2["items"]) == 1
    r3 = api.indirim_tag_add(UI(), {"id": iid, "tag": "elektronik"})
    assert r3["ok"] is True
    r4 = api.indirim_remove(UI(), {"id": iid})
    assert r4["ok"] is True and r4["items"] == []


def test_single_instance_and_updater_already_in_place():
    """Tek pencere sistemi (mutex + acquire_single_instance) ve otomatik guncelleme (updater.check/apply)
    build -47 ONCESINDEN beri zaten var; burada sadece dokunulmadigini/var oldugunu dogruluyoruz."""
    from actions import platform_utils
    from desktop_control import updater

    assert hasattr(platform_utils, "acquire_single_instance")
    assert hasattr(updater, "check") and hasattr(updater, "apply") and hasattr(updater, "update_status")


def test_task_center_snapshot_reflects_real_background_process():
    from desktop_control import proc_tools, task_center

    class FakeProc:
        def __init__(self, rc):
            self._rc = rc
        def poll(self):
            return self._rc

    with proc_tools._bg_lock:
        proc_tools._bg[99991] = {"proc": FakeProc(None), "command": "derleme calisiyor", "log": "x", "logf": None}
        proc_tools._bg[99992] = {"proc": FakeProc(0), "command": "kurulum bitti", "log": "x", "logf": None}
        proc_tools._bg[99993] = {"proc": FakeProc(1), "command": "indirme hata verdi", "log": "x", "logf": None}
    try:
        rows = {r["pid"]: r for r in task_center.snapshot()}
        assert rows[99991]["status"] == "calisiyor"
        assert rows[99992]["status"] == "tamam"
        assert rows[99993]["status"] == "hata"
    finally:
        with proc_tools._bg_lock:
            for pid in (99991, 99992, 99993):
                proc_tools._bg.pop(pid, None)


def test_task_center_notifies_once_on_background_completion_and_error():
    from desktop_control import proc_tools, task_center

    class FakeProc:
        def __init__(self, rc):
            self._rc = rc
        def poll(self):
            return self._rc

    task_center.reset_reported_for_tests()
    fired = []

    class M:
        def _log(self, t): fired.append(("log", t))
        def _notify_live(self, t): fired.append(("live", t))

    with proc_tools._bg_lock:
        proc_tools._bg[88881] = {"proc": FakeProc(0), "command": "derleme bitti ok", "log": "x", "logf": None}
        proc_tools._bg[88882] = {"proc": FakeProc(1), "command": "kurulum hatali", "log": "x", "logf": None}
    try:
        task_center.poll_and_notify(M())
        assert any(k == "live" and "GOREV TAMAMLANDI" in t for k, t in fired)
        assert any(k == "live" and "GOREV HATA" in t for k, t in fired)
        fired.clear()
        task_center.poll_and_notify(M())
        assert fired == []   # ayni biten islem IKINCI KEZ bildirilmez
    finally:
        with proc_tools._bg_lock:
            for pid in (88881, 88882):
                proc_tools._bg.pop(pid, None)
        task_center.reset_reported_for_tests()


def test_scheduler_tick_polls_task_center(monkeypatch):
    from desktop_control import scheduler, task_center

    called = []
    monkeypatch.setattr(task_center, "poll_and_notify", lambda m: called.append(m))

    class M:
        def _log(self, t): pass
        def _notify_live(self, t): pass

    sch = scheduler.Scheduler(M())
    sch.tick(now=0)
    assert len(called) == 1


def test_windows_snapshot_honest_on_non_windows():
    from desktop_control import task_center

    ok, rows = task_center.windows_snapshot()
    # Sandbox Linux'ta calisir: Windows olmadigi icin durustce False donmeli, sahte veri UYDURULMAMALI.
    assert ok is False
    assert isinstance(rows, str) and rows


def test_api_tasks_includes_background_and_update_status():
    from sari_ui import api

    class UI:
        pass
    r = api.tasks(UI(), {})
    assert r["ok"] is True
    assert "background" in r and isinstance(r["background"], list)
    assert "update" in r and "busy" in r["update"]


def test_api_windows_list_registered_and_honest():
    from sari_ui import api

    assert "windows_list" in api.HANDLERS

    class UI:
        pass
    r = api.windows_list(UI(), {})
    assert r["ok"] is False
    assert "error" in r


def test_surum_bilgisi_tool_registered_and_reads_real_changelog(ctx):
    from desktop_control import toolset

    assert "surum_bilgisi" in toolset.AGENT_TOOL_NAMES
    assert "surum_bilgisi" in toolset.LIVE_TOOL_NAMES
    out = toolset.dispatch(ctx, "surum_bilgisi", {"kind": "son_guncelleme"})
    text = out if isinstance(out, str) else getattr(out, "text", str(out))
    assert "Build" in text or "bulunamadi" in text.lower()


def test_version_info_parses_oku_beni_build_history():
    from desktop_control import version_info

    h = version_info.history(3)
    assert isinstance(h, list)
    if h:
        assert "build" in h[0] and "lines" in h[0]


def test_updater_apply_rolls_back_on_failure(tmp_path, monkeypatch):
    from desktop_control import updater
    import zipfile

    root = tmp_path / "root"
    sistem = root / "sistem"
    sistem.mkdir(parents=True)
    (sistem / "main.py").write_text("eski main", encoding="utf-8")
    (sistem / "version.py").write_text("eski version", encoding="utf-8")
    (sistem / "degismeyecek.py").write_text("degismeyecek eski icerik", encoding="utf-8")

    monkeypatch.setattr(updater, "ROOT", root)
    monkeypatch.setattr(updater, "APP_DIR", sistem)

    zp = tmp_path / "SARI_update.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("sistem/main.py", "yeni main")
        z.writestr("sistem/version.py", "yeni version")
        z.writestr("sistem/degismeyecek.py", "yeni icerik")

    def fake_download(url, dest):
        if "sha" in str(dest):
            import hashlib
            dest.write_text(hashlib.sha256(zp.read_bytes()).hexdigest(), encoding="utf-8")
        else:
            dest.write_bytes(zp.read_bytes())

    real_copy2 = updater.shutil.copy2
    calls = {"n": 0}

    def flaky_copy2(src, dst):
        calls["n"] += 1
        if calls["n"] == 3:   # bir kac dosya kopyalandiktan SONRA patlat
            raise OSError("simulated disk error")
        return real_copy2(src, dst)

    monkeypatch.setattr(updater, "_download", fake_download)
    monkeypatch.setattr(updater.shutil, "copy2", flaky_copy2)

    ok, msg = updater.apply({"asset_url": "http://x/SARI_update.zip", "sha_url": "http://x/sha",
                             "build": "2026.1.1-999"})
    assert ok is False
    assert "GERI ALINDI" in msg
    # geri alinan dosyalar ESKI icerigiyle kalmis olmali (bozulmamali)
    assert (sistem / "degismeyecek.py").read_text(encoding="utf-8") == "degismeyecek eski icerik"


def test_clear_chat_api_and_server_clears_and_publishes():
    from sari_ui import api

    assert "clear_chat" in api.HANDLERS

    class Bus:
        def __init__(self): self.events = []
        def publish(self, t, d): self.events.append((t, d))

    class UI:
        def __init__(self):
            import collections
            self._chat = collections.deque(maxlen=300)
            self._chat.append({"who": "u", "text": "merhaba", "ts": "10:00"})
            self.bus = Bus()
        def clear_chat(self):
            self._chat.clear()
            self.bus.publish("chat_cleared", {})

    ui = UI()
    assert len(ui._chat) == 1
    r = api.clear_chat(ui, {})
    assert r["ok"] is True
    assert len(ui._chat) == 0
    assert any(t == "chat_cleared" for t, _ in ui.bus.events)


def test_guncelleme_tool_registered_agent_and_live():
    from desktop_control import toolset

    assert "guncelleme" in toolset.AGENT_TOOL_NAMES
    assert "guncelleme" in toolset.LIVE_TOOL_NAMES


def test_guncelleme_honest_when_no_update_repo_configured(ctx, monkeypatch):
    from desktop_control import toolset, settings

    monkeypatch.setattr(settings, "get", lambda k, d=None: "" if k == "update_repo" else d)
    out = toolset.dispatch(ctx, "guncelleme", {"kind": "kontrol_et"})
    text = out if isinstance(out, str) else getattr(out, "text", str(out))
    assert "guncelleme kaynagi" in text.lower() or "ayarlanmamis" in text.lower()


# ── Build -61: arka planda otomatik guncelleme (Tam Yetki acikken sormadan kur) ────────────
def test_updater_start_background_passes_full_info_dict_to_notify(monkeypatch):
    """notify artik sadece (msg, build) degil, apply() icin hazir TAM info sozlugunu de alir —
    aksi halde arka plan dongusu bir sey kuramaz, sadece haber verebilirdi."""
    import threading
    from desktop_control import updater, settings as settings_mod

    captured = {}

    def fake_check(repo):
        return {"ok": True, "newer": True, "build": "2026.12.14-61", "asset_url": "u", "sha_url": "s"}

    def fake_notify(msg, build, info):
        captured["msg"] = msg
        captured["build"] = build
        captured["info"] = info
        raise SystemExit      # dongunun testte sonsuza kadar donmemesi icin aninda cik

    monkeypatch.setattr(updater, "check", fake_check)
    monkeypatch.setattr(settings_mod, "get", lambda k, d=None: "yamannerhan/erhann" if k == "update_repo" else True)
    monkeypatch.setattr(updater.time, "sleep", lambda s: None)

    t = threading.Thread(target=updater.start_background, args=(fake_notify,), daemon=True)
    t.start()
    t.join(3)
    assert captured.get("build") == "2026.12.14-61"
    assert captured.get("info", {}).get("asset_url") == "u"      # apply() icin gereken alanlar info'da


def test_manager_auto_update_installs_silently_when_full_control_on(monkeypatch):
    """Tam Yetki acikken yeni surum bulununca SORMADAN indirilip kurulmali (ve yeniden baslatilmali) —
    kullanicinin 'guncelleme geldiginde otomatik indirip acsin' istegi."""
    import threading
    from desktop_control import manager as mgr, safety, updater

    captured = {}

    def fake_start_background(notify):
        captured["notify"] = notify

    monkeypatch.setattr(updater, "start_background", fake_start_background)
    monkeypatch.setattr(mgr.DesktopController, "_api_key", staticmethod(lambda: "K"))
    c = mgr.DesktopController(None, None)
    assert "notify" in captured

    monkeypatch.setattr(safety, "full_control_allows", lambda reason: True)
    applied = {}
    done = threading.Event()

    def fake_apply(info, log=lambda s: None):
        applied["info"] = info
        log("3 dosya guncellendi")
        done.set()
        return True, "3 dosya guncellendi (2026.12.14-61)."

    def fake_restart():
        applied["restarted"] = True

    monkeypatch.setattr(updater, "apply", fake_apply)
    monkeypatch.setattr(updater, "restart", fake_restart)

    info = {"build": "2026.12.14-61", "asset_url": "u", "sha_url": "s"}
    captured["notify"]("Yeni SARI sürümü var: 2026.12.14-61.", "2026.12.14-61", info)
    assert done.wait(3)
    assert applied.get("info") is info          # dogrudan apply() cagrildi, tekrar indirme/kontrol yapilmadi
    assert applied.get("restarted") is True      # otomatik yeniden baslatildi, kullaniciya sorulmadi


def test_manager_auto_update_only_notifies_when_full_control_off(monkeypatch):
    """Tam Yetki KAPALIYSA guncelleme hala GERI DONMESI ZOR bir sistem degisikligi — otomatik kurulmamali,
    sadece sohbette/UI'da haber verilmeli (mevcut 'Guncelle' dugmesi yolu)."""
    from desktop_control import manager as mgr, safety, updater

    captured = {}
    monkeypatch.setattr(updater, "start_background", lambda notify: captured.setdefault("notify", notify))
    monkeypatch.setattr(mgr.DesktopController, "_api_key", staticmethod(lambda: "K"))

    class Bus:
        def __init__(self): self.events = []
        def publish(self, t, d): self.events.append((t, d))

    class UI:
        def __init__(self):
            self.logs = []
            self.bus = Bus()
        def write_log(self, s): self.logs.append(s)

    ui = UI()
    c = mgr.DesktopController(ui, None)

    monkeypatch.setattr(safety, "full_control_allows", lambda reason: False)
    applied = {"called": False}
    monkeypatch.setattr(updater, "apply", lambda info, log=lambda s: None: applied.__setitem__("called", True) or (True, "x"))

    info = {"build": "2026.12.14-61", "asset_url": "u", "sha_url": "s"}
    captured["notify"]("Yeni SARI sürümü var: 2026.12.14-61.", "2026.12.14-61", info)
    assert applied["called"] is False
    assert any("Güncelle" in m for m in ui.logs)
    assert any(t == "update" and d.get("build") == "2026.12.14-61" for t, d in ui.bus.events)


def test_guncelleme_kontrol_et_reports_newer_without_installing(ctx, monkeypatch):
    from desktop_control import toolset, settings, updater

    monkeypatch.setattr(settings, "get", lambda k, d=None: "yamannerhan/erhann" if k == "update_repo" else d)
    monkeypatch.setattr(updater, "check", lambda repo: {"ok": True, "newer": True, "build": "2026.1.1-999"})
    applied = []
    monkeypatch.setattr(updater, "apply", lambda *a, **k: applied.append(1))
    out = toolset.dispatch(ctx, "guncelleme", {"kind": "kontrol_et"})
    text = out if isinstance(out, str) else getattr(out, "text", str(out))
    assert "2026.1.1-999" in text
    assert applied == []   # sadece kontrol etti, KURMADI


def test_guncelleme_kur_requires_confirmation_and_applies(ctx, monkeypatch):
    from desktop_control import toolset, settings, updater

    settings.set_value("full_control", True)   # CONFIRM gate'i otomatik onaylasin (testte)
    monkeypatch.setattr(settings, "get", lambda k, d=None: "yamannerhan/erhann" if k == "update_repo" else (True if k == "full_control" else d))
    monkeypatch.setattr(updater, "check", lambda repo: {"ok": True, "newer": True, "build": "2026.1.1-999"})
    monkeypatch.setattr(updater, "apply", lambda info, log=None: (True, "5 dosya guncellendi."))
    restarted = []
    monkeypatch.setattr(updater, "restart", lambda: restarted.append(1))
    out = toolset.dispatch(ctx, "guncelleme", {"kind": "kur"})
    text = out if isinstance(out, str) else getattr(out, "text", str(out))
    assert "guncellendi" in text.lower()
    assert restarted == [1]


def test_store_mark_stale_running_as_interrupted_returns_count(ctx):
    from desktop_control import store
    import time

    with store._conn() as c:
        c.execute("INSERT INTO tasks (goal, status, started) VALUES (?, 'running', ?)", ("test gorev", time.time()))
    n = store.mark_stale_running_as_interrupted()
    assert n >= 1
    rows = store.recent_tasks(5)
    assert any(r["status"] == "interrupted" for r in rows)


def test_manager_source_notifies_about_interrupted_tasks_on_startup():
    """Build -47: yarim kalan gorevler artik SADECE veritabaninda isaretlenmiyor, kullaniciya da
    acilista SOYLENIYOR (onceden sessizce isaretleniyordu, kullanici fark etmiyordu)."""
    src = open("desktop_control/manager.py", encoding="utf-8").read()
    i = src.find("mark_stale_running_as_interrupted()")
    assert i != -1
    body = src[i:i + 300]
    assert "_log(" in body


def test_onboard_js_update_button_has_single_confirmation_path():
    """Build -47 ONCESI: tarayici confirm() + sunucu safety.confirm() CIFT onay istiyordu, bu da
    'Guncelle' dugmesinin hicbir sey yapmiyormus gibi takili kalmasina (sessizce reddedilmesine)
    yol aciyordu. Artik SADECE sunucunun gercek onay penceresi var."""
    src = open("sari_ui/web/onboard.js", encoding="utf-8").read()
    i = src.find("async function doUpdate()")
    assert i != -1
    body = src[i:i + 400]
    assert "if (!confirm(" not in body
    assert "update_apply" in body


def test_ai_status_classifies_gemini_errors_honestly():
    from desktop_control import ai_status

    assert ai_status._classify_error("429 RESOURCE_EXHAUSTED: quota exceeded") == "KOTA/HIZ SINIRI"
    assert ai_status._classify_error("401 UNAUTHORIZED: API key not valid") == "YETKILENDIRME (API anahtari)"
    assert ai_status._classify_error("Connection timed out") == "BAGLANTI"
    assert ai_status._classify_error("404 model not found") == "MODEL"
    assert ai_status._classify_error("garip bir sey") == "BILINMEYEN"


def test_provider_status_includes_hardware_based_model_recommendation():
    from sari_ui import api

    class UI:
        pass
    r = api.provider_status(UI(), {})
    assert r["ok"] is True
    assert "recommended_model" in r and "hw_level" in r and "recommended_model_ready" in r


def test_ollama_install_bg_registered_and_honest_when_already_installed(monkeypatch):
    from sari_ui import api
    from desktop_control import ollama_tools

    assert "ollama_install_bg" in api.HANDLERS
    assert "ollama_model_bg" in api.HANDLERS
    monkeypatch.setattr(ollama_tools, "installed", lambda: True)

    class UI:
        def write_log(self, t): pass
    class C:
        pass

    monkeypatch.setattr(api, "_controller", lambda ui: C())
    r = api.ollama_install_bg(UI(), {})
    assert r["ok"] is True
    assert "zaten kurulu" in r["message"].lower()


def test_ollama_model_bg_requires_ollama_installed_first(monkeypatch):
    from sari_ui import api
    from desktop_control import ollama_tools

    monkeypatch.setattr(ollama_tools, "installed", lambda: False)

    class UI:
        def write_log(self, t): pass
    class C:
        pass

    monkeypatch.setattr(api, "_controller", lambda ui: C())
    r = api.ollama_model_bg(UI(), {})
    assert r["ok"] is False
    assert "once" in r["error"].lower() or "önce" in r["error"].lower()


def test_ollama_install_bg_runs_in_background_and_logs_result(monkeypatch):
    from sari_ui import api
    from desktop_control import ollama_tools
    import time

    monkeypatch.setattr(ollama_tools, "installed", lambda: False)
    monkeypatch.setattr(ollama_tools, "install", lambda ctx: "Ollama kuruldu (sahte test).")
    logged = []

    class UI:
        def write_log(self, t): logged.append(t)
    class C:
        pass

    monkeypatch.setattr(api, "_controller", lambda ui: C())
    r = api.ollama_install_bg(UI(), {})
    assert r["ok"] is True
    assert "baslatildi" in r["message"].lower() or "başlatıldı" in r["message"].lower()
    for _ in range(50):
        if logged:
            break
        time.sleep(0.05)
    assert any("kuruldu" in t.lower() for t in logged)


def test_software_center_categories_and_category_apps():
    from desktop_control import software_center as sc

    cats = sc.categories()
    assert any(c["key"] == "coding" for c in cats)
    apps = sc.category_apps("coding")
    assert any(a["id"] == "Microsoft.VisualStudioCode" for a in apps)
    assert sc.category_apps("bilinmeyen-kategori") == []


def test_software_center_parse_table_handles_variable_padding():
    from desktop_control import software_center as sc

    sample = (
        "Name                 Id                          Version\n"
        "-----------------------------------------------------------\n"
        "Visual Studio Code   Microsoft.VisualStudioCode   1.95.0\n"
        "Git                  Git.Git                      2.47.0\n"
    )
    rows = sc._parse_table(sample)
    assert {"id": "Microsoft.VisualStudioCode", "name": "Visual Studio Code", "version": "1.95.0", "source": ""} in rows
    assert any(r["id"] == "Git.Git" and r["version"] == "2.47.0" for r in rows)


def test_software_center_honest_off_windows(monkeypatch):
    from desktop_control import software_center as sc

    monkeypatch.setattr(sc, "IS_WIN", False)
    assert sc.search("vlc") == []
    assert sc.installed() == []
    assert "yalnizca Windows" in sc.install(None, "VideoLAN.VLC")


def test_software_center_install_requires_confirmation_and_records_history(ctx, monkeypatch):
    from desktop_control import software_center as sc, safety

    monkeypatch.setattr(sc, "IS_WIN", True)
    monkeypatch.setattr(sc, "_run_winget", lambda args, timeout=120: (0, "Basariyla kuruldu"))
    safety.set_confirm_handler(lambda title, msg: True)
    msg = sc.install(ctx, "VideoLAN.VLC", "VLC")
    assert "kuruldu" in msg.lower()
    hist = sc.history(5)
    assert hist and hist[0]["id"] == "VideoLAN.VLC" and hist[0]["ok"] is True


def test_software_center_install_denied_when_not_confirmed(ctx, monkeypatch):
    from desktop_control import software_center as sc, safety, settings

    monkeypatch.setattr(sc, "IS_WIN", True)
    monkeypatch.setattr(sc, "_run_winget", lambda args, timeout=120: (0, "kuruldu"))
    settings.set_value("full_control", False)
    safety.set_confirm_handler(lambda title, msg: False)
    msg = sc.install(ctx, "VideoLAN.VLC", "VLC")
    assert "onaylanmadi" in msg.lower()
    hist = sc.history(5)
    assert hist and hist[0]["ok"] is False


def test_software_center_upgrade_all_vs_single(ctx, monkeypatch):
    from desktop_control import software_center as sc, safety

    monkeypatch.setattr(sc, "IS_WIN", True)
    calls = []

    def fake_run(args, timeout=120):
        calls.append(args)
        return 0, "ok"

    monkeypatch.setattr(sc, "_run_winget", fake_run)
    safety.set_confirm_handler(lambda title, msg: True)
    sc.upgrade(ctx, "")
    assert "--all" in calls[-1]
    sc.upgrade(ctx, "Git.Git")
    assert "--id" in calls[-1] and "Git.Git" in calls[-1]


def test_software_center_dispatch_registered_agent_and_live():
    from desktop_control import toolset

    assert "software_center" in toolset.AGENT_TOOL_NAMES
    assert "software_center" in toolset.LIVE_TOOL_NAMES


def test_software_center_run_dispatches_kinds(ctx, monkeypatch):
    from desktop_control import software_center as sc

    assert "coding" in sc.run(ctx, "kategoriler")
    assert "Microsoft.VisualStudioCode" in sc.run(ctx, "kategori", "coding")
    assert sc.run(ctx, "gecersiz-tur").startswith("Gecersiz tur")


def test_software_api_handlers_registered_and_work(monkeypatch):
    from sari_ui import api
    from desktop_control import software_center as sc

    for n in ("software_categories", "software_category_apps", "software_search", "software_upgrades",
              "software_history", "software_install_bg", "software_uninstall_bg", "software_upgrade_bg"):
        assert n in api.HANDLERS

    class UI:
        def write_log(self, t): pass

    r = api.software_categories(UI(), {})
    assert r["ok"] is True and any(c["key"] == "coding" for c in r["items"])

    monkeypatch.setattr(sc, "IS_WIN", False)
    r = api.software_search(UI(), {"q": "vlc"})
    assert r["ok"] is False


def test_software_install_bg_requires_id_and_controller(monkeypatch):
    from sari_ui import api

    class UI:
        def write_log(self, t): pass
    class C:
        pass

    monkeypatch.setattr(api, "_controller", lambda ui: None)
    r = api.software_install_bg(UI(), {"id": "VideoLAN.VLC"})
    assert r["ok"] is False

    monkeypatch.setattr(api, "_controller", lambda ui: C())
    r = api.software_install_bg(UI(), {"id": ""})
    assert r["ok"] is False


def test_store_follows_crud():
    from desktop_control import store

    fid = store.start_follow("Claude", "kod yazma")
    row = store.get_follow(fid)
    assert row["status"] == "CALISIYOR" and row["hint"] == "Claude"
    store.update_follow(fid, status="TAMAMLANDI", last_line="bitti")
    row = store.get_follow(fid)
    assert row["status"] == "TAMAMLANDI" and row["last_line"] == "bitti"
    assert any(r["id"] == fid for r in store.list_follows(active_only=True))
    store.stop_follow(fid)
    assert not any(r["id"] == fid for r in store.list_follows(active_only=True))
    assert any(r["id"] == fid for r in store.list_follows(active_only=False))


def test_screen_follow_honest_off_windows(monkeypatch):
    from desktop_control import screen_follow as sf

    monkeypatch.setattr(sf, "IS_WIN", False)

    class Mgr:
        pass

    msg = sf.start(None, "Claude")
    assert "yalnizca Windows" in msg
    sf.poll(Mgr())  # should no-op without error


def test_screen_follow_start_window_not_found_is_honest(monkeypatch):
    from desktop_control import screen_follow as sf, store

    monkeypatch.setattr(sf, "IS_WIN", True)
    monkeypatch.setattr(sf, "_find_window", lambda hint: None)
    msg = sf.start(None, "Claude")
    assert "bulamadim" in msg.lower() or "bulunamad" in msg.lower()
    assert store.list_follows(active_only=True) == []


def test_screen_follow_start_finds_window_and_persists(monkeypatch):
    from desktop_control import screen_follow as sf, store

    monkeypatch.setattr(sf, "IS_WIN", True)
    monkeypatch.setattr(sf, "_find_window", lambda hint: {"title": "Claude - Chrome", "process": "chrome.exe"})
    msg = sf.start(None, "claude", "kod yazma")
    assert "basladi" in msg.lower()
    rows = store.list_follows(active_only=True)
    assert len(rows) == 1 and rows[0]["hint"] == "claude"


def test_screen_follow_poll_window_missing_marks_kontrol_edilemiyor(monkeypatch):
    from desktop_control import screen_follow as sf, store

    monkeypatch.setattr(sf, "IS_WIN", True)
    fid = store.start_follow("Steam", "indirme")
    sf._runtime[fid] = {"next_check": 0, "stuck_strikes": 0}
    monkeypatch.setattr(sf, "_find_window", lambda hint: None)

    class Mgr:
        def _vision_ask(self, *a, **k): raise AssertionError("cagrilmamali")
        def _notify_live(self, *a, **k): pass

    sf.poll(Mgr())
    row = store.get_follow(fid)
    assert row["status"] == "KONTROL_EDILEMIYOR"


def test_screen_follow_poll_marks_completed_and_notifies_once(monkeypatch):
    from desktop_control import screen_follow as sf, store

    monkeypatch.setattr(sf, "IS_WIN", True)
    fid = store.start_follow("Claude", "kod yazma")
    sf._runtime[fid] = {"next_check": 0, "stuck_strikes": 0}
    monkeypatch.setattr(sf, "_find_window", lambda hint: {"title": "Claude", "process": "chrome.exe"})
    monkeypatch.setattr(sf, "_classify", lambda manager, win, prev: ("TAMAMLANDI", "Kod yazma bitti"))
    notified = []

    class Mgr:
        def _vision_ask(self, *a, **k): return "{}"
        def _notify_live(self, text): notified.append(text)

    sf.poll(Mgr())
    row = store.get_follow(fid)
    assert row["status"] == "TAMAMLANDI"
    assert len(notified) == 1 and "bitti" in notified[0].lower() or "Kod yazma" in notified[0]
    assert not any(r["id"] == fid for r in store.list_follows(active_only=True))


def test_screen_follow_poll_vision_failure_does_not_fabricate_status(monkeypatch):
    from desktop_control import screen_follow as sf, store

    monkeypatch.setattr(sf, "IS_WIN", True)
    fid = store.start_follow("Claude", "kod yazma")
    sf._runtime[fid] = {"next_check": 0, "stuck_strikes": 0}
    monkeypatch.setattr(sf, "_find_window", lambda hint: {"title": "Claude", "process": "chrome.exe"})
    monkeypatch.setattr(sf, "_classify", lambda manager, win, prev: None)

    class Mgr:
        def _notify_live(self, *a, **k): raise AssertionError("bildirim gonderilmemeli")

    sf.poll(Mgr())
    row = store.get_follow(fid)
    assert row["status"] == "CALISIYOR"  # degismedi
    assert "okunamadi" in (row.get("error") or "").lower()


def test_screen_follow_run_dispatches_kinds():
    from desktop_control import screen_follow as sf

    out = sf.run(None, "liste", {})
    assert "takip" in out.lower()
    assert sf.run(None, "gecersiz", {}).startswith("Gecersiz tur")
    assert "gecerli bir takip id" in sf.run(None, "durum", {}).lower()


def test_screen_follow_toolset_and_api_registered():
    from desktop_control import toolset
    from sari_ui import api

    assert "screen_follow" in toolset.AGENT_TOOL_NAMES
    assert "screen_follow" in toolset.LIVE_TOOL_NAMES
    assert "follow_list" in api.HANDLERS

    class UI:
        pass
    r = api.follow_list(UI(), {})
    assert r["ok"] is True and r["items"] == []


def test_scheduler_tick_polls_screen_follow():
    import inspect
    from desktop_control import scheduler

    src = inspect.getsource(scheduler.Scheduler.tick)
    assert "screen_follow.poll" in src


def test_chatgpt_pkce_and_host_id(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    v, c = cg._pkce()
    assert v and c and v != c
    h1 = cg._host_id()
    h2 = cg._host_id()
    assert h1 == h2 and h1.startswith("urn:uuid:")


def test_chatgpt_host_id_migrates_old_invalid_format(monkeypatch):
    """Eski (bicim-disi) 'sari_...' host_id degerleri, OpenAI'nin gercek yetkilendirme
    ucunun 'invalid_authorize_request' (param=ext_agent_host_id) ile reddettigi
    deger olduklari icin otomatik olarak gecerli 'urn:uuid:' bicimine gecirilmelidir."""
    from desktop_control import chatgpt_oauth as cg
    from desktop_control import secrets_store

    secrets_store.put("chatgpt_host_id", "sari_deadbeefdeadbeef")
    hid = cg._host_id()
    assert hid.startswith("urn:uuid:")
    assert hid == cg._host_id()


def test_chatgpt_status_reports_none_when_nothing_stored():
    from desktop_control import chatgpt_oauth as cg

    s = cg.status()
    assert s == {"connected": False, "has_api_key": False, "connected_since": 0.0, "mode": "none"}


def test_chatgpt_set_and_clear_api_key():
    from desktop_control import chatgpt_oauth as cg

    assert cg.set_api_key("").lower().startswith("hata")
    msg = cg.set_api_key("sk-test-123")
    assert "kaydedildi" in msg.lower()
    s = cg.status()
    assert s["has_api_key"] is True and s["mode"] == "api_key"
    assert "silindi" in cg.clear_api_key().lower()
    assert cg.status()["has_api_key"] is False


def test_chatgpt_connect_state_mismatch_is_rejected(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    class FakeSrv:
        def __init__(self, *a, **k):
            self.result = None
            self.server_address = ("127.0.0.1", 12345)
        def handle_request(self):
            self.result = {"state": "wrong-state", "code": "abc"}
        def server_close(self):
            pass

    monkeypatch.setattr(cg.http.server, "HTTPServer", FakeSrv)
    monkeypatch.setattr(cg.webbrowser, "open", lambda url: True)
    msg = cg.connect(timeout=2.0)
    assert "Guvenlik hatasi" in msg
    assert cg.status()["connected"] is False


def test_chatgpt_connect_timeout_offers_manual_url(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    class FakeSrv:
        def __init__(self, *a, **k):
            self.result = None
            self.server_address = ("127.0.0.1", 12345)
        def handle_request(self):
            pass
        def server_close(self):
            pass

    monkeypatch.setattr(cg.http.server, "HTTPServer", FakeSrv)
    monkeypatch.setattr(cg.webbrowser, "open", lambda url: False)
    msg = cg.connect(timeout=0.1)
    assert "zaman asimina" in msg.lower()
    assert "http" in msg  # manuel adres verildi


def test_chatgpt_authorize_url_params_match_openai_spec(monkeypatch):
    """Gercek OpenAI kullanicisi 'Invalid authorize request' (param=ext_agent_host_id)
    hatasi aldi; neden, eski host_id'nin OpenAI'nin bekledigi 'urn:uuid:' bicimine
    uymamasiydi. Bu test, uretilen yetkilendirme (authorize) URL'sinin OpenAI'nin
    resmi parametre setiyle (developers.openai.com/siwc) eslestigini kilitler."""
    from urllib.parse import urlparse, parse_qs
    from desktop_control import chatgpt_oauth as cg

    class FakeSrv:
        def __init__(self, *a, **k):
            self.result = None
            self.server_address = ("127.0.0.1", 12345)
        def handle_request(self):
            pass
        def server_close(self):
            pass

    captured = {}

    def fake_open(url):
        captured["url"] = url
        return True

    monkeypatch.setattr(cg.http.server, "HTTPServer", FakeSrv)
    monkeypatch.setattr(cg.webbrowser, "open", fake_open)
    cg.connect(timeout=0.1)

    assert "url" in captured
    q = parse_qs(urlparse(captured["url"]).query)
    assert q["ext_agent_host_id"][0].startswith("urn:uuid:")
    assert q["resource"][0] == cg.API_BASE
    assert q["response_type"][0] == "code"
    assert q["code_challenge_method"][0] == "S256"
    # ilk kayitta (varsayilan client_id) agent_name_hint gonderilmeli
    assert q["client_id"][0] == cg.DEFAULT_CLIENT_ID
    assert q.get("agent_name_hint", [""])[0] == "SARI"


def test_chatgpt_authorize_url_omits_agent_name_hint_on_reauth(monkeypatch):
    """OpenAI'nin resmi dokumantasyonu: agent_name_hint yalnizca ILK kayitta gonderilir;
    bir client_id zaten verilmisse (yeniden yetkilendirme) gonderilmemelidir."""
    from urllib.parse import urlparse, parse_qs
    from desktop_control import chatgpt_oauth as cg
    from desktop_control import secrets_store

    secrets_store.put("chatgpt_client_id", "issued-client-xyz")

    class FakeSrv:
        def __init__(self, *a, **k):
            self.result = None
            self.server_address = ("127.0.0.1", 12345)
        def handle_request(self):
            pass
        def server_close(self):
            pass

    captured = {}
    monkeypatch.setattr(cg.http.server, "HTTPServer", FakeSrv)
    monkeypatch.setattr(cg.webbrowser, "open", lambda url: captured.update(url=url) or True)
    cg.connect(timeout=0.1)

    q = parse_qs(urlparse(captured["url"]).query)
    assert q["client_id"][0] == "issued-client-xyz"
    assert "agent_name_hint" not in q


def test_chatgpt_token_exchange_includes_resource_param(monkeypatch):
    """Token ucuna (authorization_code grant) 'resource' parametresi de gonderilmeli
    (OpenAI resmi dokumantasyonu); eksikse token degisimi basarisiz olabilir."""
    from desktop_control import chatgpt_oauth as cg

    monkeypatch.setattr(cg._secrets, "token_urlsafe", lambda n: "fixed-state")

    class FakeSrv:
        def __init__(self, *a, **k):
            self.result = None
            self.server_address = ("127.0.0.1", 12345)
        def handle_request(self):
            self.result = {"state": "fixed-state", "code": "abc", "client_id": "oaiapp_issued123"}
        def server_close(self):
            pass

    captured = {}

    class FakeResp:
        status_code = 200
        text = "{}"
        def json(self):
            return {"access_token": "tok123", "expires_in": 3600}

    def fake_post(url, data=None, timeout=None):
        if url == cg.TOKEN_URL:
            captured["data"] = data
        return FakeResp()

    import requests as real_requests
    monkeypatch.setattr(cg.http.server, "HTTPServer", FakeSrv)
    monkeypatch.setattr(cg.webbrowser, "open", lambda url: True)
    monkeypatch.setattr(real_requests, "post", fake_post)

    msg = cg.connect(timeout=2.0)
    assert captured.get("data", {}).get("resource") == cg.API_BASE
    assert captured.get("data", {}).get("client_id") == "oaiapp_issued123"
    assert "baglandi" in msg.lower()


def test_chatgpt_ensure_access_token_none_when_disconnected():
    from desktop_control import chatgpt_oauth as cg

    token, err, is_plan = cg._ensure_access_token()
    assert token == "" and err and is_plan is False


def test_chatgpt_ensure_access_token_uses_api_key_fallback():
    from desktop_control import chatgpt_oauth as cg

    cg.set_api_key("sk-fallback")
    token, err, is_plan = cg._ensure_access_token()
    assert token == "sk-fallback" and err == "" and is_plan is False


def test_chatgpt_ensure_access_token_refreshes_when_expired(monkeypatch):
    from desktop_control import chatgpt_oauth as cg, secrets_store
    import time as _time

    secrets_store.put("chatgpt_access_token", "old-access")
    secrets_store.put("chatgpt_refresh_token", "old-refresh")
    secrets_store.put("chatgpt_expiry", str(_time.time() - 10))

    class Resp:
        status_code = 200
        def json(self):
            return {"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600}

    monkeypatch.setattr(cg.requests if hasattr(cg, "requests") else cg, "post", lambda *a, **k: Resp(), raising=False)
    import requests as real_requests
    monkeypatch.setattr(real_requests, "post", lambda *a, **k: Resp())
    token, err, is_plan = cg._ensure_access_token()
    assert token == "new-access" and err == "" and is_plan is True
    assert secrets_store.get("chatgpt_access_token") == "new-access"


def test_chatgpt_ensure_access_token_invalid_grant_clears_tokens(monkeypatch):
    from desktop_control import chatgpt_oauth as cg, secrets_store
    import time as _time

    secrets_store.put("chatgpt_access_token", "old-access")
    secrets_store.put("chatgpt_refresh_token", "old-refresh")
    secrets_store.put("chatgpt_expiry", str(_time.time() - 10))

    class Resp:
        status_code = 400
        text = '{"error":"invalid_grant"}'

    import requests as real_requests
    monkeypatch.setattr(real_requests, "post", lambda *a, **k: Resp())
    token, err, is_plan = cg._ensure_access_token()
    assert token == "" and "baglantisi kesilmis" in err.lower()
    assert not secrets_store.get("chatgpt_access_token")


def test_chatgpt_text_chat_api_key_path(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    cg.set_api_key("sk-test")

    class Resp:
        status_code = 200
        def json(self):
            return {"output": [{"content": [{"type": "output_text", "text": "Merhaba!"}]}]}

    import requests as real_requests
    monkeypatch.setattr(real_requests, "post", lambda *a, **k: Resp())
    reply = cg.text_chat("selam")
    assert reply == "Merhaba!"


def test_chatgpt_text_chat_plan_stream_path(monkeypatch):
    from desktop_control import chatgpt_oauth as cg, secrets_store
    import time as _time

    secrets_store.put("chatgpt_access_token", "tok")
    secrets_store.put("chatgpt_expiry", str(_time.time() + 3600))

    lines = [
        'data: {"type": "response.output_text.delta", "delta": "Me"}',
        'data: {"type": "response.output_text.delta", "delta": "rhaba"}',
        'data: {"type": "response.completed"}',
    ]

    class Resp:
        status_code = 200
        def iter_lines(self, decode_unicode=True):
            return iter(lines)

    import requests as real_requests
    monkeypatch.setattr(real_requests, "post", lambda *a, **k: Resp())
    reply = cg.text_chat("selam")
    assert reply == "Merhaba"


def test_chatgpt_text_chat_humanizes_known_errors(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    cg.set_api_key("sk-test")

    class Resp:
        status_code = 429
        text = "subscription_sharing_usage_limit_exceeded"

    import requests as real_requests
    monkeypatch.setattr(real_requests, "post", lambda *a, **k: Resp())
    reply = cg.text_chat("selam")
    assert "haftalik" in reply.lower() or "kota" in reply.lower()


def test_chatgpt_text_chat_never_fabricates_when_disconnected():
    from desktop_control import chatgpt_oauth as cg

    reply = cg.text_chat("selam")
    assert "ChatGPT'den cevap alinamadi" in reply
    assert "bagli degil" in reply.lower() or "baglanti" in reply.lower()


def test_chatgpt_run_dispatches_kinds(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    assert "chatgpt baglantisi yok" in cg.run(None, "durum", {}).lower()
    assert cg.run(None, "anahtar_kaydet", {"key": "sk-x"}).lower().find("kaydedildi") >= 0
    assert "api anahtari kayitli" in cg.run(None, "durum", {}).lower()
    assert "silindi" in cg.run(None, "anahtar_sil", {}).lower()
    assert cg.run(None, "gecersiz", {}).startswith("Gecersiz tur")


def test_ai_status_switch_chatgpt_honest_when_not_connected():
    from desktop_control import ai_status

    ok, msg = ai_status.switch("chatgpt")
    assert ok is False and "bagli degil" in msg.lower()


def test_ai_status_switch_chatgpt_succeeds_with_api_key():
    from desktop_control import ai_status, chatgpt_oauth, settings

    chatgpt_oauth.set_api_key("sk-test")
    ok, msg = ai_status.switch("chatgpt")
    assert ok is True and settings.get("ai_provider_mode") == "chatgpt"
    assert "ucretli" in msg.lower() or "api" in msg.lower()


def test_chatgpt_toolset_registered_agent_not_live():
    from desktop_control import toolset

    assert "chatgpt" in toolset.AGENT_TOOL_NAMES
    assert "chatgpt" not in toolset.LIVE_TOOL_NAMES


def test_chatgpt_toolset_dispatch(ctx, monkeypatch):
    from desktop_control import toolset, chatgpt_oauth

    monkeypatch.setattr(chatgpt_oauth, "run", lambda ctx, kind, a: f"ok:{kind}")
    r = toolset.dispatch(ctx, "chatgpt", {"kind": "durum"})
    assert "ok:durum" in r.text


def test_chatgpt_api_handlers_registered_and_status_shape(monkeypatch):
    from sari_ui import api

    for name in ("chatgpt_status", "chatgpt_connect_bg", "chatgpt_disconnect", "chatgpt_test_bg",
                 "chatgpt_set_api_key", "chatgpt_clear_api_key", "set_main_brain", "app_restart"):
        assert name in api.HANDLERS

    class UI:
        def write_log(self, *a, **k):
            pass

    r = api.chatgpt_status(UI(), {})
    assert r["ok"] is True and "connected" in r and "is_main_brain" in r

    r2 = api.chatgpt_set_api_key(UI(), {"key": "sk-abc"})
    assert r2["ok"] is True

    r3 = api.chatgpt_clear_api_key(UI(), {})
    assert r3["ok"] is True


def test_set_main_brain_api_honest_refusal_then_restart_is_separate_call(monkeypatch):
    from sari_ui import api

    class UI:
        def write_log(self, *a, **k):
            pass

    r = api.set_main_brain(UI(), {"mode": "chatgpt"})
    assert r["ok"] is False  # not connected yet

    restarted = []
    from desktop_control import updater
    monkeypatch.setattr(updater, "restart", lambda: restarted.append(True))
    r2 = api.app_restart(UI(), {})
    assert r2["ok"] is True
    import time as _t
    _t.sleep(0.05)
    assert restarted == [True]


def test_main_py_routes_chatgpt_provider_without_silent_fallback():
    src = open("main.py", encoding="utf-8").read()
    i = src.find("def _on_text_command")
    assert i != -1
    body = src[i:i + 3000]
    assert 'provider == "chatgpt"' in body
    assert "chatgpt_oauth.text_chat" in body


# ════════════════════════════════════════════════════════════════════════════
# Build -53: Instagram Arka Plan Izleme (BrowserManager / InstagramConnector /
# BackgroundTaskManager / NotificationManager / instagram_worker.py)
# ════════════════════════════════════════════════════════════════════════════

def test_store_ig_tasks_crud():
    from desktop_control import store

    tid = store.ig_create_task("test gorevi", "ahmet")
    row = store.ig_get_task(tid)
    assert row["name"] == "test gorevi" and row["contact"] == "ahmet" and row["desired_state"] == "duraklat"
    store.ig_update_task(tid, desired_state="calistir", status="CALISIYOR")
    row = store.ig_get_task(tid)
    assert row["desired_state"] == "calistir" and row["status"] == "CALISIYOR"
    assert any(r["id"] == tid for r in store.ig_list_tasks())
    store.ig_delete_task(tid)
    assert store.ig_get_task(tid) is None


def test_store_ig_message_dedupe():
    from desktop_control import store

    assert store.ig_mark_message_seen("instagram", "abc123", "ahmet") is True
    assert store.ig_mark_message_seen("instagram", "abc123", "ahmet") is False  # ayni mesaj IKI KEZ bildirilmez
    assert store.ig_mark_message_seen("instagram", "xyz999", "ahmet") is True


def test_store_ig_outbox_flow():
    from desktop_control import store

    store.ig_outbox_add("ahmet", "merhaba")
    pending = store.ig_outbox_pending()
    assert len(pending) == 1 and pending[0]["text"] == "merhaba"
    store.ig_outbox_mark_consumed(pending[0]["id"])
    assert store.ig_outbox_pending() == []


def test_ig_browser_manager_initialize_honest_when_browser_missing(monkeypatch):
    from desktop_control import ig_browser, sari_browser

    monkeypatch.setattr(sari_browser, "find_browser", lambda *a, **k: None)
    bm = ig_browser.BrowserManager("instagram")
    ok, msg = bm.initialize()
    assert ok is False and msg


def test_ig_browser_manager_create_persistent_profile_is_separate_dir():
    from desktop_control import ig_browser

    bm = ig_browser.BrowserManager("instagram")
    p = bm.create_persistent_profile()
    assert "ig_profile" in str(p) and "instagram" in str(p)
    assert p.exists()


def test_ig_browser_manager_status_shape_when_closed():
    from desktop_control import ig_browser

    bm = ig_browser.BrowserManager("instagram")
    st = bm.get_browser_status()
    assert st["open"] is False and st["platform"] == "instagram"
    bm.close_browser()  # acik degilken cagirmak HATA vermemeli


def test_ig_connector_check_authentication_delegates_to_browser_manager():
    from desktop_control import ig_connector

    class FakeBM:
        def check_session(self):
            return {"logged_in": False, "error": "giris ekraninda"}

    conn = ig_connector.InstagramConnector(FakeBM())
    auth = conn.check_authentication()
    assert auth["logged_in"] is False


def test_ig_connector_connect_fails_honestly_without_fake_success():
    from desktop_control import ig_connector

    class FakeBM:
        def open_platform(self):
            return True, "acildi"
        def check_session(self):
            return {"logged_in": False, "error": "oturum yok"}

    conn = ig_connector.InstagramConnector(FakeBM())
    ok, msg = conn.connect()
    assert ok is False and "oturum yok" in msg


def test_ig_connector_security_check_detects_captcha_text():
    from desktop_control import ig_connector

    class FakePage:
        def inner_text(self, sel, timeout=3000):
            return "Please complete this CAPTCHA to continue"

    conn = ig_connector.InstagramConnector(None)
    found = conn._security_check_text(FakePage())
    assert found == "captcha"


def test_ig_connector_search_contact_stops_on_security_check():
    from desktop_control import ig_connector

    class FakePage:
        def inner_text(self, sel, timeout=3000):
            return "We suspect automated behavior on your account"

    class FakeBM:
        page = FakePage()

    conn = ig_connector.InstagramConnector(FakeBM())
    ok, msg = conn.search_contact("ahmet")
    assert ok is False and "GUVENLIK" in msg


def test_ig_connector_read_accessible_messages_no_page():
    from desktop_control import ig_connector

    class FakeBM:
        page = None

    conn = ig_connector.InstagramConnector(FakeBM())
    ok, msgs = conn.read_accessible_messages()
    assert ok is False and msgs == []


def test_ig_connector_detect_new_messages_dedupes_via_store():
    from desktop_control import ig_connector

    class FakeBM:
        page = object()

    conn = ig_connector.InstagramConnector(FakeBM())
    conn.read_accessible_messages = lambda limit=20: (True, [{"text": "merhaba", "idx": 0}])
    ok, new1 = conn.detect_new_messages("ahmet")
    assert ok is True and len(new1) == 1
    ok2, new2 = conn.detect_new_messages("ahmet")  # AYNI mesaj tekrar gelirse BILDIRILMEZ
    assert ok2 is True and new2 == []


def test_ig_connector_save_last_message_and_disconnect():
    from desktop_control import ig_connector

    closed = []

    class FakeBM:
        def close_browser(self):
            closed.append(True)

    conn = ig_connector.InstagramConnector(FakeBM())
    conn.save_last_message("ahmet", "selam")
    assert conn.last_message_cache["ahmet"] == "selam"
    conn.disconnect()
    assert closed == [True]


def test_ig_notify_honest_off_windows(monkeypatch):
    from desktop_control import ig_notify

    monkeypatch.setattr(ig_notify, "IS_WIN", False)
    ok, msg = ig_notify.send_desktop_notification("baslik", "govde")
    assert ok is False and "Windows" in msg
    ok2, msg2 = ig_notify.play_notification_sound()
    assert ok2 is False


def test_ig_notify_desktop_notification_checks_real_returncode(monkeypatch):
    from desktop_control import ig_notify
    import subprocess as _subprocess

    monkeypatch.setattr(ig_notify, "IS_WIN", True)

    class FakeResult:
        returncode = 1
        stdout = ""
        stderr = "powershell hatasi"

    monkeypatch.setattr(_subprocess, "run", lambda *a, **k: FakeResult())
    ok, msg = ig_notify.send_desktop_notification("baslik", "govde")
    assert ok is False and "powershell hatasi" in msg  # basarisizligi SESSIZCE gizlemiyor


def test_ig_tasks_lifecycle_updates_desired_state(monkeypatch):
    from desktop_control import ig_tasks, store

    monkeypatch.setattr(ig_tasks, "ensure_worker_running", lambda: (True, "worker baslatildi (sahte)"))
    m = ig_tasks.BackgroundTaskManager()
    tid = m.create_task("test", "ahmet")
    ok, msg = m.start_task(tid)
    assert ok is True and store.ig_get_task(tid)["desired_state"] == "calistir"
    ok, msg = m.pause_task(tid)
    assert ok is True and store.ig_get_task(tid)["desired_state"] == "duraklat"
    ok, msg = m.stop_task(tid)
    assert ok is True and store.ig_get_task(tid)["desired_state"] == "durdur"
    ok, msg = m.delete_task(tid)
    assert ok is True and store.ig_get_task(tid) is None


def test_ig_tasks_start_task_unknown_id():
    from desktop_control import ig_tasks

    m = ig_tasks.BackgroundTaskManager()
    ok, msg = m.start_task(999999)
    assert ok is False and "bulunamadi" in msg.lower()


def test_ig_tasks_restore_tasks_only_when_active(monkeypatch):
    from desktop_control import ig_tasks, store

    calls = []
    monkeypatch.setattr(ig_tasks, "ensure_worker_running", lambda: (calls.append(1), (True, "ok"))[1])
    m = ig_tasks.BackgroundTaskManager()
    ok, msg = m.restore_tasks()
    assert ok is True and "yok" in msg.lower() and calls == []  # aktif gorev yoksa worker BASLATILMAZ

    tid = m.create_task("test", "ahmet")
    store.ig_update_task(tid, desired_state="calistir")
    ok, msg = m.restore_tasks()
    assert ok is True and calls == [1]


def test_ig_tasks_worker_alive_false_when_no_pidfile():
    from desktop_control import ig_tasks

    assert ig_tasks.worker_alive() is False


def test_ig_tasks_worker_alive_true_for_own_process():
    from desktop_control import ig_tasks
    import os

    ig_tasks._pid_file().write_text(str(os.getpid()), encoding="utf-8")
    assert ig_tasks.worker_alive() is True


def test_ig_tasks_stop_worker_process_noop_when_not_running():
    from desktop_control import ig_tasks

    ok, msg = ig_tasks.stop_worker_process(wait_sec=0.2)
    assert ok is True and "zaten calismiyor" in msg.lower()


def test_ig_tasks_stop_worker_process_graceful_when_signal_honored(monkeypatch):
    from desktop_control import ig_tasks
    import os

    ig_tasks._pid_file().write_text(str(os.getpid()), encoding="utf-8")
    state = {"n": 0}

    def fake_alive():
        state["n"] += 1
        return state["n"] < 3  # birkac kontrolden sonra "worker cikti" simule edilir

    monkeypatch.setattr(ig_tasks, "worker_alive", fake_alive)
    ok, msg = ig_tasks.stop_worker_process(wait_sec=5.0)
    assert ok is True and "guvenle durduruldu" in msg.lower()
    assert ig_tasks._stop_file().exists()  # dosya GERCEKTEN yazilmis (worker bunu gorup kapanir varsayimi)


def test_ig_tasks_signal_worker_stop_nowait_writes_file_fast():
    from desktop_control import ig_tasks
    import time as _t

    t0 = _t.time()
    ig_tasks.signal_worker_stop_nowait()
    assert _t.time() - t0 < 0.5
    assert ig_tasks._stop_file().exists()


def test_ig_tasks_poll_and_notify_consumes_outbox():
    from desktop_control import ig_tasks, store

    store.ig_outbox_add("ahmet", "merhaba naber")
    notified = []

    class Mgr:
        def _notify_live(self, text):
            notified.append(text)

    ig_tasks.poll_and_notify(Mgr())
    assert len(notified) == 1 and "INSTAGRAM YENI MESAJ" in notified[0] and "ahmet" in notified[0]
    assert store.ig_outbox_pending() == []  # tuketildi, TEKRAR bildirilmez


def test_ig_tasks_run_create_and_list():
    from desktop_control import ig_tasks

    out = ig_tasks.run(None, "olustur", {"name": "test", "contact": "ahmet"})
    assert "olusturuldu" in out.lower()
    out2 = ig_tasks.run(None, "liste", {})
    assert "ahmet" in out2
    assert ig_tasks.run(None, "gecersiz", {}).startswith("Gecersiz tur")


def test_ig_tasks_run_baslat_requires_confirmation(ctx, monkeypatch):
    from desktop_control import ig_tasks, safety, settings

    settings.set_value("full_control", False)
    safety.set_confirm_handler(lambda title, msg: False)
    monkeypatch.setattr(ig_tasks, "ensure_worker_running", lambda: (True, "ok"))

    tid_out = ig_tasks.run(ctx, "olustur", {"name": "t", "contact": "ahmet"})
    tid = int(tid_out.split("id=")[1].split(")")[0])
    try:
        ig_tasks.run(ctx, "baslat", {"id": tid})
        assert False, "onay reddedilince Denied firlatilmali"
    except safety.Denied:
        pass


def test_ig_tasks_run_baslat_proceeds_when_confirmed(ctx, monkeypatch):
    from desktop_control import ig_tasks, safety

    safety.set_confirm_handler(lambda title, msg: True)
    monkeypatch.setattr(ig_tasks, "ensure_worker_running", lambda: (True, "worker calisiyor (sahte)"))

    tid_out = ig_tasks.run(ctx, "olustur", {"name": "t", "contact": "ahmet"})
    tid = int(tid_out.split("id=")[1].split(")")[0])
    out = ig_tasks.run(ctx, "baslat", {"id": tid})
    assert "baslatilmak" in out.lower() or "basladi" in out.lower() or "worker" in out.lower()


def test_ig_tasks_run_sil_requires_confirmation(ctx):
    from desktop_control import ig_tasks, safety, settings

    settings.set_value("full_control", False)
    safety.set_confirm_handler(lambda title, msg: False)
    tid_out = ig_tasks.run(ctx, "olustur", {"name": "t", "contact": "ahmet"})
    tid = int(tid_out.split("id=")[1].split(")")[0])
    try:
        ig_tasks.run(ctx, "sil", {"id": tid})
        assert False
    except safety.Denied:
        pass


def test_ig_toolset_registered_agent_not_live():
    from desktop_control import toolset

    assert "instagram_watch" in toolset.AGENT_TOOL_NAMES
    assert "instagram_watch" not in toolset.LIVE_TOOL_NAMES


def test_ig_toolset_dispatch(ctx, monkeypatch):
    from desktop_control import toolset, ig_tasks

    monkeypatch.setattr(ig_tasks, "run", lambda ctx, kind, a: f"ok:{kind}")
    r = toolset.dispatch(ctx, "instagram_watch", {"kind": "liste"})
    assert "ok:liste" in r.text


def test_ig_api_handlers_registered_and_work(monkeypatch):
    from sari_ui import api
    from desktop_control import ig_tasks

    for name in ("ig_list", "ig_create", "ig_start_bg", "ig_pause", "ig_resume", "ig_stop", "ig_delete", "ig_worker_stop"):
        assert name in api.HANDLERS

    class UI:
        def write_log(self, *a, **k):
            pass

    r = api.ig_create(UI(), {"name": "t", "contact": "ahmet"})
    assert r["ok"] is True
    tid = r["id"]

    r2 = api.ig_list(UI(), {})
    assert r2["ok"] is True and any(x["id"] == tid for x in r2["items"])

    r3 = api.ig_create(UI(), {"name": "t", "contact": ""})
    assert r3["ok"] is False  # kisi bos olamaz

    r4 = api.ig_pause(UI(), {"id": tid})
    assert r4["ok"] is True

    r5 = api.ig_stop(UI(), {"id": tid})
    assert r5["ok"] is True

    monkeypatch.setattr(ig_tasks, "stop_worker_process", lambda: (True, "zaten calismiyor"))
    r6 = api.ig_worker_stop(UI(), {})
    assert r6["ok"] is True


def test_ig_worker_stop_requested_reads_and_clears_file():
    import importlib
    import instagram_worker as w

    importlib.reload(w)
    assert w._stop_requested() is False
    from desktop_control import ig_tasks

    ig_tasks.signal_worker_stop_nowait()
    assert w._stop_requested() is True
    assert w._stop_requested() is False  # dosya tuketildi, TEKRAR True donmez


def test_ig_worker_tick_task_marks_session_invalid_without_fabricating(monkeypatch):
    import sys
    import types

    import instagram_worker as w

    fake_bm_mod = types.ModuleType("desktop_control.ig_browser")
    fake_conn_mod = types.ModuleType("desktop_control.ig_connector")
    fake_notify_mod = types.ModuleType("desktop_control.ig_notify")

    class FakeBM:
        def __init__(self, platform):
            pass

        def recover_session(self):
            return True, "gorunur modda acildi"

    class FakeConn:
        def __init__(self):
            pass

        def check_authentication(self):
            return {"logged_in": False, "error": "oturum gecersiz (test)"}

    fake_bm_mod.BrowserManager = FakeBM
    fake_conn_mod.InstagramConnector = lambda bm: FakeConn()
    notified = []
    fake_notify_mod.notify_session_expired = lambda contact: notified.append(contact)
    fake_notify_mod.notify_new_message = lambda *a, **k: None
    fake_notify_mod.notify_task_error = lambda *a, **k: None

    import desktop_control

    monkeypatch.setitem(sys.modules, "desktop_control.ig_browser", fake_bm_mod)
    monkeypatch.setitem(sys.modules, "desktop_control.ig_connector", fake_conn_mod)
    monkeypatch.setitem(sys.modules, "desktop_control.ig_notify", fake_notify_mod)
    monkeypatch.setattr(desktop_control, "ig_browser", fake_bm_mod, raising=False)
    monkeypatch.setattr(desktop_control, "ig_connector", fake_conn_mod, raising=False)
    monkeypatch.setattr(desktop_control, "ig_notify", fake_notify_mod, raising=False)

    from desktop_control import store

    tid = store.ig_create_task("t", "ahmet")
    row = store.ig_get_task(tid)
    sessions = {}
    w._tick_task(row, sessions)
    row2 = store.ig_get_task(tid)
    assert row2["status"] == "OTURUM_GECERSIZ"
    assert "gecersiz" in row2["last_error"].lower()
    assert notified == ["ahmet"]  # bildirim GERCEKTEN gonderildi (sahte 'calisiyor' denmedi)


def test_scheduler_tick_polls_instagram_watch():
    import inspect
    from desktop_control import scheduler

    src = inspect.getsource(scheduler.Scheduler.tick)
    assert "ig_tasks.poll_and_notify" in src


def test_manager_restores_ig_tasks_on_startup():
    src = open("desktop_control/manager.py", encoding="utf-8").read()
    assert "ig_tasks.BackgroundTaskManager().restore_tasks()" in src


def test_server_quit_signals_ig_worker_stop():
    src = open("sari_ui/server.py", encoding="utf-8").read()
    i = src.find("def quit(self):")
    assert i != -1
    body = src[i:i + 500]
    assert "ig_tasks.signal_worker_stop_nowait()" in body


# ---------------------------------------------------------------------------
# Build -55: AI Saglayici Yonlendirme (Intelligent Task Router) + Gorev Kartlari
# ---------------------------------------------------------------------------

def test_ai_router_classify_intent_image():
    from desktop_control import ai_router

    r = ai_router.classify_intent("bana bir araba görseli oluştur")
    assert r["intent"] == "gorsel"
    # Build -59: gorsel uretim artik GERCEKTEN calistigi icin "HENUZ YOK" notu kalkti
    assert r["note"] is None


def test_ai_router_classify_intent_code_run():
    from desktop_control import ai_router

    r = ai_router.classify_intent("kodu çalıştır ve test et")
    assert r["intent"] == "kod_calistir"
    assert r["note"] and "HENUZ YOK" in r["note"]


def test_ai_router_classify_intent_chat_default():
    from desktop_control import ai_router

    r = ai_router.classify_intent("bugün hava nasıl olacak")
    assert r["intent"] == "sohbet"
    assert r["note"] is None


def test_ai_router_decide_fallback_chain_order_and_availability(monkeypatch):
    from desktop_control import ai_router

    monkeypatch.setattr(ai_router, "_chatgpt_available", lambda: True)
    monkeypatch.setattr(ai_router, "_ollama_available", lambda: False)
    chain = ai_router.decide_fallback_chain()
    assert chain[0] == ("chatgpt", True)
    assert chain[1] == ("ollama", False)


def test_ai_router_route_text_prefers_live_when_connected(monkeypatch):
    from desktop_control import ai_router

    monkeypatch.setattr(ai_router, "_chatgpt_available", lambda: True)
    monkeypatch.setattr(ai_router, "_ollama_available", lambda: True)
    d = ai_router.route_text("selam", live_connected=True)
    assert d["provider"] == "gemini_live"


def test_ai_router_route_text_falls_back_to_chatgpt(monkeypatch):
    from desktop_control import ai_router

    monkeypatch.setattr(ai_router, "_chatgpt_available", lambda: True)
    monkeypatch.setattr(ai_router, "_ollama_available", lambda: True)
    d = ai_router.route_text("selam", live_connected=False)
    assert d["provider"] == "chatgpt"
    assert "ChatGPT" in d["reason"]


def test_ai_router_route_text_falls_back_to_ollama_when_no_chatgpt(monkeypatch):
    from desktop_control import ai_router

    monkeypatch.setattr(ai_router, "_chatgpt_available", lambda: False)
    monkeypatch.setattr(ai_router, "_ollama_available", lambda: True)
    d = ai_router.route_text("selam", live_connected=False)
    assert d["provider"] == "ollama"


def test_ai_router_route_text_none_when_nothing_available(monkeypatch):
    from desktop_control import ai_router

    monkeypatch.setattr(ai_router, "_chatgpt_available", lambda: False)
    monkeypatch.setattr(ai_router, "_ollama_available", lambda: False)
    d = ai_router.route_text("selam", live_connected=False)
    assert d["provider"] is None
    assert "kullanilamiyor" in d["reason"] or "degil" in d["reason"]


def test_toolcontext_step_default_is_safe_noop():
    from desktop_control.context import ToolContext

    ctx = ToolContext()
    ctx.step("deneme")           # cagrilabilir olmali, hicbir sey patlamamali
    ctx.step("deneme2", "tamam")


def test_sari_ui_write_log_parses_adim_progress_card():
    import sari_ui.server as srv
    from types import SimpleNamespace

    ui = srv.SariUI.__new__(srv.SariUI)
    ui._chat = []
    published = []
    ui.bus = SimpleNamespace(publish=lambda topic, data: published.append((topic, data)))
    ui.write_log("ADIM[calisiyor]: VLC indiriliyor...")
    assert ui._chat[-1]["who"] == "adim"
    assert ui._chat[-1]["state"] == "calisiyor"
    assert ui._chat[-1]["text"] == "VLC indiriliyor..."
    assert published[-1][0] == "log"


def test_sari_ui_write_log_adim_unknown_state_defaults_to_calisiyor():
    import sari_ui.server as srv
    from types import SimpleNamespace

    ui = srv.SariUI.__new__(srv.SariUI)
    ui._chat = []
    ui.bus = SimpleNamespace(publish=lambda *a, **k: None)
    ui.write_log("ADIM[garip]: bir sey oluyor")
    assert ui._chat[-1]["state"] == "calisiyor"


def test_sari_ui_write_log_adim_tamam_and_hata_states():
    import sari_ui.server as srv
    from types import SimpleNamespace

    ui = srv.SariUI.__new__(srv.SariUI)
    ui._chat = []
    ui.bus = SimpleNamespace(publish=lambda *a, **k: None)
    ui.write_log("ADIM[tamam]: 'VLC' kuruldu.")
    assert ui._chat[-1]["state"] == "tamam"
    ui.write_log("ADIM[hata]: kurulum basarisiz")
    assert ui._chat[-1]["state"] == "hata"


def test_software_center_install_emits_step_cards(ctx, monkeypatch):
    import dataclasses
    from desktop_control import software_center as sc, safety

    monkeypatch.setattr(sc, "IS_WIN", True)
    monkeypatch.setattr(sc, "_run_winget", lambda args, timeout=120: (0, "Basariyla kuruldu"))
    safety.set_confirm_handler(lambda title, msg: True)
    steps = []
    c2 = dataclasses.replace(ctx, step=lambda t, s="calisiyor": steps.append((t, s)))
    msg = sc.install(c2, "VideoLAN.VLC", "VLC")
    assert "kuruldu" in msg.lower()
    assert steps, "en az bir ADIM kartı üretilmeliydi"
    assert steps[-1][1] == "tamam"
    assert any(s == "calisiyor" for _, s in steps)


def test_software_center_install_denied_emits_hata_step(ctx, monkeypatch):
    import dataclasses
    from desktop_control import software_center as sc, safety, settings

    monkeypatch.setattr(sc, "IS_WIN", True)
    settings.set_value("full_control", False)
    safety.set_confirm_handler(lambda title, msg: False)
    steps = []
    c2 = dataclasses.replace(ctx, step=lambda t, s="calisiyor": steps.append((t, s)))
    sc.install(c2, "VideoLAN.VLC", "VLC")
    assert steps[-1][1] == "hata"


def test_software_center_step_tolerates_plain_namespace_without_step():
    from types import SimpleNamespace
    from desktop_control import software_center as sc

    # sari_ui/api.py'nin bazi eski cagrilari step'siz bir SimpleNamespace kullanabilir;
    # _step bunu GUVENLE yoksaymali (patlamamali).
    sc._step(SimpleNamespace(task_id=None), "deneme")


def test_main_py_otomatik_fallback_uses_ai_router():
    src = open("main.py", encoding="utf-8").read()
    i = src.find("def _on_text_command")
    assert i != -1
    body = src[i:i + 3200]
    assert "ai_router" in body
    assert "route_text" in body


def test_chatgpt_connect_ignores_stray_request_before_real_callback(monkeypatch):
    """GERCEK hata (kullanici bildirimi): tarayici/uzanti bazen /favicon.ico gibi ikincil bir
    istek atiyor, eski kod bunu 'sonuc' saniyor ve 'kod alinamadi' diyerek BASARILI bir girisi
    bile basarisiz gosteriyordu. Bu test GERCEK bir HTTPServer'a once alakasiz bir istek, sonra
    gercek callback'i gonderip connect()'in yine de basariyla tamamlandigini kilitler."""
    import threading
    import time as _time
    import requests as real_requests
    from desktop_control import chatgpt_oauth as cg

    class FakeResp:
        status_code = 200
        text = "{}"
        def json(self):
            return {"access_token": "tok123", "expires_in": 3600}

    captured_state = {}

    def fake_open(url):
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(url).query)
        captured_state["state"] = q["state"][0]
        port = urlparse(q["redirect_uri"][0]).netloc.split(":")[1]

        def hit():
            try:
                # 1) alakasiz/erken bir istek (eski kodu kandiran senaryo)
                real_requests.get(f"http://127.0.0.1:{port}/favicon.ico", timeout=5)
            except Exception:
                pass
            _time.sleep(0.2)
            try:
                # 2) GERCEK callback
                real_requests.get(f"http://127.0.0.1:{port}/callback",
                                   params={"state": captured_state["state"], "code": "abc123", "client_id": "oaiapp_issued123"}, timeout=5)
            except Exception:
                pass

        threading.Thread(target=hit, daemon=True).start()
        return True

    monkeypatch.setattr(cg.webbrowser, "open", fake_open)
    monkeypatch.setattr(real_requests, "post", lambda *a, **k: FakeResp())
    msg = cg.connect(timeout=5.0)
    assert "baglandi" in msg.lower(), msg
    assert cg.status()["connected"] is True


# ─────────────────────────────────────────────────────────────────────────
# Build -57: GITHUB CONNECTOR (kullanicinin KENDI depolari, resmi `gh` CLI
# device-code OAuth akisi uzerinden; gh_extensions.py'den FARKLI amac)
# ─────────────────────────────────────────────────────────────────────────

def test_github_connector_status_not_ready_when_gh_missing(monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc.shutil, "which", lambda name: None)
    assert "git kurulu degil" in gc.status()


def test_github_connector_status_not_ready_when_git_present_gh_missing(monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc.shutil, "which", lambda name: "/usr/bin/git" if name == "git" else None)
    assert "GitHub CLI" in gc.status()


def test_github_connector_status_not_logged_in(monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(gc, "_run", lambda args, cwd=None, timeout=60: (1, "not logged in"))
    msg = gc.status()
    assert "giris yapilmamis" in msg


def test_github_connector_status_connected_shows_username(monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc.shutil, "which", lambda name: f"/usr/bin/{name}")

    def fake_run(args, cwd=None, timeout=60):
        if args[:3] == ["gh", "auth", "status"]:
            return 0, "Logged in"
        if args[:3] == ["gh", "api", "user"]:
            return 0, "yamannerhan"
        return 1, ""

    monkeypatch.setattr(gc, "_run", fake_run)
    msg = gc.status()
    assert "Bagl" in msg and "yamannerhan" in msg


def test_github_connector_connect_captures_device_code(monkeypatch):
    from desktop_control import github_connector as gc
    import subprocess as sp
    import io

    monkeypatch.setattr(gc.shutil, "which", lambda name: f"/usr/bin/{name}")
    gc._LOGIN_STATE.update(running=False, code="", done=False, ok=None, msg="")

    class FakeProc:
        def __init__(self):
            self.stdout = io.StringIO("! First copy your one-time code: ABCD-1234\nOpening browser...\n")

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(sp, "Popen", lambda *a, **k: FakeProc())
    msg = gc.connect()
    assert "ABCD-1234" in msg
    assert "github.com/login/device" in msg


def test_github_connector_connect_missing_gh_reports_real_install_hint(monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc.shutil, "which", lambda name: None)
    msg = gc.connect()
    assert "git kurulu degil" in msg


def test_github_connector_list_repos_not_ready(monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc, "_ready", lambda: "GitHub'a giris yapilmamis.")
    msg = gc.list_repos()
    assert "Hazir degil" in msg


def test_github_connector_list_repos_parses_json(monkeypatch):
    from desktop_control import github_connector as gc
    import json as _json

    monkeypatch.setattr(gc, "_ready", lambda: "")
    rows = [{"nameWithOwner": "yamannerhan/erhann", "description": "SARI", "visibility": "PUBLIC",
             "updatedAt": "2026-01-01", "url": "https://github.com/yamannerhan/erhann"}]
    monkeypatch.setattr(gc, "_run", lambda args, cwd=None, timeout=60: (0, _json.dumps(rows)))
    msg = gc.list_repos()
    assert "yamannerhan/erhann" in msg and "PUBLIC" in msg


def test_github_connector_list_repos_empty(monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc, "_ready", lambda: "")
    monkeypatch.setattr(gc, "_run", lambda args, cwd=None, timeout=60: (0, "[]"))
    assert "Hic deponuz yok" in gc.list_repos()


def test_github_connector_create_repo_requires_confirm(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety, settings

    settings.set_value("full_control", False)
    monkeypatch.setattr(gc, "_ready", lambda: "")
    safety.set_confirm_handler(lambda t, m: False)
    try:
        msg = gc.create_repo(ctx, "yeni-depo", private=True)
    finally:
        safety.set_confirm_handler(None)
    assert "onaylanmadi" in msg


def test_github_connector_create_repo_public_warns_in_confirm_message(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety

    monkeypatch.setattr(gc, "_ready", lambda: "")
    captured = {}

    def fake_gate(tid, tool, args, risk, detail):
        captured["detail"] = detail
        raise safety.Denied("test")

    monkeypatch.setattr(safety, "gate", fake_gate)
    gc.create_repo(ctx, "herkese-acik-depo", private=False)
    assert "GENEL" in captured["detail"] and "herkes gorebilir" in captured["detail"]


def test_github_connector_create_repo_success_extracts_url(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety

    monkeypatch.setattr(gc, "_ready", lambda: "")
    safety.set_confirm_handler(lambda t, m: True)
    monkeypatch.setattr(gc, "_run", lambda args, cwd=None, timeout=60: (0, "https://github.com/yamannerhan/yeni-depo\n"))
    try:
        msg = gc.create_repo(ctx, "yeni-depo", private=True)
    finally:
        safety.set_confirm_handler(None)
    assert "github.com/yamannerhan/yeni-depo" in msg


def test_github_connector_clone_repo_refuses_existing_dest(ctx, monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc, "_ready", lambda: "")
    (ctx.workspace / "erhann").mkdir()
    msg = gc.clone_repo(ctx, "yamannerhan/erhann")
    assert "zaten var" in msg


def test_github_connector_clone_repo_requires_confirm(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety, settings

    settings.set_value("full_control", False)
    monkeypatch.setattr(gc, "_ready", lambda: "")
    safety.set_confirm_handler(lambda t, m: False)
    try:
        msg = gc.clone_repo(ctx, "yamannerhan/erhann")
    finally:
        safety.set_confirm_handler(None)
    assert "onaylanmadi" in msg


def test_github_connector_update_file_blocks_on_secret_pattern(ctx, monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc, "_ready", lambda: "")
    secret_content = 'GEMINI_API_KEY = "AIzaSy' + "A" * 33 + '"'
    msg = gc.update_file(ctx, "yamannerhan/erhann", "config.py", secret_content)
    assert "DURDURULDU" in msg
    assert "YUKLENMEDI" in msg


def test_github_connector_update_file_requires_confirm(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety, settings

    settings.set_value("full_control", False)
    monkeypatch.setattr(gc, "_ready", lambda: "")
    safety.set_confirm_handler(lambda t, m: False)
    try:
        msg = gc.update_file(ctx, "yamannerhan/erhann", "README.md", "temiz icerik, sir yok")
    finally:
        safety.set_confirm_handler(None)
    assert "onaylanmadi" in msg


def test_github_connector_update_file_success(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety

    monkeypatch.setattr(gc, "_ready", lambda: "")
    monkeypatch.setattr(gc, "_contents_get_sha", lambda repo, path, branch="": "")
    safety.set_confirm_handler(lambda t, m: True)
    monkeypatch.setattr(gc, "_run", lambda args, cwd=None, timeout=60: (0, "ok"))
    try:
        msg = gc.update_file(ctx, "yamannerhan/erhann", "README.md", "temiz icerik")
    finally:
        safety.set_confirm_handler(None)
    assert "guncellendi" in msg


def test_github_connector_delete_file_not_found(ctx, monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc, "_ready", lambda: "")
    monkeypatch.setattr(gc, "_contents_get_sha", lambda repo, path, branch="": "")
    msg = gc.delete_file(ctx, "yamannerhan/erhann", "yok-olan.txt")
    assert "bulunamadi" in msg


def test_github_connector_delete_file_requires_confirm_and_warns_permanent(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety

    monkeypatch.setattr(gc, "_ready", lambda: "")
    monkeypatch.setattr(gc, "_contents_get_sha", lambda repo, path, branch="": "deadbeef")
    captured = {}

    def fake_gate(tid, tool, args, risk, detail):
        captured["detail"] = detail
        raise safety.Denied("test")

    monkeypatch.setattr(safety, "gate", fake_gate)
    gc.delete_file(ctx, "yamannerhan/erhann", "eski.txt")
    assert "KALICI SILINECEK" in captured["detail"]


def test_github_connector_create_branch_resolves_default_branch(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety
    import json as _json

    monkeypatch.setattr(gc, "_ready", lambda: "")

    def fake_run(args, cwd=None, timeout=60):
        if "defaultBranchRef" in args:
            return 0, _json.dumps({"defaultBranchRef": {"name": "main"}})
        if len(args) > 2 and "git/ref/heads/main" in args[2]:
            return 0, _json.dumps({"object": {"sha": "abc123"}})
        return 0, "ok"

    monkeypatch.setattr(gc, "_run", fake_run)
    safety.set_confirm_handler(lambda t, m: True)
    try:
        msg = gc.create_branch(ctx, "yamannerhan/erhann", "yeni-ozellik")
    finally:
        safety.set_confirm_handler(None)
    assert "yeni-ozellik" in msg and "main" in msg


def test_github_connector_create_pr_requires_confirm_mentions_public(ctx, monkeypatch):
    from desktop_control import github_connector as gc, safety

    monkeypatch.setattr(gc, "_ready", lambda: "")
    captured = {}

    def fake_gate(tid, tool, args, risk, detail):
        captured["detail"] = detail
        raise safety.Denied("test")

    monkeypatch.setattr(safety, "gate", fake_gate)
    gc.create_pr(ctx, "yamannerhan/erhann", "Yeni ozellik", head="yeni-ozellik")
    assert "yeni-ozellik" in captured["detail"]


def test_github_connector_run_dispatches_by_kind(ctx, monkeypatch):
    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc, "status", lambda: "TEST-DURUM")
    assert gc.run(ctx, "durum", {}) == "TEST-DURUM"
    assert "Bilinmeyen islem" in gc.run(ctx, "gecersiz_kind", {})


def test_github_connector_scan_text_secrets_reuses_publish_tools_patterns():
    from desktop_control import github_connector as gc, publish_tools

    found = gc._scan_text_secrets('token = "ghp_1234567890abcdefghij1234567890abcdef"')
    assert found
    clean = gc._scan_text_secrets("def hello():\n    return 'merhaba'\n")
    assert not clean


def test_toolset_github_connector_registered_and_dispatches(ctx, monkeypatch):
    from desktop_control import toolset

    names = [d["name"] for d in toolset.AGENT_TOOL_DECLARATIONS]
    assert "github_connector" in names
    # agent-only gibi (chatgpt/instagram_watch ile ayni desen): LIVE listesine eklenmedi
    live_names = [d["name"] for d in toolset.LIVE_TOOL_DECLARATIONS]
    assert "github_connector" not in live_names

    from desktop_control import github_connector as gc

    monkeypatch.setattr(gc, "run", lambda ctx, kind, a: f"cagrildi:{kind}")
    res = toolset.dispatch(ctx, "github_connector", {"kind": "durum"})
    assert res.text == "cagrildi:durum"


def test_chatgpt_connect_uses_issued_client_id_for_token_exchange_on_first_registration(monkeypatch):
    """GERCEK hata (kullanici bildirimi): tarayicida 'baglanti tamamlandi' goruluyordu ama Ayarlar
    sayfasinda hala 'bagli degil' kaliyordu. Sebep: ilk kayitta (dynamic_agent_client) OpenAI
    callback'e YENI/kalici bir client_id donuyor (orn. 'oaiapp_...') ve token degisiminde BUNUN
    kullanilmasi gerekiyor — eski kod callback'teki bu client_id'yi hic okumuyor, token istegini
    hala 'dynamic_agent_client' ile atiyordu (bu da token ucunda GECERSIZ, exchange SESSIZCE
    basarisiz oluyordu)."""
    from desktop_control import chatgpt_oauth as cg

    monkeypatch.setattr(cg._secrets, "token_urlsafe", lambda n: "fixed-state")

    class FakeSrv:
        def __init__(self, *a, **k):
            self.result = None
            self.server_address = ("127.0.0.1", 12345)
        def handle_request(self):
            self.result = {"state": "fixed-state", "code": "abc", "client_id": "oaiapp_issued999"}
        def server_close(self):
            pass

    captured = {}

    class FakeResp:
        status_code = 200
        text = "{}"
        def json(self):
            return {"access_token": "tok123", "expires_in": 3600}

    def fake_post(url, data=None, timeout=None):
        if url == cg.TOKEN_URL:
            captured["data"] = data
        return FakeResp()

    import requests as real_requests
    monkeypatch.setattr(cg.http.server, "HTTPServer", FakeSrv)
    monkeypatch.setattr(cg.webbrowser, "open", lambda url: True)
    monkeypatch.setattr(real_requests, "post", fake_post)

    msg = cg.connect(timeout=2.0)
    assert "baglandi" in msg.lower(), msg
    assert captured["data"]["client_id"] == "oaiapp_issued999"
    assert captured["data"]["client_id"] != cg.DEFAULT_CLIENT_ID
    # dogru client_id GERCEKTEN kalici olarak saklanmali (sonraki baglantilarda kullanilsin)
    from desktop_control import secrets_store
    assert secrets_store.get("chatgpt_client_id") == "oaiapp_issued999"


def test_chatgpt_connect_honest_error_when_first_registration_returns_no_client_id(monkeypatch):
    """Ilk kayitta (dynamic_agent_client) callback'te client_id YOKSA sahte basari verilmez,
    kayit yarim kalmis sayilir ve GERCEK sebep soylenir (OpenAI'nin kendi dokumantasyonundaki
    'treat registration as incomplete' kuraliyla uyumlu)."""
    from desktop_control import chatgpt_oauth as cg

    monkeypatch.setattr(cg._secrets, "token_urlsafe", lambda n: "fixed-state")

    class FakeSrv:
        def __init__(self, *a, **k):
            self.result = None
            self.server_address = ("127.0.0.1", 12345)
        def handle_request(self):
            self.result = {"state": "fixed-state", "code": "abc"}  # client_id YOK
        def server_close(self):
            pass

    import requests as real_requests
    posted = {"called": False}

    def fake_post(*a, **k):
        posted["called"] = True
        raise AssertionError("token exchange cagirilmamali")

    monkeypatch.setattr(cg.http.server, "HTTPServer", FakeSrv)
    monkeypatch.setattr(cg.webbrowser, "open", lambda url: True)
    monkeypatch.setattr(real_requests, "post", fake_post)

    msg = cg.connect(timeout=2.0)
    assert "tamamlanamadi" in msg.lower()
    assert not posted["called"]


# ---------------------------------------------------------------------------
# Build -59: GORSEL URETIM — saglayici yonlendirmeli (ChatGPT/DALL-E + Gemini + yedek)
# ---------------------------------------------------------------------------

def test_chatgpt_make_image_plan_oauth_extracts_base64(monkeypatch):
    from desktop_control import chatgpt_oauth as cg
    import base64 as b64, json as _json

    monkeypatch.setattr(cg, "_ensure_access_token", lambda: ("tok", "", True))

    class FakeResp:
        status_code = 200
        text = "{}"
        def json(self):
            return {"output": [{"type": "image_generation_call", "status": "completed",
                                  "result": b64.b64encode(b"FAKEPNGDATA").decode()}]}

    import requests
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResp())
    data, err = cg.make_image("bir araba çiz")
    assert err == ""
    assert data == b"FAKEPNGDATA"


def test_chatgpt_make_image_api_key_mode_uses_images_endpoint(monkeypatch):
    from desktop_control import chatgpt_oauth as cg
    import base64 as b64

    monkeypatch.setattr(cg, "_ensure_access_token", lambda: ("sk-test", "", False))
    captured = {}

    class FakeResp:
        status_code = 200
        text = "{}"
        def json(self):
            return {"data": [{"b64_json": b64.b64encode(b"API_KEY_IMG").decode()}]}

    import requests

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        return FakeResp()

    monkeypatch.setattr(requests, "post", fake_post)
    data, err = cg.make_image("bir kedi çiz")
    assert err == ""
    assert data == b"API_KEY_IMG"
    assert captured["url"].endswith("/images/generations")


def test_chatgpt_make_image_honest_error_on_failure(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    monkeypatch.setattr(cg, "_ensure_access_token", lambda: ("tok", "", True))

    class FakeResp:
        status_code = 400
        text = '{"error": {"message": "image_generation tool not supported for this account", "type": "invalid_request_error"}}'

    import requests
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResp())
    data, err = cg.make_image("bir ev çiz")
    assert data is None
    assert "not supported" in err.lower()


def test_chatgpt_make_image_no_connection_returns_error(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    monkeypatch.setattr(cg, "_ensure_access_token", lambda: ("", "ChatGPT baglantisi yok.", False))
    data, err = cg.make_image("bir şey çiz")
    assert data is None
    assert "baglanti" in err.lower() or "bağlantı" in err.lower()


def test_media_out_make_image_prefers_chatgpt_when_main_brain_is_chatgpt(tmp_path, monkeypatch):
    from desktop_control import media_out as m, settings

    settings.set_value("ai_provider_mode", "chatgpt")
    monkeypatch.setattr(m, "out_dir", lambda s: tmp_path)

    import desktop_control.chatgpt_oauth as cg
    monkeypatch.setattr(cg, "make_image", lambda prompt: (b"\x89PNG" + b"0" * 400, ""))

    shown = []
    ctx = type("C", (), {"ui": type("U", (), {"write_log": lambda s, t: None,
                                                 "show_file": lambda s, p, c="": shown.append((p, c))})()})()
    res = m.make_image(ctx, "bir uçak çiz", "ucak")
    assert "ChatGPT" in res.text
    assert shown and "ChatGPT" in shown[0][1]


def test_media_out_make_image_falls_back_to_gemini_when_chatgpt_fails(tmp_path, monkeypatch):
    from desktop_control import media_out as m, design_tools as d, settings

    settings.set_value("ai_provider_mode", "chatgpt")
    monkeypatch.setattr(m, "out_dir", lambda s: tmp_path)

    import desktop_control.chatgpt_oauth as cg
    monkeypatch.setattr(cg, "make_image", lambda prompt: (None, "ChatGPT API hatasi (kod 429): insufficient_quota"))
    monkeypatch.setattr(d, "_gemini_image", lambda p, b=None: (b"\x89PNG" + b"1" * 400, "x"))

    ctx = type("C", (), {"ui": type("U", (), {"write_log": lambda s, t: None,
                                                 "show_file": lambda s, p, c="": None})()})()
    res = m.make_image(ctx, "bir gemi çiz", "gemi")
    assert "Gemini" in res.text


def test_media_out_make_image_uses_gemini_first_when_main_brain_not_chatgpt(tmp_path, monkeypatch):
    from desktop_control import media_out as m, design_tools as d, settings

    settings.set_value("ai_provider_mode", "otomatik")
    monkeypatch.setattr(m, "out_dir", lambda s: tmp_path)
    monkeypatch.setattr(d, "_gemini_image", lambda p, b=None: (b"\x89PNG" + b"2" * 400, "x"))

    ctx = type("C", (), {"ui": type("U", (), {"write_log": lambda s, t: None,
                                                 "show_file": lambda s, p, c="": None})()})()
    res = m.make_image(ctx, "bir ağaç çiz", "agac")
    assert "Gemini" in res.text


def test_main_py_image_requests_now_routed_via_maybe_make_image():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
    assert "_maybe_make_image" in src
    assert "media_out.make_image" in src


# ── Build -61 (devam): "otomatik yonetici olarak ac" — Gorev Zamanlayicisi uzerinden ────────
def test_admin_autostart_register_builds_schtasks_command_and_requires_elevated_runner(tmp_path):
    from desktop_control import admin_autostart as aa

    captured = {}

    def fake_runner(script):
        captured["script"] = script
        return 0, "BASARILI"

    ok, msg = aa.register(r"C:\venv\Scripts\pythonw.exe", r"C:\sari\main.py", r"C:\sari", runner=fake_runner)
    assert ok is True
    assert "kaydedildi" in msg.lower() or "UAC" in msg
    assert aa.TASK_NAME in captured["script"]
    assert "/rl highest" in captured["script"]
    assert "/create" in captured["script"]
    assert r"pythonw.exe" in captured["script"] and r"main.py" in captured["script"]


def test_admin_autostart_register_honest_error_when_elevation_refused(tmp_path):
    from desktop_control import admin_autostart as aa

    ok, msg = aa.register("pyw.exe", "main.py", "C:\\sari", runner=lambda s: (1, "UAC reddedildi"))
    assert ok is False
    assert "UAC reddedildi" in msg or "kaydedilemedi" in msg.lower()


def test_admin_autostart_unregister_calls_schtasks_delete():
    from desktop_control import admin_autostart as aa

    captured = {}

    def fake_runner(script):
        captured["script"] = script
        return 0, ""

    ok, msg = aa.unregister(runner=fake_runner)
    assert ok is True
    assert "/delete" in captured["script"] and aa.TASK_NAME in captured["script"]


def test_admin_autostart_status_reports_not_windows_safely(monkeypatch):
    from desktop_control import admin_autostart as aa

    monkeypatch.setattr(aa, "IS_WIN", False)
    st = aa.status()
    assert st["is_win"] is False
    assert st["admin_now"] is False
    assert st["registered"] is False


def test_yonetici_otomatik_tool_registered_agent_only():
    from desktop_control import toolset

    assert "yonetici_otomatik" in toolset.AGENT_TOOL_NAMES
    assert "yonetici_otomatik" not in toolset.LIVE_TOOL_NAMES


def test_yonetici_otomatik_kur_requires_confirm_even_with_full_control(ctx, monkeypatch):
    """'yonetici' kelimesi ALWAYS_ASK_WORDS icinde oldugu icin Tam Yetki ACIK OLSA BILE sormali."""
    from desktop_control import toolset, settings, safety

    settings.set_value("full_control", True)
    settings.set_value("auto_approve_all", True)
    safety.set_confirm_handler(lambda t, m: False)
    try:
        out = toolset.dispatch(ctx, "yonetici_otomatik", {"kind": "kur"})
    finally:
        safety.set_confirm_handler(None)
        settings.set_value("full_control", True)
        settings.set_value("auto_approve_all", False)
    text = out if isinstance(out, str) else getattr(out, "text", str(out))
    assert "onaylamadi" in text.lower()


def test_yonetici_otomatik_kur_registers_and_saves_setting_on_confirm(ctx, monkeypatch):
    from desktop_control import toolset, settings, safety, admin_autostart

    settings.set_value("full_control", False)
    safety.set_confirm_handler(lambda t, m: True)
    monkeypatch.setattr(admin_autostart, "register", lambda pyexe, main_py, workdir: (True, "Gorev Zamanlayicisi'na kaydedildi"))
    try:
        out = toolset.dispatch(ctx, "yonetici_otomatik", {"kind": "kur"})
    finally:
        safety.set_confirm_handler(None)
        settings.set_value("full_control", True)
    text = out if isinstance(out, str) else getattr(out, "text", str(out))
    assert "kaydedildi" in text.lower()
    assert settings.get("admin_autostart") is True
    settings.set_value("admin_autostart", False)


def test_yonetici_otomatik_kaldir_unregisters_and_clears_setting(ctx, monkeypatch):
    from desktop_control import toolset, settings, safety, admin_autostart

    settings.set_value("full_control", False)
    settings.set_value("admin_autostart", True)
    safety.set_confirm_handler(lambda t, m: True)
    monkeypatch.setattr(admin_autostart, "unregister", lambda: (True, "kaldirildi"))
    try:
        out = toolset.dispatch(ctx, "yonetici_otomatik", {"kind": "kaldir"})
    finally:
        safety.set_confirm_handler(None)
        settings.set_value("full_control", True)
    text = out if isinstance(out, str) else getattr(out, "text", str(out))
    assert "kaldirildi" in text.lower()
    assert settings.get("admin_autostart") is False


def test_yonetici_otomatik_honest_error_when_task_creation_fails(ctx, monkeypatch):
    from desktop_control import toolset, settings, safety, admin_autostart

    settings.set_value("full_control", False)
    safety.set_confirm_handler(lambda t, m: True)
    monkeypatch.setattr(admin_autostart, "register", lambda pyexe, main_py, workdir: (False, "Gorev kaydedilemedi: UAC reddedildi"))
    try:
        out = toolset.dispatch(ctx, "yonetici_otomatik", {"kind": "kur"})
    finally:
        safety.set_confirm_handler(None)
        settings.set_value("full_control", True)
    text = out if isinstance(out, str) else getattr(out, "text", str(out))
    assert "UAC reddedildi" in text
    assert settings.get("admin_autostart") is False  # basarisizlikta ayar ACILMAZ


# ── Build -63: coklu sohbet gecmisi (yeni sohbet / listele / sec / sil / yeniden adlandir) ──
def test_store_create_list_rename_delete_conversation():
    from desktop_control import store

    cid = store.create_conversation()
    assert cid > 0
    rows = store.list_conversations()
    assert any(r["id"] == cid for r in rows)
    assert store.get_conversation(cid)["title"].startswith("Sohbet")
    assert store.rename_conversation(cid, "Tatil Planlama") is True
    assert store.get_conversation(cid)["title"] == "Tatil Planlama"
    assert store.delete_conversation(cid) is True
    assert store.get_conversation(cid) is None
    assert not any(r["id"] == cid for r in store.list_conversations())


def test_store_chat_messages_persist_and_order():
    from desktop_control import store

    cid = store.create_conversation("Test")
    store.add_chat_message(cid, "u", "merhaba", "10:00")
    store.add_chat_message(cid, "s", "selam, nasil yardimci olabilirim?", "10:01")
    msgs = store.get_chat_messages(cid)
    assert [m["text"] for m in msgs] == ["merhaba", "selam, nasil yardimci olabilirim?"]
    assert msgs[0]["who"] == "u" and msgs[1]["who"] == "s"


def test_store_clear_conversation_messages_keeps_conversation():
    from desktop_control import store

    cid = store.create_conversation("Test")
    store.add_chat_message(cid, "u", "x", "10:00")
    store.clear_conversation_messages(cid)
    assert store.get_chat_messages(cid) == []
    assert store.get_conversation(cid) is not None   # sohbetin kendisi SILINMEDI


def test_store_list_conversations_includes_last_message_and_count():
    from desktop_control import store

    cid = store.create_conversation("Test")
    store.add_chat_message(cid, "u", "ilk", "10:00")
    store.add_chat_message(cid, "s", "son mesaj", "10:01")
    row = next(r for r in store.list_conversations() if r["id"] == cid)
    assert row["msg_count"] == 2
    assert row["last_text"] == "son mesaj"


def test_sariui_creates_conversation_automatically_on_first_launch():
    from sari_ui.server import SariUI

    u = SariUI(launch=False, dev=False)
    try:
        assert u._active_conv_id is not None
        convs = u.list_conversations()
        assert len(convs) == 1
        assert convs[0]["active"] is True
    finally:
        u._quit.set()
        u._srv.shutdown()


def test_sariui_write_log_persists_to_active_conversation_and_survives_restart():
    from sari_ui.server import SariUI
    from desktop_control import store

    u = SariUI(launch=False, dev=False)
    try:
        u.write_log("Siz: merhaba sari")
        u.write_log("Sari: merhaba, nasil yardimci olabilirim?")
        msgs = store.get_chat_messages(u._active_conv_id)
        assert len(msgs) == 2
        assert msgs[0]["text"] == "merhaba sari"
    finally:
        u._quit.set()
        u._srv.shutdown()

    # "yeniden acilis" simulasyonu: yeni bir SariUI ayni DB'yi acar, mesajlar KAYBOLMAMALI
    u2 = SariUI(launch=False, dev=False)
    try:
        assert len(u2._chat) == 2
        assert u2._chat[0]["text"] == "merhaba sari"
    finally:
        u2._quit.set()
        u2._srv.shutdown()


def test_sariui_image_and_file_cards_not_persisted_but_shown_live(tmp_path):
    from sari_ui.server import SariUI
    from desktop_control import store

    u = SariUI(launch=False, dev=False)
    try:
        img = tmp_path / "x.png"
        img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
        u.show_image(str(img), "test gorsel")
        assert len(u._chat) == 1 and u._chat[0].get("img")
        # gorsel/dosya kartlari DB'ye KAYDEDILMEZ (adresleri oturuma ozeldir)
        assert store.get_chat_messages(u._active_conv_id) == []
    finally:
        u._quit.set()
        u._srv.shutdown()


def test_sariui_new_conversation_clears_live_chat_and_switches_active():
    from sari_ui.server import SariUI

    u = SariUI(launch=False, dev=False)
    try:
        u.write_log("Siz: eski sohbetteki mesaj")
        old_id = u._active_conv_id
        new_id = u.new_conversation("Yeni Konu")
        assert new_id != old_id
        assert u._active_conv_id == new_id
        assert len(u._chat) == 0
        convs = {c["id"]: c for c in u.list_conversations()}
        assert convs[old_id]["msg_count"] == 1
        assert convs[new_id]["active"] is True
    finally:
        u._quit.set()
        u._srv.shutdown()


def test_sariui_switch_conversation_loads_its_messages():
    from sari_ui.server import SariUI

    u = SariUI(launch=False, dev=False)
    try:
        u.write_log("Siz: birinci sohbet mesaji")
        first_id = u._active_conv_id
        second_id = u.new_conversation("Ikinci")
        u.write_log("Siz: ikinci sohbet mesaji")
        assert u.switch_conversation(first_id) is True
        assert len(u._chat) == 1 and u._chat[0]["text"] == "birinci sohbet mesaji"
        assert u.switch_conversation(second_id) is True
        assert len(u._chat) == 1 and u._chat[0]["text"] == "ikinci sohbet mesaji"
        assert u.switch_conversation(999999) is False   # var olmayan sohbet
    finally:
        u._quit.set()
        u._srv.shutdown()


def test_sariui_delete_active_conversation_falls_back_to_another():
    from sari_ui.server import SariUI

    u = SariUI(launch=False, dev=False)
    try:
        first_id = u._active_conv_id
        second_id = u.new_conversation("Ikinci")
        assert u.delete_conversation(second_id) is True
        assert u._active_conv_id == first_id   # kalan tek sohbete geri donuldu
    finally:
        u._quit.set()
        u._srv.shutdown()


def test_sariui_delete_last_conversation_creates_fresh_one():
    from sari_ui.server import SariUI

    u = SariUI(launch=False, dev=False)
    try:
        only_id = u._active_conv_id
        assert u.delete_conversation(only_id) is True
        assert u._active_conv_id is not None
        assert u._active_conv_id != only_id
        assert len(u.list_conversations()) == 1
    finally:
        u._quit.set()
        u._srv.shutdown()


def test_sohbet_api_handlers_registered():
    from sari_ui import api

    for n in ("sohbet_listele", "sohbet_yeni", "sohbet_sec", "sohbet_sil", "sohbet_yeniden_adlandir"):
        assert n in api.HANDLERS


def test_sohbet_yeni_api_creates_and_switches(monkeypatch):
    from sari_ui import api

    class FakeUI:
        def __init__(self): self._chat = []
        def new_conversation(self, title=""): self._chat = []; return 42

    r = api.sohbet_yeni(FakeUI(), {"title": "Deneme"})
    assert r["ok"] is True and r["id"] == 42


def test_sohbet_sec_api_returns_chat_on_success_and_error_on_missing(monkeypatch):
    from sari_ui import api

    class FakeUI:
        _chat = [{"who": "u", "text": "x", "ts": "10:00"}]
        def switch_conversation(self, cid): return cid == 7

    ui = FakeUI()
    r = api.sohbet_sec(ui, {"id": 7})
    assert r["ok"] is True and r["chat"] == ui._chat
    r2 = api.sohbet_sec(ui, {"id": 8})
    assert r2["ok"] is False


def test_sohbet_sil_api_requires_valid_id():
    from sari_ui import api

    class FakeUI:
        _chat = []
        def delete_conversation(self, cid): return False

    r = api.sohbet_sil(FakeUI(), {"id": "abc"})
    assert r["ok"] is False
    r2 = api.sohbet_sil(FakeUI(), {"id": 5})
    assert r2["ok"] is False


def test_sohbet_yeniden_adlandir_api_rejects_blank_title():
    from sari_ui import api

    class FakeUI:
        def rename_conversation(self, cid, title): return True

    r = api.sohbet_yeniden_adlandir(FakeUI(), {"id": 1, "title": "   "})
    assert r["ok"] is False


# ---------------------------------------------------------------------------
# Build -64: ChatGPT/Ollama "ana beyin" cevaplarinin SOHBET BALONU icinde
# gorunmesi (write_log parantezli etiket duzeltmesi) + ChatGPT plan/OAuth
# modunda GERCEK hesaba acik model secimi ('model_not_in_accessible_catalog'
# hatasinin kok nedeni duzeltmesi).
# ---------------------------------------------------------------------------

def test_write_log_recognizes_label_with_parenthetical_note_as_real_bubble():
    """DUZELTME: 'SARI (ChatGPT modu — ...): cevap' eskiden 'sari:' ile TAM eslesmiyordu
    (parantez araya giriyordu) ve sistem notu ('sys') balonu olarak gosteriliyordu."""
    from sari_ui.server import SariUI

    u = SariUI.__new__(SariUI)
    u._chat = []
    u._media = {}
    u.bus = type("B", (), {"publish": lambda self, *a, **k: None})()
    u._persist_chat_entry = lambda entry: None
    u.set_state = lambda *a, **k: None

    u.write_log("SARI (ChatGPT modu — bilgisayar kontrolü ve ses YOK): merhaba, nasil yardimci olabilirim?")
    assert u._chat[-1]["who"] == "s"
    assert u._chat[-1]["text"] == "merhaba, nasil yardimci olabilirim?"

    u.write_log("SARI (yerel/Ollama modu — bilgisayar kontrolü ve ses YOK): selam")
    assert u._chat[-1]["who"] == "s"
    assert u._chat[-1]["text"] == "selam"


def test_write_log_still_parses_plain_labels_unchanged():
    """Eski, parantezsiz bicimler (regresyon korumasi) hala ayni sekilde calismali."""
    from sari_ui.server import SariUI

    u = SariUI.__new__(SariUI)
    u._chat = []
    u._media = {}
    u.bus = type("B", (), {"publish": lambda self, *a, **k: None})()
    u._persist_chat_entry = lambda entry: None
    u.set_state = lambda *a, **k: None

    u.write_log("Siz: merhaba")
    u.write_log("SARI: selam")
    u.write_log("ERR: patladi")
    u.write_log("SYS: bilgi")
    assert [m["who"] for m in u._chat] == ["u", "s", "err", "sys"]


def test_write_log_unrelated_colon_text_stays_sys():
    """'Konu: Faturalar' gibi, etiket haritasinda OLMAYAN bir basliktan sonra ':' gelirse
    hala 'sys' balonu olarak kalmali (yanlislikla 's'/'u' sayilmamali)."""
    from sari_ui.server import SariUI

    u = SariUI.__new__(SariUI)
    u._chat = []
    u._media = {}
    u.bus = type("B", (), {"publish": lambda self, *a, **k: None})()
    u._persist_chat_entry = lambda entry: None
    u.set_state = lambda *a, **k: None

    u.write_log("Konu: Faturalar bu ay odendi")
    assert u._chat[-1]["who"] == "sys"


def test_pick_model_prefers_codex_tagged_model_from_live_catalog(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    cg._MODEL_CACHE.clear()

    class Resp:
        status_code = 200
        def json(self):
            return {"data": [
                {"id": "gpt-6.2-sol", "visibility": "list"},
                {"id": "gpt-5.3-codex-spark", "visibility": "list"},
                {"id": "gizli-model", "visibility": "hidden"},
            ]}

    import requests as real_requests
    monkeypatch.setattr(real_requests, "get", lambda *a, **k: Resp())
    chosen, err = cg._pick_model("tok-abc")
    assert err == ""
    assert chosen == "gpt-5.3-codex-spark"
    assert "gizli-model" not in chosen


def test_pick_model_caches_result_and_does_not_refetch(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    cg._MODEL_CACHE.clear()
    calls = {"n": 0}

    class Resp:
        status_code = 200
        def json(self):
            calls["n"] += 1
            return {"data": [{"id": "gpt-5-codex", "visibility": "list"}]}

    import requests as real_requests
    monkeypatch.setattr(real_requests, "get", lambda *a, **k: Resp())
    chosen1, _ = cg._pick_model("tok-xyz")
    chosen2, _ = cg._pick_model("tok-xyz")
    assert chosen1 == chosen2 == "gpt-5-codex"
    assert calls["n"] == 1   # ikinci cagri onbellekten geldi


def test_pick_model_falls_back_to_default_when_listing_fails(monkeypatch):
    from desktop_control import chatgpt_oauth as cg

    cg._MODEL_CACHE.clear()

    class Resp:
        status_code = 500
        text = "sunucu hatasi"

    import requests as real_requests
    monkeypatch.setattr(real_requests, "get", lambda *a, **k: Resp())
    chosen, err = cg._pick_model("tok-fail")
    assert chosen == cg.DEFAULT_MODEL
    assert err != ""


def test_text_chat_plan_mode_sends_live_picked_model(monkeypatch):
    """Kok neden duzeltmesi: artik sabit DEFAULT_MODEL yerine /v1/models'tan GERCEKTEN
    gelen (hesaba acik) bir model gonderilmeli — eskiden hep sabit 'gpt-6.2-sol' gonderilip
    kullanicinin GERCEK hesabinda 'model_not_in_accessible_catalog' hatasi aliniyordu."""
    from desktop_control import chatgpt_oauth as cg, secrets_store
    import time as _time

    cg._MODEL_CACHE.clear()
    secrets_store.put("chatgpt_access_token", "tok")
    secrets_store.put("chatgpt_expiry", str(_time.time() + 3600))

    class GetResp:
        status_code = 200
        def json(self):
            return {"data": [{"id": "gpt-5-codex", "visibility": "list"}]}

    captured = {}

    class PostResp:
        status_code = 200
        def iter_lines(self, decode_unicode=True):
            return iter(['data: {"type": "response.output_text.delta", "delta": "tamam"}',
                          'data: {"type": "response.completed"}'])

    def fake_post(url, headers=None, json=None, timeout=None, stream=None):
        captured["model"] = json.get("model") if json else None
        return PostResp()

    import requests as real_requests
    monkeypatch.setattr(real_requests, "get", lambda *a, **k: GetResp())
    monkeypatch.setattr(real_requests, "post", fake_post)
    reply = cg.text_chat("selam")
    assert reply == "tamam"
    assert captured["model"] == "gpt-5-codex"
    assert captured["model"] != cg.DEFAULT_MODEL


# ---------------------------------------------------------------------------
# Build -65: uzun suren islemler (surucu/calisma-zamani kurulumu, buyuk dosya
# indirme) artik sessizce BEKLEMIYOR -- canli ADIM + YUZDE ilerlemesi bildiriyor.
# ---------------------------------------------------------------------------

def test_context_step_accepts_optional_pct_without_error():
    from desktop_control.context import ToolContext

    ctx = ToolContext()
    ctx.step("deneme", "calisiyor")          # eski 2-parametre cagrisi hala calismali
    ctx.step("deneme", "calisiyor", 42)      # yeni 3. parametre


def test_write_log_adim_with_percentage_sets_pct_field():
    from sari_ui.server import SariUI

    u = SariUI.__new__(SariUI)
    u._chat = []
    u._media = {}
    u.bus = type("B", (), {"publish": lambda self, *a, **k: None})()
    u._persist_chat_entry = lambda entry: None
    u.set_state = lambda *a, **k: None

    u.write_log("ADIM[calisiyor:42]: Surucu X kuruluyor")
    assert u._chat[-1]["who"] == "adim"
    assert u._chat[-1]["state"] == "calisiyor"
    assert u._chat[-1]["pct"] == 42
    assert u._chat[-1]["text"] == "Surucu X kuruluyor"


def test_write_log_adim_without_percentage_has_no_pct_field():
    from sari_ui.server import SariUI

    u = SariUI.__new__(SariUI)
    u._chat = []
    u._media = {}
    u.bus = type("B", (), {"publish": lambda self, *a, **k: None})()
    u._persist_chat_entry = lambda entry: None
    u.set_state = lambda *a, **k: None

    u.write_log("ADIM[tamam]: Bitti")
    assert "pct" not in u._chat[-1]


def test_write_log_adim_percentage_clamped_to_0_100():
    from sari_ui.server import SariUI

    u = SariUI.__new__(SariUI)
    u._chat = []
    u._media = {}
    u.bus = type("B", (), {"publish": lambda self, *a, **k: None})()
    u._persist_chat_entry = lambda entry: None
    u.set_state = lambda *a, **k: None

    u.write_log("ADIM[calisiyor:150]: asiri deger")
    assert u._chat[-1]["pct"] == 100
    u.write_log("ADIM[calisiyor:-5]: negatif deger")
    assert u._chat[-1]["pct"] == 0


def test_manager_step_sends_percentage_suffix_when_given():
    from desktop_control.manager import DesktopController

    class FakeUI:
        def __init__(self):
            self.lines = []

        def write_log(self, t):
            self.lines.append(t)

    dc = DesktopController.__new__(DesktopController)
    dc.ui = FakeUI()
    dc._step("Ornek adim", "calisiyor", 55)
    assert dc.ui.lines[-1] == "ADIM[calisiyor:55]: Ornek adim"
    dc._step("Yuzdesiz adim", "tamam")
    assert dc.ui.lines[-1] == "ADIM[tamam]: Yuzdesiz adim"


def test_pc_care_watch_progress_log_reports_ilerleme_and_bitti(tmp_path):
    import threading
    from desktop_control import pc_care

    log = tmp_path / "ilerleme.txt"
    log.write_text("ILERLEME|1|2|Birinci paket kuruluyor\nILERLEME|2|2|Ikinci paket kuruluyor\nBITTI|Hepsi bitti.\n", encoding="utf-8")

    steps = []
    done = threading.Event()

    class FakeUI:
        def write_log(self, t):
            pass

    class FakeCtx:
        ui = FakeUI()

        def step(self, title, state="calisiyor", pct=None):
            steps.append((title, state, pct))
            if state == "tamam":
                done.set()

    pc_care._watch_progress_log(FakeCtx(), str(log), timeout=10)
    assert done.wait(5), "BITTI satiri zamaninda islenmedi"
    titles = [s[0] for s in steps]
    assert "Birinci paket kuruluyor" in titles
    assert "Ikinci paket kuruluyor" in titles
    pcts = {s[0]: s[2] for s in steps}
    assert pcts["Birinci paket kuruluyor"] == 50
    assert pcts["Ikinci paket kuruluyor"] == 100
    assert steps[-1] == ("Hepsi bitti.", "tamam", 100)


def test_pc_care_watch_progress_log_reports_hata_and_stops(tmp_path):
    import threading
    from desktop_control import pc_care

    log = tmp_path / "hata.txt"
    log.write_text("HATA|Bir seyler ters gitti.\n", encoding="utf-8")

    steps = []
    done = threading.Event()

    class FakeCtx:
        ui = None

        def step(self, title, state="calisiyor", pct=None):
            steps.append((title, state, pct))
            if state == "hata":
                done.set()

    pc_care._watch_progress_log(FakeCtx(), str(log), timeout=10)
    assert done.wait(5)
    assert steps[-1] == ("Bir seyler ters gitti.", "hata", None)


def test_pc_care_drivers_install_starts_background_progress_watcher(monkeypatch):
    from desktop_control import pc_care, safety

    monkeypatch.setattr(pc_care, "IS_WIN", True)
    safety.set_confirm_handler(lambda t, m: True)

    called = {}
    monkeypatch.setattr(pc_care, "_async_elevated", lambda script, log: called.setdefault("script", script) or log)
    monkeypatch.setattr(pc_care, "_watch_progress_log", lambda ctx, log, timeout=1800.0: called.setdefault("watched", log))

    class FakeCtx:
        task_id = None

        def step(self, *a, **k):
            pass

    msg = pc_care.run(FakeCtx(), "drivers_install")
    assert "arka planda basladi" in msg.lower()
    assert "ILERLEME" in called["script"]
    assert "BITTI" in called["script"]
    assert called["watched"]


def test_pc_care_runtimes_installs_sequentially_with_progress(monkeypatch):
    from desktop_control import pc_care, safety

    monkeypatch.setattr(pc_care, "IS_WIN", True)
    safety.set_confirm_handler(lambda t, m: True)

    called = {}
    monkeypatch.setattr(pc_care, "_async_elevated", lambda script, log: called.setdefault("script", script) or log)
    monkeypatch.setattr(pc_care, "_watch_progress_log", lambda ctx, log, timeout=1800.0: called.setdefault("watched", log))

    class FakeCtx:
        task_id = None

        def step(self, *a, **k):
            pass

    msg = pc_care.run(FakeCtx(), "runtimes")
    assert "arka planda basladi" in msg.lower()
    assert called["script"].count("ILERLEME|") == len(pc_care.RUNTIMES)
    assert "BITTI" in called["script"]


def test_web_tools_download_file_reports_percentage_with_content_length(tmp_path, monkeypatch):
    from desktop_control import web_tools, safety
    from desktop_control.context import ToolContext

    safety.set_confirm_handler(lambda t, m: True)
    steps = []
    ctx = ToolContext(workspace=tmp_path, step=lambda t, s="calisiyor", p=None: steps.append((t, s, p)))

    payload = b"x" * 1000

    class FakeResp:
        status_code = 200
        headers = {"Content-Length": str(len(payload))}

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            for i in range(0, len(payload), 200):
                yield payload[i:i + 200]

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    import requests as real_requests
    monkeypatch.setattr(real_requests, "get", lambda *a, **k: FakeResp())
    out = web_tools.download_file(ctx, "https://example.com/dosya.bin")
    assert "Indirildi" in out
    assert steps[0][1] == "calisiyor"
    assert steps[-1] == (steps[-1][0], "tamam", 100)
    pcts = [s[2] for s in steps if s[2] is not None]
    assert 100 in pcts


def test_web_tools_download_file_no_content_length_still_steps(tmp_path, monkeypatch):
    from desktop_control import web_tools, safety
    from desktop_control.context import ToolContext

    safety.set_confirm_handler(lambda t, m: True)
    steps = []
    ctx = ToolContext(workspace=tmp_path, step=lambda t, s="calisiyor", p=None: steps.append((t, s, p)))

    class FakeResp:
        status_code = 200
        headers = {}

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"abc"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    import requests as real_requests
    monkeypatch.setattr(real_requests, "get", lambda *a, **k: FakeResp())
    out = web_tools.download_file(ctx, "https://example.com/dosya.bin")
    assert "Indirildi" in out
    assert steps[0][2] is None     # boyut bilinmiyor -- sahte yuzde UYDURULMADI
    assert steps[-1][1] == "tamam" and steps[-1][2] == 100


# ── Build -66: ChatGPT tarayici motoru (Asama 1) ──

def test_chatgpt_browser_manager_initialize_honest_when_browser_missing(monkeypatch):
    from desktop_control import chatgpt_browser, sari_browser

    monkeypatch.setattr(sari_browser, "find_browser", lambda *a, **k: None)
    bm = chatgpt_browser.BrowserManager()
    ok, msg = bm.initialize()
    assert ok is False and msg


def test_chatgpt_browser_manager_create_persistent_profile_is_separate_dir():
    from desktop_control import chatgpt_browser, ig_browser

    bm = chatgpt_browser.BrowserManager()
    p = bm.create_persistent_profile()
    assert "chatgpt_profile" in str(p)
    assert p.exists()
    # Instagram'in profili ile AYNI yer DEGIL (ayri, bagimsiz profil).
    igbm = ig_browser.BrowserManager("instagram")
    assert str(p) != str(igbm.create_persistent_profile())


def test_chatgpt_browser_manager_status_shape_when_closed():
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    st = bm.get_browser_status()
    assert st["open"] is False and st["platform"] == "chatgpt"
    bm.close_browser()  # acik degilken cagirmak HATA vermemeli


def test_chatgpt_browser_check_session_without_page_tries_to_open_and_fails_honestly(monkeypatch):
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    monkeypatch.setattr(bm, "open_chatgpt", lambda: (False, "tarayici acilamadi (test)"))
    sess = bm.check_session()
    assert sess["logged_in"] is False and "test" in sess["error"]


def test_chatgpt_browser_check_session_detects_login_url():
    from desktop_control import chatgpt_browser

    class FakePage:
        url = "https://auth.openai.com/login"

        def wait_for_load_state(self, *a, **k):
            pass

    bm = chatgpt_browser.BrowserManager()
    bm._page = FakePage()
    bm._ctx = object()
    sess = bm.check_session()
    assert sess["logged_in"] is False and "giris" in sess["error"]


def test_chatgpt_browser_check_session_true_when_composer_present():
    from desktop_control import chatgpt_browser

    class FakeLocator:
        def count(self):
            return 1

    class FakePage:
        url = "https://chatgpt.com/"

        def wait_for_load_state(self, *a, **k):
            pass

        def locator(self, sel):
            return FakeLocator()

    bm = chatgpt_browser.BrowserManager()
    bm._page = FakePage()
    bm._ctx = object()
    sess = bm.check_session()
    assert sess["logged_in"] is True and sess["error"] == ""


def test_chatgpt_browser_send_message_without_browser_is_honest_error():
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    ok, out = bm.send_message("merhaba")
    assert ok is False and "acik degil" in out


def test_chatgpt_browser_send_message_reads_real_reply_from_fake_page():
    from desktop_control import chatgpt_browser

    class FakeComposer:
        def click(self, timeout=10000):
            pass

        def fill(self, text):
            self.sent = text

        def press(self, key):
            pass

    class FakeLocatorFirst:
        def __init__(self, inner):
            self.first = inner

    class FakeStopBtn:
        def count(self):
            return 0  # cevap cok hizli gelmis, "Durdur" gorunmedi

        @property
        def first(self):
            class _F:
                def wait_for(self, state="visible", timeout=5000):
                    raise Exception("hic gorunmedi (normal)")

            return _F()

    class FakeMsg:
        def inner_text(self):
            return "  Gercek ChatGPT cevabi burada.  "

    class FakeMsgs:
        def count(self):
            return 2

        def nth(self, i):
            assert i == 1
            return FakeMsg()

    class FakePage:
        def locator(self, sel):
            if sel == chatgpt_browser._COMPOSER_SELECTOR:
                return FakeLocatorFirst(FakeComposer())
            if sel == chatgpt_browser._STOP_BUTTON_SELECTOR:
                return FakeStopBtn()
            if sel == chatgpt_browser._ASSISTANT_MSG_SELECTOR:
                return FakeMsgs()
            raise AssertionError(sel)

    bm = chatgpt_browser.BrowserManager()
    bm._page = FakePage()
    bm._ctx = object()
    ok, out = bm.send_message("merhaba", timeout=5)
    assert ok is True and out == "Gercek ChatGPT cevabi burada."


def test_chatgpt_browser_send_message_honest_when_no_reply_found():
    from desktop_control import chatgpt_browser

    class FakeComposer:
        def click(self, timeout=10000):
            pass

        def fill(self, text):
            pass

        def press(self, key):
            pass

    class FakeLocatorFirst:
        def __init__(self, inner):
            self.first = inner

    class FakeStopBtn:
        def count(self):
            return 0

        @property
        def first(self):
            class _F:
                def wait_for(self, state="visible", timeout=5000):
                    raise Exception("hic gorunmedi")

            return _F()

    class FakeMsgsEmpty:
        def count(self):
            return 0

    class FakePage:
        def locator(self, sel):
            if sel == chatgpt_browser._COMPOSER_SELECTOR:
                return FakeLocatorFirst(FakeComposer())
            if sel == chatgpt_browser._STOP_BUTTON_SELECTOR:
                return FakeStopBtn()
            if sel == chatgpt_browser._ASSISTANT_MSG_SELECTOR:
                return FakeMsgsEmpty()
            raise AssertionError(sel)

    bm = chatgpt_browser.BrowserManager()
    bm._page = FakePage()
    bm._ctx = object()
    ok, out = bm.send_message("merhaba", timeout=5)
    assert ok is False and "bulunamadi" in out


def test_chatgpt_browser_get_manager_is_singleton():
    from desktop_control import chatgpt_browser

    chatgpt_browser._shared = None
    a = chatgpt_browser.get_manager()
    b = chatgpt_browser.get_manager()
    assert a is b
    chatgpt_browser._shared = None


def test_chatgpt_browser_run_durum_reports_closed_when_never_opened(monkeypatch):
    from desktop_control import chatgpt_browser

    chatgpt_browser._shared = None
    out = chatgpt_browser.run(None, "durum", {})
    assert "kapali" in out
    chatgpt_browser._shared = None


def test_chatgpt_browser_run_gonder_requires_text():
    from desktop_control import chatgpt_browser

    chatgpt_browser._shared = None
    out = chatgpt_browser.run(None, "gonder", {})
    assert "Hata" in out and "text" in out
    chatgpt_browser._shared = None


def test_chatgpt_browser_run_gonder_without_session_asks_to_connect_first(monkeypatch):
    from desktop_control import chatgpt_browser

    class FakeBM:
        def check_session(self):
            return {"logged_in": False, "error": "giris ekraninda"}

    monkeypatch.setattr(chatgpt_browser, "get_manager", lambda: FakeBM())
    out = chatgpt_browser.run(None, "gonder", {"text": "merhaba"})
    assert "baglan" in out and "giris ekraninda" in out


def test_chatgpt_browser_run_gonder_relays_real_reply(monkeypatch):
    from desktop_control import chatgpt_browser

    class FakeBM:
        def check_session(self):
            return {"logged_in": True, "error": ""}

        def send_message(self, text, timeout=90):
            assert text == "merhaba"
            return True, "gercek cevap"

    monkeypatch.setattr(chatgpt_browser, "get_manager", lambda: FakeBM())
    out = chatgpt_browser.run(None, "gonder", {"text": "merhaba"})
    assert out == "gercek cevap"


def test_chatgpt_browser_run_gonder_relays_honest_failure(monkeypatch):
    from desktop_control import chatgpt_browser

    class FakeBM:
        def check_session(self):
            return {"logged_in": True, "error": ""}

        def send_message(self, text, timeout=90):
            return False, "Cevap bulunamadi (sayfa yapisi degismis olabilir)."

    monkeypatch.setattr(chatgpt_browser, "get_manager", lambda: FakeBM())
    out = chatgpt_browser.run(None, "gonder", {"text": "merhaba"})
    assert out.startswith("ChatGPT'den cevap alinamadi:") and "sayfa yapisi" in out


def test_chatgpt_browser_run_baglan_calls_recover_session(monkeypatch):
    from desktop_control import chatgpt_browser

    class FakeBM:
        def recover_session(self):
            return True, "Giris icin tarayici GORUNUR modda acildi."

    monkeypatch.setattr(chatgpt_browser, "get_manager", lambda: FakeBM())
    out = chatgpt_browser.run(None, "baglan", {})
    assert "GORUNUR" in out


def test_chatgpt_browser_run_dogrula_reports_valid_and_invalid(monkeypatch):
    from desktop_control import chatgpt_browser

    class FakeBMOk:
        def check_session(self):
            return {"logged_in": True, "error": ""}

    class FakeBMBad:
        def check_session(self):
            return {"logged_in": False, "error": "oturum yok"}

    monkeypatch.setattr(chatgpt_browser, "get_manager", lambda: FakeBMOk())
    assert "GECERLI" in chatgpt_browser.run(None, "dogrula", {})
    monkeypatch.setattr(chatgpt_browser, "get_manager", lambda: FakeBMBad())
    assert "GECERSIZ" in chatgpt_browser.run(None, "dogrula", {}) and "oturum yok" in chatgpt_browser.run(None, "dogrula", {})


def test_chatgpt_browser_run_kapat_calls_close_browser(monkeypatch):
    from desktop_control import chatgpt_browser

    closed = []

    class FakeBM:
        def close_browser(self):
            closed.append(True)

    monkeypatch.setattr(chatgpt_browser, "get_manager", lambda: FakeBM())
    out = chatgpt_browser.run(None, "kapat", {})
    assert closed and "kapatildi" in out


def test_chatgpt_browser_run_unknown_kind_gives_usage_hint():
    from desktop_control import chatgpt_browser

    out = chatgpt_browser.run(None, "bilinmeyen", {})
    assert "Gecersiz" in out and "durum" in out


def test_toolset_chatgpt_web_is_agent_only_not_live_tool():
    from desktop_control import toolset

    agent_names = {d["name"] for d in toolset.AGENT_TOOL_DECLARATIONS}
    live_names = {d["name"] for d in toolset.LIVE_TOOL_DECLARATIONS}
    assert "chatgpt_web" in agent_names
    assert "chatgpt_web" not in live_names


def test_toolset_dispatch_routes_chatgpt_web_to_run(monkeypatch):
    from desktop_control import toolset, chatgpt_browser
    from types import SimpleNamespace

    monkeypatch.setattr(chatgpt_browser, "run", lambda ctx, kind, a: f"cagrildi:{kind}")
    fake_ctx = SimpleNamespace(task_id="t1")
    r = toolset.dispatch(fake_ctx, "chatgpt_web", {"kind": "durum"})
    assert "cagrildi:durum" in r.text


def test_api_chatgpt_web_status_returns_ok_and_shape(monkeypatch):
    from sari_ui import api
    from desktop_control import chatgpt_browser

    chatgpt_browser._shared = None
    assert "chatgpt_web_status" in api.HANDLERS
    r = api.chatgpt_web_status(None, {})
    assert r["ok"] is True and r["open"] is False and r["platform"] == "chatgpt"
    chatgpt_browser._shared = None


def test_api_chatgpt_web_connect_bg_starts_background_and_logs_result(monkeypatch):
    from sari_ui import api
    import threading
    import time

    done = threading.Event()
    logged = []

    class FakeUI:
        def write_log(self, text):
            logged.append(text)
            done.set()

    class FakeBM:
        def recover_session(self):
            return True, "Giris icin tarayici GORUNUR modda acildi."

    monkeypatch.setattr("desktop_control.chatgpt_browser.get_manager", lambda: FakeBM())
    assert "chatgpt_web_connect_bg" in api.HANDLERS
    r = api.chatgpt_web_connect_bg(FakeUI(), {})
    assert r["ok"] is True
    assert done.wait(timeout=5)
    assert logged and "SYS:" in logged[0] and "GORUNUR" in logged[0]


def test_api_chatgpt_web_send_bg_rejects_empty_message():
    from sari_ui import api

    class FakeUI:
        def write_log(self, text):
            raise AssertionError("bos mesajda write_log COGRULMAMALI")

    r = api.chatgpt_web_send_bg(FakeUI(), {"text": "   "})
    assert r["ok"] is False and r["error"]


def test_api_chatgpt_web_send_bg_logs_user_then_real_reply_as_normal_bubbles(monkeypatch):
    from sari_ui import api
    import threading

    done = threading.Event()
    logged = []

    class FakeUI:
        def write_log(self, text):
            logged.append(text)
            if text.startswith("SARI (ChatGPT"):
                done.set()

    class FakeBM:
        def check_session(self):
            return {"logged_in": True, "error": ""}

        def send_message(self, text, timeout=90):
            assert text == "merhaba dunya"
            return True, "gercek chatgpt cevabi"

    monkeypatch.setattr("desktop_control.chatgpt_browser.get_manager", lambda: FakeBM())
    r = api.chatgpt_web_send_bg(FakeUI(), {"text": "merhaba dunya"})
    assert r["ok"] is True
    # Siz mesaji HEMEN (senkron) yazilir.
    assert logged and logged[0] == "Siz (ChatGPT - tarayıcı): merhaba dunya"
    assert done.wait(timeout=5)
    assert any("SARI (ChatGPT - tarayıcı): gercek chatgpt cevabi" == t for t in logged)


def test_api_chatgpt_web_send_bg_logs_honest_error_when_not_logged_in(monkeypatch):
    from sari_ui import api
    import threading

    done = threading.Event()
    logged = []

    class FakeUI:
        def write_log(self, text):
            logged.append(text)
            if text.startswith("Err:"):
                done.set()

    class FakeBM:
        def check_session(self):
            return {"logged_in": False, "error": "oturum yok"}

    monkeypatch.setattr("desktop_control.chatgpt_browser.get_manager", lambda: FakeBM())
    r = api.chatgpt_web_send_bg(FakeUI(), {"text": "merhaba"})
    assert r["ok"] is True  # istek kabul edildi (arka plan hata VERECEK, bu normal)
    assert done.wait(timeout=5)
    assert any("oturum yok" in t and "önce bağlan" in t for t in logged)


def test_api_chatgpt_web_close_calls_close_browser(monkeypatch):
    from sari_ui import api

    closed = []

    class FakeBM:
        def close_browser(self):
            closed.append(True)

    monkeypatch.setattr("desktop_control.chatgpt_browser.get_manager", lambda: FakeBM())
    assert "chatgpt_web_close" in api.HANDLERS
    r = api.chatgpt_web_close(None, {})
    assert r["ok"] is True and closed


# ── Build -66b: kilitli ChatGPT tarayici profili duzeltmesi ──

def test_chatgpt_browser_kill_stale_profile_processes_targets_only_matching_cmdline(monkeypatch):
    from desktop_control import chatgpt_browser

    class FakeProc:
        def __init__(self, pid, name, cmdline):
            self.info = {"pid": pid, "name": name, "cmdline": cmdline}
            self.terminated = False

        def terminate(self):
            self.terminated = True

    prof = str(chatgpt_browser._profile_dir())
    procs = [
        FakeProc(1, "chrome.exe", ["chrome.exe", f"--user-data-dir={prof}", "--remote-debugging-pipe"]),
        FakeProc(2, "chrome.exe", ["chrome.exe", "--user-data-dir=C:\\Users\\x\\ChromeProfile", "--foo"]),  # kullanicinin KENDI Chrome'u -- DOKUNULMAMALI
        FakeProc(3, "notepad.exe", ["notepad.exe"]),
    ]

    class FakePsutil:
        @staticmethod
        def process_iter(attrs):
            return procs

    monkeypatch.setitem(__import__("sys").modules, "psutil", FakePsutil())
    bm = chatgpt_browser.BrowserManager()
    n = bm._kill_stale_profile_processes()
    assert n == 1
    assert procs[0].terminated is True
    assert procs[1].terminated is False  # kullanicinin GUNLUK Chrome'u ASLA ETKILENMEMELI
    assert procs[2].terminated is False


def test_chatgpt_browser_kill_stale_profile_processes_honest_zero_without_psutil(monkeypatch):
    from desktop_control import chatgpt_browser
    import sys

    monkeypatch.setitem(sys.modules, "psutil", None)  # psutil "yok" gibi simule et
    real_import = __import__("builtins").__import__

    def fake_import(name, *a, **k):
        if name == "psutil":
            raise ImportError("psutil yok (test)")
        return real_import(name, *a, **k)

    monkeypatch.setattr("builtins.__import__", fake_import)
    bm = chatgpt_browser.BrowserManager()
    assert bm._kill_stale_profile_processes() == 0


def test_chatgpt_browser_launch_retries_once_after_killing_stale_process_on_locked_profile(monkeypatch):
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    monkeypatch.setattr(bm, "initialize", lambda: (True, "ok"))
    monkeypatch.setattr(bm, "create_persistent_profile", lambda: chatgpt_browser._profile_dir())
    killed = {"n": 0}
    monkeypatch.setattr(bm, "_kill_stale_profile_processes", lambda: (killed.__setitem__("n", killed["n"] + 1) or 1))

    calls = {"n": 0}

    class FakeTargetClosedError(Exception):
        pass

    class FakeCtx:
        pages = []

        def new_page(self):
            return object()

    class FakeChromium:
        def launch_persistent_context(self, *a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise FakeTargetClosedError("Target page, context or browser has been closed")
            return FakeCtx()

    class FakePW:
        chromium = FakeChromium()

        def stop(self):
            pass

    class FakeSyncPW:
        def start(self):
            return FakePW()

    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: FakeSyncPW())
    monkeypatch.setattr(chatgpt_browser.time, "sleep", lambda s: None)
    ok, msg = bm.launch_browser(headless=True)
    assert ok is True
    assert calls["n"] == 2          # ilk deneme basarisiz, temizlik sonrasi IKINCI deneme basarili
    assert killed["n"] == 1         # SADECE bir kez temizlik yapildi (sonsuz donguye GIRMEDI)


def test_chatgpt_browser_launch_gives_honest_actionable_error_when_cleanup_does_not_help(monkeypatch):
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    monkeypatch.setattr(bm, "initialize", lambda: (True, "ok"))
    monkeypatch.setattr(bm, "create_persistent_profile", lambda: chatgpt_browser._profile_dir())
    monkeypatch.setattr(bm, "_kill_stale_profile_processes", lambda: 0)  # temizlenecek bir sey bulunamadi

    class FakeTargetClosedError(Exception):
        pass

    class FakeChromium:
        def launch_persistent_context(self, *a, **k):
            raise FakeTargetClosedError("Target page, context or browser has been closed")

    class FakePW:
        chromium = FakeChromium()

        def stop(self):
            pass

    class FakeSyncPW:
        def start(self):
            return FakePW()

    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: FakeSyncPW())
    ok, msg = bm.launch_browser(headless=True)
    assert ok is False
    assert "baska bir pencerede" in msg and "kilitli" in msg


def test_chatgpt_browser_close_browser_also_sweeps_stale_processes(monkeypatch):
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    called = []
    monkeypatch.setattr(bm, "_kill_stale_profile_processes", lambda: called.append(True) or 0)
    bm.close_browser()
    assert called == [True]


# ── Build -68: ChatGPT tarayicisi icin 'kendi Chrome'um' modu ──

def test_chatgpt_browser_get_mode_defaults_to_izole():
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    assert bm._get_mode() == "izole"


def test_chatgpt_browser_get_mode_reads_setting():
    from desktop_control import chatgpt_browser, settings

    settings.set_value("chatgpt_browser_mode", "kendi_chrome")
    bm = chatgpt_browser.BrowserManager()
    assert bm._get_mode() == "kendi_chrome"


def test_chatgpt_browser_get_mode_ignores_invalid_value():
    from desktop_control import chatgpt_browser, settings

    settings.set_value("chatgpt_browser_mode", "gecersiz-deger")
    bm = chatgpt_browser.BrowserManager()
    assert bm._get_mode() == "izole"


def test_chatgpt_browser_kill_all_chrome_processes_is_broad_unlike_stale_cleanup(monkeypatch):
    from desktop_control import chatgpt_browser

    class FakeProc:
        def __init__(self, pid, name):
            self.info = {"pid": pid, "name": name}
            self.terminated = False

        def terminate(self):
            self.terminated = True

    procs = [FakeProc(1, "chrome.exe"), FakeProc(2, "msedge.exe"), FakeProc(3, "notepad.exe")]

    class FakePsutil:
        @staticmethod
        def process_iter(attrs):
            return procs

    monkeypatch.setitem(__import__("sys").modules, "psutil", FakePsutil())
    bm = chatgpt_browser.BrowserManager()
    n = bm._kill_all_chrome_processes()
    assert n == 2
    assert procs[0].terminated and procs[1].terminated
    assert procs[2].terminated is False


def test_chatgpt_browser_launch_own_chrome_declines_without_confirmation(monkeypatch):
    from desktop_control import chatgpt_browser, safety, sari_browser

    monkeypatch.setattr(sari_browser, "_port_open", lambda port: False)
    safety.set_confirm_handler(None)  # onay mekanizmasi yok -> REDDEDER
    bm = chatgpt_browser.BrowserManager()
    ok, msg = bm._launch_own_chrome()
    assert ok is False and "onaylamadi" in msg
    safety.set_confirm_handler(None)


def test_chatgpt_browser_launch_own_chrome_asks_confirmation_every_time(monkeypatch):
    from desktop_control import chatgpt_browser, safety, sari_browser

    asked = []

    def handler(title, msg):
        asked.append(title)
        return True

    monkeypatch.setattr(sari_browser, "_port_open", lambda port: False)
    safety.set_confirm_handler(handler)
    bm = chatgpt_browser.BrowserManager()
    bm._exe = "chrome.exe"
    monkeypatch.setattr(bm, "_kill_all_chrome_processes", lambda: 0)
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: object())
    # port acilmayacak -> zaman asimi ile basarisiz olmasi beklenir ama ONAY istendigi dogrulanir
    monkeypatch.setattr(chatgpt_browser.time, "sleep", lambda s: None)
    bm._launch_own_chrome()
    assert asked and "Chrome" in asked[0]
    safety.set_confirm_handler(None)


def test_chatgpt_browser_launch_own_chrome_connects_without_reasking_when_port_already_open(monkeypatch):
    from desktop_control import chatgpt_browser, safety, sari_browser

    asked = []
    safety.set_confirm_handler(lambda t, m: asked.append(t) or True)
    monkeypatch.setattr(sari_browser, "_port_open", lambda port: True)  # zaten ACIK (daha once baglanilmis)

    class FakeCtx:
        pages = []

        def new_page(self):
            return object()

    class FakeBrowser:
        contexts = [FakeCtx()]

    class FakeChromium:
        def connect_over_cdp(self, url):
            return FakeBrowser()

    class FakePW:
        chromium = FakeChromium()

        def stop(self):
            pass

    class FakeSyncPW:
        def start(self):
            return FakePW()

    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: FakeSyncPW())
    bm = chatgpt_browser.BrowserManager()
    ok, msg = bm._launch_own_chrome()
    assert ok is True, msg
    assert asked == []  # port zaten acikken TEKRAR ONAY istenmemeli
    assert bm._own_chrome is True
    safety.set_confirm_handler(None)


def test_chatgpt_browser_launch_browser_dispatches_to_own_chrome_mode(monkeypatch):
    from desktop_control import chatgpt_browser, settings

    settings.set_value("chatgpt_browser_mode", "kendi_chrome")
    bm = chatgpt_browser.BrowserManager()
    monkeypatch.setattr(bm, "initialize", lambda: (True, "ok"))
    called = []
    monkeypatch.setattr(bm, "_launch_own_chrome", lambda: (called.append(True) or (True, "baglanildi")))
    ok, msg = bm.launch_browser()
    assert ok is True and called == [True]


def test_chatgpt_browser_close_browser_in_own_chrome_mode_never_closes_users_chrome(monkeypatch):
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    bm._own_chrome = True

    class FakeCtx:
        def close(self):
            raise AssertionError("kullanicinin GERCEK Chrome'u ASLA kapatilmamali")

    bm._ctx = FakeCtx()
    bm.close_browser()  # AssertionError FIRLAMAMALI -- ctx.close() cagrilmamali
    assert bm._ctx is None and bm._own_chrome is False


def test_chatgpt_browser_status_reports_mode_and_own_chrome_flag():
    from desktop_control import chatgpt_browser, settings

    settings.set_value("chatgpt_browser_mode", "kendi_chrome")
    bm = chatgpt_browser.BrowserManager()
    st = bm.get_browser_status()
    assert st["mode"] == "kendi_chrome" and st["own_chrome"] is False


def test_api_chatgpt_web_set_mode_validates_and_persists(monkeypatch):
    from sari_ui import api
    from desktop_control import settings

    assert "chatgpt_web_set_mode" in api.HANDLERS
    bad = api.chatgpt_web_set_mode(None, {"mode": "cokgecersiz"})
    assert bad["ok"] is False
    r = api.chatgpt_web_set_mode(None, {"mode": "kendi_chrome"})
    assert r["ok"] is True and r["mode"] == "kendi_chrome"
    assert settings.get("chatgpt_browser_mode") == "kendi_chrome"


# ── Build -69: kendi_chrome modu SARI'nin KENDI penceresini kapatiyordu (GERCEK kullanici bildirimi) ──

def test_chatgpt_browser_kill_all_chrome_processes_never_kills_sari_own_ui_window(monkeypatch):
    from desktop_control import chatgpt_browser
    from app_paths import data_path

    ui_profile = str(data_path("ui_profile", ".keep").parent)

    class FakeProc:
        def __init__(self, pid, name, cmdline):
            self.info = {"pid": pid, "name": name, "cmdline": cmdline}
            self.terminated = False

        def terminate(self):
            self.terminated = True

    procs = [
        FakeProc(1, "chrome.exe", ["chrome.exe", f"--app=http://127.0.0.1:1234", f"--user-data-dir={ui_profile}"]),  # SARI'nin KENDI penceresi
        FakeProc(2, "chrome.exe", ["chrome.exe", "--user-data-dir=C:\\Users\\x\\Default", "--foo"]),  # kullanicinin GUNLUK Chrome'u -- KAPATILMALI
        FakeProc(3, "notepad.exe", ["notepad.exe"]),
    ]

    class FakePsutil:
        @staticmethod
        def process_iter(attrs):
            return procs

    monkeypatch.setitem(__import__("sys").modules, "psutil", FakePsutil())
    bm = chatgpt_browser.BrowserManager()
    n = bm._kill_all_chrome_processes()
    assert n == 1
    assert procs[0].terminated is False, "SARI'nin KENDI arayuz penceresi ASLA kapatilmamali"
    assert procs[1].terminated is True
    assert procs[2].terminated is False


def test_chatgpt_browser_kill_all_chrome_processes_protects_instagram_and_chatgpt_isolated_profiles(monkeypatch):
    from desktop_control import chatgpt_browser, ig_browser

    ig_prof = str(ig_browser._profile_dir("instagram"))
    cg_prof = str(chatgpt_browser._profile_dir())

    class FakeProc:
        def __init__(self, pid, name, cmdline):
            self.info = {"pid": pid, "name": name, "cmdline": cmdline}
            self.terminated = False

        def terminate(self):
            self.terminated = True

    procs = [
        FakeProc(1, "chrome.exe", ["chrome.exe", f"--user-data-dir={ig_prof}"]),
        FakeProc(2, "chrome.exe", ["chrome.exe", f"--user-data-dir={cg_prof}"]),
    ]

    class FakePsutil:
        @staticmethod
        def process_iter(attrs):
            return procs

    monkeypatch.setitem(__import__("sys").modules, "psutil", FakePsutil())
    bm = chatgpt_browser.BrowserManager()
    n = bm._kill_all_chrome_processes()
    assert n == 0
    assert all(p.terminated is False for p in procs)


def test_chatgpt_browser_protected_profile_dirs_includes_ui_and_platform_profiles():
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    dirs = bm._protected_profile_dirs()
    assert any("ui_profile" in d for d in dirs)
    assert any("chatgpt_profile" in d for d in dirs)
    assert any("ig_profile" in d for d in dirs)


# ---------------------------------------------------------------------------
# BUILD -70: "kendi_chrome" modunda GERCEK kullanici testinde bulunan 2 hata:
#  1) _kill_all_chrome_processes terminate() sinyali gonderip surecin GERCEKTEN
#     oldugunu beklemiyordu -> Chrome'un SingletonLock dosyasi hala tutulu
#     oldugundan yeniden baslatma "hata ayiklama portu acilmadi (zaman asimi)"
#     ile basarisiz oluyordu. Simdi psutil.wait_procs ile GERCEKTEN beklenir,
#     gerekirse kill() ile zorlanir.
#  2) SARI'nin baglandigi sekme, kullanicinin GORDUGU/aktif sekme olmayabiliyordu
#     (kullanici "google sayfasi acik, chatgpt'ye girmiyor" bildirdi) -> artik
#     hem _launch_own_chrome hem open_chatgpt sonunda bring_to_front() cagrilir.
# ---------------------------------------------------------------------------


def test_chatgpt_browser_kill_all_chrome_processes_waits_for_real_exit(monkeypatch):
    from desktop_control import chatgpt_browser

    class FakeProc:
        def __init__(self, pid, name):
            self.info = {"pid": pid, "name": name}
            self.terminated = False
            self.killed = False

        def terminate(self):
            self.terminated = True

    procs = [FakeProc(1, "chrome.exe"), FakeProc(2, "chrome.exe")]
    waited = []

    class FakePsutil:
        @staticmethod
        def process_iter(attrs):
            return procs

        @staticmethod
        def wait_procs(plist, timeout=None):
            waited.append((list(plist), timeout))
            # ilk cagri: hicbiri henuz olmedi (alive donsun) -> ikinci cagriya girsin
            if len(waited) == 1:
                return [], list(plist)
            return list(plist), []

    monkeypatch.setitem(__import__("sys").modules, "psutil", FakePsutil())
    bm = chatgpt_browser.BrowserManager()
    n = bm._kill_all_chrome_processes()
    assert n == 2
    # ilk wait_procs'ta hala "alive" donenler kill() ile zorlanmali
    assert all(p.terminated for p in procs)
    assert len(waited) == 2, "olmeyen surecler icin IKINCI bir wait_procs cagrisi yapilmali (kill sonrasi)"


def test_chatgpt_browser_launch_own_chrome_brings_page_to_front(monkeypatch):
    from desktop_control import chatgpt_browser, safety, sari_browser

    safety.set_confirm_handler(None)
    monkeypatch.setattr(sari_browser, "_port_open", lambda port: True)  # zaten acik -> onay gerekmez

    front_calls = []

    class FakePage:
        def is_closed(self):
            return False

        def bring_to_front(self):
            front_calls.append(True)

    class FakeCtx:
        pages = [FakePage()]

    class FakeBrowser:
        contexts = [FakeCtx()]

    class FakeChromium:
        def connect_over_cdp(self, url):
            return FakeBrowser()

    class FakePW:
        chromium = FakeChromium()

        def stop(self):
            pass

    class FakeSyncPW:
        def start(self):
            return FakePW()

    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: FakeSyncPW())
    bm = chatgpt_browser.BrowserManager()
    ok, msg = bm._launch_own_chrome()
    assert ok is True, msg
    assert front_calls == [True], "baglanilan sekme kullaniciya GORUNUR kilinmali (bring_to_front)"
    safety.set_confirm_handler(None)


def test_chatgpt_browser_open_chatgpt_brings_page_to_front(monkeypatch):
    from desktop_control import chatgpt_browser

    bm = chatgpt_browser.BrowserManager()
    front_calls = []

    class FakePage:
        url = chatgpt_browser.CHATGPT_URL

        def goto(self, url, wait_until=None, timeout=None):
            pass

        def bring_to_front(self):
            front_calls.append(True)

    bm._ctx = object()
    bm._page = FakePage()
    ok, msg = bm.open_chatgpt()
    assert ok is True, msg
    assert front_calls == [True]


def test_chatgpt_browser_kill_all_chrome_processes_tolerates_missing_wait_procs(monkeypatch):
    """psutil surumu/sahte nesnesi wait_procs sunmazsa bile sessizce devam etmeli,
    terminate() edilen surec sayisini dogru dondurmeli (eski davranis regresyon korumasi)."""
    from desktop_control import chatgpt_browser

    class FakeProc:
        def __init__(self, pid, name):
            self.info = {"pid": pid, "name": name}

        def terminate(self):
            pass

    procs = [FakeProc(1, "chrome.exe")]

    class FakePsutil:
        @staticmethod
        def process_iter(attrs):
            return procs
        # wait_procs KASITLI OLARAK yok

    monkeypatch.setitem(__import__("sys").modules, "psutil", FakePsutil())
    bm = chatgpt_browser.BrowserManager()
    n = bm._kill_all_chrome_processes()
    assert n == 1


# ---------------------------------------------------------------------------
# BUILD -71: "masaustu" (ChatGPT masaustu uygulamasi) modu -- Playwright/CDP
# KULLANMAZ, bu yuzden Google/OpenAI'nin tarayici-otomasyonu tespiti (kullanici
# "kendi Chrome'umda bile bot olarak algiliyor" diye bildirdi) buraya HIC
# UYGULANMAZ. SARI, kullanicinin kendi kurdugu ChatGPT masaustu programini
# fare/klavye ile kullanir (ayni WhatsApp Desktop ozelligindeki gibi).
# ---------------------------------------------------------------------------


def test_chatgpt_desktop_get_mode_accepts_masaustu():
    from desktop_control import chatgpt_browser, settings

    settings.set_value("chatgpt_browser_mode", "masaustu")
    bm = chatgpt_browser.BrowserManager()
    assert bm._get_mode() == "masaustu"
    settings.set_value("chatgpt_browser_mode", "izole")


def test_chatgpt_desktop_check_session_reports_window_closed(monkeypatch):
    from desktop_control import chatgpt_desktop

    monkeypatch.setattr(chatgpt_desktop, "_window_open", lambda: False)
    sess = chatgpt_desktop.check_session()
    assert sess["logged_in"] is False
    assert "acik degil" in sess["error"]


def test_chatgpt_desktop_check_session_reports_composer_missing(monkeypatch):
    from desktop_control import chatgpt_desktop

    monkeypatch.setattr(chatgpt_desktop, "_window_open", lambda: True)
    monkeypatch.setattr(chatgpt_desktop, "_find_composer", lambda: None)
    sess = chatgpt_desktop.check_session()
    assert sess["logged_in"] is False


def test_chatgpt_desktop_check_session_logged_in_when_composer_found(monkeypatch):
    from desktop_control import chatgpt_desktop

    monkeypatch.setattr(chatgpt_desktop, "_window_open", lambda: True)
    monkeypatch.setattr(chatgpt_desktop, "_find_composer", lambda: {"x": 500, "y": 900})
    sess = chatgpt_desktop.check_session()
    assert sess["logged_in"] is True and sess["error"] == ""


def test_chatgpt_desktop_focus_honest_error_when_app_not_found(monkeypatch):
    from desktop_control import chatgpt_desktop

    monkeypatch.setattr("actions.open_app.open_app", lambda name: "'ChatGPT' bulunamadi veya acilamadi.")
    ok, msg = chatgpt_desktop._focus()
    assert ok is False
    assert "bulunamadi" in msg.lower()


def test_chatgpt_desktop_send_message_fails_honestly_without_composer(monkeypatch):
    from desktop_control import chatgpt_desktop

    monkeypatch.setattr(chatgpt_desktop, "_focus", lambda: (True, "odaklandi"))
    monkeypatch.setattr(chatgpt_desktop, "_find_composer", lambda: None)
    ok, msg = chatgpt_desktop.send_message("merhaba")
    assert ok is False
    assert "yazi kutusu bulunamadi" in msg.lower()


def test_chatgpt_desktop_send_message_types_clicks_and_reads_stable_reply(monkeypatch):
    from desktop_control import chatgpt_desktop, gui

    monkeypatch.setattr(chatgpt_desktop, "_focus", lambda: (True, "odaklandi"))
    monkeypatch.setattr(chatgpt_desktop, "_find_composer", lambda: {"x": 500, "y": 900})
    clicked, typed = [], []
    monkeypatch.setattr(gui, "click", lambda x, y: clicked.append((x, y)))
    monkeypatch.setattr(gui, "type_text", lambda t, press_enter=False: typed.append((t, press_enter)))

    calls = {"n": 0}

    def fake_list(hint, max_items=200, time_budget=4.0):
        calls["n"] += 1
        # ilk cagrida bos/degisken, sonra sabitlesen bir cevap
        if calls["n"] < 3:
            return [{"name": f"yaziliyor {calls['n']}", "type": "Text", "x": 1, "y": 1}]
        return [{"name": "Merhaba! Nasil yardimci olabilirim?", "type": "Text", "x": 1, "y": 1}]

    monkeypatch.setattr(gui, "list_ui_elements", fake_list)
    monkeypatch.setattr(chatgpt_desktop.time, "sleep", lambda s: None)
    ok, out = chatgpt_desktop.send_message("merhaba", timeout=10)
    assert ok is True, out
    assert "Merhaba" in out
    assert clicked == [(500, 900)]
    assert typed == [("merhaba", True)]


def test_chatgpt_desktop_send_message_times_out_honestly_with_no_text(monkeypatch):
    from desktop_control import chatgpt_desktop, gui

    monkeypatch.setattr(chatgpt_desktop, "_focus", lambda: (True, "odaklandi"))
    monkeypatch.setattr(chatgpt_desktop, "_find_composer", lambda: {"x": 1, "y": 1})
    monkeypatch.setattr(gui, "click", lambda x, y: None)
    monkeypatch.setattr(gui, "type_text", lambda t, press_enter=False: None)
    monkeypatch.setattr(gui, "list_ui_elements", lambda *a, **k: [])
    # zamani ilerlet ki dongu hemen bitsin
    t = {"now": 0.0}
    monkeypatch.setattr(chatgpt_desktop.time, "time", lambda: t.__setitem__("now", t["now"] + 5) or t["now"])
    monkeypatch.setattr(chatgpt_desktop.time, "sleep", lambda s: None)
    ok, msg = chatgpt_desktop.send_message("merhaba", timeout=1)
    assert ok is False
    assert "okunamadi" in msg.lower()


def test_chatgpt_browser_routes_check_session_to_desktop_mode_when_masaustu(monkeypatch):
    from desktop_control import chatgpt_browser, chatgpt_desktop, settings

    settings.set_value("chatgpt_browser_mode", "masaustu")
    monkeypatch.setattr(chatgpt_desktop, "check_session", lambda: {"logged_in": True, "error": ""})
    bm = chatgpt_browser.BrowserManager()
    sess = bm.check_session()
    assert sess == {"logged_in": True, "error": ""}
    settings.set_value("chatgpt_browser_mode", "izole")


def test_chatgpt_browser_routes_send_message_to_desktop_mode_when_masaustu(monkeypatch):
    from desktop_control import chatgpt_browser, chatgpt_desktop, settings

    settings.set_value("chatgpt_browser_mode", "masaustu")
    monkeypatch.setattr(chatgpt_desktop, "send_message", lambda text, timeout=90.0: (True, f"echo:{text}"))
    bm = chatgpt_browser.BrowserManager()
    ok, out = bm.send_message("selam")
    assert ok is True and out == "echo:selam"
    settings.set_value("chatgpt_browser_mode", "izole")


def test_chatgpt_browser_routes_recover_session_to_desktop_connect_when_masaustu(monkeypatch):
    from desktop_control import chatgpt_browser, chatgpt_desktop, settings

    settings.set_value("chatgpt_browser_mode", "masaustu")
    monkeypatch.setattr(chatgpt_desktop, "connect", lambda: (True, "acildi"))
    bm = chatgpt_browser.BrowserManager()
    ok, msg = bm.recover_session()
    assert ok is True and msg == "acildi"
    settings.set_value("chatgpt_browser_mode", "izole")


def test_chatgpt_browser_status_routes_to_desktop_mode_when_masaustu(monkeypatch):
    from desktop_control import chatgpt_browser, chatgpt_desktop, settings

    settings.set_value("chatgpt_browser_mode", "masaustu")
    monkeypatch.setattr(chatgpt_desktop, "get_status", lambda: {"platform": "chatgpt", "open": True})
    bm = chatgpt_browser.BrowserManager()
    st = bm.get_browser_status()
    assert st["mode"] == "masaustu" and st["open"] is True
    settings.set_value("chatgpt_browser_mode", "izole")


def test_chatgpt_browser_close_browser_never_touches_users_desktop_app_when_masaustu(monkeypatch):
    from desktop_control import chatgpt_browser, settings

    settings.set_value("chatgpt_browser_mode", "masaustu")
    bm = chatgpt_browser.BrowserManager()
    called = []
    monkeypatch.setattr(bm, "_kill_stale_profile_processes", lambda: called.append(True))
    monkeypatch.setattr(bm, "_kill_all_chrome_processes", lambda: called.append(True))
    bm.close_browser()
    assert called == [], "masaustu modunda hicbir surec kapatma fonksiyonu cagrilmamali"
    settings.set_value("chatgpt_browser_mode", "izole")


def test_chatgpt_web_set_mode_handler_accepts_masaustu(monkeypatch):
    from desktop_control import settings
    from sari_ui import api

    r = api.chatgpt_web_set_mode(None, {"mode": "masaustu"})
    assert r.get("ok") is True and r.get("mode") == "masaustu"
    assert settings.get("chatgpt_browser_mode") == "masaustu"
    settings.set_value("chatgpt_browser_mode", "izole")
