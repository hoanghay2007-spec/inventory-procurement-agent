from __future__ import annotations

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

    broker.ack.assert_awaited_once_with("response-1", "success", trace_id=broker.ack.await_args.kwargs["trace_id"])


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
    broker.ack.assert_awaited_once_with("response-2", "success", trace_id=broker.ack.await_args.kwargs["trace_id"])
