"""Unit tests độc lập (không cần MySQL) cho Inventory & Reservation (TV4)."""

from datetime import datetime, timezone
from typing import cast

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from src.inventory.schemas import AvailabilityResult
from src.inventory.service import (
    InventoryDataIntegrityError,
    InventoryService,
    _escape_like_literal,
)
from src.reservation import service as res_service_mod
from src.reservation.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidReservationStateError,
    ProductNotFoundError,
    ReservationExpiredError,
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
    _is_idempotency_duplicate_error,
    _is_mysql_deadlock,
    get_default_reservation_ttl_minutes,
)


def test_compute_request_hash_is_deterministic_and_key_order_independent() -> None:
    h1 = _compute_request_hash("reserve_stock", {"product_id": "PHY-LAB-01", "quantity": 5})
    h2 = _compute_request_hash("reserve_stock", {"quantity": 5, "product_id": "PHY-LAB-01"})
    h3 = _compute_request_hash("reserve_stock", {"product_id": "PHY-LAB-01", "quantity": 6})
    assert h1 == h2
    assert h1 != h3
    assert len(h1) == 64


def test_format_iso_utc_outputs_z_suffix() -> None:
    dt = datetime(2026, 12, 8, 9, 30, 0)
    assert _format_iso_utc(dt) == "2026-12-08T09:30:00Z"


def test_is_mysql_deadlock_detection() -> None:
    err_1213 = OperationalError("SQL", {}, Exception(1213, "Deadlock found"))
    err_1205 = OperationalError("SQL", {}, Exception(1205, "Lock wait timeout"))
    err_2006 = OperationalError("SQL", {}, Exception(2006, "Server has gone away"))
    assert _is_mysql_deadlock(err_1213) is True
    assert _is_mysql_deadlock(err_1205) is True
    assert _is_mysql_deadlock(err_2006) is False


def test_reservation_status_enum_matches_contract() -> None:
    assert {s.value for s in ReservationStatus} == {"HELD", "FULFILLED", "CANCELLED", "EXPIRED"}


def test_availability_result_schema_validation() -> None:
    res = AvailabilityResult(
        product_id="PHY-LAB-01",
        requested_quantity=30,
        on_hand=18,
        reserved=0,
        available=18,
        shortage=12,
        procurement_required=True,
    )
    assert res.available == 18
    assert res.shortage == 12
    assert res.procurement_required is True

    with pytest.raises(ValidationError):
        AvailabilityResult(
            product_id="PHY-LAB-01",
            requested_quantity=30,
            on_hand=-1,
            reserved=0,
            available=0,
            shortage=30,
            procurement_required=True,
        )


def test_reservation_result_schema_validation() -> None:
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    res = ReservationResult(
        reservation_id="res-001",
        product=ReservationProduct(product_id="PHY-LAB-01", product_name="Tài liệu VLĐC 1"),
        quantity=5,
        status=ReservationStatus.HELD,
        timestamps=ReservationTimestamps(
            created_at=now_iso,
            expires_at=now_iso,
            updated_at=now_iso,
            status_changed_at=now_iso,
        ),
        inventory_snapshot=InventorySnapshot(on_hand=20, reserved=5, available=15),
    )
    assert res.status == ReservationStatus.HELD
    assert res.inventory_snapshot.available == 15


def test_reservation_service_input_guards_without_db() -> None:
    svc = ReservationService(db=cast(Session, None))
    with pytest.raises(ValueError):
        svc.reserve_stock("PHY-LAB-01", 0, idempotency_key="k1")
    with pytest.raises(ValueError):
        svc.reserve_stock("PHY-LAB-01", 5, idempotency_key="   ")
    with pytest.raises(ValueError):
        svc.fulfill_reservation("res-001", idempotency_key="")
    with pytest.raises(ValueError):
        svc.cancel_reservation("res-001", idempotency_key="  ")


