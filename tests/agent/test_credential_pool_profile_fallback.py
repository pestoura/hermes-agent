"""Regression coverage for read-only credential fallback in Hermes Profiles."""

from __future__ import annotations

import json


def test_load_pool_nous_global_fallback_does_not_materialize_profile_auth(
    tmp_path, monkeypatch
):
    """A Profile may borrow root Nous credentials without owning auth.json."""
    hermes_root = tmp_path / ".hermes"
    profile_home = hermes_root / "profiles" / "fg-eval-regression"
    profile_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile_home))

    global_auth = hermes_root / "auth.json"
    global_payload = {
        "version": 1,
        "active_provider": "nous",
        "providers": {
            "nous": {
                "access_token": "test-access-token",
                "refresh_token": "test-refresh-token",
                "agent_key": "test-agent-key",
                "client_id": "hermes-cli",
                "portal_base_url": "https://portal.example.test",
                "inference_base_url": "https://inference.example.test/v1",
                "token_type": "Bearer",
                "scope": "inference:invoke",
            }
        },
    }
    global_auth.write_text(json.dumps(global_payload, sort_keys=True))
    global_before = global_auth.read_bytes()
    profile_auth = profile_home / "auth.json"
    assert not profile_auth.exists()

    from agent.credential_pool import load_pool

    pool = load_pool("nous")
    entries = pool.entries()

    assert len(entries) == 1
    assert entries[0].source == "device_code"
    assert entries[0].access_token == "test-access-token"
    assert entries[0].agent_key == "test-agent-key"
    assert not profile_auth.exists(), (
        "global fallback must remain read-only; load_pool() materialized "
        "profile-local auth.json"
    )
    assert global_auth.read_bytes() == global_before


def test_load_pool_global_pool_fallback_stays_read_only(tmp_path, monkeypatch):
    """Rows borrowed from root credential_pool must not be copied into a Profile."""
    hermes_root = tmp_path / ".hermes"
    profile_home = hermes_root / "profiles" / "fg-eval-global-pool"
    profile_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile_home))

    global_auth = hermes_root / "auth.json"
    global_payload = {
        "version": 1,
        "credential_pool": {
            "openrouter": [
                {
                    "id": "root01",
                    "label": "root",
                    "auth_type": "api_key",
                    "priority": 0,
                    "source": "manual",
                    "access_token": "test-root-key",
                }
            ]
        },
    }
    global_auth.write_text(json.dumps(global_payload, sort_keys=True))
    global_before = global_auth.read_bytes()
    profile_auth = profile_home / "auth.json"

    from agent.credential_pool import load_pool

    entries = load_pool("openrouter").entries()

    assert len(entries) == 1
    assert entries[0].id == "root01"
    assert entries[0].access_token == "test-root-key"
    assert not profile_auth.exists()
    assert global_auth.read_bytes() == global_before


def test_borrowed_nous_singleton_does_not_leak_when_profile_has_local_pool(
    tmp_path, monkeypatch
):
    """A local pool row must not cause a borrowed root singleton to be persisted."""
    hermes_root = tmp_path / ".hermes"
    profile_home = hermes_root / "profiles" / "fg-eval-mixed"
    profile_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile_home))

    global_auth = hermes_root / "auth.json"
    global_payload = {
        "version": 1,
        "providers": {
            "nous": {
                "access_token": "test-global-access",
                "refresh_token": "test-global-refresh",
                "agent_key": "test-global-agent-key",
                "client_id": "hermes-cli",
                "portal_base_url": "https://portal.example.test",
                "inference_base_url": "https://inference.example.test/v1",
                "token_type": "Bearer",
                "scope": "inference:invoke",
            }
        },
    }
    global_auth.write_text(json.dumps(global_payload, sort_keys=True))
    global_before = global_auth.read_bytes()

    profile_auth = profile_home / "auth.json"
    local_payload = {
        "version": 1,
        "credential_pool": {
            "nous": [
                {
                    "id": "local1",
                    "label": "local-manual",
                    "auth_type": "api_key",
                    "priority": 0,
                    "source": "manual",
                    "access_token": "test-local-key",
                }
            ]
        },
    }
    profile_auth.write_text(json.dumps(local_payload, sort_keys=True))
    local_before = json.loads(profile_auth.read_text())

    from agent.credential_pool import load_pool

    entries = load_pool("nous").entries()
    assert any(entry.id == "local1" for entry in entries)
    assert any(entry.source == "device_code" for entry in entries)

    local_after = json.loads(profile_auth.read_text())
    local_rows = local_after["credential_pool"]["nous"]
    assert [row["id"] for row in local_rows] == ["local1"]
    assert local_rows == local_before["credential_pool"]["nous"]
    assert global_auth.read_bytes() == global_before


