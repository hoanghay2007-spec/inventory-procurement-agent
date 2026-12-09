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

from src.inventory.service import InventoryDataIntegrityError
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

DEFAULT_RESERVATION_TTL_MINUTES = 15
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MAX_DEADLOCK_RETRIES = 5
MYSQL_RETRYABLE_ERRNOS = {1205, 1213}  # Lock wait timeout & Deadlock
MYSQL_DUPLICATE_ENTRY_ERRNO = 1062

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


def _is_idempotency_duplicate_error(exc: IntegrityError) -> bool:
    """
    Chỉ xác nhận IntegrityError xuất phát từ UNIQUE/PRIMARY của processed_requests.idempotency_key.
    Không dùng điều kiện rộng 'for key primary' thiếu tên bảng.
    """
    orig = getattr(exc, "orig", None)
    args = getattr(orig, "args", ())
    if not args or args[0] != MYSQL_DUPLICATE_ENTRY_ERRNO:
        return False
    msg = str(orig).lower()
    return (
        "for key 'processed_requests.primary'" in msg
        or "for key 'processed_requests.idempotency_key'" in msg
        or "processed_requests.primary" in msg
        or "processed_requests.idempotency_key" in msg
    )


def _normalize_id(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} phải là chuỗi không rỗng")
    return value.strip()


def _normalize_idempotency_key(idempotency_key: str, operation: str) -> str:
    if not isinstance(idempotency_key, str) or not idempotency_key.strip():
        raise ValueError(f"Thiếu Idempotency-Key cho thao tác {operation}")
    normalized = idempotency_key.strip()
    if len(normalized) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise ValueError(
            f"Idempotency-Key không được vượt quá {MAX_IDEMPOTENCY_KEY_LENGTH} ký tự"
        )
    return normalized


def _validate_positive_int(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} phải là số nguyên dương lớn hơn 0")
    return value


def get_default_reservation_ttl_minutes() -> int:
    """Đọc và validate RESERVATION_TTL_MINUTES khi khởi tạo service (fail-fast nếu sai cấu hình)."""
    raw = os.getenv("RESERVATION_TTL_MINUTES")
    if raw is None:
        return DEFAULT_RESERVATION_TTL_MINUTES
    stripped = raw.strip()
    if not stripped:
        raise ValueError("RESERVATION_TTL_MINUTES không được để trống; phải là số nguyên dương")
    try:
        value = int(stripped)
    except ValueError as exc:
        raise ValueError(
            f"RESERVATION_TTL_MINUTES không hợp lệ ('{raw}'): phải là số nguyên dương"
        ) from exc
    if value <= 0:
        raise ValueError(f"RESERVATION_TTL_MINUTES phải lớn hơn 0 (nhận được: {value})")
    return value


