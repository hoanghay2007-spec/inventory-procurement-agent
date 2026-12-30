"""Exception nghiệp vụ của TV2 cần chuyển thành Error Envelope (S11).

TV2 định nghĩa và raise; TV3 map sang Envelope ở src/api/routes.py và
src/distributed/worker.py để Direct HTTP và Broker Pull có cùng semantics.
Cấu trúc error_code / message / details giống ReservationError của TV4.
Owner: TV2.
"""
from __future__ import annotations

from typing import Any

from src.ai.schemas import Clarification
from src.procurement.schemas import ProcurementPlan


class TV2BusinessError(Exception):
    """Base: kết quả nghiệp vụ không thành công, không phải lỗi hệ thống."""

    def __init__(self, error_code: str, message: str, details: dict[str, Any] | None = None) -> None:
        self.error_code = error_code
        self.message = message
        self.details = details or {}
        super().__init__(message)


class ProcurementInfeasibleError(TV2BusinessError):
    """Không có Supplier đáp ứng (business-flow.md 4.7): status ERROR, NO_FEASIBLE_PROCUREMENT.

    details giữ nguyên business payload đã có: availability (available, shortage),
    substitution (nếu có) và procurement_plan không khả thi (có reason, rejected_offers).
    """

    def __init__(self, plan: ProcurementPlan, payload: dict[str, Any]) -> None:
        self.plan = plan
        # Business fields stay at payload top level; error.details carries only diagnostics.
        self.business_payload = dict(payload)
        super().__init__(
            error_code="NO_FEASIBLE_PROCUREMENT",
            message=f"Không có phương án thu mua khả thi cho {plan.product_id}: {plan.reason}",
            details={"product_id": plan.product_id, "reason": plan.reason},
        )


class ClarificationRequired(TV2BusinessError):
    """NLU cần người dùng làm rõ: status ERROR, INVALID_REQUEST, Clarification trong error.details."""

    def __init__(self, clarification: Clarification) -> None:
        self.clarification = clarification
        super().__init__(
            error_code="INVALID_REQUEST",
            message=clarification.clarification_question,
            details={"clarification": clarification.model_dump(mode="json")},
        )


class AvailabilityLookupError(RuntimeError):
    """Không lấy được available của một SKU ứng viên qua TV4 (SKU có trong Product Dataset
    nhưng không có trong Inventory, hoặc TV4 trả dữ liệu sai dạng).

    Là lỗi dữ liệu/tích hợp, không phải "hết hàng": KHÔNG được coi là available = 0.
    Không mang error_code nghiệp vụ nên routes map về INTERNAL_ERROR.
    """

    def __init__(self, product_id: str, cause: str) -> None:
        self.product_id = product_id
        super().__init__(f"Không lấy được availability của {product_id}: {cause}")
