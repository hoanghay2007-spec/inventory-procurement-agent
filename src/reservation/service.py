"""Business logic cho Reservation State Machine, Concurrency & Idempotency (TV4)."""

import hashlib
import json
import os
import random
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import TypeVar
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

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

DEFAULT_RESERVATION_TTL_MINUTES = int(os.getenv("RESERVATION_TTL_MINUTES", "15"))
MAX_DEADLOCK_RETRIES = 5
MYSQL_RETRYABLE_ERRNOS = {1205, 1213}  # Lock wait timeout & Deadlock

T = TypeVar("T")


def _utc_now() -> datetime:
    """Trả về thời gian hiện tại dạng naive UTC (tương thích DATETIME(6) MySQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _format_iso_utc(dt: datetime) -> str:
    """Định dạng datetime UTC thành chuỗi ISO-8601 có hậu tố Z."""
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def _compute_request_hash(operation: str, payload: dict) -> str:
    """Tính SHA-256 ổn định của (operation, payload) để phát hiện IDEMPOTENCY_CONFLICT."""
    canonical = json.dumps(
        {"operation": operation, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_mysql_deadlock(exc: OperationalError) -> bool:
    """Kiểm tra OperationalError có phải MySQL Deadlock (1213) hoặc Lock Timeout (1205)."""
    orig = getattr(exc, "orig", None)
    args = getattr(orig, "args", ())
    return bool(args and args[0] in MYSQL_RETRYABLE_ERRNOS)


class ReservationService:
    """Quản lý vòng đời Reservation, bảo vệ bất biến tồn kho và Idempotency."""

    def __init__(
        self,
        db: Session,
        ttl_minutes: int = DEFAULT_RESERVATION_TTL_MINUTES,
    ) -> None:
        self._db = db
        self._ttl_minutes = ttl_minutes

    # ------------------------------------------------------------------
    # Helper nội bộ (chạy bên trong transaction hiện tại)
    # ------------------------------------------------------------------
    def _run_with_deadlock_retry(self, fn: Callable[[], T]) -> T:
        """Thực thi transaction với cơ chế retry cục bộ khi MySQL báo Deadlock (1213)."""
        for attempt in range(MAX_DEADLOCK_RETRIES):
            try:
                return fn()
            except OperationalError as exc:
                self._db.rollback()
                if _is_mysql_deadlock(exc) and attempt < MAX_DEADLOCK_RETRIES - 1:
                    time.sleep(random.uniform(0.01, 0.05) * (attempt + 1))
                    continue
                raise
            except Exception:
                # Một transaction có thể đã được rollback bởi tầng xử lý bên trong;
                # rollback lần nữa là an toàn và tránh Session còn transaction dang dở.
                self._db.rollback()
                raise
        raise RuntimeError("Không thể hoàn tất transaction sau số lần retry deadlock tối đa")

    def _check_idempotency(
        self, idempotency_key: str, operation: str, request_hash: str
    ) -> ReservationResult | None:
        """
        Kiểm tra bảng processed_requests (SELECT thường, KHÔNG dùng FOR UPDATE để tránh Gap Lock).
        Replay nếu khớp payload; ném IdempotencyConflictError nếu khác payload.
        """
        row = (
            self._db.execute(
                text(
                    """
                    SELECT operation, request_hash, stored_response
                    FROM processed_requests
                    WHERE idempotency_key = :key
                    """
                ),
                {"key": idempotency_key},
            )
            .mappings()
            .first()
        )
        if row is None:
            return None

        if row["operation"] != operation or row["request_hash"] != request_hash:
            raise IdempotencyConflictError(idempotency_key)

        stored = row["stored_response"]
        if isinstance(stored, str):
            stored = json.loads(stored)
        return ReservationResult(**stored)

    def _save_idempotency(
        self,
        idempotency_key: str,
        operation: str,
        request_hash: str,
        result: ReservationResult,
    ) -> None:
        """Lưu kết quả ổn định vào bảng processed_requests trong cùng transaction."""
        self._db.execute(
            text(
                """
                INSERT INTO processed_requests (
                    idempotency_key, operation, request_hash, http_status, stored_response
                )
                VALUES (:key, :op, :req_hash, 200, :resp)
                """
            ),
            {
                "key": idempotency_key,
                "op": operation,
                "req_hash": request_hash,
                "resp": result.model_dump_json(),
            },
        )

    def _build_reservation_result(self, reservation_id: str) -> ReservationResult:
        """Đọc lại bản ghi Reservation + Inventory Snapshot hiện tại."""
        row = (
            self._db.execute(
                text(
                    """
                    SELECT
                        r.reservation_id, r.product_id, p.product_name,
                        r.quantity, r.status,
                        r.created_at, r.expires_at, r.updated_at, r.status_changed_at,
                        i.on_hand, i.reserved
                    FROM reservations r
                    INNER JOIN products p ON r.product_id = p.product_id
                    INNER JOIN inventory i ON r.product_id = i.product_id
                    WHERE r.reservation_id = :res_id
                    """
                ),
                {"res_id": reservation_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise ReservationNotFoundError(reservation_id)

        on_hand = int(row["on_hand"])
        reserved = int(row["reserved"])
        return ReservationResult(
            reservation_id=str(row["reservation_id"]),
            product=ReservationProduct(
                product_id=str(row["product_id"]),
                product_name=str(row["product_name"]),
            ),
            quantity=int(row["quantity"]),
            status=ReservationStatus(row["status"]),
            timestamps=ReservationTimestamps(
                created_at=_format_iso_utc(row["created_at"]),
                expires_at=_format_iso_utc(row["expires_at"]),
                updated_at=_format_iso_utc(row["updated_at"]),
                status_changed_at=_format_iso_utc(row["status_changed_at"]),
            ),
            inventory_snapshot=InventorySnapshot(
                on_hand=on_hand,
                reserved=reserved,
                available=on_hand - reserved,
            ),
        )

    def _apply_lazy_expiration_if_needed(self, reservation_id: str, now: datetime) -> bool:
        """Nếu Reservation đang HELD và expires_at <= now -> chuyển sang EXPIRED + giải phóng reserved."""
        row = (
            self._db.execute(
                text(
                    """
                    SELECT product_id, quantity, status, expires_at
                    FROM reservations
                    WHERE reservation_id = :res_id
                    FOR UPDATE
                    """
                ),
                {"res_id": reservation_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise ReservationNotFoundError(reservation_id)

        if row["status"] == ReservationStatus.HELD.value and row["expires_at"] <= now:
            updated = self._db.execute(
                text(
                    """
                    UPDATE reservations
                    SET status = 'EXPIRED', updated_at = :now, status_changed_at = :now
                    WHERE reservation_id = :res_id AND status = 'HELD'
                    """
                ),
                {"res_id": reservation_id, "now": now},
            )
            if updated.rowcount == 1:
                released = self._db.execute(
                    text(
                        """
                        UPDATE inventory
                        SET reserved = reserved - :qty, updated_at = :now
                        WHERE product_id = :pid AND reserved >= :qty
                        """
                    ),
                    {"pid": row["product_id"], "qty": int(row["quantity"]), "now": now},
                )
                if released.rowcount != 1:
                    raise RuntimeError(
                        f"Inventory invariant violation while expiring reservation {reservation_id}"
                    )
            return True
        return False

    # ------------------------------------------------------------------
    # Public API của ReservationService
    # ------------------------------------------------------------------
    def reserve_stock(
        self,
        product_id: str,
        quantity: int,
        idempotency_key: str,
        ttl_minutes: int | None = None,
    ) -> ReservationResult:
        """Tạo Reservation ở trạng thái HELD với Conditional Atomic Update và Idempotency."""
        if quantity <= 0:
            raise ValueError("quantity phải lớn hơn 0")
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("Thiếu Idempotency-Key cho thao tác reserve_stock")

        operation = "reserve_stock"
        request_hash = _compute_request_hash(
            operation, {"product_id": product_id, "quantity": quantity}
        )
        effective_ttl = self._ttl_minutes if ttl_minutes is None else ttl_minutes
        if effective_ttl <= 0:
            raise ValueError("ttl_minutes phải là số nguyên dương")

        def _execute() -> ReservationResult:
            try:
                cached = self._check_idempotency(idempotency_key, operation, request_hash)
                if cached is not None:
                    self._db.commit()
                    return cached

                now = _utc_now()
                expires_at = now + timedelta(minutes=effective_ttl)

                # Conditional atomic update bảo vệ bất biến 0 <= reserved <= on_hand
                update_res = self._db.execute(
                    text(
                        """
                        UPDATE inventory
                        SET reserved = reserved + :qty, updated_at = :now
                        WHERE product_id = :pid AND (on_hand - reserved) >= :qty
                        """
                    ),
                    {"pid": product_id, "qty": quantity, "now": now},
                )

                if update_res.rowcount == 0:
                    self._db.rollback()
                    # Phòng trường hợp request trùng key vừa commit lấy nốt tồn kho cuối cùng
                    cached_after = self._check_idempotency(idempotency_key, operation, request_hash)
                    if cached_after is not None:
                        self._db.commit()
                        return cached_after

                    inv_row = (
                        self._db.execute(
                            text(
                                """
                                SELECT i.on_hand, i.reserved
                                FROM products p
                                INNER JOIN inventory i ON p.product_id = i.product_id
                                WHERE p.product_id = :pid AND p.is_active = TRUE
                                """
                            ),
                            {"pid": product_id},
                        )
                        .mappings()
                        .first()
                    )
                    self._db.commit()
                    if inv_row is None:
                        raise ProductNotFoundError(product_id)
                    available = int(inv_row["on_hand"]) - int(inv_row["reserved"])
                    raise InsufficientStockError(product_id, quantity, available)

                reservation_id = f"res-{uuid4().hex[:12]}"
                self._db.execute(
                    text(
                        """
                        INSERT INTO reservations (
                            reservation_id, product_id, quantity, status,
                            created_at, expires_at, updated_at, status_changed_at
                        )
                        VALUES (
                            :res_id, :pid, :qty, 'HELD',
                            :now, :expires_at, :now, :now
                        )
                        """
                    ),
                    {
                        "res_id": reservation_id,
                        "pid": product_id,
                        "qty": quantity,
                        "now": now,
                        "expires_at": expires_at,
                    },
                )

                result = self._build_reservation_result(reservation_id)
                self._save_idempotency(idempotency_key, operation, request_hash, result)
                self._db.commit()
                return result

            except IntegrityError:
                # 2 request trùng idempotency_key đến cùng lúc -> rollback và replay bản đã commit
                self._db.rollback()
                cached = self._check_idempotency(idempotency_key, operation, request_hash)
                self._db.commit()
                if cached is not None:
                    return cached
                raise
            except Exception:
                self._db.rollback()
                raise

        return self._run_with_deadlock_retry(_execute)

    def fulfill_reservation(
        self, reservation_id: str, idempotency_key: str
    ) -> ReservationResult:
        """Chuyển HELD -> FULFILLED, giảm cả reserved và on_hand trong 1 transaction."""
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("Thiếu Idempotency-Key cho thao tác fulfill_reservation")

        operation = "fulfill_reservation"
        request_hash = _compute_request_hash(operation, {"reservation_id": reservation_id})

        def _execute() -> ReservationResult:
            try:
                cached = self._check_idempotency(idempotency_key, operation, request_hash)
                if cached is not None:
                    self._db.commit()
                    return cached

                now = _utc_now()
                was_expired = self._apply_lazy_expiration_if_needed(reservation_id, now)
                if was_expired:
                    self._db.commit()
                    raise ReservationExpiredError(reservation_id)

                row = (
                    self._db.execute(
                        text(
                            """
                            SELECT product_id, quantity, status
                            FROM reservations
                            WHERE reservation_id = :res_id
                            FOR UPDATE
                            """
                        ),
                        {"res_id": reservation_id},
                    )
                    .mappings()
                    .first()
                )
                if row is None:
                    raise ReservationNotFoundError(reservation_id)

                if row["status"] == ReservationStatus.EXPIRED.value:
                    raise ReservationExpiredError(reservation_id)

                if row["status"] != ReservationStatus.HELD.value:
                    raise InvalidReservationStateError(
                        reservation_id, str(row["status"]), ReservationStatus.FULFILLED.value
                    )

                qty = int(row["quantity"])
                self._db.execute(
                    text(
                        """
                        UPDATE reservations
                        SET status = 'FULFILLED', updated_at = :now, status_changed_at = :now
                        WHERE reservation_id = :res_id AND status = 'HELD'
                        """
                    ),
                    {"res_id": reservation_id, "now": now},
                )
                self._db.execute(
                    text(
                        """
                        UPDATE inventory
                        SET reserved = reserved - :qty, on_hand = on_hand - :qty, updated_at = :now
                        WHERE product_id = :pid AND reserved >= :qty AND on_hand >= :qty
                        """
                    ),
                    {"pid": row["product_id"], "qty": qty, "now": now},
                )

                result = self._build_reservation_result(reservation_id)
                self._save_idempotency(idempotency_key, operation, request_hash, result)
                self._db.commit()
                return result

            except IntegrityError:
                self._db.rollback()
                cached = self._check_idempotency(idempotency_key, operation, request_hash)
                self._db.commit()
                if cached is not None:
                    return cached
                raise
            except Exception:
                self._db.rollback()
                raise

        return self._run_with_deadlock_retry(_execute)

    def cancel_reservation(
        self, reservation_id: str, idempotency_key: str
    ) -> ReservationResult:
        """Chuyển HELD -> CANCELLED, giải phóng reserved trong 1 transaction."""
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("Thiếu Idempotency-Key cho thao tác cancel_reservation")

        operation = "cancel_reservation"
        request_hash = _compute_request_hash(operation, {"reservation_id": reservation_id})

        def _execute() -> ReservationResult:
            try:
                cached = self._check_idempotency(idempotency_key, operation, request_hash)
                if cached is not None:
                    self._db.commit()
                    return cached

                now = _utc_now()
                was_expired = self._apply_lazy_expiration_if_needed(reservation_id, now)
                if was_expired:
                    self._db.commit()
                    raise ReservationExpiredError(reservation_id)

                row = (
                    self._db.execute(
                        text(
                            """
                            SELECT product_id, quantity, status
                            FROM reservations
                            WHERE reservation_id = :res_id
                            FOR UPDATE
                            """
                        ),
                        {"res_id": reservation_id},
                    )
                    .mappings()
                    .first()
                )
                if row is None:
                    raise ReservationNotFoundError(reservation_id)

                if row["status"] == ReservationStatus.EXPIRED.value:
                    raise ReservationExpiredError(reservation_id)

                if row["status"] != ReservationStatus.HELD.value:
                    raise InvalidReservationStateError(
                        reservation_id, str(row["status"]), ReservationStatus.CANCELLED.value
                    )

                qty = int(row["quantity"])
                self._db.execute(
                    text(
                        """
                        UPDATE reservations
                        SET status = 'CANCELLED', updated_at = :now, status_changed_at = :now
                        WHERE reservation_id = :res_id AND status = 'HELD'
                        """
                    ),
                    {"res_id": reservation_id, "now": now},
                )
                self._db.execute(
                    text(
                        """
                        UPDATE inventory
                        SET reserved = reserved - :qty, updated_at = :now
                        WHERE product_id = :pid AND reserved >= :qty
                        """
                    ),
                    {"pid": row["product_id"], "qty": qty, "now": now},
                )

                result = self._build_reservation_result(reservation_id)
                self._save_idempotency(idempotency_key, operation, request_hash, result)
                self._db.commit()
                return result

            except IntegrityError:
                self._db.rollback()
                cached = self._check_idempotency(idempotency_key, operation, request_hash)
                self._db.commit()
                if cached is not None:
                    return cached
                raise
            except Exception:
                self._db.rollback()
                raise

        return self._run_with_deadlock_retry(_execute)

    def get_reservation(self, reservation_id: str) -> ReservationResult:
        """Đọc trạng thái Reservation, tự động áp dụng lazy expiration nếu đã quá hạn."""
        try:
            now = _utc_now()
            self._apply_lazy_expiration_if_needed(reservation_id, now)
            result = self._build_reservation_result(reservation_id)
            self._db.commit()
            return result
        except Exception:
            self._db.rollback()
            raise

    def expire_overdue_reservations(self) -> int:
        """Startup sweep: quét toàn bộ Reservation HELD quá hạn và giải phóng tồn kho."""
        now = _utc_now()
        expired_count = 0
        try:
            rows = (
                self._db.execute(
                    text(
                        """
                        SELECT reservation_id, product_id, quantity
                        FROM reservations
                        WHERE status = 'HELD' AND expires_at <= :now
                        FOR UPDATE
                        """
                    ),
                    {"now": now},
                )
                .mappings()
                .all()
            )

            for row in rows:
                updated = self._db.execute(
                    text(
                        """
                        UPDATE reservations
                        SET status = 'EXPIRED', updated_at = :now, status_changed_at = :now
                        WHERE reservation_id = :res_id AND status = 'HELD'
                        """
                    ),
                    {"res_id": row["reservation_id"], "now": now},
                )
                if updated.rowcount == 1:
                    released = self._db.execute(
                        text(
                            """
                            UPDATE inventory
                            SET reserved = reserved - :qty, updated_at = :now
                            WHERE product_id = :pid AND reserved >= :qty
                            """
                        ),
                        {"pid": row["product_id"], "qty": int(row["quantity"]), "now": now},
                    )
                    if released.rowcount != 1:
                        raise RuntimeError(
                            f"Inventory invariant violation while expiring reservation {row['reservation_id']}"
                        )
                    expired_count += 1

            self._db.commit()
            return expired_count
        except Exception:
            self._db.rollback()
            raise