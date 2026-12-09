"""Kiểm thử Concurrency Control, Idempotency đồng thời, Lost Reply và Startup Sweep (TV4)."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from src.inventory.database import get_db_session
from src.reservation.exceptions import InsufficientStockError, InvalidReservationStateError
from src.reservation.schemas import ReservationStatus
from src.reservation.service import ReservationService
from tests.integration._tv4_test_utils import isolated_test_sku

load_dotenv()
pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="Bỏ qua DB concurrency tests khi môi trường CI chưa cấu hình DATABASE_URL",
)


def _assert_inventory_invariants(product_id: str) -> None:
    """P2.4: Đọc trực tiếp từ MySQL để xác nhận toàn bộ bất biến Inventory và Reservation."""
    with get_db_session() as db:
        inv = db.execute(
            text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
            {"pid": product_id},
        ).mappings().one()
        held_sum = db.execute(
            text(
                "SELECT COALESCE(SUM(quantity), 0) FROM reservations "
                "WHERE product_id = :pid AND status = 'HELD'"
            ),
            {"pid": product_id},
        ).scalar_one()

    on_hand = int(inv["on_hand"])
    reserved = int(inv["reserved"])
    assert on_hand >= 0
    assert reserved >= 0
    assert reserved <= on_hand
    assert reserved == int(held_sum)


def test_concurrent_reservations_no_overbooking() -> None:
    """20 luồng đồng thời đặt giữ 3 sản phẩm/luồng trên tồn kho chỉ có 25 sản phẩm."""
    with isolated_test_sku(on_hand=25, reserved=0) as sku:
        total_threads = 20
        qty_per_request = 3
        barrier = Barrier(total_threads)

        def worker(idx: int) -> str:
            barrier.wait()
            with get_db_session() as db:
                svc = ReservationService(db)
                try:
                    svc.reserve_stock(
                        product_id=sku,
                        quantity=qty_per_request,
                        idempotency_key=f"conc-{idx}-{uuid4().hex}",
                    )
                    return "SUCCESS"
                except InsufficientStockError:
                    return "INSUFFICIENT_STOCK"

        with ThreadPoolExecutor(max_workers=total_threads) as executor:
            outcomes = list(executor.map(worker, range(total_threads)))

        assert outcomes.count("SUCCESS") == 8
        assert outcomes.count("INSUFFICIENT_STOCK") == 12

        with get_db_session() as db:
            inv = db.execute(
                text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                {"pid": sku},
            ).mappings().one()
            held_count = db.execute(
                text(
                    "SELECT COUNT(*) FROM reservations WHERE product_id = :pid AND status = 'HELD'"
                ),
                {"pid": sku},
            ).scalar_one()

        assert inv["on_hand"] == 25
        assert inv["reserved"] == 24
        assert held_count == 8
        _assert_inventory_invariants(sku)


def test_concurrent_same_idempotency_key_at_most_one_side_effect() -> None:
    """10 luồng bắn đồng thời CÙNG 1 Idempotency-Key và cùng payload."""
    with isolated_test_sku(on_hand=50, reserved=0) as sku:
        total_threads = 10
        shared_key = f"same-key-{uuid4().hex}"
        barrier = Barrier(total_threads)

        def worker(_: int) -> str:
            barrier.wait()
            with get_db_session() as db:
                svc = ReservationService(db)
                res = svc.reserve_stock(
                    product_id=sku,
                    quantity=5,
                    idempotency_key=shared_key,
                )
                return res.reservation_id

        with ThreadPoolExecutor(max_workers=total_threads) as executor:
            reservation_ids = list(executor.map(worker, range(total_threads)))

        assert len(set(reservation_ids)) == 1

        with get_db_session() as db:
            inv = db.execute(
                text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                {"pid": sku},
            ).mappings().one()
            res_count = db.execute(
                text("SELECT COUNT(*) FROM reservations WHERE product_id = :pid"),
                {"pid": sku},
            ).scalar_one()

        assert inv["reserved"] == 5
        assert res_count == 1
        _assert_inventory_invariants(sku)


def test_lost_reply_retry_fulfill_and_cancel() -> None:
    """Mô phỏng Lost Reply + Retry cho FULFILL và CANCEL."""
    with isolated_test_sku(on_hand=30, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)

            r1 = svc.reserve_stock(sku, 10, idempotency_key=f"lr-res1-{uuid4().hex}")
            ful_key = f"lr-ful-{uuid4().hex}"
            f1 = svc.fulfill_reservation(r1.reservation_id, idempotency_key=ful_key)
            f2 = svc.fulfill_reservation(r1.reservation_id, idempotency_key=ful_key)

            assert f1.status == ReservationStatus.FULFILLED
            assert f2.reservation_id == f1.reservation_id
            assert f2.inventory_snapshot.on_hand == 20
            assert f2.inventory_snapshot.reserved == 0

            r2 = svc.reserve_stock(sku, 6, idempotency_key=f"lr-res2-{uuid4().hex}")
            can_key = f"lr-can-{uuid4().hex}"
            c1 = svc.cancel_reservation(r2.reservation_id, idempotency_key=can_key)
            c2 = svc.cancel_reservation(r2.reservation_id, idempotency_key=can_key)

            assert c1.status == ReservationStatus.CANCELLED
            assert c2.reservation_id == c1.reservation_id
            assert c2.inventory_snapshot.on_hand == 20
            assert c2.inventory_snapshot.reserved == 0

        _assert_inventory_invariants(sku)


def test_startup_sweep_expires_overdue_reservations_after_restart() -> None:
    """Mô phỏng restart service: quét các reservation quá hạn và giải phóng reserved."""
    with isolated_test_sku(on_hand=50, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            r1 = svc.reserve_stock(sku, 7, idempotency_key=f"sw1-{uuid4().hex}", ttl_minutes=15)
            r2 = svc.reserve_stock(sku, 8, idempotency_key=f"sw2-{uuid4().hex}", ttl_minutes=15)
            active = svc.reserve_stock(sku, 5, idempotency_key=f"sw3-{uuid4().hex}", ttl_minutes=15)

            db.execute(
                text(
                    "UPDATE reservations SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 MINUTE "
                    "WHERE reservation_id IN (:id1, :id2)"
                ),
                {"id1": r1.reservation_id, "id2": r2.reservation_id},
            )
            db.commit()

        with get_db_session() as db_after_restart:
            svc_after_restart = ReservationService(db_after_restart)
            expired_count = svc_after_restart.expire_overdue_reservations()
            assert expired_count >= 2

            inv = db_after_restart.execute(
                text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                {"pid": sku},
            ).mappings().one()
            active_check = svc_after_restart.get_reservation(active.reservation_id)

        assert inv["on_hand"] == 50
        assert inv["reserved"] == 5
        assert active_check.status == ReservationStatus.HELD
        _assert_inventory_invariants(sku)


def test_concurrent_fulfill_and_cancel_same_reservation() -> None:
    """P1.6 #6: Fulfill và Cancel đồng thời trên cùng 1 reservation -> đúng 1 thao tác thắng."""
    with isolated_test_sku(on_hand=30, reserved=0) as sku:
        with get_db_session() as db:
            held = ReservationService(db).reserve_stock(
                sku, 10, idempotency_key=f"fc-setup-{uuid4().hex}"
            )

        barrier = Barrier(2)

        def _do_fulfill() -> str:
            barrier.wait()
            with get_db_session() as db:
                try:
                    ReservationService(db).fulfill_reservation(
                        held.reservation_id, idempotency_key=f"fc-ful-{uuid4().hex}"
                    )
                    return "FULFILLED"
                except InvalidReservationStateError:
                    return "CONFLICT"

        def _do_cancel() -> str:
            barrier.wait()
            with get_db_session() as db:
                try:
                    ReservationService(db).cancel_reservation(
                        held.reservation_id, idempotency_key=f"fc-can-{uuid4().hex}"
                    )
                    return "CANCELLED"
                except InvalidReservationStateError:
                    return "CONFLICT"

        with ThreadPoolExecutor(max_workers=2) as executor:
            f_ful = executor.submit(_do_fulfill)
            f_can = executor.submit(_do_cancel)
            outcomes = [f_ful.result(), f_can.result()]

        assert outcomes.count("CONFLICT") == 1
        winner = "FULFILLED" if "FULFILLED" in outcomes else "CANCELLED"

        with get_db_session() as db:
            inv = db.execute(
                text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                {"pid": sku},
            ).mappings().one()
            checked = ReservationService(db).get_reservation(held.reservation_id)

        assert inv["reserved"] == 0
        if winner == "FULFILLED":
            assert checked.status == ReservationStatus.FULFILLED
            assert inv["on_hand"] == 20
        else:
            assert checked.status == ReservationStatus.CANCELLED
            assert inv["on_hand"] == 30
        _assert_inventory_invariants(sku)


