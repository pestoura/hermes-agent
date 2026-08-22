from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from gateway.kanban_watchers import _resolve_auto_decompose_settings
from hermes_cli import kanban_db as kb
from hermes_cli import kanban_decompose as decomp
from hermes_cli.config import load_config, save_config


def _load_plugin_router():
    repo_root = Path(__file__).resolve().parents[2]
    plugin_file = repo_root / "plugins" / "kanban" / "dashboard" / "plugin_api.py"
    spec = importlib.util.spec_from_file_location("kanban_board_orch_test", plugin_file)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.router


@pytest.fixture
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / ".hermes"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    kb.init_db()
    kb.create_board("factory")
    kb.create_board("other")
    save_config({
        "kanban": {
            "orchestrator_profile": "",
            "default_assignee": "",
            "auto_decompose": True,
        }
    })
    return home


def _write_board_orchestration(slug: str, values: dict) -> None:
    path = kb.board_metadata_path(slug)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["orchestration"] = values
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def test_dashboard_orchestration_settings_are_scoped_to_board(isolated_home, monkeypatch):
    from hermes_cli import profiles as profiles_mod

    monkeypatch.setattr(profiles_mod, "profile_exists", lambda name: name == "factory-orchestrator")
    monkeypatch.setattr(profiles_mod, "get_active_profile_name", lambda: "default")

    app = FastAPI()
    app.include_router(_load_plugin_router(), prefix="/api/plugins/kanban")
    client = TestClient(app)

    response = client.put(
        "/api/plugins/kanban/orchestration?board=factory",
        json={
            "orchestrator_profile": "factory-orchestrator",
            "default_assignee": "factory-orchestrator",
            "auto_decompose": False,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["orchestrator_profile"] == "factory-orchestrator"
    assert data["resolved_orchestrator_profile"] == "factory-orchestrator"
    assert data["auto_decompose"] is False

    board_meta = kb.read_board_metadata("factory")
    assert board_meta["orchestration"] == {
        "orchestrator_profile": "factory-orchestrator",
        "default_assignee": "factory-orchestrator",
        "auto_decompose": False,
    }

    global_cfg = load_config()["kanban"]
    assert global_cfg["orchestrator_profile"] == ""
    assert global_cfg["default_assignee"] == ""
    assert global_cfg["auto_decompose"] is True

    other = client.get("/api/plugins/kanban/orchestration?board=other")
    assert other.status_code == 200
    assert other.json()["orchestrator_profile"] == ""
    assert other.json()["auto_decompose"] is True


def test_decomposer_uses_current_board_orchestration_override(isolated_home, monkeypatch):
    _write_board_orchestration("factory", {
        "orchestrator_profile": "factory-orchestrator",
        "default_assignee": "factory-orchestrator",
        "auto_decompose": False,
    })
    monkeypatch.setenv("HERMES_KANBAN_BOARD", "factory")

    from hermes_cli import profiles as profiles_mod
    monkeypatch.setattr(profiles_mod, "profile_exists", lambda name: name == "factory-orchestrator")
    monkeypatch.setattr(profiles_mod, "get_active_profile_name", lambda: "default")

    cfg = {"kanban": {"orchestrator_profile": "", "default_assignee": ""}}
    assert decomp._resolve_orchestrator_profile(cfg) == "factory-orchestrator"
    assert decomp._resolve_default_assignee(cfg) == "factory-orchestrator"


def test_gateway_auto_decompose_respects_current_board_disable(isolated_home, monkeypatch):
    _write_board_orchestration("factory", {"auto_decompose": False})
    monkeypatch.setenv("HERMES_KANBAN_BOARD", "factory")

    enabled, per_tick = _resolve_auto_decompose_settings(
        lambda: {"kanban": {"auto_decompose": True, "auto_decompose_per_tick": 3}}
    )
    assert enabled is False
    assert per_tick == 3


def test_dashboard_bundle_scopes_orchestration_calls_to_selected_board():
    bundle = (
        Path(__file__).resolve().parents[2]
        / "plugins" / "kanban" / "dashboard" / "dist" / "index.js"
    ).read_text(encoding="utf-8")
    assert 'h(OrchestrationPanel, { boardSlug: board })' in bundle
    assert 'withBoard(`${API}/orchestration`, boardSlug)' in bundle
