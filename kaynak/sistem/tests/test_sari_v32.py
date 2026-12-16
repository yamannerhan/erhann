"""SARI v3.2: akici fare (144 Hz), mikrofon isleme/barge-in, paralel gorev, gizli mod, arayuz."""

import math
import struct

import pytest

from desktop_control import gui, settings, winput
from voice_dsp import MicProcessor, apply_gain, rms


def pcm(amp, n=512, freq=220):
    return struct.pack(f"<{n}h", *[int(amp * math.sin(2 * math.pi * freq * i / 16000)) for i in range(n)])


# ── 144 Hz fare ─────────────────────────────────────────────────────────────
def test_glide_points_frame_count_and_endpoints():
    pts = winput.glide_points(0, 0, 1000, 500, 0.2, 144)
    assert len(pts) == round(0.2 * 144) == 29
    assert pts[-1] == (1000, 500)                         # tam hedefe varir
    xs = [p[0] for p in pts]
    assert xs == sorted(xs)                                # geri gitmez
    steps = [b - a for a, b in zip(xs, xs[1:])]
    assert steps[0] > steps[-1]                            # ease-out: once hizli, sonra yavas


def test_glide_duration_is_short_and_capped():
    assert winput.glide_duration(10) <= 0.06
    assert winput.glide_duration(5000) == winput.MAX_GLIDE_SECONDS <= 0.25
    # tam ekran gezisi 144 FPS'te en fazla ~32 kare
    assert len(winput.glide_points(0, 0, 1900, 1000, winput.glide_duration(2147), 144)) <= 32


def test_glide_runs_at_target_rate(monkeypatch):
    moves = []
    monkeypatch.setattr(winput, "cursor_pos", lambda: (0, 0))
    monkeypatch.setattr(winput, "move_to", lambda x, y: moves.append((x, y)))
    import time

    t0 = time.perf_counter()
    winput.glide(800, 400, duration=0.1, fps=144)
    dt = time.perf_counter() - t0
    assert len(moves) == 14 and moves[-1] == (800, 400)
    assert 0.08 < dt < 0.25                                # sure tutarli (zaman asimi/yavaslama yok)


def test_vk_mapping():
    assert winput.vk_for("ctrl") == 0x11 and winput.vk_for("enter") == 0x0D and winput.vk_for("f5") == 0x74
    assert winput.vk_for("a") == ord("A") and winput.vk_for("uc_boyutlu") is None