def test_concurrent_reserve_and_expiration_sweep_no_double_release() -> None:
    """P1.6 #7: Reserve mới và Expiration Sweep chạy đồng thời trên cùng SKU."""
    with isolated_test_sku(on_hand=20, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            r1 = svc.reserve_stock(sku, 10, idempotency_key=f"re-exp1-{uuid4().hex}")
            r2 = svc.reserve_stock(sku, 10, idempotency_key=f"re-exp2-{uuid4().hex}")
            db.execute(
                text(
                    "UPDATE reservations SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 MINUTE "
                    "WHERE reservation_id IN (:id1, :id2)"
                ),
                {"id1": r1.reservation_id, "id2": r2.reservation_id},
            )
            db.commit()

        barrier = Barrier(4)

        def _run_sweep() -> int:
            barrier.wait()
            with get_db_session() as db:
                return ReservationService(db).expire_overdue_reservations(batch_size=10)

        def _run_reserve(idx: int) -> str:
            barrier.wait()
            with get_db_session() as db:
                try:
                    ReservationService(db).reserve_stock(
                        sku, 5, idempotency_key=f"re-new-{idx}-{uuid4().hex}"
                    )
                    return "SUCCESS"
                except InsufficientStockError:
                    return "INSUFFICIENT"

        with ThreadPoolExecutor(max_workers=4) as executor:
            f_s1 = executor.submit(_run_sweep)
            f_s2 = executor.submit(_run_sweep)
            f_r1 = executor.submit(_run_reserve, 1)
            f_r2 = executor.submit(_run_reserve, 2)
            total_expired = f_s1.result() + f_s2.result()
            res_outcomes = [f_r1.result(), f_r2.result()]

        assert total_expired == 2
        succeeded = res_outcomes.count("SUCCESS")

        with get_db_session() as db:
            inv = db.execute(
                text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                {"pid": sku},
            ).mappings().one()

        assert inv["on_hand"] == 20
        assert inv["reserved"] == succeeded * 5
        _assert_inventory_invariants(sku)


def test_concurrent_reserve_multiple_products_independently() -> None:
    """P2.3: Reserve đồng thời trên nhiều SKU khác nhau không xung đột và giữ đúng invariants."""
    with isolated_test_sku(on_hand=15, reserved=0) as sku_a, isolated_test_sku(
        on_hand=15, reserved=0
    ) as sku_b:
        barrier = Barrier(10)

        def _worker(idx: int) -> str:
            target_sku = sku_a if idx % 2 == 0 else sku_b
            barrier.wait()
            with get_db_session() as db:
                try:
                    ReservationService(db).reserve_stock(
                        target_sku, 4, idempotency_key=f"multi-sku-{idx}-{uuid4().hex}"
                    )
                    return f"{target_sku}:OK"
                except InsufficientStockError:
                    return f"{target_sku}:FULL"

        with ThreadPoolExecutor(max_workers=10) as executor:
            outcomes = list(executor.map(_worker, range(10)))

        assert outcomes.count(f"{sku_a}:OK") == 3
        assert outcomes.count(f"{sku_b}:OK") == 3
        _assert_inventory_invariants(sku_a)
        _assert_inventory_invariants(sku_b)


def test_concurrent_sweep_batch_progress_no_infinite_loop() -> None:
    """P1.4: Hai sweep chạy đồng thời với batch nhỏ phải hoàn tất hữu hạn, không double-release."""
    with isolated_test_sku(on_hand=50, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            ids = [
                svc.reserve_stock(sku, 2, idempotency_key=f"swb-{i}-{uuid4().hex}").reservation_id
                for i in range(6)
            ]
            for rid in ids:
                db.execute(
                    text(
                        "UPDATE reservations SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 MINUTE "
                        "WHERE reservation_id = :res_id"
                    ),
                    {"res_id": rid},
                )
            db.commit()

        barrier = Barrier(2)

        def _sweep() -> int:
            barrier.wait()
            with get_db_session() as db:
                return ReservationService(db).expire_overdue_reservations(
                    batch_size=2, max_batches=10
                )

        with ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(_sweep)
            f2 = executor.submit(_sweep)
            total_expired = f1.result() + f2.result()

        assert total_expired == 6
        _assert_inventory_invariants(sku)

def test_expiration_sweep_snapshot_survives_concurrent_status_changes() -> None:
    """A candidate that changes state after snapshot must not hide later expired rows."""
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        with get_db_session() as db:
            svc = ReservationService(db)
            reservations = [
                svc.reserve_stock(
                    sku, 2, idempotency_key=f"snap-{i}-{uuid4().hex}"
                )
                for i in range(4)
            ]
            for item in reservations:
                db.execute(
                    text(
                        "UPDATE reservations SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 MINUTE "
                        "WHERE reservation_id = :rid"
                    ),
                    {"rid": item.reservation_id},
                )
            db.commit()

        # Simulate a concurrent terminal transition before the sweep:
        # the completed row must not affect processing of the remaining IDs.
        with get_db_session() as db:
            first = reservations[0]
            db.execute(
                text(
                    "UPDATE reservations SET status = 'CANCELLED' "
                    "WHERE reservation_id = :rid"
                ),
                {"rid": first.reservation_id},
            )
            db.execute(
                text(
                    "UPDATE inventory SET reserved = reserved - 2 "
                    "WHERE product_id = :pid"
                ),
                {"pid": sku},
            )
            db.commit()

        with get_db_session() as db:
            expired = ReservationService(db).expire_overdue_reservations(
                batch_size=1, max_batches=10
            )
            assert expired == 3

        with get_db_session() as db:
            statuses = db.execute(
                text(
                    "SELECT status FROM reservations WHERE product_id = :pid"
                ),
                {"pid": sku},
            ).scalars().all()
        assert statuses.count("CANCELLED") == 1
        assert statuses.count("EXPIRED") == 3
        _assert_inventory_invariants(sku)
