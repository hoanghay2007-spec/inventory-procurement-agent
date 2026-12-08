"""Kiểm thử Concurrency Control, Idempotency đồng thời, Lost Reply và Startup Sweep (TV4)."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from tests.integration._tv4_test_utils import isolated_test_sku
import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from src.inventory.database import get_db_session
from src.reservation.exceptions import InsufficientStockError
from src.reservation.schemas import ReservationStatus
from src.reservation.service import ReservationService

load_dotenv()
pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="Bỏ qua DB concurrency tests khi môi trường CI chưa cấu hình DATABASE_URL",
)


def _reset_sku_clean(product_id: str, on_hand: int, reserved: int = 0) -> None:
    """Đưa tồn kho của 1 SKU về trạng thái sạch và xóa reservation test cũ của SKU đó."""
    with get_db_session() as db:
        db.execute(
            text("DELETE FROM reservations WHERE product_id = :pid"),
            {"pid": product_id},
        )
        db.execute(
            text("UPDATE inventory SET on_hand = :oh, reserved = :res WHERE product_id = :pid"),
            {"oh": on_hand, "res": reserved, "pid": product_id},
        )
        db.commit()


def test_concurrent_reservations_no_overbooking() -> None:
    """20 luồng đồng thời đặt giữ 3 sản phẩm/luồng trên tồn kho chỉ có 25 sản phẩm."""
    sku = "NB-200-A4"
    _reset_sku_clean(sku, on_hand=25, reserved=0)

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
            text("SELECT COUNT(*) FROM reservations WHERE product_id = :pid AND status = 'HELD'"),
            {"pid": sku},
        ).scalar_one()

    assert inv["on_hand"] == 25
    assert inv["reserved"] == 24
    assert 0 <= inv["reserved"] <= inv["on_hand"]
    assert held_count == 8


def test_concurrent_same_idempotency_key_at_most_one_side_effect() -> None:
    """10 luồng bắn đồng thời CÙNG 1 Idempotency-Key và cùng payload."""
    sku = "CALC-580VNX"
    _reset_sku_clean(sku, on_hand=50, reserved=0)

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


def test_lost_reply_retry_fulfill_and_cancel() -> None:
    """Mô phỏng Lost Reply + Retry cho FULFILL và CANCEL."""
    sku = "CALC-580VNX"
    _reset_sku_clean(sku, on_hand=30, reserved=0)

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


def test_startup_sweep_expires_overdue_reservations_after_restart() -> None:
    """Mô phỏng restart service: quét các reservation quá hạn và giải phóng reserved."""
    sku = "NB-200-A4"
    _reset_sku_clean(sku, on_hand=50, reserved=0)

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

def test_concurrent_fulfill_and_cancel_same_reservation() -> None:
    """P1.6 #6: Fulfill và Cancel đồng thời trên cùng 1 reservation -> đúng 1 thao tác thắng."""
    from src.reservation.exceptions import InvalidReservationStateError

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

        # 2 bản ghi hết hạn chỉ được giải phóng đúng 2 lần tổng cộng (không double-release)
        assert total_expired == 2
        succeeded = res_outcomes.count("SUCCESS")

        with get_db_session() as db:
            inv = db.execute(
                text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                {"pid": sku},
            ).mappings().one()

        assert inv["on_hand"] == 20
        assert inv["reserved"] == succeeded * 5
        assert 0 <= inv["reserved"] <= inv["on_hand"]