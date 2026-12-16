"""SARI v3.1: acik sekmede gezinme, gorsel bulma/tiklama, YouTube kontrolu, ogrenilen yontemler."""

import json

import pytest
from PIL import Image

from desktop_control import browser_nav, gui, safety, screen_tools, settings, store, toolset, vision
from desktop_control.agent import AgentEngine, ModelTurn, ToolCall
from desktop_control.context import ToolContext


# ── Tarayici gezinme ────────────────────────────────────────────────────────
def test_normalize_url():
    assert browser_nav.normalize_url("youtube.com/results?search_query=a") == "https://youtube.com/results?search_query=a"
    assert browser_nav.normalize_url("https://x.y/z") == "https://x.y/z"
    assert browser_nav.normalize_url("hava durumu istanbul").startswith("https://www.google.com/search?q=hava+durumu")
    assert browser_nav.normalize_url("") == ""


WINS = [
    {"hwnd": 1, "title": "EROAI v3.0 PRO", "process": "msedge.exe"},         # kendi penceremiz
    {"hwnd": 2, "title": "Not Defteri", "process": "notepad.exe"},
    {"hwnd": 3, "title": "Haber - Microsoft Edge", "process": "msedge.exe"},
    {"hwnd": 4, "title": "Gmail - Google Chrome", "process": "chrome.exe"},
]


def test_pick_window_skips_own_and_prefers_foreground_then_chrome():
    assert browser_nav.pick_browser_window(WINS)["hwnd"] == 4                 # chrome tercih
    assert browser_nav.pick_browser_window(WINS, foreground_hwnd=3)["hwnd"] == 3  # on plandaki tarayici
    assert browser_nav.pick_browser_window(WINS, foreground_hwnd=1)["hwnd"] == 4  # SARI penceresi secilmez
    assert browser_nav.pick_browser_window([WINS[0], WINS[1]]) is None


class FakeGui:
    def __init__(self):
        self.keys, self.clip, self.focused = [], "", []

    def press_keys(self, k, repeat=1):
        self.keys.append(k)

    def set_clipboard(self, t):
        self.clip = t

    def get_clipboard(self):
        return "eski pano"

    def focus_hwnd(self, h):
        self.focused.append(h)

    def list_windows(self, n=40):
        return WINS


@pytest.fixture
def win_nav(monkeypatch):
    fg = FakeGui()
    monkeypatch.setattr(browser_nav, "IS_WIN", True)
    for n in ("press_keys", "set_clipboard", "get_clipboard", "focus_hwnd", "list_windows"):
        monkeypatch.setattr(gui, n, getattr(fg, n))
    titles = iter(["Gmail - Google Chrome", "YouTube - Google Chrome", "YouTube - Google Chrome", "YouTube - Google Chrome"])
    last = {"t": "Gmail - Google Chrome"}

    def title(h):
        try:
            last["t"] = next(titles)
        except StopIteration:
            pass
        return last["t"]

    monkeypatch.setattr(browser_nav, "_title_of", title)
    monkeypatch.setattr(browser_nav, "_foreground_hwnd", lambda: None)
    monkeypatch.setattr(browser_nav.time, "sleep", lambda s: None)
    launched = []
    monkeypatch.setattr(browser_nav, "_launch", lambda u: launched.append(u) or "Chrome baslatildi")
    fg.launched = launched
    return fg


def test_navigate_reuses_open_tab_no_new_tab_no_launch(win_nav):
    out = browser_nav.navigate("youtube.com/results?search_query=sezen")
    assert "acik sekmede acildi" in out and "YouTube" in out
    assert win_nav.keys == ["ctrl+l", "ctrl+v", "delete", "enter"]          # Ctrl+T YOK
    assert win_nav.clip == "eski pano"                                    # pano geri yuklendi
    assert win_nav.focused == [4] and not win_nav.launched


def test_navigate_new_tab_only_when_requested(win_nav):
    browser_nav.navigate("example.com", new_tab=True)
    assert win_nav.keys[0] == "ctrl+t" and "ctrl+l" not in win_nav.keys