def test_reservation_exceptions_error_codes_and_details() -> None:
    e1 = ProductNotFoundError("SKU-X")
    assert e1.error_code == "PRODUCT_NOT_FOUND"
    assert e1.details["product_id"] == "SKU-X"

    e2 = InsufficientStockError("SKU-X", requested=10, available=4)
    assert e2.error_code == "INSUFFICIENT_STOCK"
    assert e2.details["shortage"] == 6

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
    """P1.1: Chặn key rỗng sau trim, key dài quá 128 ký tự và kiểu bool/ttl <= 0."""
    svc = ReservationService(db=cast(Session, None))

    with pytest.raises(ValueError, match="128"):
        svc.reserve_stock("PHY-LAB-01", 1, idempotency_key="k" * 129)

    with pytest.raises(ValueError, match="quantity"):
        svc.reserve_stock("PHY-LAB-01", True, idempotency_key="key-bool")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="ttl_minutes"):
        svc.reserve_stock("PHY-LAB-01", 1, idempotency_key="key-ttl", ttl_minutes=0)


def test_inventory_search_validation_and_like_escaping() -> None:
    """P2.1 & P2.2: Chặn limit không hợp lệ và escape wildcard SQL LIKE."""
    assert _escape_like_literal("100%_test\\x") == "100\\%\\_test\\\\x"

    inv_svc = InventoryService(db=cast(Session, None))
    for bad_limit in (0, -5, 101, True, "10"):
        with pytest.raises(ValueError, match="limit"):
            inv_svc.search_products("abc", limit=bad_limit)  # type: ignore[arg-type]


def test_is_idempotency_duplicate_error_strict_matching() -> None:
    """P1.1: Chỉ khớp duplicate trên processed_requests; từ chối bảng khác hoặc không rõ constraint."""
    dup_idem = IntegrityError(
        "INSERT", {}, Exception(1062, "Duplicate entry 'k1' for key 'processed_requests.PRIMARY'")
    )
    dup_other_pk = IntegrityError(
        "INSERT", {}, Exception(1062, "Duplicate entry 'res-1' for key 'reservations.PRIMARY'")
    )
    dup_bare_primary = IntegrityError(
        "INSERT", {}, Exception(1062, "Duplicate entry 'x' for key 'PRIMARY'")
    )
    dup_other_unique = IntegrityError(
        "INSERT", {}, Exception(1062, "Duplicate entry 'x' for key 'products.uq_sku'")
    )
    unknown_db_err = IntegrityError("INSERT", {}, Exception(1452, "Foreign key constraint fails"))

    assert _is_idempotency_duplicate_error(dup_idem) is True
    assert _is_idempotency_duplicate_error(dup_other_pk) is False
    assert _is_idempotency_duplicate_error(dup_bare_primary) is False
    assert _is_idempotency_duplicate_error(dup_other_unique) is False
    assert _is_idempotency_duplicate_error(unknown_db_err) is False


def test_build_reservation_result_distinguishes_not_found_and_missing_relations() -> None:
    """P1.3: Phân biệt ReservationNotFoundError với thiếu Product hoặc thiếu Inventory."""
    now = datetime(2026, 12, 8, 10, 0, 0)

    class _FakeMappings:
        def __init__(self, row):
            self._row = row

        def first(self):
            return self._row

    class _FakeResult:
        def __init__(self, row):
            self._row = row

        def mappings(self):
            return _FakeMappings(self._row)

    class _FakeSession:
        def __init__(self, row):
            self._row = row

        def execute(self, *_args, **_kwargs):
            return _FakeResult(self._row)

    svc_none = ReservationService(db=cast(Session, _FakeSession(None)))
    with pytest.raises(ReservationNotFoundError):
        svc_none._build_reservation_result("res-missing")

    row_no_prod = {
        "reservation_id": "res-1",
        "product_id": "SKU-1",
        "product_name": None,
        "quantity": 5,
        "status": "HELD",
        "created_at": now,
        "expires_at": now,
        "updated_at": now,
        "status_changed_at": now,
        "on_hand": 10,
        "reserved": 5,
    }
    svc_no_prod = ReservationService(db=cast(Session, _FakeSession(row_no_prod)))
    with pytest.raises(InventoryDataIntegrityError, match="product bị thiếu"):
        svc_no_prod._build_reservation_result("res-1")

    row_no_inv = {**row_no_prod, "product_name": "Test Product", "on_hand": None, "reserved": None}
    svc_no_inv = ReservationService(db=cast(Session, _FakeSession(row_no_inv)))
    with pytest.raises(InventoryDataIntegrityError, match="thiếu bản ghi inventory"):
        svc_no_inv._build_reservation_result("res-1")

    row_ok = {**row_no_prod, "product_name": "Test Product"}
    svc_ok = ReservationService(db=cast(Session, _FakeSession(row_ok)))
    res = svc_ok._build_reservation_result("res-1")
    assert res.reservation_id == "res-1"
    assert res.inventory_snapshot.available == 5


