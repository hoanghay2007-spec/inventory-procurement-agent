"""Kiểm thử Reservation State Machine, Idempotency và Expiration (TV4)."""

import os
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.inventory.database import get_db_session
from src.inventory.service import InventoryDataIntegrityError, InventoryService
from src.reservation.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidReservationStateError,
    ReservationExpiredError,
)
from src.reservation.schemas import ReservationStatus
from src.reservation.service import ReservationService
from tests.integration._tv4_test_utils import isolated_test_sku

load_dotenv()
pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="Bỏ qua DB integration tests khi môi trường CI chưa cấu hình DATABASE_URL",
)


def test_reserve_and_fulfill_flow() -> None:
    """HELD -> FULFILLED: tăng reserved rồi trừ cả on_hand và reserved."""
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            held = svc.reserve_stock(sku, 10, idempotency_key=f"res-{uuid4().hex}")
            assert held.status == ReservationStatus.HELD
            assert held.inventory_snapshot.on_hand == 40
            assert held.inventory_snapshot.reserved == 10
            assert held.inventory_snapshot.available == 30

            fulfilled = svc.fulfill_reservation(
                held.reservation_id, idempotency_key=f"ful-{uuid4().hex}"
            )
            assert fulfilled.status == ReservationStatus.FULFILLED
            assert fulfilled.inventory_snapshot.on_hand == 30
            assert fulfilled.inventory_snapshot.reserved == 0
            assert fulfilled.inventory_snapshot.available == 30


def test_reserve_and_cancel_flow() -> None:
    """HELD -> CANCELLED: giải phóng reserved, giữ nguyên on_hand."""
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            held = svc.reserve_stock(sku, 15, idempotency_key=f"res-{uuid4().hex}")
            cancelled = svc.cancel_reservation(
                held.reservation_id, idempotency_key=f"can-{uuid4().hex}"
            )

            assert cancelled.status == ReservationStatus.CANCELLED
            assert cancelled.inventory_snapshot.on_hand == 40
            assert cancelled.inventory_snapshot.reserved == 0
            assert cancelled.inventory_snapshot.available == 40


def test_no_partial_reservation() -> None:
    """Thiếu hàng phải báo INSUFFICIENT_STOCK và không trừ một phần."""
    with isolated_test_sku(on_hand=40, reserved=35) as sku:  # available = 5
        with get_db_session() as db:
            svc = ReservationService(db)
            with pytest.raises(InsufficientStockError):
                svc.reserve_stock(sku, 10, idempotency_key=f"res-{uuid4().hex}")


def test_idempotency_replay_and_conflict() -> None:
    """Cùng key + cùng payload/TTL -> replay; khác quantity hoặc khác ttl_minutes -> CONFLICT."""
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        key = f"idem-{uuid4().hex}"

        with get_db_session() as db:
            svc = ReservationService(db)
            first = svc.reserve_stock(sku, 10, idempotency_key=key, ttl_minutes=15)
            replay = svc.reserve_stock(sku, 10, idempotency_key=key, ttl_minutes=15)
            replay_default = svc.reserve_stock(sku, 10, idempotency_key=key)

            assert replay.reservation_id == first.reservation_id
            assert replay_default.reservation_id == first.reservation_id
            assert replay.inventory_snapshot.reserved == 10  # Không bị cộng thành 20

            with pytest.raises(IdempotencyConflictError):
                svc.reserve_stock(sku, 12, idempotency_key=key, ttl_minutes=15)

            with pytest.raises(IdempotencyConflictError):
                svc.reserve_stock(sku, 10, idempotency_key=key, ttl_minutes=30)


def test_cannot_double_fulfill_with_different_key() -> None:
    """Không được fulfill 2 lần dù dùng Idempotency-Key mới."""
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            held = svc.reserve_stock(sku, 5, idempotency_key=f"res-{uuid4().hex}")
            svc.fulfill_reservation(held.reservation_id, idempotency_key=f"ful1-{uuid4().hex}")

            with pytest.raises(InvalidReservationStateError):
                svc.fulfill_reservation(
                    held.reservation_id, idempotency_key=f"ful2-{uuid4().hex}"
                )