def test_gui_prefers_native_and_falls_back(monkeypatch):
    calls = []
    monkeypatch.setattr(gui, "IS_WIN", True)
    monkeypatch.setattr(gui, "_native_ok", True)
    monkeypatch.setattr(gui, "_ensure_dpi", lambda: None)
    monkeypatch.setattr(winput, "screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(winput, "glide", lambda x, y, **k: calls.append(("glide", x, y)))
    monkeypatch.setattr(winput, "click", lambda b, c: calls.append(("click", b, c)))
    r = gui.click(500, 500)
    assert ("click", "left", 1) in calls and calls[0][0] == "glide" and "tik" in r
    # yerel girdi bozulursa pyautogui'ye duser (burada pyautogui yok → GuiUnavailable, yani dustugunu kanitlar)
    monkeypatch.setattr(winput, "click", lambda b, c: (_ for _ in ()).throw(OSError("x")))
    with pytest.raises(gui.GuiUnavailable):
        gui.click(500, 500)
    assert gui._native_ok is False
    gui._native_ok = True


def test_type_text_native_unicode_and_press_keys(monkeypatch):
    seen = []
    monkeypatch.setattr(gui, "IS_WIN", True)
    monkeypatch.setattr(gui, "_native_ok", True)
    monkeypatch.setattr(winput, "type_unicode", lambda t: seen.append(("type", t)))
    monkeypatch.setattr(winput, "press_combo", lambda k: seen.append(("keys", tuple(k))) or True)
    gui.type_text("Çağrı şüğıİ", press_enter=True)
    gui.press_keys("ctrl+shift+t")
    assert seen == [("type", "Çağrı şüğıİ"), ("keys", ("enter",)), ("keys", ("ctrl", "shift", "t"))]


# ── mikrofon: kazanc ve barge-in ────────────────────────────────────────────
def test_quiet_mic_gets_boosted():
    p = MicProcessor()
    for _ in range(40):                                    # once oda sessizligi ogrenilir
        p.process(pcm(40), speaking=False)
    for _ in range(30):                                    # sonra zayif mikrofonla konusma
        out, barge, lvl = p.process(pcm(500), speaking=False)
    assert rms(out) > rms(pcm(500)) * 2.5                 # zayif mikrofon yukseltilir
    assert not barge


def test_silence_not_boosted_and_floor_learned():
    p = MicProcessor()
    for _ in range(100):
        out, _, _ = p.process(pcm(60), speaking=False)
    assert rms(out) < 120 and p.gain < 1.3


def test_apply_gain_clips():
    out = apply_gain(pcm(30000, 64), 6.0)
    vals = struct.unpack("<64h", out)
    assert max(vals) <= 32767 and min(vals) >= -32768


def test_barge_in_when_user_speaks_over_assistant():
    # BARGE_FRAMES 8'e yukseltildi (kulaklik yoksa yanki yuzunden cumle yarida kesilmesin diye);
    # bu yuzden gercek soz kesme icin biraz daha fazla ardisik yuksek-seviyeli kare gerekiyor.
    p = MicProcessor(barge_in=True)
    loud = pcm(9000)
    res = [p.process(loud, speaking=True) for _ in range(9)]
    assert any(r[1] for r in res)                          # birkac kare sonra araya girildi
    assert res[0][0] is None                               # ilk karelerde (henuz emin degil) gonderilmez


def test_assistant_own_quiet_echo_does_not_barge():
    p = MicProcessor(barge_in=True)
    echo = pcm(900)
    assert not any(p.process(echo, speaking=True)[1] for _ in range(50))


def test_barge_in_disabled_never_sends_while_speaking():
    p = MicProcessor(barge_in=False)
    out, barge, _ = p.process(pcm(9000), speaking=True)
    assert out is None and not barge


def test_normal_speech_passes_when_assistant_silent():
    out, barge, _ = MicProcessor().process(pcm(4000), speaking=False)
    assert out is not None and not barge


def test_main_wires_vad_config_barge_and_interrupt():
    src = open("main.py", encoding="utf-8").read()
    assert "**extra" in src                                # hizli algilama ayari gercekten uygulanir
    assert "MicProcessor" in src and "_flush_playback" in src
    assert 'getattr(sc, "interrupted"' in src
    assert "prefix_padding_ms=200" in src


# ── Arayuz: tek pencere kontrolu, tek 'PRO', kendi kendini degistirme ───────
import json
import pathlib

WEB = pathlib.Path("eroai_ui/web")


def test_no_duplicate_window_buttons_or_pro_labels():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'id="wMin"' not in html and 'id="wMax"' not in html and 'class="winctl"' not in html   # yalnizca Windows'un kendi dugmeleri
    assert "pill pro" not in html
    assert html.count("PRO") == 1                                                               # surum yazisi tek yerde
    assert "<title>EROAI</title>" in html
    assert "wMin" not in (WEB / "app.js").read_text(encoding="utf-8")


def test_hidden_mode_keeps_running(monkeypatch):
    from eroai_ui.server import SariUI

    settings.set_value("hidden_mode", True)
    assert SariUI._is_hidden() is True
    settings.set_value("hidden_mode", False)
    assert SariUI._is_hidden() is False


def test_manager_does_not_unhide_ui_in_hidden_mode():
    from desktop_control.manager import DesktopController

    class Root:
        calls = []

        def after(self, ms, fn):
            Root.calls.append("after")

        def iconify(self):
            Root.calls.append("iconify")

    class U:
        root = Root()

    c = DesktopController.__new__(DesktopController)
    c.ui, c._hidden, c._ui_hidden, c._tasks = U(), True, False, {}
    import threading

    c._lock = threading.Lock()
    c._before_gui()
    c._restore_ui()
    assert Root.calls == [] and c._ui_hidden is False        # gizliyken pencereye hic dokunmaz


def test_ui_overlay_edit_restore_and_validation(tmp_path):
    from eroai_ui import customize

    reloads = []
    customize.set_reload_callback(lambda: reloads.append(1))
    assert "color" in customize.read("style.css")
    with pytest.raises(ValueError):
        customize.read("../main.py")
    with pytest.raises(ValueError):
        customize.edit("server.py", "a", "b")
    with pytest.raises(ValueError):
        customize.edit("style.css", "BU_METIN_YOK_123", "x")
    msg = customize.edit("style.css", "--bg:#060606;", "--bg:#101820;")
    assert "guncellendi" in msg and reloads
    assert "--bg:#101820;" in customize.read("style.css")
    assert "--bg:#060606;" in (WEB / "style.css").read_text(encoding="utf-8")        # orijinal dosya BOZULMADI
    with pytest.raises(ValueError):
        customize.edit("app.js", "function applyAccent(a){", "function applyAccent(a){ {{{")   # denge bozan degisiklik reddedilir
    assert "orijinaline" in customize.restore() and "--bg:#060606;" in customize.read("style.css")
    customize.set_reload_callback(None)


def test_overlay_served_and_auto_reverted_on_js_error(tmp_path):
    from eroai_ui import customize
    from eroai_ui.server import SariUI

    u = SariUI(launch=False, dev=True)
    try:
        import http.client

        customize.edit("style.css", "--bg:#060606;", "--bg:#0a1a2a;")
        c = http.client.HTTPConnection("127.0.0.1", u.port, timeout=5)
        c.request("GET", "/style.css")
        assert b"--bg:#0a1a2a;" in c.getresponse().read()                       # degisiklik sunuldu
        ck = {"Cookie": f"eroai_k={u.token}"}
        c = http.client.HTTPConnection("127.0.0.1", u.port, timeout=5)
        c.request("POST", "/api/ui_error", body=json.dumps({"msg": "SyntaxError"}), headers=ck)
        assert json.loads(c.getresponse().read())["reverted"] is True           # hata → otomatik geri
        c = http.client.HTTPConnection("127.0.0.1", u.port, timeout=5)
        c.request("GET", "/style.css")
        assert b"--bg:#060606;" in c.getresponse().read()
    finally:
        customize.restore()
        u._quit.set()
        u._srv.shutdown()


def test_ui_error_does_not_revert_when_no_recent_edit():
    from eroai_ui import customize

    assert customize.report_js_error("x") is False


def test_ui_tools_through_dispatch(ctx):
    from desktop_control import toolset
    from eroai_ui import customize

    r = toolset.dispatch(ctx, "ui_read", {"file": "index.html", "lines": 3})
    assert "satir 1-3" in r.text
    assert "Hata" in toolset.dispatch(ctx, "ui_edit", {"file": "run.bat", "old": "a", "new": "b"}).text
    ok = toolset.dispatch(ctx, "ui_edit", {"file": "style.css", "old": "--green:#37e06a;", "new": "--green:#00ff88;"})
    assert "guncellendi" in ok.text
    assert "orijinaline" in toolset.dispatch(ctx, "ui_restore", {}).text
    customize.restore()


def test_set_ui_option_weather_and_accent(ctx):
    from desktop_control import toolset

    assert "Ankara" in toolset.dispatch(ctx, "set_ui_option", {"option": "hava durumu", "value": "Ankara"}).text
    assert settings.get("weather_city") == "Ankara"
    assert "mavi" in toolset.dispatch(ctx, "set_ui_option", {"option": "renk", "value": "Mavi"}).text
    assert settings.get("accent") == "mavi"
    assert "#12ab34" in toolset.dispatch(ctx, "set_ui_option", {"option": "accent", "value": "#12AB34"}).text.lower()
    assert "Hata" in toolset.dispatch(ctx, "set_ui_option", {"option": "accent", "value": "yazi tura"}).text
    assert "Hata" in toolset.dispatch(ctx, "set_ui_option", {"option": "bilinmeyen", "value": "x"}).text


def test_accent_palette_matches_javascript():
    from eroai_ui import customize

    js = (WEB / "app.js").read_text(encoding="utf-8")
    for name, cols in customize.ACCENTS.items():
        assert f"{name}:['{cols[0]}','{cols[1]}','{cols[2]}','{cols[3]}']" in js


def test_weather_uses_configured_city(monkeypatch):
    from eroai_ui.server import SariUI
    import requests

    settings.set_value("weather_city", "Izmir")
    seen = {}

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"current_condition": [{"temp_C": "21", "weatherDesc": [{"value": "Acik"}]}]}

    monkeypatch.setattr(requests, "get", lambda url, **k: seen.setdefault("url", url) and R())
    w = SariUI._fetch_weather()
    assert seen["url"].endswith("/Izmir") and w["city"] == "Izmir" and w["temp"] == 21.0


def test_live_has_set_ui_option_and_parallel_prompt():
    from desktop_control import toolset

    assert "set_ui_option" in toolset.LIVE_TOOL_NAMES and "set_ui_option" in toolset.AGENT_TOOL_NAMES
    txt = open("core/prompt.txt", encoding="utf-8").read()
    assert "ÇOKLU GÖREV" in txt and "KONUŞURKEN SUSMA" in txt


def test_agent_adapter_has_timeout_and_fast_ask():
    src = open("desktop_control/agent.py", encoding="utf-8").read()
    assert "HttpOptions(timeout=" in src and "thinking_budget=0" in src
