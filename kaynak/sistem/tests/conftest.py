import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Her test kendi veri klasorunde calisir; gercek veriye dokunmaz."""
    import app_paths
    from desktop_control import safety, settings, store

    monkeypatch.setattr(app_paths, "_data_dir_cache", tmp_path / "data")
    (tmp_path / "data").mkdir()
    store.set_db_path(tmp_path / "test.db")
    settings.reset_cache()
    safety.clear_stop()
    safety.set_confirm_handler(None)
    safety.set_ask_handler(None)
    yield
    safety.clear_stop()
    safety.set_confirm_handler(None)
    safety.set_ask_handler(None)


@pytest.fixture
def ctx(tmp_path):
    from desktop_control.context import ToolContext

    ws = tmp_path / "ws"
    ws.mkdir()
    return ToolContext(task_id=1, workspace=ws)


import pytest


@pytest.fixture(autouse=True)
def _no_license_gate(monkeypatch):
    """Testlerde lisans kapisi kapali (lisans mantigi kendi testinde denenir)."""
    try:
        from desktop_control import license_tools
        monkeypatch.setattr(license_tools, "require", lambda: (True, ""))
    except Exception:
        pass