def test_navigate_honest_when_title_does_not_change(win_nav, monkeypatch):
    monkeypatch.setattr(browser_nav, "_title_of", lambda h: "Ayni Baslik")
    ticks = iter(range(0, 1000))
    monkeypatch.setattr(browser_nav.time, "time", lambda: next(ticks) * 3.0)
    out = browser_nav.navigate("example.com")
    assert "degismedi" in out and "acildi:" not in out


def test_navigate_launches_when_no_browser(win_nav, monkeypatch):
    monkeypatch.setattr(gui, "list_windows", lambda n=40: [WINS[1]])
    ticks = iter(range(0, 1000))
    monkeypatch.setattr(browser_nav.time, "time", lambda: next(ticks) * 0.5)
    out = browser_nav.navigate("example.com")
    assert win_nav.launched == ["https://example.com"] and "Chrome baslatildi" in out


def test_navigate_respects_keyboard_off(win_nav, monkeypatch):
    settings.set_value("keyboard", False)
    opened = []
    import actions.platform_utils as pu

    monkeypatch.setattr(pu, "open_path", lambda u: opened.append(u) or (True, "ok"))
    out = browser_nav.navigate("example.com")
    assert opened and win_nav.keys == [] and "klavye kapali" in out


def test_actions_browser_open_uses_navigate(monkeypatch):
    import actions.browser as ab

    seen = []
    monkeypatch.setattr(browser_nav, "navigate", lambda u, **k: seen.append(u) or "ok")
    ab._open("https://www.youtube.com/watch?v=abc")
    assert seen == ["https://www.youtube.com/watch?v=abc"]


def test_tab_action_unknown_lists_valid():
    assert "Gecerli" in browser_nav.tab_action("uc_boyutlu")


# ── Gorsel bulma ────────────────────────────────────────────────────────────
def test_parse_json_and_box():
    assert vision.parse_json('```json\n{"found": true, "box_2d": [10,20,30,40]}\n```')["found"] is True
    assert vision.parse_json('Iste: {"found": false} tamam')["found"] is False
    assert vision.parse_json("saçma") is None
    (xmin, ymin, xmax, ymax), label, conf = vision.parse_box({"found": True, "box_2d": [100, 200, 300, 400], "label": "x", "confidence": 0.9})
    assert (xmin, ymin, xmax, ymax) == (200, 100, 400, 300) and conf == 0.9           # [ymin,xmin,ymax,xmax] sirasi
    assert vision.parse_box({"found": False}) is None
    assert vision.parse_box({"found": True, "box_2d": [5, 5, 5, 5]}) is None          # bos kutu
    assert vision.parse_box({"found": True, "box_2d": [1, 2, 3]}) is None


@pytest.fixture
def fake_screen(monkeypatch):
    img = Image.new("RGB", (1920, 1080), (30, 30, 30))
    monkeypatch.setattr(gui, "grab_image", lambda: img)
    return img


def test_locate_two_stage_refines_small_target(fake_screen):
    calls = []

    def ask(prompt, imgs):
        calls.append(prompt)
        if "buyutulmus" in prompt:     # ikinci asama: kirpim icinde tam ortada kucuk kutu
            return json.dumps({"found": True, "box_2d": [450, 450, 550, 550], "label": "hoparlor", "confidence": 0.95})
        return json.dumps({"found": True, "box_2d": [480, 480, 520, 520], "label": "ses", "confidence": 0.7})

    loc = vision.locate(ask, "hoparlor simgesi")
    assert len(calls) == 2 and loc.refined
    # kirpim merkezi = ilk tahminin merkezi (500, 500) → nihai merkez ayni noktada
    assert abs(loc.x - 500) < 1 and abs(loc.y - 500) < 1
    assert loc.confidence == 0.95


def test_locate_ignores_wild_refinement(fake_screen):
    def ask(prompt, imgs):
        if "buyutulmus" in prompt:
            return json.dumps({"found": True, "box_2d": [0, 0, 60, 60], "confidence": 0.9})   # kirpimin kosesi: >80 uzak
        return json.dumps({"found": True, "box_2d": [500, 500, 540, 540], "confidence": 0.8})

    loc = vision.locate(ask, "dugme")
    assert not loc.refined and abs(loc.x - 520) < 1 and abs(loc.y - 520) < 1


