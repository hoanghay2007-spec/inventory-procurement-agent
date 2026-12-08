
from unittest.mock import AsyncMock

import httpx
import pytest

from src.common.schemas import AgentResponse
from src.distributed.agent_client import (
    AgentClient,
    AgentNotFoundError,
    AgentUnavailableError,
    AmbiguousProviderError,
    AgentProtocolError,
)
from src.distributed.config import Settings
from src.distributed.registry import Provider, RegistryError


class FakeRegistry:
    def __init__(self, providers=None, error=None):
        self.providers = providers or []
        self.error = error

    async def discover(self, capability):
        if self.error:
            raise self.error
        return self.providers


def make_provider(
    agent_id="supplier-agent",
    endpoint="https://supplier.example/agent",
):
    return Provider(
        agent_id=agent_id,
        status="ONLINE",
        endpoint=endpoint,
        capabilities=("supplier.search",),
    )


def make_response(request_data):
    return {
        "message_id": "response-message-001",
        "conversation_id": request_data["conversation_id"],
        "trace_id": request_data["trace_id"],
        "reply_to": request_data["message_id"],
        "from": request_data["to"],
        "to": request_data["from"],
        "type": "response",
        "status": "SUCCESS",
        "payload": {"suppliers": []},
    }


@pytest.mark.anyio
async def test_invoke_success():
    received = {}

    async def handler(request):
        import json

        body = json.loads(request.content)
        received["body"] = body
        received["headers"] = request.headers
        return httpx.Response(
            200,
            json=make_response(body),
        )

    transport = httpx.MockTransport(handler)
    http_client = httpx.AsyncClient(transport=transport)

    registry = FakeRegistry([make_provider()])
    config = Settings(agent_id="inventory-agent")

    agent_client = AgentClient(
        registry=registry,
        config=config,
        client=http_client,
    )

    try:
        result = await agent_client.invoke(
            capability="supplier.search",
            input_data={"product_id": "P001"},
            conversation_id="conversation-001",
            trace_id="trace-001",
            idempotency_key="idem-001",
        )

        assert isinstance(result, AgentResponse)
        assert result.status == "SUCCESS"
        assert result.from_ == "supplier-agent"
        assert result.to == "inventory-agent"

        assert received["body"]["type"] == "request"
        assert received["body"]["from"] == "inventory-agent"
        assert received["body"]["to"] == "supplier-agent"

        assert received["headers"]["X-Trace-Id"] == "trace-001"
        assert received["headers"]["Idempotency-Key"] == "idem-001"

    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_agent_not_found():
    registry = FakeRegistry([])
    config = Settings(agent_id="inventory-agent")

    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200)
        )
    )

    agent_client = AgentClient(registry, config, http_client)

    try:
        with pytest.raises(AgentNotFoundError):
            await agent_client.invoke(
                capability="supplier.search",
                input_data={},
                conversation_id="conversation-001",
                trace_id="trace-001",
            )
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_ambiguous_provider():
    registry = FakeRegistry([
        make_provider("supplier-agent-1"),
        make_provider("supplier-agent-2"),
    ])

    config = Settings(agent_id="inventory-agent")
    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200)
        )
    )

    agent_client = AgentClient(registry, config, http_client)

    try:
        with pytest.raises(AmbiguousProviderError):
            await agent_client.invoke(
                capability="supplier.search",
                input_data={},
                conversation_id="conversation-001",
                trace_id="trace-001",
            )
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_registry_unavailable():
    registry = FakeRegistry(error=RegistryError("Registry unavailable"))
    config = Settings(agent_id="inventory-agent")

    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200)
        )
    )

    agent_client = AgentClient(registry, config, http_client)

    try:
        with pytest.raises(AgentUnavailableError):
            await agent_client.invoke(
                capability="supplier.search",
                input_data={},
                conversation_id="conversation-001",
                trace_id="trace-001",
            )
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_timeout():
    async def handler(request):
        raise httpx.ReadTimeout("Request timed out")

    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    )

    registry = FakeRegistry([make_provider()])
    config = Settings(agent_id="inventory-agent")

    agent_client = AgentClient(registry, config, http_client)

    try:
        with pytest.raises(AgentUnavailableError):
            await agent_client.invoke(
                capability="supplier.search",
                input_data={},
                conversation_id="conversation-001",
                trace_id="trace-001",
            )
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_invalid_response_schema():
    async def handler(request):
        return httpx.Response(
            200,
            json={"invalid": "response"},
        )

    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    )

    registry = FakeRegistry([make_provider()])
    config = Settings(agent_id="inventory-agent")

    agent_client = AgentClient(registry, config, http_client)

    try:
        with pytest.raises(AgentProtocolError):
            await agent_client.invoke(
                capability="supplier.search",
                input_data={},
                conversation_id="conversation-001",
                trace_id="trace-001",
            )
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_response_trace_mismatch():
    async def handler(request):
        import json

        body = json.loads(request.content)
        response_data = make_response(body)
        response_data["trace_id"] = "wrong-trace-id"

        return httpx.Response(200, json=response_data)

    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    )

    registry = FakeRegistry([make_provider()])
    config = Settings(agent_id="inventory-agent")

    agent_client = AgentClient(registry, config, http_client)

    try:
        with pytest.raises(AgentProtocolError):
            await agent_client.invoke(
                capability="supplier.search",
                input_data={},
                conversation_id="conversation-001",
                trace_id="trace-001",
            )
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_rejects_broker_pull_endpoint():
    registry = FakeRegistry([
        make_provider(endpoint="https://pull.invalid")
    ])

    config = Settings(agent_id="inventory-agent")
    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200)
        )
    )

    agent_client = AgentClient(registry, config, http_client)

    try:
        with pytest.raises(AgentProtocolError):
            await agent_client.invoke(
                capability="supplier.search",
                input_data={},
                conversation_id="conversation-001",
                trace_id="trace-001",
            )
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_retries_transient_http_with_same_idempotency_context():
    import json

    attempts = []

    async def handler(request):
        body = json.loads(request.content)
        attempts.append((body, request.headers.get("Idempotency-Key")))
        if len(attempts) == 1:
            return httpx.Response(503, json={"detail": "temporarily unavailable"})
        return httpx.Response(200, json=make_response(body))

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    agent_client = AgentClient(
        FakeRegistry([make_provider()]),
        Settings(agent_id="inventory-agent"),
        http_client,
    )

    try:
        result = await agent_client.invoke(
            "supplier.search",
            {"product_id": "P001"},
            conversation_id="conversation-retry",
            trace_id="trace-retry",
            idempotency_key="idem-retry",
        )
        assert result.status == "SUCCESS"
        assert len(attempts) == 2
        assert attempts[0][0]["message_id"] != attempts[1][0]["message_id"]
        assert all(item[0]["conversation_id"] == "conversation-retry" for item in attempts)
        assert all(item[0]["trace_id"] == "trace-retry" for item in attempts)
        assert [item[1] for item in attempts] == ["idem-retry", "idem-retry"]
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_does_not_retry_post_without_idempotency_key():
    attempts = 0

    async def handler(request):
        nonlocal attempts
        attempts += 1
        return httpx.Response(503, json={"detail": "temporarily unavailable"})

    http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    agent_client = AgentClient(
        FakeRegistry([make_provider()]),
        Settings(agent_id="inventory-agent"),
        http_client,
    )

    try:
        with pytest.raises(AgentUnavailableError):
            await agent_client.invoke(
                "supplier.search",
                {},
                conversation_id="conversation-no-retry",
                trace_id="trace-no-retry",
            )
        assert attempts == 1
    finally:
        await http_client.aclose()


@pytest.mark.anyio
async def test_invoke_rejects_blank_idempotency_key():
    http_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200))
    )
    agent_client = AgentClient(
        FakeRegistry([make_provider()]),
        Settings(agent_id="inventory-agent"),
        http_client,
    )

    try:
        with pytest.raises(ValueError, match="idempotency_key"):
            await agent_client.invoke(
                "supplier.search",
                {},
                conversation_id="conversation-001",
                trace_id="trace-001",
                idempotency_key="   ",
            )
    finally:
        await http_client.aclose()