def test_lazy_expiration_and_startup_sweep() -> None:
    """Reservation quá hạn phải tự chuyển sang EXPIRED, giải phóng reserved và chặn fulfill."""
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            held = svc.reserve_stock(
                sku, 8, idempotency_key=f"exp-{uuid4().hex}", ttl_minutes=15
            )
            # Giả lập quá hạn trong DB (vì service chặn ttl_minutes <= 0)
            db.execute(
                text(
                    "UPDATE reservations SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 MINUTE "
                    "WHERE reservation_id = :res_id"
                ),
                {"res_id": held.reservation_id},
            )
            db.commit()

            with pytest.raises(ReservationExpiredError):
                svc.fulfill_reservation(
                    held.reservation_id, idempotency_key=f"ful-exp-{uuid4().hex}"
                )

            checked = svc.get_reservation(held.reservation_id)
            assert checked.status == ReservationStatus.EXPIRED
            assert checked.inventory_snapshot.reserved == 0


def test_reserve_stock_rollback_on_mid_transaction_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Giả lập lỗi xảy ra giữa transaction reserve_stock (sau khi UPDATE inventory và
    INSERT reservations nhưng trước khi COMMIT).
    Kỳ vọng: MySQL ROLLBACK toàn bộ -> inventory.reserved, reservations và processed_requests giữ nguyên.
    """
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        idem_key = f"rb-res-{uuid4().hex}"

        with get_db_session() as db:
            before_res_count = db.execute(
                text("SELECT COUNT(*) FROM reservations WHERE product_id = :pid"),
                {"pid": sku},
            ).scalar_one()

            svc = ReservationService(db)

            def _fail_mid_tx(*args: object, **kwargs: object) -> None:
                raise RuntimeError("Simulated failure before COMMIT")

            monkeypatch.setattr(svc, "_save_idempotency", _fail_mid_tx)

            with pytest.raises(RuntimeError, match="Simulated failure before COMMIT"):
                svc.reserve_stock(sku, 10, idempotency_key=idem_key)

        # Mở session mới để xác minh dữ liệu thực tế trong MySQL không bị thay đổi
        with get_db_session() as verify_db:
            inv = verify_db.execute(
                text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                {"pid": sku},
            ).mappings().one()
            after_res_count = verify_db.execute(
                text("SELECT COUNT(*) FROM reservations WHERE product_id = :pid"),
                {"pid": sku},
            ).scalar_one()
            idem_exists = verify_db.execute(
                text("SELECT COUNT(*) FROM processed_requests WHERE idempotency_key = :key"),
                {"key": idem_key},
            ).scalar_one()

        assert inv["on_hand"] == 40
        assert inv["reserved"] == 0
        assert after_res_count == before_res_count
        assert idem_exists == 0


def test_fulfill_reservation_rollback_on_mid_transaction_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Giả lập lỗi xảy ra giữa transaction fulfill_reservation.
    Kỳ vọng: Reservation vẫn giữ nguyên trạng thái HELD, on_hand và reserved không bị trừ.
    """
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            held = svc.reserve_stock(sku, 10, idempotency_key=f"rb-setup-{uuid4().hex}")

        ful_key = f"rb-ful-{uuid4().hex}"
        with get_db_session() as db:
            svc = ReservationService(db)

            def _fail_mid_tx(*args: object, **kwargs: object) -> None:
                raise RuntimeError("Simulated failure during fulfill")

            monkeypatch.setattr(svc, "_save_idempotency", _fail_mid_tx)

            with pytest.raises(RuntimeError, match="Simulated failure during fulfill"):
                svc.fulfill_reservation(held.reservation_id, idempotency_key=ful_key)

        with get_db_session() as verify_db:
            checked = ReservationService(verify_db).get_reservation(held.reservation_id)
            idem_exists = verify_db.execute(
                text("SELECT COUNT(*) FROM processed_requests WHERE idempotency_key = :key"),
                {"key": ful_key},
            ).scalar_one()

        assert checked.status == ReservationStatus.HELD
        assert checked.inventory_snapshot.on_hand == 40
        assert checked.inventory_snapshot.reserved == 10
        assert idem_exists == 0