def test_locate_not_found_returns_none(fake_screen):
    assert vision.locate(lambda p, i: '{"found": false}', "olmayan sey") is None
    assert vision.locate(lambda p, i: "bilmiyorum", "x") is None
    assert vision.locate(lambda p, i: "{}", "") is None


def test_locate_region_maps_to_full_screen(fake_screen):
    # bolge: sag yari (500-1000 x, 0-1000 y); kirpimda kutu tam ortada
    loc = vision.locate(lambda p, i: json.dumps({"found": True, "box_2d": [400, 400, 600, 600]}),
                        "x", region=[500, 0, 1000, 1000], refine=False)
    assert abs(loc.x - 750) < 1 and abs(loc.y - 500) < 1


def test_annotate_returns_jpeg(fake_screen):
    loc = vision.Located(500, 500, (480, 480, 520, 520), "a", 0.9)
    assert vision.annotate(fake_screen, loc)[:2] == b"\xff\xd8"


# ── Gorsel araclar ──────────────────────────────────────────────────────────
class Rec:
    def __init__(self):
        self.clicks, self.moves, self.drags, self.keys = [], [], [], []


@pytest.fixture
def rec(monkeypatch, fake_screen):
    r = Rec()
    monkeypatch.setattr(gui, "click", lambda x, y, b="left", c=1: r.clicks.append((round(x), round(y), b, c)) or "tiklandi")
    monkeypatch.setattr(gui, "move", lambda x, y: r.moves.append((round(x), round(y))) or "tasindi")
    monkeypatch.setattr(gui, "drag", lambda a, b, c, d, button="left": r.drags.append((round(a), round(b), round(c), round(d))) or "surukleme")
    monkeypatch.setattr(gui, "press_keys", lambda k, repeat=1: r.keys.append(k) or "tus")
    monkeypatch.setattr(gui, "to_real", lambda x, y: (int(x), int(y)))
    monkeypatch.setattr(screen_tools.time, "sleep", lambda s: None)
    return r


def vctx(ctx, answers):
    """Sirayla yanit verir; yakin kirpim (ikinci bakis) istekleri 'bulunamadi' doner → ilk tahmin kalir."""
    seq = list(answers)

    def ask(p, i):
        if "buyutulmus" in p:
            return '{"found": false}'
        return seq.pop(0) if len(seq) > 1 else seq[0]

    ctx.vision_ask = ask
    return ctx


def box(x1, y1, x2, y2, conf=0.9):
    return json.dumps({"found": True, "box_2d": [y1, x1, y2, x2], "label": "o", "confidence": conf})


def test_click_element_clicks_found_center(ctx, rec):
    vctx(ctx, [box(100, 200, 300, 400)])
    r = toolset.dispatch(ctx, "click_element", {"description": "Gonder dugmesi"})
    assert rec.clicks == [(200, 300, "left", 1)]
    assert "tiklandi" in r.text


def test_click_element_not_found_never_clicks(ctx, rec):
    vctx(ctx, ['{"found": false}'])
    r = toolset.dispatch(ctx, "click_element", {"description": "olmayan"})
    assert rec.clicks == [] and "BULUNAMADI" in r.text


def test_click_element_low_confidence_does_not_click(ctx, rec):
    vctx(ctx, [box(100, 200, 300, 400, conf=0.1)])
    r = toolset.dispatch(ctx, "click_element", {"description": "belirsiz"})
    assert rec.clicks == [] and "TIKLANMADI" in r.text


def test_click_element_without_vision_is_honest(ctx, rec):
    ctx.vision_ask = None
    r = toolset.dispatch(ctx, "click_element", {"description": "x"})
    assert "kullanilamiyor" in r.text and rec.clicks == []


def test_click_element_blocked_when_mouse_off(ctx, rec):
    settings.set_value("mouse", False)
    vctx(ctx, [box(100, 200, 300, 400)])
    r = toolset.dispatch(ctx, "click_element", {"description": "x"})
    assert "KAPALI" in r.text and rec.clicks == []


