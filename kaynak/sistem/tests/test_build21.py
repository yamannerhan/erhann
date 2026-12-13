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
        assert (tmp_path / "bar" / "manifest.json").is_file()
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


def test_ext_management_api_handlers_registered():
    from sari_ui import api
    for name in ("ext_disable", "ext_enable", "ext_update", "ext_restore", "ext_check_updates"):
        assert name in api.HANDLERS


def test_price_research_new_categories_present():
    from desktop_control import web_research
    for cat in ("market", "yemek", "emlak", "oto", "mobilya", "tekstil", "kozmetik", "insaat",
                "evcilhayvan", "kitap", "spor", "bebek", "uluslararasi"):
        assert cat in web_research.CATEGORY_SITES and web_research.CATEGORY_SITES[cat]