def test_missing_inventory_record_raises_data_integrity_error() -> None:
    """P0.4: Product tồn tại nhưng thiếu dòng inventory không được báo ProductNotFoundError."""
    with isolated_test_sku(with_inventory=False) as sku:
        with get_db_session() as db:
            inv_svc = InventoryService(db)
            with pytest.raises(InventoryDataIntegrityError):
                inv_svc.check_availability(sku, 5)

            res_svc = ReservationService(db)
            with pytest.raises(InventoryDataIntegrityError):
                res_svc.reserve_stock(sku, 5, idempotency_key=f"no-inv-{uuid4().hex}")


def test_fulfill_rollback_when_inventory_update_rowcount_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P1.6 #1: UPDATE inventory có rowcount = 0 khi fulfill phải rollback cả status HELD."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with get_db_session() as db:
            held = ReservationService(db).reserve_stock(
                sku, 5, idempotency_key=f"f0-setup-{uuid4().hex}"
            )

        with get_db_session() as db:
            real_execute = db.execute

            class _ZeroResult:
                rowcount = 0

            def _fake_execute(stmt, *args, **kwargs):
                if "UPDATE inventory" in str(stmt):
                    return _ZeroResult()
                return real_execute(stmt, *args, **kwargs)

            monkeypatch.setattr(db, "execute", _fake_execute)
            with pytest.raises(RuntimeError, match="Inventory invariant violation"):
                ReservationService(db).fulfill_reservation(
                    held.reservation_id, idempotency_key=f"f0-ful-{uuid4().hex}"
                )

        with get_db_session() as verify_db:
            checked = ReservationService(verify_db).get_reservation(held.reservation_id)
            assert checked.status == ReservationStatus.HELD
            assert checked.inventory_snapshot.on_hand == 20
            assert checked.inventory_snapshot.reserved == 5


def test_cancel_rollback_when_inventory_update_rowcount_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P1.6 #2: UPDATE inventory có rowcount = 0 khi cancel phải rollback cả status HELD."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with get_db_session() as db:
            held = ReservationService(db).reserve_stock(
                sku, 5, idempotency_key=f"c0-setup-{uuid4().hex}"
            )

        with get_db_session() as db:
            real_execute = db.execute

            class _ZeroResult:
                rowcount = 0

            def _fake_execute(stmt, *args, **kwargs):
                if "UPDATE inventory" in str(stmt):
                    return _ZeroResult()
                return real_execute(stmt, *args, **kwargs)

            monkeypatch.setattr(db, "execute", _fake_execute)
            with pytest.raises(RuntimeError, match="Inventory invariant violation"):
                ReservationService(db).cancel_reservation(
                    held.reservation_id, idempotency_key=f"c0-can-{uuid4().hex}"
                )

        with get_db_session() as verify_db:
            checked = ReservationService(verify_db).get_reservation(held.reservation_id)
            assert checked.status == ReservationStatus.HELD
            assert checked.inventory_snapshot.on_hand == 20
            assert checked.inventory_snapshot.reserved == 5


def test_expiration_release_failure_rolls_back_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P1.6 #3: Giải phóng inventory thất bại khi expire không được commit trạng thái EXPIRED."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with get_db_session() as db:
            held = ReservationService(db).reserve_stock(
                sku, 6, idempotency_key=f"ex0-setup-{uuid4().hex}"
            )
            db.execute(
                text(
                    "UPDATE reservations SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 MINUTE "
                    "WHERE reservation_id = :res_id"
                ),
                {"res_id": held.reservation_id},
            )
            db.commit()

        with get_db_session() as db:
            real_execute = db.execute

            class _ZeroResult:
                rowcount = 0

            def _fake_execute(stmt, *args, **kwargs):
                if "UPDATE inventory" in str(stmt):
                    return _ZeroResult()
                return real_execute(stmt, *args, **kwargs)

            monkeypatch.setattr(db, "execute", _fake_execute)
            with pytest.raises(RuntimeError, match="Inventory invariant violation"):
                ReservationService(db).fulfill_reservation(
                    held.reservation_id, idempotency_key=f"ex0-ful-{uuid4().hex}"
                )

        with get_db_session() as verify_db:
            row = (
                verify_db.execute(
                    text("SELECT status FROM reservations WHERE reservation_id = :res_id"),
                    {"res_id": held.reservation_id},
                )
                .mappings()
                .one()
            )
            assert row["status"] == "HELD"


