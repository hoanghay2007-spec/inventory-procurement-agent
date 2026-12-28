from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from src.distributed.config import Settings
from src.distributed.worker import BrokerWorker


@pytest.mark.anyio
async def test_response_without_handler_is_acknowledged_as_terminal_discard():
    broker = AsyncMock()
    worker = BrokerWorker(
        broker,
        Settings(agent_id="inventory-agent", broker_url="https://broker.example"),
    )

    await worker._process({
        "message_id": "response-1",
        "type": "response",
        "trace_id": "trace-1",
        "reply_to": "request-that-cannot-be-correlated",
        "payload": {},
    })

    broker.ack.assert_awaited_once_with("response-1", "success", trace_id="trace-1")


@pytest.mark.anyio
async def test_response_handler_success_is_acknowledged():
    broker = AsyncMock()
    handler = AsyncMock()
    worker = BrokerWorker(
        broker,
        Settings(agent_id="inventory-agent", broker_url="https://broker.example"),
        response_handler=handler,
    )
    raw = {
        "message_id": "response-2",
        "type": "response",
        "trace_id": "trace-2",
        "reply_to": "request-2",
        "payload": {},
    }

    await worker._process(raw)

    handler.assert_awaited_once_with(raw)
    broker.ack.assert_awaited_once_with("response-2", "success", trace_id="trace-2")


@pytest.mark.anyio
async def test_response_handler_failure_is_not_acked_for_redelivery():
    broker = AsyncMock()
    handler = AsyncMock(side_effect=RuntimeError("temporary response processing failure"))
    worker = BrokerWorker(
        broker,
        Settings(agent_id="inventory-agent", broker_url="https://broker.example"),
        response_handler=handler,
    )
    raw = {
        "message_id": "response-transient-1",
        "type": "response",
        "trace_id": "trace-transient-1",
        "conversation_id": "conversation-transient-1",
        "reply_to": "request-transient-1",
        "payload": {"result": "value"},
    }

    await worker._process(raw)

    handler.assert_awaited_once_with(raw)
    broker.ack.assert_not_awaited()


@pytest.mark.anyio
async def test_response_handler_success_acks_only_after_handler_finishes():
    broker = AsyncMock()
    events = []

    async def handle(raw):
        events.append("handler-start")
        await asyncio.sleep(0)
        events.append("handler-finished")

    async def acknowledge(*args, **kwargs):
        events.append("ack")

    broker.ack.side_effect = acknowledge
    worker = BrokerWorker(
        broker,
        Settings(agent_id="inventory-agent", broker_url="https://broker.example"),
        response_handler=handle,
    )

    await worker._process({
        "message_id": "response-order-1",
        "type": "response",
        "trace_id": "trace-order-1",
        "reply_to": "request-order-1",
        "payload": {},
    })

    assert events == ["handler-start", "handler-finished", "ack"]
    broker.ack.assert_awaited_once_with(
        "response-order-1", "success", trace_id="trace-order-1"
    )


@pytest.mark.anyio
async def test_response_ack_failure_causes_handler_replay_on_redelivery():
    broker = AsyncMock()
    handler = AsyncMock()
    broker.ack.side_effect = [RuntimeError("ACK unavailable"), None]
    worker = BrokerWorker(
        broker,
        Settings(agent_id="inventory-agent", broker_url="https://broker.example"),
        response_handler=handler,
    )
    raw = {
        "message_id": "response-redelivery-1",
        "type": "response",
        "trace_id": "trace-redelivery-1",
        "conversation_id": "conversation-redelivery-1",
        "reply_to": "request-redelivery-1",
        "payload": {"result": "value"},
    }

    # The first handler succeeds but ACK fails. Broker may redeliver the same
    # transport message; the consumer must tolerate replay.
    await worker._process(raw)
    await worker._process(raw)

    assert handler.await_count == 2
    handler.assert_awaited_with(raw)
    assert broker.ack.await_count == 2
    broker.ack.assert_any_await(
        "response-redelivery-1", "success", trace_id="trace-redelivery-1"
    )
