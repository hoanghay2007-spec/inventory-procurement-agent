from __future__ import annotations

import json

import httpx
import pytest

from src.distributed.agent_client import AgentClient, AgentNotFoundError, AgentUnavailableError
from src.distributed.config import Settings
from src.distributed.registry import Provider, RegistryClient


@pytest.fixture
def config() -> Settings:
    return Settings(
        agent_id="inventory-agent",
        registry_url="https://registry.test",
        request_timeout=1.0,
    )


@pytest.mark.anyio
async def test_health_endpoint_returns_success_and_configured_agent_id():
    from src.main import app
    from src.distributed.config import settings

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://inventory.test",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "agent_id": settings.agent_id,
    }


@pytest.mark.anyio
async def test_registry_discovery_excludes_offline_and_unknown_status(config):
    payload = [
        {
            "agent_id": "supplier-online",
            "status": "ONLINE",
            "endpoint": "https://online.test/agent",
            "capabilities": ["get_supplier_offer"],
        },
        {
            "agent_id": "supplier-offline",
            "status": "OFFLINE",
            "endpoint": "https://offline.test/agent",
            "capabilities": ["get_supplier_offer"],
        },
        {
            "agent_id": "supplier-unknown",
            "status": "UNKNOWN",
            "endpoint": "https://unknown.test/agent",
            "capabilities": ["get_supplier_offer"],
        },
    ]

    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=payload)
        )
    )
    registry = RegistryClient(config, http)
    try:
        providers = await registry.discover("get_supplier_offer")
    finally:
        await http.aclose()

    assert [provider.agent_id for provider in providers] == ["supplier-online"]


@pytest.mark.anyio
async def test_pinned_target_unavailable_does_not_fail_over_to_another_provider():
    providers = [
        Provider(
            agent_id="supplier-alternate",
            status="ONLINE",
            endpoint="https://alternate.test/agent",
            capabilities=("get_supplier_offer",),
        )
    ]
    http_attempts = []

    async def handler(request):
        http_attempts.append(request.url.host)
        return httpx.Response(500)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as http:
        agent = AgentClient(
            registry=type(
                "FakeRegistry",
                (),
                {"discover": lambda self, capability: _providers(providers)},
            )(),
            config=Settings(agent_id="inventory-agent"),
            client=http,
        )
        with pytest.raises(AgentNotFoundError):
            await agent.invoke(
                "get_supplier_offer",
                {"product_id": "PHY-LAB-01"},
                conversation_id="conv-p3",
                trace_id="trace-p3",
                target_agent_id="supplier-pinned",
                idempotency_key="procurement-p3-001",
            )

    assert http_attempts == []


async def _providers(providers):
    return providers

@pytest.mark.anyio
async def test_registry_status_preserves_offline_state_for_diagnostics(config):
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "agent_id": "supplier-offline",
                    "status": "OFFLINE",
                    "last_heartbeat": "2026-12-28T10:00:00Z",
                    "lease_expires_at": "2026-12-28T09:59:30Z",
                },
            )
        )
    )
    registry = RegistryClient(config, http)
    try:
        status = await registry.get_status("supplier-offline")
    finally:
        await http.aclose()

    assert status["agent_id"] == "supplier-offline"
    assert status["status"] == "OFFLINE"


@pytest.mark.anyio
async def test_provider_timeout_after_successful_discovery_fails_without_retry_when_no_key():
    provider = Provider(
        agent_id="supplier-provider",
        status="ONLINE",
        endpoint="https://provider.test/agent",
        capabilities=("get_supplier_offer",),
    )
    attempts = []

    async def handler(request):
        attempts.append(request)
        raise httpx.ReadTimeout("provider became unreachable after discovery")

    async def discover(capability):
        return [provider]

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as http:
        agent = AgentClient(
            registry=type("FakeRegistry", (), {"discover": lambda self, capability: _providers([provider])})(),
            config=Settings(agent_id="inventory-agent"),
            client=http,
        )
        with pytest.raises(AgentUnavailableError):
            await agent.invoke(
                "get_supplier_offer",
                {"product_id": "PHY-LAB-01"},
                conversation_id="conv-offline-after-discovery",
                trace_id="trace-offline-after-discovery",
            )

    assert len(attempts) == 1




@pytest.mark.anyio
async def test_agent_client_normalizes_target_and_correlation_fields():
    provider = Provider(
        agent_id="supplier-provider",
        status="ONLINE",
        endpoint="https://provider.test/agent",
        capabilities=("get_supplier_offer",),
    )
    captured = {}

    async def handler(request):
        body = json.loads(request.content)
        captured["body"] = body
        captured["trace_header"] = request.headers["X-Trace-Id"]
        return httpx.Response(
            200,
            json={
                "message_id": "response-001",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": provider.agent_id,
                "to": "inventory-agent",
                "type": "response",
                "status": "SUCCESS",
                "payload": {"ok": True},
            },
        )

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as http:
        agent = AgentClient(
            registry=type(
                "FakeRegistry",
                (),
                {"discover": lambda self, capability: _providers([provider])},
            )(),
            config=Settings(agent_id="inventory-agent"),
            client=http,
        )
        result = await agent.invoke(
            " get_supplier_offer ",
            {"product_id": "PHY-LAB-01"},
            conversation_id=" conv-001 ",
            trace_id=" trace-001 ",
            target_agent_id=" supplier-provider ",
        )

    assert captured["body"]["conversation_id"] == "conv-001"
    assert captured["body"]["trace_id"] == "trace-001"
    assert captured["body"]["payload"]["capability"] == "get_supplier_offer"
    assert captured["trace_header"] == "trace-001"
    assert result.conversation_id == "conv-001"
    assert result.trace_id == "trace-001"


@pytest.mark.anyio
async def test_agent_client_rejects_whitespace_only_correlation_fields():
    provider = Provider(
        agent_id="supplier-provider",
        status="ONLINE",
        endpoint="https://provider.test/agent",
        capabilities=("get_supplier_offer",),
    )
    http_attempts = []

    async def handler(request):
        http_attempts.append(request)
        return httpx.Response(500)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    ) as http:
        agent = AgentClient(
            registry=type(
                "FakeRegistry",
                (),
                {"discover": lambda self, capability: _providers([provider])},
            )(),
            config=Settings(agent_id="inventory-agent"),
            client=http,
        )
        with pytest.raises(ValueError, match="conversation_id"):
            await agent.invoke(
                "get_supplier_offer",
                {},
                conversation_id="   ",
                trace_id="trace-001",
            )

    assert http_attempts == []
