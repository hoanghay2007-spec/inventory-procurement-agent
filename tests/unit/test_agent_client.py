from __future__ import annotations

import json
import logging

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


def make_provider(agent_id="supplier-agent", endpoint="https://supplier.example/agent"):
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
async def test_invoke_success_and_propagates_trace_and_idempotency():
    received = {}

    async def handler(request):
        body = json.loads(request.content)
        received["body"] = body
        received["headers"] = request.headers
        return httpx.Response(200, json=make_response(body))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(FakeRegistry([make_provider()]), Settings(agent_id="inventory-agent"), client)
        result = await agent.invoke(
            "supplier.search",
            {"product_id": "P001"},
            conversation_id="conversation-001",
            trace_id="trace-001",
            idempotency_key="idem-001",
        )

    assert isinstance(result, AgentResponse)
    assert result.status == "SUCCESS"
    assert received["headers"]["X-Trace-Id"] == "trace-001"
    assert received["headers"]["Idempotency-Key"] == "idem-001"
    assert received["body"]["from"] == "inventory-agent"
    assert received["body"]["to"] == "supplier-agent"


@pytest.mark.anyio
async def test_invoke_rejects_response_with_blank_message_id():
    async def handler(request):
        body = json.loads(request.content)
        response = make_response(body)
        response["message_id"] = "   "
        return httpx.Response(200, json=response)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(
            FakeRegistry([make_provider()]),
            Settings(agent_id="inventory-agent"),
            client,
        )
        with pytest.raises(AgentProtocolError, match="invalid Response Envelope"):
            await agent.invoke(
                "supplier.search",
                {},
                conversation_id="blank-response-id",
                trace_id="blank-response-trace",
            )


@pytest.mark.anyio
async def test_invoke_agent_not_found():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        agent = AgentClient(FakeRegistry([]), Settings(agent_id="inventory-agent"), client)
        with pytest.raises(AgentNotFoundError):
            await agent.invoke("supplier.search", {}, conversation_id="c1", trace_id="t1")


@pytest.mark.anyio
async def test_invoke_ambiguous_provider():
    providers = [make_provider("supplier-1"), make_provider("supplier-2")]
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        agent = AgentClient(FakeRegistry(providers), Settings(agent_id="inventory-agent"), client)
        with pytest.raises(AmbiguousProviderError):
            await agent.invoke("supplier.search", {}, conversation_id="c1", trace_id="t1")


@pytest.mark.anyio
async def test_invoke_registry_unavailable():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        agent = AgentClient(FakeRegistry(error=RegistryError("down")), Settings(agent_id="inventory-agent"), client)
        with pytest.raises(AgentUnavailableError):
            await agent.invoke("supplier.search", {}, conversation_id="c1", trace_id="t1")


@pytest.mark.anyio
async def test_invoke_timeout_without_key_is_not_retried():
    attempts = 0

    async def handler(request):
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("timeout")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(FakeRegistry([make_provider()]), Settings(agent_id="inventory-agent"), client)
        with pytest.raises(AgentUnavailableError):
            await agent.invoke("supplier.search", {}, conversation_id="c1", trace_id="t1")
    assert attempts == 1


@pytest.mark.anyio
async def test_invoke_retries_503_with_same_operation_identity_and_new_message_id(caplog):
    attempts = []

    async def handler(request):
        body = json.loads(request.content)
        attempts.append((body, request.headers.get("Idempotency-Key")))
        if len(attempts) == 1:
            return httpx.Response(503, json={"detail": "temporary"})
        return httpx.Response(200, json=make_response(body))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(FakeRegistry([make_provider()]), Settings(agent_id="inventory-agent"), client)
        result = await agent.invoke(
            "supplier.search", {}, conversation_id="c-retry", trace_id="t-retry",
            idempotency_key="idem-retry",
        )

    assert result.status == "SUCCESS"
    assert len(attempts) == 2
    assert attempts[0][0]["message_id"] != attempts[1][0]["message_id"]
    assert all(x[0]["conversation_id"] == "c-retry" for x in attempts)
    assert all(x[0]["trace_id"] == "t-retry" for x in attempts)
    assert [x[1] for x in attempts] == ["idem-retry", "idem-retry"]
    retry_logs = [
        record for record in caplog.records
        if getattr(record, "event", None) == "agent_invocation_retry"
    ]
    assert len(retry_logs) == 1
    assert retry_logs[0].message_id == attempts[0][0]["message_id"]
    assert retry_logs[0].conversation_id == "c-retry"
    assert retry_logs[0].trace_id == "t-retry"
    assert retry_logs[0].from_agent_id == "inventory-agent"
    assert retry_logs[0].to_agent_id == "supplier-agent"
    assert retry_logs[0].agent_path == "inventory-agent->supplier-agent"
    assert retry_logs[0].retry_count == 1
    assert retry_logs[0].latency_ms >= 0


