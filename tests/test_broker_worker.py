from __future__ import annotations

import asyncio
import threading
from unittest.mock import AsyncMock, Mock

import pytest

from src.distributed import worker as worker_module
from src.distributed.config import Settings
from src.distributed.worker import BrokerWorker


@pytest.fixture
def config() -> Settings:
    return Settings(
        agent_id="inventory-agent",
        broker_url="https://broker.example",
        broker_reconnect_seconds=0.1,
    )


@pytest.fixture
def broker():
    client = AsyncMock()
    client.send = AsyncMock()
    client.ack = AsyncMock()
    client.receive = AsyncMock(return_value=[])
    return client


def request_message(**overrides):
    message = {
        "message_id": "msg-001",
        "conversation_id": "conv-001",
        "trace_id": "trace-001",
        "from": "procurement-agent",
        "to": "inventory-agent",
        "type": "request",
        "payload": {
            "capability": "search_product",
            "input": {"sku": "SKU-001"},
        },
    }
    message.update(overrides)
    return message


@pytest.mark.anyio
async def test_valid_request_sends_response_then_acks_success(
    broker, config, monkeypatch
):
    result = {"capability": "search_product", "result": "MOCK"}
    handler = Mock(return_value=result)
    monkeypatch.setattr(worker_module, "handle_request", handler)

    worker = BrokerWorker(broker=broker, config=config)
    await worker._process(request_message())

    handler.assert_called_once_with(
        "search_product", {"sku": "SKU-001"}, idempotency_key=None
    )
    broker.send.assert_awaited_once()
    send_args = broker.send.await_args.kwargs

    assert send_args["to"] == "procurement-agent"
    assert send_args["message_type"] == "response"
    assert send_args["trace_id"] == "trace-001"

    # Correlation metadata must be at Broker envelope level.
    assert send_args["conversation_id"] == "conv-001"
    assert send_args["reply_to"] == "msg-001"

    response = send_args["payload"]
    assert response["type"] == "response"
    assert response["message_id"]
    assert response["conversation_id"] == "conv-001"
    assert response["trace_id"] == "trace-001"
    assert response["reply_to"] == "msg-001"
    assert response["from"] == "inventory-agent"
    assert response["to"] == "procurement-agent"
    assert response["status"] == "SUCCESS"
    assert response["payload"] == result

    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_unsupported_capability_is_failed_acked(
    broker, config
):
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(
        request_message(
            payload={
                "capability": "delete_everything",
                "input": {},
            }
        )
    )

    broker.send.assert_awaited_once()
    assert broker.send.await_args.kwargs["payload"]["status"] == "ERROR"
    assert broker.send.await_args.kwargs["payload"]["payload"]["error"]["error_code"] == "INVALID_REQUEST"
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_unsupported_message_type_sends_error_response_then_acks(broker, config):
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(request_message(type="unsupported"))

    broker.send.assert_awaited_once()
    response = broker.send.await_args.kwargs["payload"]
    assert response["status"] == "ERROR"
    assert response["payload"]["error"]["error_code"] == "INVALID_REQUEST"
    assert response["reply_to"] == "msg-001"
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_malformed_message_without_safe_reply_route_is_discarded(broker, config):
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(
        request_message(
            **{"from": None},
            payload={"input": {}},
        )
    )

    broker.send.assert_not_awaited()
    # A terminal poison message must not be retried indefinitely.
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_invalid_request_schema_is_failed_acked(broker, config):
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(
        request_message(payload={"input": {}})
    )

    broker.send.assert_awaited_once()
    response = broker.send.await_args.kwargs["payload"]
    assert response["status"] == "ERROR"
    assert response["payload"]["error"]["error_code"] == "INVALID_REQUEST"
    assert response["reply_to"] == "msg-001"
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_message_for_another_agent_is_failed_acked(
    broker, config
):
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(request_message(to="another-agent"))

    broker.send.assert_awaited_once()
    assert broker.send.await_args.kwargs["payload"]["payload"]["error"]["error_code"] == "INVALID_REQUEST"
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_send_failure_does_not_ack_message(
    broker, config, monkeypatch
):
    monkeypatch.setattr(
        worker_module,
        "handle_request",
        lambda capability, data, *, idempotency_key=None: {"result": "MOCK"},
    )
    broker.send.side_effect = RuntimeError("temporary broker failure")

    worker = BrokerWorker(broker=broker, config=config)
    await worker._process(request_message())

    broker.send.assert_awaited_once()
    broker.ack.assert_not_awaited()


