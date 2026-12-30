from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from src.distributed.broker_agent_client import BrokerAgentClient
from src.distributed.config import Settings
from src.distributed.pending_requests import PendingRequestManager
from src.distributed.registry import Provider


@pytest.mark.anyio
async def test_invoke_discovers_sends_and_waits_for_response():
    config = Settings(
        agent_id="inventory-agent",
        broker_url="https://broker.example",
        request_timeout=1,
    )
    registry = AsyncMock()
    registry.discover = AsyncMock(return_value=[
        Provider(
            agent_id="supplier-agent",
            status="ONLINE",
            endpoint="https://pull.invalid",
            capabilities=("get_offer",),
        )
    ])
    broker = AsyncMock()
    broker.send = AsyncMock()
    pending = PendingRequestManager(config)

    async def resolve_after_send(**kwargs):
        request_id = kwargs["message_id"]
        # Simulate a response arriving through BrokerWorker after send.
        await pending.handle_response({
            "message_id": "response-1",
            "conversation_id": kwargs["conversation_id"],
            "trace_id": kwargs["trace_id"],
            "reply_to": request_id,
            "from": "supplier-agent",
            "to": "inventory-agent",
            "type": "response",
            "payload": {"offer": "MOCK"},
        })

    broker.send.side_effect = resolve_after_send
    client = BrokerAgentClient(registry, broker, pending, config)

    result = await client.invoke(
        "get_offer",
        {"sku": "SKU-1"},
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    assert result.payload == {"offer": "MOCK"}
    registry.discover.assert_awaited_once_with("get_offer")
    broker.send.assert_awaited_once()
    sent = broker.send.await_args.kwargs
    assert sent["to"] == "supplier-agent"
    assert sent["message_type"] == "request"
    assert sent["payload"] == {
        "capability": "get_offer",
        "input": {"sku": "SKU-1"},
    }
    assert sent["conversation_id"] == "conv-1"
    assert sent["trace_id"] == "trace-1"
    assert pending._pending == {}


@pytest.mark.anyio
async def test_invoke_includes_idempotency_key_in_payload_for_side_effect():
    config = Settings(
        agent_id="procurement-agent",
        broker_url="https://broker.example",
        request_timeout=1,
    )
    registry = AsyncMock()
    registry.discover = AsyncMock(return_value=[
        Provider(
            agent_id="inventory-agent",
            status="ONLINE",
            endpoint="https://pull.invalid",
            capabilities=("reserve_stock",),
        )
    ])
    broker = AsyncMock()
    broker.send = AsyncMock()
    pending = PendingRequestManager(config)

    async def resolve_after_send(**kwargs):
        await pending.handle_response({
            "message_id": "response-2",
            "conversation_id": kwargs["conversation_id"],
            "trace_id": kwargs["trace_id"],
            "reply_to": kwargs["message_id"],
            "from": "inventory-agent",
            "to": "procurement-agent",
            "type": "response",
            "payload": {"reservation": {"reservation_id": "res-1"}},
        })

    broker.send.side_effect = resolve_after_send
    client = BrokerAgentClient(registry, broker, pending, config)

    await client.invoke(
        "reserve_stock",
        {"product_id": "SKU-1", "quantity": 1},
        conversation_id="conv-2",
        trace_id="trace-2",
        idempotency_key="reserve-order-123",
    )

    assert broker.send.await_args.kwargs["payload"]["idempotency_key"] == "reserve-order-123"


@pytest.mark.anyio
async def test_invoke_rejects_side_effect_without_idempotency_key():
    config = Settings(agent_id="procurement-agent", broker_url="https://broker.example")
    registry = AsyncMock()
    broker = AsyncMock()
    pending = PendingRequestManager(config)
    client = BrokerAgentClient(registry, broker, pending, config)

    with pytest.raises(ValueError, match="idempotency_key is required"):
        await client.invoke(
            "reserve_stock",
            {"product_id": "SKU-1", "quantity": 1},
            conversation_id="conv-3",
            trace_id="trace-3",
        )

    registry.discover.assert_not_awaited()
    broker.send.assert_not_awaited()


@pytest.mark.anyio
async def test_invoke_normalizes_correlation_ids_before_send_and_registration():
    config = Settings(
        agent_id="inventory-agent",
        broker_url="https://broker.example",
        request_timeout=1,
    )
    registry = AsyncMock()
    registry.discover = AsyncMock(return_value=[
        Provider(
            agent_id=" supplier-agent ",
            status="ONLINE",
            endpoint="https://pull.invalid",
            capabilities=("get_offer",),
        )
    ])
    broker = AsyncMock()
    pending = PendingRequestManager(config)

    async def resolve_after_send(**kwargs):
        await pending.handle_response({
            "message_id": "response-normalized",
            "conversation_id": kwargs["conversation_id"],
            "trace_id": kwargs["trace_id"],
            "reply_to": kwargs["message_id"],
            "from": kwargs["to"],
            "to": "inventory-agent",
            "type": "response",
            "payload": {"offer": "OK"},
        })

    broker.send.side_effect = resolve_after_send
    client = BrokerAgentClient(registry, broker, pending, config)

    result = await client.invoke(
        "get_offer",
        {"sku": "SKU-1"},
        conversation_id="  conv-normalized  ",
        trace_id="  trace-normalized  ",
        target_agent_id=" supplier-agent ",
    )

    sent = broker.send.await_args.kwargs
    assert sent["to"] == "supplier-agent"
    assert sent["conversation_id"] == "conv-normalized"
    assert sent["trace_id"] == "trace-normalized"
    assert result.reply_to == sent["message_id"]
    assert pending._pending == {}
