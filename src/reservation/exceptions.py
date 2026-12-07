"""Các exception nghiệp vụ cho module Reservation."""


class ReservationError(Exception):
    """Base exception cho toàn bộ lỗi của module Reservation."""

    def __init__(self, error_code: str, message: str, details: dict | None = None) -> None:
        self.error_code = error_code
        self.message = message
        self.details = details or {}
        super().__init__(message)


class ProductNotFoundError(ReservationError):
    """Không tìm thấy sản phẩm theo SKU."""

    def __init__(self, product_id: str) -> None:
        super().__init__(
            error_code="PRODUCT_NOT_FOUND",
            message=f"Không tìm thấy sản phẩm với mã SKU: {product_id}",
            details={"product_id": product_id},
        )


class InsufficientStockError(ReservationError):
    """Tồn kho khả dụng không đủ cho toàn bộ số lượng yêu cầu (cấm Partial Reservation)."""

    def __init__(self, product_id: str, requested: int, available: int) -> None:
        super().__init__(
            error_code="INSUFFICIENT_STOCK",
            message=f"Không đủ hàng cho {product_id}: cần {requested}, khả dụng {available}",
            details={
                "product_id": product_id,
                "requested_quantity": requested,
                "available": available,
                "shortage": max(0, requested - available),
            },
        )


class ReservationNotFoundError(ReservationError):
    """Không tìm thấy bản ghi Reservation."""

    def __init__(self, reservation_id: str) -> None:
        super().__init__(
            error_code="RESERVATION_NOT_FOUND",
            message=f"Không tìm thấy reservation: {reservation_id}",
            details={"reservation_id": reservation_id},
        )


class InvalidStateTransitionError(ReservationError):
    """Chuyển trạng thái không hợp lệ (chỉ cho phép từ HELD)."""

    def __init__(self, reservation_id: str, current_status: str, target_status: str) -> None:
        super().__init__(
            error_code="INVALID_STATE_TRANSITION",
            message=f"Không thể chuyển {reservation_id} từ {current_status} sang {target_status}",
            details={
                "reservation_id": reservation_id,
                "current_status": current_status,
                "target_status": target_status,
            },
        )


class IdempotencyConflictError(ReservationError):
    """Cùng Idempotency-Key nhưng payload khác với request đã lưu."""

    def __init__(self, idempotency_key: str) -> None:
        super().__init__(
            error_code="IDEMPOTENCY_CONFLICT",
            message=f"Idempotency-Key '{idempotency_key}' đã được sử dụng với payload khác",
            details={"idempotency_key": idempotency_key},
        )