@pytest.mark.parametrize("desc", ["Satın Al düğmesi", "Ödeme yap", "Hesabı sil", "Delete account", "Pay now", "Para gönder (EFT)"])
def test_risky_clicks_always_ask_even_in_full_control(ctx, rec, desc):
    assert settings.get("full_control") is True
    vctx(ctx, [box(100, 200, 300, 400)])
    r = toolset.dispatch(ctx, "click_element", {"description": desc})
    assert "REDDEDILDI" in r.text and rec.clicks == []       # onay yok → varsayilan RED


def test_normal_clicks_not_flagged():
    for d in ["Gönder düğmesi", "Ara", "Ayarlar", "Paylaş", "hoparlör simgesi"]:
        assert screen_tools.risky_click_reason(d) is None


def test_drag_element_uses_both_locations(ctx, rec):
    vctx(ctx, [box(100, 100, 140, 140), box(800, 800, 900, 900)])
    toolset.dispatch(ctx, "drag_element", {"source": "dosya", "target": "klasor"})
    assert rec.drags == [(120, 120, 850, 850)]


def test_scroll_until_scrolls_then_finds(ctx, rec, monkeypatch):
    scrolled = []
    monkeypatch.setattr(gui, "scroll", lambda a, x=None, y=None: scrolled.append(a))
    vctx(ctx, ['{"found": false}', '{"found": false}', box(400, 400, 600, 600)])
    r = toolset.dispatch(ctx, "scroll_until", {"description": "Yorumlar"})
    assert scrolled == [-5, -5] and "2 kaydirmadan sonra" in r.text


def test_scroll_until_gives_up_honestly(ctx, rec, monkeypatch):
    monkeypatch.setattr(gui, "scroll", lambda *a, **k: None)
    vctx(ctx, ['{"found": false}'])
    r = toolset.dispatch(ctx, "scroll_until", {"description": "yok", "max_scrolls": 2})
    assert "BULUNAMADI" in r.text


def test_read_screen_returns_model_answer(ctx, fake_screen):
    ctx.vision_ask = lambda p, i: "Mail konusu: Fatura"
    assert toolset.dispatch(ctx, "read_screen", {"question": "konu ne?"}).text == "Mail konusu: Fatura"


def test_find_on_screen_returns_annotated_image(ctx, fake_screen):
    vctx(ctx, [box(100, 100, 400, 400)])
    r = toolset.dispatch(ctx, "find_on_screen", {"description": "kutu"})
    assert r.image[:2] == b"\xff\xd8" and "bulundu" in r.text


# ── YouTube kontrolu ────────────────────────────────────────────────────────
@pytest.fixture
def yt(monkeypatch, rec):
    monkeypatch.setattr(screen_tools, "_yt_window", lambda: {"hwnd": 9, "title": "Video - YouTube", "process": "chrome.exe"})
    monkeypatch.setattr(gui, "focus_hwnd", lambda h: "ok")
    state = {"vol": "ACIK", "play": "OYNUYOR", "locates": []}

    def locate(ask, desc, region=None, refine=True, img=None):
        state["locates"].append(desc)
        if "video oynaticisinin kendisi" in desc:
            return vision.Located(400, 400, (100, 100, 700, 700), "video", 0.9)
        return vision.Located(60, 910, (50, 900, 70, 920), "dugme", 0.9)

    monkeypatch.setattr(vision, "locate", locate)
    return state


def run_yt(ctx, action, reads):
    seq = list(reads)
    ctx.vision_ask = lambda p, i: "{}"
    import desktop_control.screen_tools as st

    orig = vision.read_screen
    vision.read_screen = lambda ask, q, region=None: seq.pop(0)
    try:
        return toolset.dispatch(ctx, "youtube_control", {"action": action})
    finally:
        vision.read_screen = orig


