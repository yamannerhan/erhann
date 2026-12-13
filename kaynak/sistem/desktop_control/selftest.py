"""
Bilgisayar kontrol motoru tanisi:  RUN.bat --agent-selftest

Gercek makinede neyin calistigini gosterir: bagimliliklar, API anahtari, Gemini
modelleri, ekran yakalama, pencere listesi, dosya/komut araclari. Hicbir yikici
islem yapmaz.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path


def run() -> int:
    from . import env_loader, gui, safety, store, toolset
    from .agent import DEFAULT_MODELS, GeminiAdapter
    from .context import ToolContext

    lines: list[str] = []
    bad = 0

    def out(t=""):
        lines.append(str(t))
        print(t)

    def check(label, fn, required=True):
        nonlocal bad
        try:
            detail = fn()
            out(f"  [OK]    {label}" + (f" — {detail}" if detail else ""))
        except Exception as e:  # noqa: BLE001
            tag = "HATA " if required else "UYARI"
            out(f"  [{tag}] {label} — {type(e).__name__}: {e}")
            if required:
                bad += 1

    out("SARI — bilgisayar kontrol motoru tanisi\n")
    out(f"Python {sys.version.split()[0]} / {sys.platform}")
    env_files = env_loader.load_env()
    out(f".env dosyalari: {[str(p) for p in env_files] or 'yok'}")

    out("\nBagimliliklar:")
    for mod, req in (("google.genai", True), ("pyautogui", True), ("PIL", True), ("psutil", True),
                     ("win32gui", sys.platform == "win32"), ("win32clipboard", sys.platform == "win32"),
                     ("pywinauto", False), ("playwright", False), ("requests", True)):
        check(mod, lambda m=mod: (__import__(m), "")[1], required=req)

    out("\nGemini:")
    adapter = GeminiAdapter(lambda: __import__("desktop_control.manager", fromlist=["x"]).DesktopController._api_key())
    check("API anahtari bulundu", lambda: "evet" if adapter._api_key_fn() else (_ for _ in ()).throw(RuntimeError("yok")))
    avail: list[str] = []

    def models():
        nonlocal avail
        avail = adapter.list_generate_models()
        wanted = adapter.usable_models()[:4]
        return (f"{len(avail)} model; ajan icin secilenler: {wanted or 'HICBIRI — SARI_AGENT_MODEL ayarla'}; "
                f"computer-use: {[m for m in avail if 'computer-use' in m] or 'yok'}")

    check("model listesi", models)
    check("function calling + goruntu testi", lambda: _fc_probe(adapter))

    out("\nEkran ve giris:")
    check("ekran boyutu", lambda: "x".join(map(str, gui.screen_size())))
    check("ekran goruntusu", lambda: f"{len(gui.screenshot_jpeg())} bayt")
    check("pencere listesi", lambda: f"{len(gui.list_windows())} pencere", required=sys.platform == "win32")

    out("\nAraclar (zararsiz):")
    with tempfile.TemporaryDirectory() as td:
        ctx = ToolContext(workspace=Path(td))
        check("dosya yaz/oku", lambda: toolset.dispatch(ctx, "write_file", {"path": "t.txt", "content": "merhaba"}).text[:60])
        check("komut", lambda: toolset.dispatch(ctx, "run_command", {"command": "echo tamam"}).text.strip()[:60])
    check("risk siniflandirma", lambda: f"format c: → {safety.classify_command('format c:').level}")
    check("SQLite deposu", lambda: str(store.db_path()))

    out(f"\nSONUC: {'SORUN VAR' if bad else 'HAZIR'} ({bad} hata)")
    try:
        from app_paths import data_path

        data_path("erhan_agent_tani.log").write_text("\n".join(lines), encoding="utf-8")
        print("Rapor: " + str(data_path("erhan_agent_tani.log")))
    except Exception:
        pass
    return 1 if bad else 0


def _fc_probe(adapter) -> str:
    """Secili modelin function calling'i gercekten calistirdigini dogrular."""
    probe = [{"name": "ping", "description": "Test araci. Cagir.",
              "parameters": {"type": "OBJECT", "properties": {"x": {"type": "STRING", "description": "x"}}, "required": ["x"]}}]
    turn = adapter.generate("Her zaman ping aracini cagir.", [{"kind": "user", "text": "ping x=1", "images": []}], probe)
    if not turn.calls:
        raise RuntimeError(f"{adapter.active_model} arac cagirmadi")
    return f"{adapter.active_model} calisiyor"