@pytest.mark.anyio
async def test_invoke_does_not_retry_503_without_idempotency_key():
    attempts = 0

    async def handler(request):
        nonlocal attempts
        attempts += 1
        return httpx.Response(503, json={"detail": "temporary"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(FakeRegistry([make_provider()]), Settings(agent_id="inventory-agent"), client)
        with pytest.raises(AgentUnavailableError):
            await agent.invoke("supplier.search", {}, conversation_id="c1", trace_id="t1")
    assert attempts == 1


@pytest.mark.anyio
async def test_invoke_rejects_blank_idempotency_key():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        agent = AgentClient(FakeRegistry([make_provider()]), Settings(agent_id="inventory-agent"), client)
        with pytest.raises(ValueError, match="idempotency_key"):
            await agent.invoke(
                "supplier.search", {}, conversation_id="c1", trace_id="t1", idempotency_key="  "
            )


@pytest.mark.anyio
async def test_invoke_rejects_broker_pull_endpoint():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        agent = AgentClient(
            FakeRegistry([make_provider(endpoint="https://pull.invalid")]),
            Settings(agent_id="inventory-agent"),
            client,
        )
        with pytest.raises(AgentProtocolError):
            await agent.invoke("supplier.search", {}, conversation_id="c1", trace_id="t1")


@pytest.mark.anyio
async def test_invoke_stops_after_two_retries_and_preserves_idempotency_key(monkeypatch):
    attempts = []
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr("src.distributed.agent_client.asyncio.sleep", fake_sleep)

    async def handler(request):
        attempts.append(request.headers.get("Idempotency-Key"))
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(
            FakeRegistry([make_provider()]),
            Settings(agent_id="inventory-agent", external_agent_timeout=3.0),
            client,
        )
        with pytest.raises(AgentUnavailableError):
            await agent.invoke(
                "supplier.search", {}, conversation_id="c-retry", trace_id="t-retry",
                idempotency_key="same-key",
            )

    assert len(attempts) == 3
    assert attempts == ["same-key", "same-key", "same-key"]
    assert sleeps == [0.5, 1.0]


@pytest.mark.anyio
async def test_invoke_does_not_retry_terminal_4xx_even_with_idempotency_key():
    attempts = 0

    async def handler(request):
        nonlocal attempts
        attempts += 1
        return httpx.Response(400)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(FakeRegistry([make_provider()]), Settings(agent_id="inventory-agent"), client)
        with pytest.raises(AgentProtocolError):
            await agent.invoke(
                "supplier.search", {}, conversation_id="c1", trace_id="t1",
                idempotency_key="idem-400",
            )

    assert attempts == 1


@pytest.mark.anyio
async def test_invoke_uses_external_agent_timeout():
    observed_timeout = []

    async def handler(request):
        observed_timeout.append(request.extensions.get("timeout"))
        return httpx.Response(200, json=make_response(json.loads(request.content)))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(
            FakeRegistry([make_provider()]),
            Settings(agent_id="inventory-agent", external_agent_timeout=3.0),
            client,
        )
        await agent.invoke("supplier.search", {}, conversation_id="c1", trace_id="t1")

    assert observed_timeout == [{"connect": 3.0, "read": 3.0, "write": 3.0, "pool": 3.0}]


@pytest.mark.anyio
async def test_invoke_success_emits_correlated_completion_log(caplog):
    async def handler(request):
        body = json.loads(request.content)
        return httpx.Response(200, json=make_response(body))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(
            FakeRegistry([make_provider()]),
            Settings(agent_id="inventory-agent"),
            client,
        )
        with caplog.at_level(logging.INFO, logger="src.distributed.agent_client"):
            await agent.invoke(
                "supplier.search",
                {"product_id": "P001"},
                conversation_id="conversation-log",
                trace_id="trace-log",
                idempotency_key="idem-log",
            )

    events = [
        record for record in caplog.records
        if getattr(record, "event", None) == "agent_invocation_completed"
    ]
    assert len(events) == 1
    event = events[0]
    assert event.outcome == "success"
    assert event.from_agent_id == "inventory-agent"
    assert event.to_agent_id == "supplier-agent"
    assert event.agent_path == "inventory-agent->supplier-agent"
    assert event.operation == "supplier.search"
    assert event.conversation_id == "conversation-log"
    assert event.trace_id == "trace-log"
    assert event.retry_count == 0
    assert event.http_status == 200
    assert event.latency_ms >= 0


@pytest.mark.anyio
async def test_invoke_timeout_emits_terminal_failure_log(caplog):
    async def handler(request):
        raise httpx.ReadTimeout("timeout")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(
            FakeRegistry([make_provider()]),
            Settings(agent_id="inventory-agent"),
            client,
        )
        with caplog.at_level(logging.WARNING, logger="src.distributed.agent_client"):
            with pytest.raises(AgentUnavailableError):
                await agent.invoke(
                    "supplier.search", {}, conversation_id="failure-conv",
                    trace_id="failure-trace",
                )

    events = [
        record for record in caplog.records
        if getattr(record, "event", None) == "agent_invocation_failed"
    ]
    assert len(events) == 1
    event = events[0]
    assert event.outcome == "failure"
    assert event.error == "TIMEOUT"
    assert event.from_agent_id == "inventory-agent"
    assert event.to_agent_id == "supplier-agent"
    assert event.conversation_id == "failure-conv"
    assert event.trace_id == "failure-trace"
    assert event.latency_ms >= 0


@pytest.mark.anyio
async def test_invoke_invalid_json_emits_terminal_failure_log(caplog):
    async def handler(request):
        return httpx.Response(200, content=b"not-json")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(
            FakeRegistry([make_provider()]),
            Settings(agent_id="inventory-agent"),
            client,
        )
        with caplog.at_level(logging.WARNING, logger="src.distributed.agent_client"):
            with pytest.raises(AgentProtocolError, match="invalid JSON"):
                await agent.invoke(
                    "supplier.search", {}, conversation_id="bad-json-conv",
                    trace_id="bad-json-trace",
                )

    events = [
        record for record in caplog.records
        if getattr(record, "event", None) == "agent_invocation_failed"
    ]
    assert len(events) == 1
    assert events[0].error == "INVALID_JSON"
    assert events[0].http_status == 200
    assert events[0].trace_id == "bad-json-trace"


@pytest.mark.anyio
async def test_invoke_registry_unavailable_emits_failure_log(caplog):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        agent = AgentClient(
            FakeRegistry(error=RegistryError("private registry detail")),
            Settings(agent_id="inventory-agent"),
            client,
        )
        with caplog.at_level(logging.WARNING, logger="src.distributed.agent_client"):
            with pytest.raises(AgentUnavailableError):
                await agent.invoke(
                    "supplier.search", {}, conversation_id="registry-conv",
                    trace_id="registry-trace",
                )

    events = [
        record for record in caplog.records
        if getattr(record, "event", None) == "agent_invocation_failed"
    ]
    assert len(events) == 1
    assert events[0].error == "REGISTRY_UNAVAILABLE"
    assert events[0].trace_id == "registry-trace"
    assert "private registry detail" not in events[0].getMessage()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("field", "wrong_value", "error_code", "message"),
    [
        ("reply_to", "another-request", "REPLY_TO_MISMATCH", "reply_to"),
        ("conversation_id", "another-conversation", "CONVERSATION_ID_MISMATCH", "conversation_id"),
        ("trace_id", "another-trace", "TRACE_ID_MISMATCH", "trace_id"),
        ("from", "imposter-agent", "SENDER_MISMATCH", "sender"),
        ("to", "another-caller", "RECIPIENT_MISMATCH", "recipient"),
    ],
)
async def test_invoke_rejects_response_correlation_mismatch_and_logs_safe_failure(
    caplog, field, wrong_value, error_code, message
):
    async def handler(request):
        body = json.loads(request.content)
        response = make_response(body)
        response[field] = wrong_value
        return httpx.Response(200, json=response)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(
            FakeRegistry([make_provider()]),
            Settings(agent_id="inventory-agent"),
            client,
        )
        with caplog.at_level(logging.WARNING, logger="src.distributed.agent_client"):
            with pytest.raises(AgentProtocolError, match=message):
                await agent.invoke(
                    "supplier.search", {}, conversation_id="correlation-conv",
                    trace_id="correlation-trace",
                )

    failures = [
        record for record in caplog.records
        if getattr(record, "event", None) == "agent_invocation_failed"
    ]
    assert len(failures) == 1
    assert failures[0].error == error_code
    assert failures[0].conversation_id == "correlation-conv"
    assert failures[0].trace_id == "correlation-trace"
    assert not any(
        getattr(record, "event", None) == "agent_invocation_completed"
        for record in caplog.records
    )