class ReservationService:
    """
    Quản lý vòng đời Reservation, bảo vệ bất biến tồn kho và Durable Idempotency.

    Quy ước đồng bộ hóa:
    - Thứ tự khóa thống nhất trên mọi thao tác ghi: `inventory` -> `reservations`.
    - Idempotency replay luôn trả đúng `stored_response` (gồm `inventory_snapshot`
      tại thời điểm thực thi thành công ban đầu), không tạo lại từ tồn kho hiện tại.
    """

    def __init__(
        self,
        db: Session,
        ttl_minutes: int | None = None,
    ) -> None:
        self._db = db
        self._ttl_minutes = (
            get_default_reservation_ttl_minutes()
            if ttl_minutes is None
            else _validate_positive_int(ttl_minutes, "ttl_minutes")
        )

    # ------------------------------------------------------------------
    # Helper nội bộ
    # ------------------------------------------------------------------
    def _run_with_deadlock_retry(self, fn: Callable[[], T]) -> T:
        """Thực thi transaction mới với retry cục bộ khi MySQL báo Deadlock (1213/1205)."""
        for attempt in range(MAX_DEADLOCK_RETRIES):
            try:
                return fn()
            except OperationalError as exc:
                self._db.rollback()
                if _is_mysql_deadlock(exc) and attempt < MAX_DEADLOCK_RETRIES - 1:
                    time.sleep(random.uniform(0.01, 0.05) * (attempt + 1))
                    continue
                raise
            except ReservationExpiredError:
                # Trạng thái EXPIRED và giải phóng tồn kho đã được commit trước khi raise
                raise
            except Exception:
                self._db.rollback()
                raise
        raise RuntimeError("Không thể hoàn tất transaction sau số lần retry deadlock tối đa")

    def _check_idempotency(
        self, idempotency_key: str, operation: str, request_hash: str
    ) -> ReservationResult | None:
        """
        Kiểm tra bảng processed_requests (SELECT thường, không FOR UPDATE để tránh Gap Lock).
        Replay nguyên bản stored_response nếu khớp; ném IdempotencyConflictError nếu khác payload.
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

    def _commit_with_idempotency(
        self,
        idempotency_key: str,
        operation: str,
        request_hash: str,
        result: ReservationResult,
    ) -> ReservationResult:
        """Lưu idempotency record và commit; chỉ replay nếu lỗi đúng duplicate idempotency_key."""
        try:
            self._save_idempotency(idempotency_key, operation, request_hash, result)
            self._db.commit()
            return result
        except IntegrityError as exc:
            self._db.rollback()
            if not _is_idempotency_duplicate_error(exc):
                raise
            cached = self._check_idempotency(idempotency_key, operation, request_hash)
            self._db.commit()
            if cached is not None:
                return cached
            raise

    def _build_reservation_result(self, reservation_id: str) -> ReservationResult:
        """
        Đọc lại bản ghi Reservation + Inventory Snapshot hiện tại.
        Dùng LEFT JOIN để phân biệt ReservationNotFoundError với dữ liệu liên kết bị thiếu (P1.3).
        """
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
                    LEFT JOIN products p ON r.product_id = p.product_id
                    LEFT JOIN inventory i ON r.product_id = i.product_id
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

        product_id = str(row["product_id"])
        if row["product_name"] is None:
            raise InventoryDataIntegrityError(
                product_id,
                f"Reservation {reservation_id} tham chiếu tới product bị thiếu: {product_id}",
            )
        if row["on_hand"] is None or row["reserved"] is None:
            raise InventoryDataIntegrityError(
                product_id,
                f"Reservation {reservation_id} thiếu bản ghi inventory cho product: {product_id}",
            )

        on_hand = int(row["on_hand"])
        reserved = int(row["reserved"])
        return ReservationResult(
            reservation_id=str(row["reservation_id"]),
            product=ReservationProduct(
                product_id=product_id,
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

    def _lock_inventory_then_reservation(self, reservation_id: str) -> dict:
        """
        Thống nhất thứ tự lock `inventory` -> `reservations`:
        1. Đọc product_id (bất biến) không lock để xác định dòng inventory.
        2. Lock dòng `inventory` trước (`FOR UPDATE`).
        3. Lock dòng `reservations` sau (`FOR UPDATE`).
        """
        pid_row = (
            self._db.execute(
                text("SELECT product_id FROM reservations WHERE reservation_id = :res_id"),
                {"res_id": reservation_id},
            )
            .mappings()
            .first()
        )
        if pid_row is None:
            raise ReservationNotFoundError(reservation_id)

        product_id = str(pid_row["product_id"])
        inv_locked = (
            self._db.execute(
                text("SELECT product_id FROM inventory WHERE product_id = :pid FOR UPDATE"),
                {"pid": product_id},
            )
            .mappings()
            .first()
        )
        if inv_locked is None:
            raise InventoryDataIntegrityError(product_id)

        res_row = (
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
        if res_row is None:
            raise ReservationNotFoundError(reservation_id)
        return dict(res_row)

    def _expire_locked_reservation(self, reservation_id: str, row: dict, now: datetime) -> bool:
        """Chuyển reservation đang lock từ HELD sang EXPIRED và giải phóng reserved."""
        if row["status"] != ReservationStatus.HELD.value or row["expires_at"] > now:
            return False

        res_updated = self._db.execute(
            text(
                """
                UPDATE reservations
                SET status = 'EXPIRED', updated_at = :now, status_changed_at = :now
                WHERE reservation_id = :res_id AND status = 'HELD'
                """
            ),
            {"res_id": reservation_id, "now": now},
        )
        if res_updated.rowcount != 1:
            raise RuntimeError(
                f"Không thể cập nhật trạng thái EXPIRED cho reservation {reservation_id}"
            )

        inv_released = self._db.execute(
            text(
                """
                UPDATE inventory
                SET reserved = reserved - :qty, updated_at = :now
                WHERE product_id = :pid AND reserved >= :qty
                """
            ),
            {"pid": row["product_id"], "qty": int(row["quantity"]), "now": now},
        )
        if inv_released.rowcount != 1:
            raise RuntimeError(
                f"Inventory invariant violation while expiring reservation {reservation_id}"
            )
        return True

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
        """Tạo Reservation HELD với Conditional Atomic Update (rowcount == 1) và Durable Idempotency."""
        pid = _normalize_id(product_id, "product_id")
        qty = _validate_positive_int(quantity, "quantity")
        operation = "reserve_stock"
        idem_key = _normalize_idempotency_key(idempotency_key, operation)
        effective_ttl = (
            self._ttl_minutes
            if ttl_minutes is None
            else _validate_positive_int(ttl_minutes, "ttl_minutes")
        )

        request_hash = _compute_request_hash(operation, {"product_id": pid, "quantity": qty})

        def _execute() -> ReservationResult:
            cached = self._check_idempotency(idem_key, operation, request_hash)
            if cached is not None:
                self._db.commit()
                return cached

            now = _utc_now()
            expires_at = now + timedelta(minutes=effective_ttl)

            # Lock order: inventory trước, reservations sau
            update_res = self._db.execute(
                text(
                    """
                    UPDATE inventory
                    SET reserved = reserved + :qty, updated_at = :now
                    WHERE product_id = :pid AND (on_hand - reserved) >= :qty
                    """
                ),
                {"pid": pid, "qty": qty, "now": now},
            )

            if update_res.rowcount == 0:
                self._db.rollback()
                cached_after = self._check_idempotency(idem_key, operation, request_hash)
                if cached_after is not None:
                    self._db.commit()
                    return cached_after

                prod_row = (
                    self._db.execute(
                        text(
                            "SELECT product_id FROM products WHERE product_id = :pid AND is_active = TRUE"
                        ),
                        {"pid": pid},
                    )
                    .mappings()
                    .first()
                )
                if prod_row is None:
                    self._db.commit()
                    raise ProductNotFoundError(pid)

                inv_row = (
                    self._db.execute(
                        text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                        {"pid": pid},
                    )
                    .mappings()
                    .first()
                )
                self._db.commit()
                if inv_row is None:
                    raise InventoryDataIntegrityError(pid)

                available = int(inv_row["on_hand"]) - int(inv_row["reserved"])
                raise InsufficientStockError(pid, qty, available)

            if update_res.rowcount != 1:
                raise InventoryDataIntegrityError(
                    pid,
                    f"UPDATE inventory tác động số dòng bất thường ({update_res.rowcount}) cho SKU {pid}",
                )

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
                    "pid": pid,
                    "qty": qty,
                    "now": now,
                    "expires_at": expires_at,
                },
            )

            result = self._build_reservation_result(reservation_id)
            return self._commit_with_idempotency(idem_key, operation, request_hash, result)

        return self._run_with_deadlock_retry(_execute)

    def fulfill_reservation(
        self, reservation_id: str, idempotency_key: str
    ) -> ReservationResult:
        """Chuyển HELD -> FULFILLED, giảm reserved và on_hand với kiểm tra rowcount == 1."""
        res_id = _normalize_id(reservation_id, "reservation_id")
        operation = "fulfill_reservation"
        idem_key = _normalize_idempotency_key(idempotency_key, operation)
        request_hash = _compute_request_hash(operation, {"reservation_id": res_id})

        def _execute() -> ReservationResult:
            cached = self._check_idempotency(idem_key, operation, request_hash)
            if cached is not None:
                self._db.commit()
                return cached

            now = _utc_now()
            row = self._lock_inventory_then_reservation(res_id)

            if self._expire_locked_reservation(res_id, row, now):
                self._db.commit()
                raise ReservationExpiredError(res_id)

            if row["status"] == ReservationStatus.EXPIRED.value:
                self._db.commit()
                raise ReservationExpiredError(res_id)

            if row["status"] != ReservationStatus.HELD.value:
                self._db.commit()
                raise InvalidReservationStateError(
                    res_id, str(row["status"]), ReservationStatus.FULFILLED.value
                )

            qty = int(row["quantity"])
            res_updated = self._db.execute(
                text(
                    """
                    UPDATE reservations
                    SET status = 'FULFILLED', updated_at = :now, status_changed_at = :now
                    WHERE reservation_id = :res_id AND status = 'HELD'
                    """
                ),
                {"res_id": res_id, "now": now},
            )
            if res_updated.rowcount != 1:
                raise RuntimeError(
                    f"Không thể chuyển trạng thái FULFILLED cho reservation {res_id}"
                )

            inv_updated = self._db.execute(
                text(
                    """
                    UPDATE inventory
                    SET reserved = reserved - :qty, on_hand = on_hand - :qty, updated_at = :now
                    WHERE product_id = :pid AND reserved >= :qty AND on_hand >= :qty
                    """
                ),
                {"pid": row["product_id"], "qty": qty, "now": now},
            )
            if inv_updated.rowcount != 1:
                raise RuntimeError(
                    f"Inventory invariant violation while fulfilling reservation {res_id}"
                )

            result = self._build_reservation_result(res_id)
            return self._commit_with_idempotency(idem_key, operation, request_hash, result)

        return self._run_with_deadlock_retry(_execute)

    def cancel_reservation(
        self, reservation_id: str, idempotency_key: str
    ) -> ReservationResult:
        """Chuyển HELD -> CANCELLED, giải phóng reserved với kiểm tra rowcount == 1."""
        res_id = _normalize_id(reservation_id, "reservation_id")
        operation = "cancel_reservation"
        idem_key = _normalize_idempotency_key(idempotency_key, operation)
        request_hash = _compute_request_hash(operation, {"reservation_id": res_id})

        def _execute() -> ReservationResult:
            cached = self._check_idempotency(idem_key, operation, request_hash)
            if cached is not None:
                self._db.commit()
                return cached

            now = _utc_now()
            row = self._lock_inventory_then_reservation(res_id)

            if self._expire_locked_reservation(res_id, row, now):
                self._db.commit()
                raise ReservationExpiredError(res_id)

            if row["status"] == ReservationStatus.EXPIRED.value:
                self._db.commit()
                raise ReservationExpiredError(res_id)

            if row["status"] != ReservationStatus.HELD.value:
                self._db.commit()
                raise InvalidReservationStateError(
                    res_id, str(row["status"]), ReservationStatus.CANCELLED.value
                )

            qty = int(row["quantity"])
            res_updated = self._db.execute(
                text(
                    """
                    UPDATE reservations
                    SET status = 'CANCELLED', updated_at = :now, status_changed_at = :now
                    WHERE reservation_id = :res_id AND status = 'HELD'
                    """
                ),
                {"res_id": res_id, "now": now},
            )
            if res_updated.rowcount != 1:
                raise RuntimeError(
                    f"Không thể chuyển trạng thái CANCELLED cho reservation {res_id}"
                )

            inv_updated = self._db.execute(
                text(
                    """
                    UPDATE inventory
                    SET reserved = reserved - :qty, updated_at = :now
                    WHERE product_id = :pid AND reserved >= :qty
                    """
                ),
                {"pid": row["product_id"], "qty": qty, "now": now},
            )
            if inv_updated.rowcount != 1:
                raise RuntimeError(
                    f"Inventory invariant violation while cancelling reservation {res_id}"
                )

            result = self._build_reservation_result(res_id)
            return self._commit_with_idempotency(idem_key, operation, request_hash, result)

        return self._run_with_deadlock_retry(_execute)

    def get_reservation(self, reservation_id: str) -> ReservationResult:
        """
        Read-with-lazy-expiration (P1.5):
        - Đọc trạng thái Reservation, không yêu cầu Idempotency-Key.
        - Nếu Reservation còn HELD và đã quá hạn (expires_at <= now), tự động chuyển
          sang EXPIRED và giải phóng reserved trong cùng một local transaction.
        - Nếu giải phóng tồn kho thất bại, toàn bộ transaction được rollback.
        """
        res_id = _normalize_id(reservation_id, "reservation_id")

        def _execute() -> ReservationResult:
            now = _utc_now()
            row = self._lock_inventory_then_reservation(res_id)
            self._expire_locked_reservation(res_id, row, now)
            result = self._build_reservation_result(res_id)
            self._db.commit()
            return result

        return self._run_with_deadlock_retry(_execute)

    def expire_overdue_reservations(
        self, batch_size: int = 50, max_batches: int = 100
    ) -> int:
        """
        Startup sweep theo batch ngắn với keyset cursor (P1.4):
        - Quét theo cursor (expires_at, reservation_id) và giới hạn max_batches để bảo đảm
          luôn có tiến triển và không lặp vô hạn khi nhiều worker sweep đồng thời.
        - Mỗi candidate được lock theo thứ tự `inventory` -> `reservations` trong transaction
          ngắn riêng biệt và kiểm tra lại trạng thái HELD trước khi giải phóng tồn kho.
        """
        validated_batch = _validate_positive_int(batch_size, "batch_size")
        validated_max_batches = _validate_positive_int(max_batches, "max_batches")
        expired_count = 0
        sweep_cutoff = _utc_now()
        cursor_expires_at: datetime | None = None
        cursor_res_id: str | None = None

        for _ in range(validated_max_batches):
            if cursor_expires_at is None:
                candidates = (
                    self._db.execute(
                        text(
                            """
                            SELECT reservation_id, expires_at
                            FROM reservations
                            WHERE status = 'HELD' AND expires_at <= :cutoff
                            ORDER BY expires_at ASC, reservation_id ASC
                            LIMIT :batch_size
                            """
                        ),
                        {"cutoff": sweep_cutoff, "batch_size": validated_batch},
                    )
                    .mappings()
                    .all()
                )
            else:
                candidates = (
                    self._db.execute(
                        text(
                            """
                            SELECT reservation_id, expires_at
                            FROM reservations
                            WHERE status = 'HELD'
                              AND expires_at <= :cutoff
                              AND (
                                  expires_at > :cursor_exp
                                  OR (expires_at = :cursor_exp AND reservation_id > :cursor_id)
                              )
                            ORDER BY expires_at ASC, reservation_id ASC
                            LIMIT :batch_size
                            """
                        ),
                        {
                            "cutoff": sweep_cutoff,
                            "cursor_exp": cursor_expires_at,
                            "cursor_id": cursor_res_id,
                            "batch_size": validated_batch,
                        },
                    )
                    .mappings()
                    .all()
                )
            self._db.commit()

            if not candidates:
                break

            last_candidate = candidates[-1]
            cursor_expires_at = last_candidate["expires_at"]
            cursor_res_id = str(last_candidate["reservation_id"])

            for candidate in candidates:
                res_id = str(candidate["reservation_id"])

                def _expire_one(target_id: str = res_id) -> bool:
                    current_now = _utc_now()
                    try:
                        row = self._lock_inventory_then_reservation(target_id)
                    except ReservationNotFoundError:
                        self._db.commit()
                        return False
                    did_expire = self._expire_locked_reservation(target_id, row, current_now)
                    self._db.commit()
                    return did_expire

                if self._run_with_deadlock_retry(_expire_one):
                    expired_count += 1

            if len(candidates) < validated_batch:
                break

        return expired_count