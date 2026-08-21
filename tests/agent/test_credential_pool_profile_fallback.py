"""Regression coverage for read-only credential fallback in Hermes Profiles."""

from __future__ import annotations

import json


def test_load_pool_nous_global_fallback_does_not_materialize_profile_auth(
    tmp_path, monkeypatch
):
    """A Profile may borrow root Nous credentials without owning auth.json.

    Native Hermes Profile fallback is intentionally read-only.  Loading a
    credential pool from a Profile must keep globally-owned singleton state in
    memory and must not create a profile-local auth.json as a side effect.
    """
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