def test_local_nous_singleton_still_persists_profile_pool(tmp_path, monkeypatch):
    """Locally-owned singleton state keeps the existing writable Profile behavior."""
    hermes_root = tmp_path / ".hermes"
    profile_home = hermes_root / "profiles" / "local-owned"
    profile_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile_home))

    profile_auth = profile_home / "auth.json"
    local_payload = {
        "version": 1,
        "providers": {
            "nous": {
                "access_token": "test-local-access",
                "refresh_token": "test-local-refresh",
                "agent_key": "test-local-agent-key",
                "client_id": "hermes-cli",
                "portal_base_url": "https://portal.example.test",
                "inference_base_url": "https://inference.example.test/v1",
                "token_type": "Bearer",
                "scope": "inference:invoke",
            }
        },
    }
    profile_auth.write_text(json.dumps(local_payload, sort_keys=True))

    from agent.credential_pool import load_pool

    entries = load_pool("nous").entries()
    assert len(entries) == 1
    assert entries[0].source == "device_code"

    persisted = json.loads(profile_auth.read_text())
    rows = persisted["credential_pool"]["nous"]
    assert len(rows) == 1
    assert rows[0]["source"] == "device_code"
    assert rows[0]["agent_key"] == "test-local-agent-key"


def test_sync_nous_borrowed_entry_after_root_refresh_stays_memory_only(
    tmp_path, monkeypatch
):
    """A root refresh may update memory but must not materialize Profile auth."""
    hermes_root = tmp_path / ".hermes"
    profile_home = hermes_root / "profiles" / "fg-eval-refresh"
    profile_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile_home))

    global_auth = hermes_root / "auth.json"
    global_payload = {
        "version": 1,
        "providers": {
            "nous": {
                "access_token": "old-access",
                "refresh_token": "old-refresh",
                "agent_key": "old-agent-key",
                "inference_base_url": "https://inference.example.test/v1",
            }
        },
    }
    global_auth.write_text(json.dumps(global_payload, sort_keys=True))
    profile_auth = profile_home / "auth.json"

    from agent.credential_pool import load_pool

    pool = load_pool("nous")
    entry = pool.entries()[0]
    assert not profile_auth.exists()

    global_payload["providers"]["nous"].update(
        access_token="new-access",
        refresh_token="new-refresh",
        agent_key="new-agent-key",
    )
    global_auth.write_text(json.dumps(global_payload, sort_keys=True))
    global_after_refresh = global_auth.read_bytes()

    synced = pool._sync_nous_entry_from_auth_store(entry)

    assert synced.access_token == "new-access"
    assert synced.refresh_token == "new-refresh"
    assert synced.agent_key == "new-agent-key"
    assert not profile_auth.exists()
    assert global_auth.read_bytes() == global_after_refresh


def test_borrowed_nous_entry_refresh_persist_stays_profile_read_only(
    tmp_path, monkeypatch
):
    """Refresh-time pool persistence must not materialize a borrowed root entry."""
    hermes_root = tmp_path / ".hermes"
    profile_home = hermes_root / "profiles" / "fg-eval-refresh-persist"
    profile_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(profile_home))

    global_auth = hermes_root / "auth.json"
    global_payload = {
        "version": 1,
        "providers": {
            "nous": {
                "access_token": "old-access",
                "refresh_token": "old-refresh",
                "agent_key": "old-agent-key",
                "inference_base_url": "https://inference.example.test/v1",
            }
        },
    }
    global_auth.write_text(json.dumps(global_payload, sort_keys=True))
    global_before = global_auth.read_bytes()
    profile_auth = profile_home / "auth.json"

    from dataclasses import replace
    from agent.credential_pool import load_pool

    pool = load_pool("nous")
    entry = pool.entries()[0]
    refreshed = replace(
        entry,
        access_token="new-access",
        refresh_token="new-refresh",
        agent_key="new-agent-key",
    )
    pool._replace_entry(entry, refreshed)
    pool._persist()

    assert not profile_auth.exists(), (
        "refresh-time persistence must not copy a root-borrowed credential "
        "into the active Profile"
    )
    assert global_auth.read_bytes() == global_before
