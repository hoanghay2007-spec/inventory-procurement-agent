from __future__ import annotations

import logging

import httpx
import pytest

from src.distributed.broker import BrokerClient, BrokerError
from src.distributed.config import Settings
from src.common.observability import JsonFormatter


class FakeTokenClient:
    async def get_token(self) -> str:
        return "sensitive-test-token"

    async def invalidate(self, token: str) -> None:
        raise AssertionError("No token refresh expected")


@pytest.mark.anyio
async def test_broker_send_receive_and_ack_emit_structured_operation_logs(caplog):
    requests: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/receive":
            return httpx.Response(200, json=[{"message_id": "in-001"}])
        if request.url.path == "/send":
            return httpx.Response(202)
        return httpx.Response(200)

    settings = Settings(
        agent_id="inventory-agent",
        broker_url="https://broker.example",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        broker = BrokerClient(FakeTokenClient(), settings, client)
        with caplog.at_level(logging.INFO, logger="inventory_agent.broker"):
            await broker.send(
                to="procurement-agent",
                message_id="out-001",
                message_type="response",
                payload={"status": "SUCCESS"},
                trace_id="trace-001",
                conversation_id="conv-001",
                reply_to="in-001",
            )
            messages = await broker.receive(wait=1)
            await broker.ack("in-001", "success", trace_id="trace-001")

    assert messages == [{"message_id": "in-001"}]
    events = [
        record for record in caplog.records
        if getattr(record, "event", "").startswith("broker_")
    ]
    completed = [record for record in events if record.event == "broker_operation_completed"]
    batches = [record for record in events if record.event == "broker_receive_batch"]

    assert [record.action for record in completed] == ["send", "receive", "ack"]
    assert completed[0].trace_id == "trace-001"
    assert completed[0].message_id == "out-001"
    assert completed[0].agent_id == "inventory-agent"
    assert completed[0].from_agent_id == "inventory-agent"
    assert completed[0].to_agent_id == "procurement-agent"
    assert completed[0].conversation_id == "conv-001"
    assert completed[0].retry_count == 0
    assert completed[0].http_status == 202
    assert completed[1].action == "receive"
    assert completed[1].to_agent_id == "inventory-agent"
    assert completed[2].message_id == "in-001"
    assert completed[2].trace_id == "trace-001"
    assert completed[2].from_agent_id == "inventory-agent"
    assert batches[0].message_count == 1
    assert batches[0].to_agent_id == "inventory-agent"

    rendered = " ".join(JsonFormatter().format(record) for record in events)
    assert "sensitive-test-token" not in rendered
    sent_envelope = requests[0].read()
    import json
    sent_body = json.loads(sent_envelope)
    assert sent_body["trace_id"] == "trace-001"
    assert sent_body["conversation_id"] == "conv-001"
    assert sent_body["message_id"] == "out-001"
    assert sent_body["reply_to"] == "in-001"
    assert all(request.headers["Authorization"] == "Bearer sensitive-test-token" for request in requests)



@pytest.mark.anyio
async def test_broker_receive_invalid_json_emits_safe_failure_log(caplog):
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    settings = Settings(agent_id="inventory-agent", broker_url="https://broker.example")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        broker = BrokerClient(FakeTokenClient(), settings, client)
        with caplog.at_level(logging.WARNING, logger="inventory_agent.broker"):
            with pytest.raises(BrokerError, match="invalid JSON"):
                await broker.receive(wait=1)

    failures = [
        record for record in caplog.records
        if getattr(record, "event", None) == "broker_operation_failed"
    ]
    assert len(failures) == 1
    assert failures[0].action == "receive"
    assert failures[0].error == "INVALID_JSON"
    assert failures[0].outcome == "failure"
    assert failures[0].to_agent_id == "inventory-agent"



@pytest.mark.anyio
async def test_broker_receive_invalid_shape_emits_safe_failure_log(caplog):
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": "shape"})

    settings = Settings(agent_id="inventory-agent", broker_url="https://broker.example")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        broker = BrokerClient(FakeTokenClient(), settings, client)
        with caplog.at_level(logging.WARNING, logger="inventory_agent.broker"):
            with pytest.raises(BrokerError, match="response must be a list"):
                await broker.receive(wait=1)

    failures = [
        record for record in caplog.records
        if getattr(record, "event", None) == "broker_operation_failed"
    ]
    assert len(failures) == 1
    assert failures[0].action == "receive"
    assert failures[0].error == "INVALID_RESPONSE_SHAPE"
    assert failures[0].outcome == "failure"