def test_youtube_mute_hovers_not_clicks_player_then_clicks_button_and_verifies(ctx, rec, yt):
    r = run_yt(ctx, "sesi kapat", ["ACIK", "SESSIZ"])
    # videonun uzerine gelindi ama video alanina TIKLANMADI; yalnizca ses dugmesine tiklandi
    assert rec.moves and all(100 <= x <= 700 and 100 <= y <= 700 for x, y in rec.moves)
    assert rec.clicks == [(60, 910, "left", 1)]
    assert "dogrulandi" in r.text and "Tamam" in r.text


def test_youtube_already_muted_does_nothing(ctx, rec, yt):
    r = run_yt(ctx, "mute", ["SESSIZ"])
    assert rec.clicks == [] and "Zaten" in r.text


def test_youtube_falls_back_to_hotkey_and_is_honest(ctx, rec, yt):
    r = run_yt(ctx, "pause", ["OYNUYOR", "OYNUYOR", "DURAKLATILMIS"])     # tiklama islemedi → 'k' kisayolu isledi
    assert rec.clicks and rec.keys == ["k"] and "dogrulandi" in r.text


def test_youtube_reports_failure_when_unverified(ctx, rec, yt):
    r = run_yt(ctx, "mute", ["ACIK", "ACIK", "ACIK"])
    assert "UYARI" in r.text and "Tamam" not in r.text


def test_youtube_needs_youtube_window(ctx, rec, monkeypatch):
    monkeypatch.setattr(screen_tools, "_yt_window", lambda: None)
    ctx.vision_ask = lambda p, i: "{}"
    r = toolset.dispatch(ctx, "youtube_control", {"action": "mute"})
    assert "gorunmuyor" in r.text and rec.clicks == []


def test_youtube_action_aliases_and_unknown(ctx):
    assert screen_tools._yt_action_key("Sesi Kapat") == "mute"
    assert screen_tools._yt_action_key("DURAKLAT") == "pause"
    assert screen_tools._yt_action_key("tam ekran") == "fullscreen"
    assert screen_tools._yt_action_key("uc") is None
    ctx.vision_ask = lambda p, i: "{}"
    assert "Bilinmeyen" in toolset.dispatch(ctx, "youtube_control", {"action": "uc"}).text


def test_parse_state():
    assert screen_tools.parse_state("SESSİZ", ("SESSIZ", "ACIK")) == "SESSIZ"
    assert screen_tools.parse_state("Ses açık.", ("SESSIZ", "ACIK")) == "ACIK"
    assert screen_tools.parse_state("emin degilim", ("SESSIZ", "ACIK")) == "BELIRSIZ"


# ── Dosya penceresi ─────────────────────────────────────────────────────────
def test_file_dialog_rejects_secrets_and_missing(ctx, tmp_path):
    assert screen_tools.is_secret_path("C:\\Users\\x\\.ssh\\id_rsa")
    assert screen_tools.is_secret_path("C:\\proje\\.env")
    assert screen_tools.is_secret_path("C:\\sari\\config\\api_keys.json")
    assert not screen_tools.is_secret_path("C:\\Users\\x\\Belgeler\\rapor.pdf")
    assert "bulunamadi" in toolset.dispatch(ctx, "file_dialog_fill", {"path": str(tmp_path / "yok.txt")}).text
    secret = tmp_path / ".env"
    secret.write_text("K=1")
    assert "REDDEDILDI" in toolset.dispatch(ctx, "file_dialog_fill", {"path": str(secret)}).text