def test_deadlock_retry_behavior_and_rollback(monkeypatch: pytest.MonkeyPatch) -> None:
    """P1.6: Kiểm tra retry 1213/1205, không retry lỗi khác, rollback trước mỗi lần thử, hết retry thì raise."""
    monkeypatch.setattr(res_service_mod.time, "sleep", lambda _s: None)

    class _TrackingSession:
        def __init__(self) -> None:
            self.rollbacks = 0

        def rollback(self) -> None:
            self.rollbacks += 1

    db1 = _TrackingSession()
    svc1 = ReservationService(db=cast(Session, db1))
    attempts1 = 0

    def _op_1213() -> str:
        nonlocal attempts1
        attempts1 += 1
        if attempts1 == 1:
            raise OperationalError("SQL", {}, Exception(1213, "Deadlock found"))
        return "OK"

    assert svc1._run_with_deadlock_retry(_op_1213) == "OK"
    assert attempts1 == 2
    assert db1.rollbacks == 1

    db2 = _TrackingSession()
    svc2 = ReservationService(db=cast(Session, db2))
    attempts2 = 0

    def _op_1205() -> str:
        nonlocal attempts2
        attempts2 += 1
        if attempts2 == 1:
            raise OperationalError("SQL", {}, Exception(1205, "Lock wait timeout exceeded"))
        return "OK_1205"

    assert svc2._run_with_deadlock_retry(_op_1205) == "OK_1205"
    assert attempts2 == 2
    assert db2.rollbacks == 1

    db3 = _TrackingSession()
    svc3 = ReservationService(db=cast(Session, db3))
    attempts3 = 0

    def _op_other() -> str:
        nonlocal attempts3
        attempts3 += 1
        raise OperationalError("SQL", {}, Exception(2006, "MySQL server has gone away"))

    with pytest.raises(OperationalError):
        svc3._run_with_deadlock_retry(_op_other)
    assert attempts3 == 1
    assert db3.rollbacks == 1

    db4 = _TrackingSession()
    svc4 = ReservationService(db=cast(Session, db4))
    attempts4 = 0

    def _op_always_deadlock() -> str:
        nonlocal attempts4
        attempts4 += 1
        raise OperationalError("SQL", {}, Exception(1213, "Deadlock found"))

    with pytest.raises(OperationalError):
        svc4._run_with_deadlock_retry(_op_always_deadlock)
    assert attempts4 == res_service_mod.MAX_DEADLOCK_RETRIES
    assert db4.rollbacks == res_service_mod.MAX_DEADLOCK_RETRIES


def test_reservation_ttl_env_configuration_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    """P1.7: Validate RESERVATION_TTL_MINUTES khi khởi tạo service."""
    monkeypatch.delenv("RESERVATION_TTL_MINUTES", raising=False)
    assert get_default_reservation_ttl_minutes() == 15

    monkeypatch.setenv("RESERVATION_TTL_MINUTES", "30")
    assert get_default_reservation_ttl_minutes() == 30

    for bad_val in ("0", "-5", "abc", "   "):
        monkeypatch.setenv("RESERVATION_TTL_MINUTES", bad_val)
        with pytest.raises(ValueError, match="RESERVATION_TTL_MINUTES"):
            ReservationService(db=cast(Session, None))