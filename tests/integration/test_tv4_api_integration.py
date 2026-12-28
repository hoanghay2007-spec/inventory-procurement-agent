"""Integration tests Pair Integration TV3 <-> TV4 qua endpoint POST /agent."""

import asyncio
import os
from unittest.mock import AsyncMock, call
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from src.distributed.config import settings
from src.main import app
from src.distributed.worker import BrokerWorker
from tests.integration._tv4_test_utils import isolated_test_sku

load_dotenv()
pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="Bỏ qua TV4 API integration tests khi chưa cấu hình DATABASE_URL",
)


def _envelope(capability: str, input_data: dict) -> dict:
    return {
        "message_id": f"msg-{uuid4().hex[:10]}",
        "conversation_id": f"conv-{uuid4().hex[:10]}",
        "trace_id": f"trace-{uuid4().hex[:10]}",
        "from": "test-client",
        "to": settings.agent_id,
        "type": "request",
        "payload": {
            "capability": capability,
            "input": input_data,
        },
    }


def test_tv4_search_and_check_availability_via_agent_api() -> None:
    """search_product và check_availability hoạt động thật qua POST /agent."""
    with isolated_test_sku(on_hand=18, reserved=0) as sku:
        with TestClient(app) as client:
            r_search = client.post("/agent", json=_envelope("search_product", {"product": sku}))
            assert r_search.status_code == 200
            body_search = r_search.json()
            assert body_search["status"] == "SUCCESS"
            ids = {p["product_id"] for p in body_search["payload"]["products"]}
            assert sku in ids

            r_avail = client.post(
                "/agent",
                json=_envelope("check_availability", {"product": sku, "quantity": 30}),
            )
            assert r_avail.status_code == 200
            avail = r_avail.json()["payload"]["availability"]
            assert avail["product_id"] == sku
            assert avail["available"] == 18
            assert avail["shortage"] == 12
            assert avail["procurement_required"] is True

            r_404 = client.post(
                "/agent",
                json=_envelope("check_availability", {"product": "SKU-404-NONE", "quantity": 1}),
            )
            assert r_404.status_code == 404
            assert r_404.json()["status"] == "ERROR"
            assert r_404.json()["payload"]["error"]["error_code"] == "PRODUCT_NOT_FOUND"

            # Reservation ProductNotFoundError exposes details, not product_id.
            # The API adapter must preserve the agreed 404 envelope without raising
            # while evaluating a fallback value.
            r_reserve_404 = client.post(
                "/agent",
                headers={"Idempotency-Key": f"api-missing-{uuid4().hex}"},
                json=_envelope("reserve_stock", {"product": "SKU-404-NONE", "quantity": 1}),
            )
            assert r_reserve_404.status_code == 404
            assert r_reserve_404.json()["status"] == "ERROR"
            assert r_reserve_404.json()["payload"]["error"]["error_code"] == "PRODUCT_NOT_FOUND"


