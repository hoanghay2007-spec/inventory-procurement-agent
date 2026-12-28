from __future__ import annotations

import json
import pytest

from src.distributed.config import Settings


def make_settings(**overrides):
    values = {
        "agent_id": "inventory-agent",
        "identity_url": "https://identity.test",
        "registry_url": "https://registry.test",
        "broker_url": "https://broker.test",
        "request_timeout": 5.0,
        "broker_poll_wait": 20,
        "broker_reconnect_seconds": 3.0,
    }
    values.update(overrides)
    return Settings(**values)


def test_settings_accepts_registry_agent_id_format():
    assert make_settings(agent_id="team_3-inventory").agent_id == "team_3-inventory"


@pytest.mark.parametrize("agent_id", ["", "-bad", "has space", "x" * 65])
def test_settings_rejects_invalid_agent_id(agent_id):
    with pytest.raises(ValueError, match="AGENT_ID"):
        make_settings(agent_id=agent_id)


@pytest.mark.parametrize(
    "field,value",
    [
        ("request_timeout", 0),
        ("request_timeout", float("inf")),
        ("external_agent_timeout", 0),
        ("external_agent_timeout", float("nan")),
        ("broker_reconnect_seconds", 0),
        ("broker_reconnect_seconds", float("nan")),
        ("broker_poll_wait", 0),
        ("broker_poll_wait", 21),
    ],
)
def test_settings_rejects_invalid_runtime_bounds(field, value):
    with pytest.raises(ValueError):
        make_settings(**{field: value})


def test_settings_rejects_invalid_log_level():
    with pytest.raises(ValueError, match="LOG_LEVEL"):
        make_settings(log_level="VERBOSE")


def test_broker_runtime_validation_requires_broker_url():
    settings = make_settings(broker_url="", broker_worker_enabled=True)
    with pytest.raises(RuntimeError, match="BROKER_URL"):
        settings.validate_broker_runtime()


def test_broker_runtime_validation_checks_local_credentials(tmp_path):
    credential_file = tmp_path / "agent-credentials.json"
    credential_file.write_text(
        json.dumps({"client_id": "inventory-agent", "client_secret": "secret-value"}),
        encoding="utf-8",
    )
    settings = make_settings(
        broker_worker_enabled=True,
        agent_secret_file=str(credential_file),
    )
    assert settings.validate_broker_runtime() is None


def test_broker_runtime_validation_rejects_missing_credentials():
    settings = make_settings(broker_worker_enabled=True, agent_secret_file="")
    with pytest.raises(RuntimeError, match="AGENT_SECRET_FILE"):
        settings.validate_broker_runtime()