@pytest.mark.anyio
async def test_response_message_calls_response_handler_then_acks(
    broker, config
):
    response_handler = AsyncMock()
    worker = BrokerWorker(
        broker=broker,
        config=config,
        response_handler=response_handler,
    )
    message = {
        "message_id": "response-001",
        "trace_id": "trace-001",
        "type": "response",
        "payload": {"status": "SUCCESS"},
    }

    await worker._process(message)

    response_handler.assert_called_once_with(message)
    broker.send.assert_not_awaited()
    broker.ack.assert_awaited_once_with("response-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_response_without_handler_is_terminally_acked(broker, config):
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(
        {
            "message_id": "response-001",
            "type": "response",
            "payload": {},
        }
    )

    broker.send.assert_not_awaited()
    # No correlation consumer can recover this response on redelivery.
    broker.ack.assert_awaited_once()
    generated_trace_id = broker.ack.await_args.kwargs["trace_id"]
    assert isinstance(generated_trace_id, str) and generated_trace_id


@pytest.mark.anyio
async def test_message_without_message_id_cannot_be_acked(
    broker, config
):
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(
        {
            "type": "request",
            "from": "procurement-agent",
            "to": "inventory-agent",
            "payload": {
                "capability": "search_product",
                "input": {},
            },
        }
    )

    broker.send.assert_not_awaited()
    broker.ack.assert_not_awaited()


@pytest.mark.anyio
async def test_handler_failure_is_failed_acked(
    broker, config, monkeypatch
):
    def failing_handler(capability, data, *, idempotency_key=None):
        raise ValueError("unsupported capability")

    monkeypatch.setattr(
        worker_module, "handle_request", failing_handler
    )
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(request_message())

    broker.send.assert_awaited_once()
    assert broker.send.await_args.kwargs["payload"]["payload"]["error"]["error_code"] == "INVALID_REQUEST"
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_ack_failure_after_response_send_does_not_resend_response(
    broker, config, monkeypatch
):
    monkeypatch.setattr(
        worker_module,
        "handle_request",
        lambda capability, data, *, idempotency_key=None: {"result": "MOCK"},
    )
    broker.ack.side_effect = RuntimeError("ACK unavailable")

    worker = BrokerWorker(broker=broker, config=config)
    await worker._process(request_message())

    broker.send.assert_awaited_once()
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_broker_side_effect_without_payload_key_is_rejected(
    broker, config, monkeypatch
):
    """Side effects without a business key fail closed."""
    from src.common.handler import RequestDispatcher
    from src.reservation.handlers import handle_reserve_stock

    dispatcher = RequestDispatcher()
    dispatcher.register("reserve_stock", handle_reserve_stock)
    monkeypatch.setattr(worker_module, "handle_request", dispatcher.dispatch)

    worker = BrokerWorker(broker=broker, config=config)
    await worker._process(
        request_message(
            payload={
                "capability": "reserve_stock",
                "input": {"product_id": "SKU-001", "quantity": 1},
            }
        )
    )

    # Handler validates the missing key before opening a DB session.
    broker.send.assert_awaited_once()
    assert broker.send.await_args.kwargs["payload"]["payload"]["error"]["error_code"] == "INVALID_REQUEST"
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_broker_side_effect_passes_payload_key_to_dispatcher(
    broker, config, monkeypatch
):
    handler = Mock(return_value={"reservation_id": "res-001"})
    monkeypatch.setattr(worker_module, "handle_request", handler)
    worker = BrokerWorker(broker=broker, config=config)

    await worker._process(
        request_message(
            payload={
                "capability": "reserve_stock",
                "input": {"product_id": "SKU-001", "quantity": 1},
                "idempotency_key": "reserve-order-123",
            }
        )
    )

    handler.assert_called_once_with(
        "reserve_stock",
        {"product_id": "SKU-001", "quantity": 1},
        idempotency_key="reserve-order-123",
    )
    broker.send.assert_awaited_once()
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_terminal_insufficient_stock_sends_error_then_acks(broker, config, monkeypatch):
    from src.reservation.exceptions import InsufficientStockError

    def fail(*args, **kwargs):
        raise InsufficientStockError("SKU-001", 8, 3)

    monkeypatch.setattr(worker_module, "handle_request", fail)
    worker = BrokerWorker(broker=broker, config=config)
    await worker._process(request_message())

    broker.send.assert_awaited_once()
    response = broker.send.await_args.kwargs["payload"]
    assert response["status"] == "ERROR"
    assert response["payload"]["error"]["error_code"] == "INSUFFICIENT_STOCK"
    assert response["payload"]["error"]["details"]["shortage"] == 5
    assert response["reply_to"] == "msg-001"
    assert response["conversation_id"] == "conv-001"
    assert response["trace_id"] == "trace-001"
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_terminal_internal_error_does_not_leak_database_details(broker, config, monkeypatch):
    from src.inventory.service import InventoryDataIntegrityError

    def fail(*args, **kwargs):
        raise InventoryDataIntegrityError("SKU-001", "SELECT * FROM secrets")

    monkeypatch.setattr(worker_module, "handle_request", fail)
    worker = BrokerWorker(broker=broker, config=config)
    await worker._process(request_message())

    response = broker.send.await_args.kwargs["payload"]
    error = response["payload"]["error"]
    assert error["error_code"] == "INTERNAL_ERROR"
    assert "SELECT" not in error["message"]
    assert "details" not in error
    broker.ack.assert_awaited_once_with("msg-001", "success", trace_id="trace-001")


@pytest.mark.anyio
async def test_unexpected_handler_error_is_not_acked_for_redelivery(broker, config, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("temporary infrastructure failure")

    monkeypatch.setattr(worker_module, "handle_request", fail)
    worker = BrokerWorker(broker=broker, config=config)
    await worker._process(request_message())

    broker.send.assert_not_awaited()
    broker.ack.assert_not_awaited()


@pytest.mark.anyio
async def test_terminal_error_response_send_failure_is_not_acked(broker, config, monkeypatch):
    from src.reservation.exceptions import InsufficientStockError

    def fail(*args, **kwargs):
        raise InsufficientStockError("SKU-001", 8, 3)

    monkeypatch.setattr(worker_module, "handle_request", fail)
    broker.send.side_effect = RuntimeError("broker unavailable")
    worker = BrokerWorker(broker=broker, config=config)
    await worker._process(request_message())

    broker.send.assert_awaited_once()
    broker.ack.assert_not_awaited()


@pytest.mark.anyio
async def test_duplicate_delivery_reuses_business_idempotency_key(broker, config, monkeypatch):
    calls = []

    def handler(capability, data, *, idempotency_key=None):
        calls.append(idempotency_key)
        return {"reservation": {"reservation_id": "res-stable"}}

    monkeypatch.setattr(worker_module, "handle_request", handler)
    worker = BrokerWorker(broker=broker, config=config)
    message = request_message(
        payload={
            "capability": "reserve_stock",
            "input": {"product_id": "SKU-001", "quantity": 2},
            "idempotency_key": "order-duplicate-001",
        }
    )

    broker.ack.side_effect = [RuntimeError("ACK unavailable"), None]
    await worker._process(message)
    await worker._process(message)

    assert calls == ["order-duplicate-001", "order-duplicate-001"]
    assert broker.send.await_count == 2
    first = broker.send.await_args_list[0].kwargs["payload"]
    second = broker.send.await_args_list[1].kwargs["payload"]
    assert first["payload"] == second["payload"]
    assert first["reply_to"] == second["reply_to"] == "msg-001"
    assert first["message_id"] != second["message_id"]
    assert broker.ack.await_count == 2


@pytest.mark.anyio
async def test_worker_shutdown_cancels_long_poll_without_ack(broker, config):
    receive_started = asyncio.Event()
    receive_cancelled = asyncio.Event()

    async def blocking_receive():
        receive_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            receive_cancelled.set()
            raise

    broker.receive.side_effect = blocking_receive
    worker = BrokerWorker(broker=broker, config=config)
    task = asyncio.create_task(worker.run())

    await receive_started.wait()
    worker.stop()
    await asyncio.wait_for(task, timeout=0.5)

    assert receive_cancelled.is_set()
    broker.ack.assert_not_awaited()


@pytest.mark.anyio
async def test_worker_task_cancellation_does_not_ack_inflight_message(broker, config, monkeypatch):
    started = asyncio.Event()

    async def blocked_process(message):
        started.set()
        await asyncio.Event().wait()

    broker.receive.return_value = [request_message()]
    worker = BrokerWorker(broker=broker, config=config)
    monkeypatch.setattr(worker, "_process", blocked_process)
    task = asyncio.create_task(worker.run())

    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    broker.ack.assert_not_awaited()


@pytest.mark.anyio
async def test_cancellation_during_threaded_handler_does_not_ack_but_thread_continues(
    broker, config, monkeypatch
):
    """Cancelling to_thread's awaiter does not stop the underlying sync handler."""
    handler_started = threading.Event()
    release_handler = threading.Event()
    handler_finished = threading.Event()
    observed_keys = []

    def blocking_handler(capability, data, *, idempotency_key=None):
        observed_keys.append(idempotency_key)
        handler_started.set()
        release_handler.wait(timeout=3.0)
        handler_finished.set()
        return {"result": "completed-in-thread"}

    monkeypatch.setattr(worker_module, "handle_request", blocking_handler)
    worker = BrokerWorker(broker=broker, config=config)
    message = request_message(
        payload={
            "capability": "reserve_stock",
            "input": {"product_id": "SKU-001", "quantity": 1},
            "idempotency_key": "cancelled-reservation-001",
        }
    )

    task = asyncio.create_task(worker._process(message))
    try:
        assert await asyncio.to_thread(handler_started.wait, 1.0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        # Cancellation stops the coroutine's wait, not the already-running thread.
        assert not handler_finished.is_set()
        broker.ack.assert_not_awaited()
        assert observed_keys == ["cancelled-reservation-001"]
    finally:
        release_handler.set()

    assert await asyncio.to_thread(handler_finished.wait, 1.0)


@pytest.mark.anyio
async def test_receive_and_stop_completion_race_discards_unprocessed_batch(
    broker, config
):
    worker = BrokerWorker(broker=broker, config=config)

    async def receive_then_stop():
        worker.stop()
        # Let the stop waiter complete before receive returns, so both tasks
        # are complete when asyncio.wait() observes the race.
        await asyncio.sleep(0)
        return [request_message()]

    broker.receive.side_effect = receive_then_stop

    messages = await worker._receive_or_stop()

    assert messages is None
    broker.ack.assert_not_awaited()

@pytest.mark.anyio
async def test_worker_reconnects_after_poll_failure_and_stops_cleanly(broker, config):
    attempts = 0
    worker = BrokerWorker(broker=broker, config=config)

    async def receive_with_transient_failure():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("temporary broker outage")
        worker.stop()
        return []

    broker.receive.side_effect = receive_with_transient_failure

    await worker.run()

    assert attempts == 2

@pytest.mark.anyio
async def test_worker_stop_interrupts_reconnect_backoff(broker, config):
    config = Settings(
        agent_id="inventory-agent",
        broker_url="https://broker.example",
        broker_reconnect_seconds=30.0,
    )
    receive_started = asyncio.Event()

    async def failing_receive():
        receive_started.set()
        raise RuntimeError("temporary broker outage")

    broker.receive.side_effect = failing_receive
    worker = BrokerWorker(broker=broker, config=config)
    task = asyncio.create_task(worker.run())

    await asyncio.wait_for(receive_started.wait(), timeout=1.0)
    # Allow run() to enter its reconnect wait after the first failure.
    await asyncio.sleep(0)

    worker.stop()
    await asyncio.wait_for(task, timeout=1.0)

    assert broker.receive.await_count == 1


@pytest.mark.anyio
async def test_worker_cancellation_during_reconnect_propagates(broker, config):
    config = Settings(
        agent_id="inventory-agent",
        broker_url="https://broker.example",
        broker_reconnect_seconds=30.0,
    )
    receive_started = asyncio.Event()

    async def failing_receive():
        receive_started.set()
        raise RuntimeError("temporary broker outage")

    broker.receive.side_effect = failing_receive
    worker = BrokerWorker(broker=broker, config=config)
    task = asyncio.create_task(worker.run())

    await asyncio.wait_for(receive_started.wait(), timeout=1.0)
    await asyncio.sleep(0)
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, timeout=1.0)

    assert broker.receive.await_count == 1