def test_tv4_reserve_replay_conflict_fulfill_and_cancel_via_agent_api() -> None:
    """Kiểm thử toàn bộ vòng đời reserve -> replay -> conflict -> fulfill & cancel qua HTTP."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with TestClient(app) as client:
            # 1. Thiếu Idempotency-Key -> 400 INVALID_REQUEST
            r_no_key = client.post(
                "/agent",
                json=_envelope("reserve_stock", {"product": sku, "quantity": 5}),
            )
            assert r_no_key.status_code == 400
            assert r_no_key.json()["payload"]["error"]["error_code"] == "INVALID_REQUEST"

            # 2. Reserve thành công + Replay cùng key -> cùng reservation_id, không trừ 2 lần
            key_res = f"api-res-{uuid4().hex}"
            r1 = client.post(
                "/agent",
                headers={"Idempotency-Key": key_res},
                json=_envelope("reserve_stock", {"product": sku, "quantity": 5}),
            )
            assert r1.status_code == 200
            res1 = r1.json()["payload"]["reservation"]
            assert res1["status"] == "HELD"
            assert res1["inventory_snapshot"]["reserved"] == 5

            r1_replay = client.post(
                "/agent",
                headers={"Idempotency-Key": key_res},
                json=_envelope("reserve_stock", {"product": sku, "quantity": 5}),
            )
            assert r1_replay.status_code == 200
            assert (
                r1_replay.json()["payload"]["reservation"]["reservation_id"]
                == res1["reservation_id"]
            )

            # 3b. Cùng key + cùng SKU/quantity nhưng khác ttl_minutes -> 409 IDEMPOTENCY_CONFLICT
            r1_ttl_conflict = client.post(
                "/agent",
                headers={"Idempotency-Key": key_res},
                json=_envelope(
                    "reserve_stock",
                    {"product": sku, "quantity": 5, "ttl_minutes": 30},
                ),
            )
            assert r1_ttl_conflict.status_code == 409
            assert r1_ttl_conflict.json()["payload"]["error"]["error_code"] == "IDEMPOTENCY_CONFLICT"

            # 4. Fulfill -> 200 FULFILLED (on_hand giảm từ 20 -> 15, reserved về 0)
            r_ful = client.post(
                "/agent",
                headers={"Idempotency-Key": f"api-ful-{uuid4().hex}"},
                json=_envelope("fulfill_reservation", {"reservation_id": res1["reservation_id"]}),
            )
            assert r_ful.status_code == 200
            ful_data = r_ful.json()["payload"]["reservation"]
            assert ful_data["status"] == "FULFILLED"
            assert ful_data["inventory_snapshot"]["on_hand"] == 15
            assert ful_data["inventory_snapshot"]["reserved"] == 0

            # 5. Double fulfill với key mới -> 409 INVALID_RESERVATION_STATE
            r_double = client.post(
                "/agent",
                headers={"Idempotency-Key": f"api-ful2-{uuid4().hex}"},
                json=_envelope("fulfill_reservation", {"reservation_id": res1["reservation_id"]}),
            )
            assert r_double.status_code == 409
            assert r_double.json()["payload"]["error"]["error_code"] == "INVALID_RESERVATION_STATE"

            # 6. Reserve mới rồi Cancel -> 200 CANCELLED (on_hand giữ nguyên 15, reserved về 0)
            r2 = client.post(
                "/agent",
                headers={"Idempotency-Key": f"api-res2-{uuid4().hex}"},
                json=_envelope("reserve_stock", {"product": sku, "quantity": 6}),
            )
            assert r2.status_code == 200
            res2_id = r2.json()["payload"]["reservation"]["reservation_id"]

            r_can = client.post(
                "/agent",
                headers={"Idempotency-Key": f"api-can-{uuid4().hex}"},
                json=_envelope("cancel_reservation", {"reservation_id": res2_id}),
            )
            assert r_can.status_code == 200
            can_data = r_can.json()["payload"]["reservation"]
            assert can_data["status"] == "CANCELLED"
            assert can_data["inventory_snapshot"]["on_hand"] == 15
            assert can_data["inventory_snapshot"]["reserved"] == 0

            # 7. Thiếu hàng -> 409 INSUFFICIENT_STOCK
            r_short = client.post(
                "/agent",
                headers={"Idempotency-Key": f"api-short-{uuid4().hex}"},
                json=_envelope("reserve_stock", {"product": sku, "quantity": 99}),
            )
            assert r_short.status_code == 409
            assert r_short.json()["payload"]["error"]["error_code"] == "INSUFFICIENT_STOCK"


def test_tv4_missing_inventory_maps_to_internal_error_without_leaking_sql() -> None:
    """P2.1: InventoryDataIntegrityError map sang HTTP 500 INTERNAL_ERROR, không lộ chi tiết DB."""
    with isolated_test_sku(with_inventory=False) as sku:
        with TestClient(app) as client:
            r = client.post(
                "/agent",
                json=_envelope("check_availability", {"product": sku, "quantity": 1}),
            )
            assert r.status_code == 500
            body = r.json()
            assert body["status"] == "ERROR"
            assert body["payload"]["error"]["error_code"] == "INTERNAL_ERROR"
            assert "SELECT" not in body["payload"]["error"]["message"].upper()


def test_broker_redelivery_replays_tv4_idempotent_reservation() -> None:
    """Lost ACK redelivery must replay TV4's stored result without a second reservation."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with TestClient(app):
            broker = AsyncMock()
            broker.send = AsyncMock()
            broker.ack = AsyncMock(side_effect=[RuntimeError("ACK unavailable"), None])
            worker = BrokerWorker(broker=broker, config=settings)
            message = {
                "message_id": "broker-redelivery-001",
                "conversation_id": "conv-redelivery-001",
                "trace_id": "trace-redelivery-001",
                "from": "procurement-agent",
                "to": settings.agent_id,
                "type": "request",
                "payload": {
                    "capability": "reserve_stock",
                    "input": {"product_id": sku, "quantity": 5},
                    "idempotency_key": f"broker-reserve-{uuid4().hex}",
                },
            }

            asyncio.run(worker._process(message))
            asyncio.run(worker._process(message))

            assert broker.send.await_count == 2
            first = broker.send.await_args_list[0].kwargs["payload"]
            replay = broker.send.await_args_list[1].kwargs["payload"]
            first_reservation = first["payload"]["reservation"]
            replay_reservation = replay["payload"]["reservation"]

            assert first_reservation["reservation_id"] == replay_reservation["reservation_id"]
            assert first_reservation["inventory_snapshot"]["reserved"] == 5
            assert replay_reservation["inventory_snapshot"]["reserved"] == 5
            assert first["reply_to"] == replay["reply_to"] == "broker-redelivery-001"
            assert first["message_id"] != replay["message_id"]
            broker.ack.assert_has_awaits([
                call("broker-redelivery-001", "success", trace_id="trace-redelivery-001"),
                call("broker-redelivery-001", "success", trace_id="trace-redelivery-001"),
            ])
