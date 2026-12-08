"""Unit tests độc lập (không cần MySQL) cho schemas, exceptions và helpers của TV4."""

from datetime import datetime
from typing import cast

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from src.inventory.schemas import AvailabilityResult
from src.reservation.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidReservationStateError, ReservationExpiredError,
    ProductNotFoundError,
    ReservationNotFoundError,
)
from src.reservation.schemas import (
    InventorySnapshot,
    ReservationProduct,
    ReservationResult,
    ReservationStatus,
    ReservationTimestamps,
)
from src.reservation.service import (
    ReservationService,
    _compute_request_hash,
    _format_iso_utc,
    _is_mysql_deadlock,
)


def test_compute_request_hash_is_deterministic_and_key_order_independent() -> None:
    """Cùng operation và payload nhưng khác thứ tự key phải cho ra cùng một SHA-256."""
    hash_1 = _compute_request_hash("reserve_stock", {"product_id": "PHY-LAB-01", "quantity": 10})
    hash_2 = _compute_request_hash("reserve_stock", {"quantity": 10, "product_id": "PHY-LAB-01"})
    hash_diff_qty = _compute_request_hash("reserve_stock", {"product_id": "PHY-LAB-01", "quantity": 12})
    hash_diff_op = _compute_request_hash("cancel_reservation", {"product_id": "PHY-LAB-01", "quantity": 10})

    assert hash_1 == hash_2
    assert len(hash_1) == 64
    assert hash_1 != hash_diff_qty
    assert hash_1 != hash_diff_op


def test_format_iso_utc_outputs_z_suffix() -> None:
    """Timestamp trả về phải đúng chuẩn ISO-8601 UTC có hậu tố Z."""
    dt = datetime(2026, 12, 2, 9, 0, 0)
    assert _format_iso_utc(dt) == "2026-12-02T09:00:00Z"


def test_is_mysql_deadlock_detection() -> None:
    """Chỉ nhận diện mã lỗi MySQL 1213 (Deadlock) và 1205 (Lock wait timeout)."""
    err_deadlock = OperationalError("UPDATE", {}, Exception(1213, "Deadlock found"))
    err_timeout = OperationalError("UPDATE", {}, Exception(1205, "Lock wait timeout"))
    err_other = OperationalError("INSERT", {}, Exception(1062, "Duplicate entry"))

    assert _is_mysql_deadlock(err_deadlock) is True
    assert _is_mysql_deadlock(err_timeout) is True
    assert _is_mysql_deadlock(err_other) is False


def test_reservation_status_enum_matches_contract() -> None:
    """State Machine chỉ được phép có đúng 4 trạng thái theo Shared Contract."""
    statuses = {status.value for status in ReservationStatus}
    assert statuses == {"HELD", "FULFILLED", "CANCELLED", "EXPIRED"}


def test_availability_result_schema_validation() -> None:
    """requested_quantity phải > 0 và các chỉ số tồn kho không được âm."""
    with pytest.raises(ValidationError):
        AvailabilityResult(
            product_id="PHY-LAB-01",
            requested_quantity=0,
            on_hand=50,
            reserved=10,
            available=40,
            shortage=0,
            procurement_required=False,
        )

    with pytest.raises(ValidationError):
        AvailabilityResult(
            product_id="PHY-LAB-01",
            requested_quantity=5,
            on_hand=-1,
            reserved=0,
            available=0,
            shortage=5,
            procurement_required=True,
        )


def test_reservation_result_schema_validation() -> None:
    """ReservationResult phải chặn quantity <= 0 và inventory_snapshot âm."""
    timestamps = ReservationTimestamps(
        created_at="2026-12-02T09:00:00Z",
        expires_at="2026-12-02T09:15:00Z",
        updated_at="2026-12-02T09:00:00Z",
        status_changed_at="2026-12-02T09:00:00Z",
    )
    with pytest.raises(ValidationError):
        ReservationResult(
            reservation_id="res-001",
            product=ReservationProduct(product_id="PHY-LAB-01", product_name="Vật lý 1"),
            quantity=0,
            status=ReservationStatus.HELD,
            timestamps=timestamps,
            inventory_snapshot=InventorySnapshot(on_hand=50, reserved=10, available=40),
        )


def test_reservation_service_input_guards_without_db() -> None:
    """Các hàm ghi phải chặn sớm quantity <= 0 hoặc thiếu Idempotency-Key trước khi gọi DB."""
    svc = ReservationService(db=cast(Session, None))

    with pytest.raises(ValueError, match="quantity"):
        svc.reserve_stock("PHY-LAB-01", 0, idempotency_key="key-1")

    with pytest.raises(ValueError, match="Idempotency-Key"):
        svc.reserve_stock("PHY-LAB-01", 5, idempotency_key="   ")

    with pytest.raises(ValueError, match="Idempotency-Key"):
        svc.fulfill_reservation("res-001", idempotency_key="")

    with pytest.raises(ValueError, match="Idempotency-Key"):
        svc.cancel_reservation("res-001", idempotency_key="")


def test_reservation_exceptions_error_codes_and_details() -> None:
    """Kiểm tra mã lỗi chuẩn contract và trường details của từng Exception."""
    e1 = ProductNotFoundError("SKU-404")
    assert e1.error_code == "PRODUCT_NOT_FOUND"
    assert e1.details["product_id"] == "SKU-404"

    e2 = InsufficientStockError("PHY-LAB-01", requested=30, available=18)
    assert e2.error_code == "INSUFFICIENT_STOCK"
    assert e2.details["shortage"] == 12

    e3 = ReservationNotFoundError("res-404")
    assert e3.error_code == "RESERVATION_NOT_FOUND"

    e4 = InvalidReservationStateError("res-001", "FULFILLED", "CANCELLED")
    assert e4.error_code == "INVALID_RESERVATION_STATE"
    assert e4.details["current_status"] == "FULFILLED"
    assert e4.details["target_status"] == "CANCELLED"

    e5 = ReservationExpiredError("res-002")
    assert e5.error_code == "RESERVATION_EXPIRED"
    assert e5.details["current_status"] == "EXPIRED"

    e6 = IdempotencyConflictError("key-dup")
    assert e6.error_code == "IDEMPOTENCY_CONFLICT"
    assert e6.details["idempotency_key"] == "key-dup"

def test_idempotency_key_normalization_and_length_guard() -> None:
    """P1.1: Chặn key rỗng sau trim và key dài quá 128 ký tự."""
    svc = ReservationService(db=cast(Session, None))

    with pytest.raises(ValueError, match="128"):
        svc.reserve_stock("PHY-LAB-01", 1, idempotency_key="k" * 129)

    with pytest.raises(ValueError, match="quantity"):
        svc.reserve_stock("PHY-LAB-01", True, idempotency_key="key-bool")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="ttl_minutes"):
        svc.reserve_stock("PHY-LAB-01", 1, idempotency_key="key-ttl", ttl_minutes=0)


def test_inventory_search_validation_and_like_escaping() -> None:
    """P2.1 & P2.2: Chặn limit không hợp lệ và escape wildcard SQL LIKE."""
    from src.inventory.service import InventoryService, _escape_like_literal

    assert _escape_like_literal("100%_test\\x") == "100\\%\\_test\\\\x"

    inv_svc = InventoryService(db=cast(Session, None))
    for bad_limit in (0, -5, 101, True, "10"):
        with pytest.raises(ValueError, match="limit"):
            inv_svc.search_products("abc", limit=bad_limit)  # type: ignore[arg-type]