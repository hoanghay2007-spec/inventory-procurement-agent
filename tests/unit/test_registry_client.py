from __future__ import annotations

import httpx
import pytest


@pytest.fixture
def anyio_backend():
    return "asyncio"


from src.distributed.config import Settings
from src.distributed.registry import RegistryClient, RegistryError


@pytest.fixture
def config():
    return Settings(
        agent_id="inventory-agent",
        registry_url="https://registry.test",
        request_timeout=1.0,
    )


@pytest.mark.anyio
async def test_discover_returns_online_providers_and_uses_query(config):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[
            {
                "agent_id": "team-02",
                "status": "ONLINE",
                "endpoint": "https://agent-02.test/agent",
                "capabilities": ["check_availability"],
            },
            {
                "agent_id": "team-03",
                "status": "UNREACHABLE",
                "endpoint": "https://agent-03.test/agent",
                "capabilities": ["check_availability"],
            },
        ])

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    registry = RegistryClient(config, http)
    try:
        providers = await registry.discover("check_availability")
        assert len(providers) == 1
        assert providers[0].agent_id == "team-02"
        assert seen[0].url.path == "/v1/agents"
        assert seen[0].url.params["capability"] == "check_availability"
        assert "authorization" not in seen[0].headers
    finally:
        await http.aclose()


@pytest.mark.anyio
async def test_discover_empty_result_is_not_an_error(config):
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=[])
        )
    )
    registry = RegistryClient(config, http)
    try:
        assert await registry.discover("missing_capability") == []
    finally:
        await http.aclose()


@pytest.mark.anyio
async def test_discover_rejects_invalid_response_schema(config):
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"agents": []})
        )
    )
    registry = RegistryClient(config, http)
    try:
        with pytest.raises(RegistryError, match="array"):
            await registry.discover("capability")
    finally:
        await http.aclose()


@pytest.mark.anyio
async def test_get_status_validates_agent_identity(config):
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={
                "agent_id": "team-02",
                "status": "ONLINE",
                "last_heartbeat": "2026-12-08T10:00:00Z",
                "lease_expires_at": "2026-12-08T10:00:30Z",
            })
        )
    )
    registry = RegistryClient(config, http)
    try:
        status = await registry.get_status("team-02")
        assert status["status"] == "ONLINE"
    finally:
        await http.aclose()


@pytest.mark.anyio
async def test_get_status_normalizes_agent_id_before_request_and_validation(config):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={
            "agent_id": "team-02",
            "status": "ONLINE",
        })

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    registry = RegistryClient(config, http)
    try:
        status = await registry.get_status("  team-02  ")
        assert status["agent_id"] == "team-02"
        assert seen[0].url.path == "/v1/agents/team-02/status"
    finally:
        await http.aclose()


@pytest.mark.anyio
async def test_registry_unavailable_is_distinct_from_empty_result(config):
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(503)
        )
    )
    registry = RegistryClient(config, http)
    try:
        with pytest.raises(RegistryError, match="discovery request failed"):
            await registry.discover("capability")
    finally:
        await http.aclose()