def test_file_dialog_needs_open_dialog(ctx, tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("x")
    monkeypatch.setattr(screen_tools, "_foreground_is_file_dialog", lambda: False)
    assert "dosya secme" in toolset.dispatch(ctx, "file_dialog_fill", {"path": str(f)}).text


# ── Arac kaydi ──────────────────────────────────────────────────────────────
NEW_AGENT = {"find_on_screen", "click_element", "hover_element", "drag_element", "scroll_until", "wait_for_element",
             "read_screen", "zoom_screen", "youtube_control", "file_dialog_fill", "browser_navigate", "browser_tab"}
NEW_LIVE = {"computer_youtube", "computer_click", "computer_look", "computer_open_url"}


def test_new_tools_declared_with_valid_schema():
    assert NEW_AGENT <= toolset.AGENT_TOOL_NAMES and NEW_LIVE <= toolset.LIVE_TOOL_NAMES
    for d in toolset.AGENT_TOOL_DECLARATIONS + toolset.LIVE_TOOL_DECLARATIONS:
        for p in (d.get("parameters") or {}).get("properties", {}).values():
            assert p["type"] in ("STRING", "NUMBER", "INTEGER", "BOOLEAN", "ARRAY")
        for req in (d.get("parameters") or {}).get("required", []):
            assert req in d["parameters"]["properties"]


def test_every_declared_agent_tool_is_dispatchable(ctx):
    """Bildirilen her arac dagiticida bilinmeyen olmamali."""
    for name in NEW_AGENT | NEW_LIVE - {"computer_youtube", "computer_click", "computer_look", "computer_open_url"}:
        r = toolset.dispatch(ctx, name, {})
        assert "Bilinmeyen arac" not in r.text, name


def test_live_tools_route_to_direct_input(monkeypatch):
    from desktop_control.manager import DesktopController

    c = DesktopController.__new__(DesktopController)
    seen = []
    c._direct_input = lambda n, a: seen.append(n) or "ok"
    for n in NEW_LIVE:
        c.handle_live_tool(n, {})
    assert set(seen) == NEW_LIVE


def test_prompts_mention_new_capabilities():
    from desktop_control.agent import SYSTEM_PROMPT

    for w in ("click_element", "youtube_control", "file_dialog_fill", "OGRENILEN YONTEMLER", "ARASTIR"):
        assert w in SYSTEM_PROMPT
    live = (browser_nav.__file__.rsplit("desktop_control", 1)[0] + "core/prompt.txt")
    txt = open(live, encoding="utf-8").read()
    assert "computer_youtube" in txt and "YENİ SEKME AÇMA" in txt


# ── Ogrenilen yontemler ─────────────────────────────────────────────────────
def test_playbook_roundtrip_and_similarity():
    store.save_playbook("youtube'da sezen aksu sarkisi ac", ["youtube_search(query=sezen aksu)"], True, "acildi")
    store.save_playbook("dosyalari zip yap", ["zip_create(source=a)"], True, "tamam")
    hit = store.find_playbooks("youtube sezen aksu videosunu ac")
    assert hit and "youtube_search" in hit[0]["steps"]
    assert store.find_playbooks("tamamen alakasiz konu hakkinda") == []
    assert store.list_playbooks()


def test_agent_learns_sanitized_steps_and_reuses_them(ctx):
    from tests.test_desktop_control import FakeAdapter, turn, engine  # noqa: F401  (ayni paket)

    a = FakeAdapter([
        turn(("write_file", {"path": "not.txt", "content": "GIZLI-PAROLA-123"})),
        turn(("list_dir", {"path": "."})),
        turn(("task_complete", {"success": True, "summary": "yazildi"})),
    ])
    res = engine(a).run("not defterine selam yaz", ctx)
    assert res.status == "done"
    pb = store.list_playbooks()
    assert pb and pb[0]["ok"] == 1
    steps = store.find_playbooks("not defterine selam yaz")[0]["steps"]
    assert "GIZLI-PAROLA" not in steps and "<gizli>" in steps and "list_dir" not in steps   # sir yok, salt-okuma adimi yok
    # yeni benzer gorevde yontem modele gosterilir
    b = FakeAdapter([turn(("task_complete", {"success": True, "summary": "ok"}))])
    engine(b).run("not defterine merhaba yaz", ctx)
    first_user = b.transcripts[0][0]["text"]
    assert "OGRENILEN YONTEMLER" in first_user and "write_file" in first_user


def test_failed_task_saved_as_lesson_without_steps(ctx):
    from tests.test_desktop_control import FakeAdapter, turn, engine

    a = FakeAdapter([turn(("task_complete", {"success": False, "summary": "site acilmadi"}))])
    engine(a).run("ornek site ac", ctx)
    row = [r for r in store.list_playbooks() if not r["ok"]]
    assert row and "site acilmadi" in row[0]["summary"]
