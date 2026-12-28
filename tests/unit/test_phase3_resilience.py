from __future__ import annotations

import json

import httpx
import pytest

from src.distributed.agent_client import AgentClient, AgentNotFoundError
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

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://inventory.test",
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "agent_id": app.state.__dict__.get("agent_id", "inventory-agent-"),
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
