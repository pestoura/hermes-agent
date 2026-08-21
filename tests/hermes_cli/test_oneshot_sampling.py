from __future__ import annotations

import pytest

from hermes_cli import oneshot


def test_oneshot_temperature_override_absent_preserves_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HERMES_ONESHOT_TEMPERATURE", raising=False)
    assert oneshot._oneshot_request_overrides() == {}


def test_oneshot_temperature_override_accepts_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HERMES_ONESHOT_TEMPERATURE", "0")
    assert oneshot._oneshot_request_overrides() == {"temperature": 0.0}


@pytest.mark.parametrize("value", ["-0.1", "2.1", "nan", "not-a-number"])
def test_oneshot_temperature_override_rejects_invalid_values(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("HERMES_ONESHOT_TEMPERATURE", value)
    with pytest.raises(ValueError, match="HERMES_ONESHOT_TEMPERATURE"):
        oneshot._oneshot_request_overrides()


def test_run_agent_wires_oneshot_temperature_into_request_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hermes_cli.config as config_mod
    import hermes_cli.mcp_startup as mcp_startup
    import hermes_cli.runtime_provider as runtime_provider
    import run_agent as run_agent_mod

    captured: dict[str, object] = {}

    class FakeAgent:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)
            self._session_messages: list[dict[str, object]] = []

        def run_conversation(self, prompt: str) -> dict[str, object]:
            return {"final_response": "ok", "failed": False}

        def shutdown_memory_provider(self, *args: object) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setenv("HERMES_ONESHOT_TEMPERATURE", "0")
    monkeypatch.setattr(config_mod, "load_config", lambda: {"model": {"default": "tencent/hy3:free", "provider": "nous"}})
    monkeypatch.setattr(
        runtime_provider,
        "resolve_runtime_provider",
        lambda **kwargs: {
            "api_key": "opaque-test-key",
            "base_url": "https://example.invalid/v1",
            "provider": "nous",
            "requested_provider": "nous",
            "api_mode": "chat_completions",
            "credential_pool": None,
        },
    )
    monkeypatch.setattr(mcp_startup, "ensure_mcp_discovery_before_agent_build", lambda **kwargs: None)
    monkeypatch.setattr(run_agent_mod, "AIAgent", FakeAgent)
    monkeypatch.setattr(oneshot, "_create_session_db_for_oneshot", lambda: None)
    monkeypatch.setattr(oneshot, "get_fallback_chain", lambda cfg: [])

    response, result = oneshot._run_agent(
        "return one token",
        model="tencent/hy3:free",
        provider="nous",
        toolsets=["vision"],
    )

    assert response == "ok"
    assert result["failed"] is False
    assert captured["request_overrides"] == {"temperature": 0.0}


def test_oneshot_temperature_override_preserves_provider_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HERMES_ONESHOT_TEMPERATURE", "0")
    assert oneshot._oneshot_request_overrides(
        {"service_tier": "priority", "extra_body": {"x": 1}}
    ) == {
        "service_tier": "priority",
        "extra_body": {"x": 1},
        "temperature": 0.0,
    }


def test_chat_completions_transport_applies_zero_temperature_override() -> None:
    from agent.transports.chat_completions import ChatCompletionsTransport
    from providers import get_provider_profile

    transport = ChatCompletionsTransport()
    kwargs = transport.build_kwargs(
        model="tencent/hy3:free",
        messages=[{"role": "user", "content": "return one token"}],
        tools=None,
        provider_profile=get_provider_profile("nous"),
        request_overrides={"temperature": 0.0},
    )
    assert kwargs["temperature"] == 0.0
