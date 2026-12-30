from __future__ import annotations

import asyncio

import pytest

from src.distributed.config import Settings
from src.distributed.pending_requests import PendingRequestManager, ResponseProtocolError


@pytest.fixture
def config():
    return Settings(agent_id="inventory-agent", broker_url="https://broker.example")


def response(**overrides):
    message = {
        "message_id": "response-1",
        "conversation_id": "conv-1",
        "trace_id": "trace-1",
        "reply_to": "request-1",
        "from": "supplier-agent",
        "to": "inventory-agent",
        "type": "response",
        "payload": {"offer": "MOCK"},
    }
    message.update(overrides)
    return message


@pytest.mark.anyio
async def test_correlates_response_and_resolves_future(config):
    manager = PendingRequestManager(config)
    future = manager.register(
        "request-1",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    await manager.handle_response(response())
    result = await manager.wait("request-1", future, timeout=0.1)

    assert result.status == "SUCCESS"
    assert result.reply_to == "request-1"
    assert result.from_ == "supplier-agent"
    assert result.payload == {"offer": "MOCK"}
    assert manager._pending == {}


@pytest.mark.anyio
async def test_register_normalizes_correlation_identifiers(config):
    manager = PendingRequestManager(config)
    future = manager.register(
        " request-1 ",
        expected_agent_id=" supplier-agent ",
        conversation_id=" conv-1 ",
        trace_id=" trace-1 ",
    )

    assert "request-1" in manager._pending
    pending = manager._pending["request-1"]
    assert pending.expected_agent_id == "supplier-agent"
    assert pending.conversation_id == "conv-1"
    assert pending.trace_id == "trace-1"

    await manager.handle_response(response())
    assert future.result().reply_to == "request-1"


@pytest.mark.anyio
@pytest.mark.parametrize(
    "field",
    ["request_id", "expected_agent_id", "conversation_id", "trace_id"],
)
async def test_register_rejects_non_string_or_blank_correlation_identifiers(config, field):
    manager = PendingRequestManager(config)
    values = {
        "request_id": "request-1",
        "expected_agent_id": "supplier-agent",
        "conversation_id": "conv-1",
        "trace_id": "trace-1",
    }
    values[field] = "   "

    with pytest.raises(ValueError, match=field):
        manager.register(
            values["request_id"],
            expected_agent_id=values["expected_agent_id"],
            conversation_id=values["conversation_id"],
            trace_id=values["trace_id"],
        )


@pytest.mark.anyio
async def test_late_or_unmatched_response_is_ignored(config):
    manager = PendingRequestManager(config)
    await manager.handle_response(response(reply_to="unknown-request"))
    assert manager._pending == {}


@pytest.mark.anyio
async def test_sender_mismatch_fails_correlated_future(config):
    manager = PendingRequestManager(config)
    future = manager.register(
        "request-1",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    await manager.handle_response(response(**{"from": "other-agent"}))
    with pytest.raises(ResponseProtocolError, match="sender mismatch"):
        await manager.wait("request-1", future, timeout=0.1)


@pytest.mark.anyio
async def test_timeout_cleans_pending_request(config):
    manager = PendingRequestManager(config)
    future = manager.register(
        "request-1",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    with pytest.raises(asyncio.TimeoutError):
        await manager.wait("request-1", future, timeout=0.001)
    assert manager._pending == {}



@pytest.mark.anyio
async def test_duplicate_response_does_not_overwrite_first_result(config):
    manager = PendingRequestManager(config)
    future = manager.register(
        "request-1",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    await manager.handle_response(response(payload={"offer": "FIRST"}))
    await manager.handle_response(
        response(message_id="response-2", payload={"offer": "DUPLICATE"})
    )

    assert future.result().payload == {"offer": "FIRST"}
    assert manager._pending["request-1"].future is future
    manager.discard("request-1", future)
    assert manager._pending == {}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("field", "wrong_value", "error_match"),
    [
        ("from", "imposter-agent", "sender mismatch"),
        ("to", "another-agent", "recipient mismatch"),
        ("conversation_id", "another-conversation", "conversation_id mismatch"),
        ("trace_id", "another-trace", "trace_id mismatch"),
        ("type", "request", "message type is not response"),
        ("message_id", "", "response message_id is missing"),
    ],
)
async def test_rejects_broker_response_correlation_mismatch(
    config, field, wrong_value, error_match
):
    manager = PendingRequestManager(config)
    future = manager.register(
        "request-1",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    await manager.handle_response(response(**{field: wrong_value}))

    with pytest.raises(ResponseProtocolError, match=error_match):
        await manager.wait("request-1", future, timeout=0.1)
    assert manager._pending == {}


@pytest.mark.anyio
async def test_rejected_broker_response_does_not_resolve_as_success(config, caplog):
    import logging

    manager = PendingRequestManager(config)
    future = manager.register(
        "request-1",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    with caplog.at_level(logging.WARNING, logger="src.distributed.pending_requests"):
        await manager.handle_response(response(trace_id="wrong-trace"))

    assert future.done()
    assert not future.cancelled()
    assert isinstance(future.exception(), ResponseProtocolError)
    rejected = [
        record for record in caplog.records
        if getattr(record, "event", None) == "broker_response_rejected"
    ]
    assert len(rejected) == 1
    assert rejected[0].message_id == "response-1"
    assert rejected[0].reply_to == "request-1"
    assert rejected[0].trace_id == "wrong-trace"


@pytest.mark.anyio
async def test_response_reply_to_is_normalized_before_pending_lookup(config):
    manager = PendingRequestManager(config)
    future = manager.register(
        "request-1",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    await manager.handle_response(response(reply_to="  request-1  "))

    result = await manager.wait("request-1", future, timeout=0.1)
    assert result.reply_to == "request-1"
    assert result.payload == {"offer": "MOCK"}
    assert manager._pending == {}


@pytest.mark.anyio
async def test_fail_normalizes_request_id_and_delivers_exception(config):
    manager = PendingRequestManager(config)
    future = manager.register(
        "request-fail",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    manager.fail("  request-fail  ", ResponseProtocolError("remote failed"))

    with pytest.raises(ResponseProtocolError, match="remote failed"):
        await future
    assert manager._pending == {}


@pytest.mark.anyio
async def test_discard_normalizes_request_id(config):
    manager = PendingRequestManager(config)
    future = manager.register(
        "request-discard",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )

    manager.discard("  request-discard  ", future)

    assert future.cancelled()
    assert manager._pending == {}


@pytest.mark.anyio
async def test_discard_with_old_future_does_not_remove_newer_request(config):
    manager = PendingRequestManager(config)
    old_future = manager.register(
        "request-reused",
        expected_agent_id="supplier-agent",
        conversation_id="conv-1",
        trace_id="trace-1",
    )
    manager.discard("request-reused", old_future)
    new_future = manager.register(
        "request-reused",
        expected_agent_id="supplier-agent",
        conversation_id="conv-2",
        trace_id="trace-2",
    )

    manager.discard("request-reused", old_future)

    assert manager._pending["request-reused"].future is new_future
    manager.discard("request-reused", new_future)