def test_non_idempotency_integrity_error_is_reraised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P0.3 & P1.6 #5: IntegrityError không phải duplicate idempotency_key phải được raise lại."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)

            def _raise_fk_error(*args, **kwargs):
                raise IntegrityError(
                    "INSERT",
                    {},
                    Exception(
                        1452,
                        "Cannot add or update a child row: a foreign key constraint fails",
                    ),
                )

            monkeypatch.setattr(svc, "_save_idempotency", _raise_fk_error)

            with pytest.raises(IntegrityError):
                svc.reserve_stock(sku, 5, idempotency_key=f"fk-err-{uuid4().hex}")


def test_reserve_stock_abnormal_rowcount_rolls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P1.2: UPDATE inventory tác động > 1 dòng phải raise InventoryDataIntegrityError và không tạo reservation."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with get_db_session() as db:
            real_execute = db.execute

            class _MultiRowResult:
                rowcount = 2

            def _fake_execute(stmt, *args, **kwargs):
                if "UPDATE inventory" in str(stmt):
                    return _MultiRowResult()
                return real_execute(stmt, *args, **kwargs)

            monkeypatch.setattr(db, "execute", _fake_execute)
            with pytest.raises(InventoryDataIntegrityError):
                ReservationService(db).reserve_stock(
                    sku, 5, idempotency_key=f"multi-rc-{uuid4().hex}"
                )

        with get_db_session() as verify_db:
            res_count = verify_db.execute(
                text("SELECT COUNT(*) FROM reservations WHERE product_id = :pid"),
                {"pid": sku},
            ).scalar_one()
            assert res_count == 0


def test_get_reservation_lazy_expiration_semantics_and_rollback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P1.5: GET chưa hết hạn không đổi DB; GET quá hạn release đúng 1 lần; lỗi release phải rollback."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            held = svc.reserve_stock(sku, 6, idempotency_key=f"get-sem-{uuid4().hex}")

            # 1. GET khi chưa hết hạn không thay đổi dữ liệu
            active = svc.get_reservation(held.reservation_id)
            assert active.status == ReservationStatus.HELD
            assert active.inventory_snapshot.reserved == 6

            # Đẩy quá hạn
            db.execute(
                text(
                    "UPDATE reservations SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 MINUTE "
                    "WHERE reservation_id = :res_id"
                ),
                {"res_id": held.reservation_id},
            )
            db.commit()

        # 2. Giả lập lỗi release inventory khi GET -> rollback giữ nguyên HELD
        with get_db_session() as db_fail:
            real_execute = db_fail.execute

            class _ZeroResult:
                rowcount = 0

            def _fake_execute(stmt, *args, **kwargs):
                if "UPDATE inventory" in str(stmt):
                    return _ZeroResult()
                return real_execute(stmt, *args, **kwargs)

            monkeypatch.setattr(db_fail, "execute", _fake_execute)
            with pytest.raises(RuntimeError, match="Inventory invariant violation"):
                ReservationService(db_fail).get_reservation(held.reservation_id)

        with get_db_session() as db_check:
            raw_status = db_check.execute(
                text("SELECT status FROM reservations WHERE reservation_id = :res_id"),
                {"res_id": held.reservation_id},
            ).scalar_one()
            assert raw_status == "HELD"

            # 3. GET bình thường -> chuyển EXPIRED và release đúng 1 lần (gọi lại lần 2 không trừ nữa)
            expired_1 = ReservationService(db_check).get_reservation(held.reservation_id)
            expired_2 = ReservationService(db_check).get_reservation(held.reservation_id)
            assert expired_1.status == ReservationStatus.EXPIRED
            assert expired_1.inventory_snapshot.reserved == 0
            assert expired_2.status == ReservationStatus.EXPIRED
            assert expired_2.inventory_snapshot.reserved == 0