"""Schema Supplier Offer và Procurement Plan.

Theo docs/contracts/supplier-offer.md và docs/contracts/procurement-plan.md
(quy tắc TV2 đề xuất, TV3 xác nhận ngày 08/12/2026).
Owner: TV2. Mọi tên field chỉ khai báo ở file này.
"""
from datetime import datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

FUTURE_TOLERANCE = timedelta(minutes=5)

RejectReason = Literal[
    "INVALID_OFFER",
    "FUTURE_TIMESTAMP",
    "PRODUCT_MISMATCH",
    "STALE_OFFER",
    "INSUFFICIENT_STOCK",
    "MISSES_DEADLINE",
    "OVER_BUDGET",
    "SUPERSEDED",
    "CONFLICTING_OFFER",
]

InfeasibleReason = Literal[
    "NO_OFFERS",
    "NO_VALID_OFFERS",
    "ALL_OFFERS_STALE",
    "INSUFFICIENT_SUPPLIER_STOCK",
    "NO_SUPPLIER_MEETS_DEADLINE",
    "NO_SUPPLIER_WITHIN_BUDGET",
    "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS",
]


class SupplierOffer(BaseModel):
    """Một Supplier Offer gồm đúng 8 field của contract.

    Field `TTL` giữ nguyên chữ hoa theo contract (không đổi thành ttl_seconds).
    """

    # Bỏ qua field phụ do Agent khác gửi kèm; field nghiệp vụ vẫn bắt buộc đủ.
    model_config = ConfigDict(extra="ignore", frozen=True)

    supplier_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    price: int = Field(gt=0, strict=True)           # VND cho một sản phẩm
    available_stock: int = Field(ge=0, strict=True)
    lead_time: int = Field(ge=0, strict=True)       # ngày lịch
    timestamp: AwareDatetime                        # lúc phát hành/cập nhật Offer
    TTL: int = Field(gt=0, strict=True)             # giây
    source_agent: str = Field(min_length=1)

    @property
    def expires_at(self) -> datetime:
        """Thời điểm Offer hết hiệu lực: timestamp + TTL giây."""
        return self.timestamp + timedelta(seconds=self.TTL)

    def is_fresh(self, now: datetime) -> bool:
        """Offer còn hiệu lực khi now < timestamp + TTL."""
        return now < self.expires_at

    def is_future(self, now: datetime) -> bool:
        """Timestamp ở tương lai quá ngưỡng clock skew 5 phút."""
        return self.timestamp > now + FUTURE_TOLERANCE

    def estimated_delivery(self, now: datetime) -> datetime:
        """Thời điểm giao dự kiến: now + lead_time × 24 giờ."""
        return now + timedelta(days=self.lead_time)

    def identity_key(self) -> tuple[str, str, str, datetime]:
        """Khóa nhận diện Offer (supplier-offer.md mục 8)."""
        return (self.source_agent, self.supplier_id, self.product_id, self.timestamp)


class SupplierOfferResponse(BaseModel):
    """Payload nghiệp vụ của get_supplier_offer: {"offers": [...]}."""

    model_config = ConfigDict(extra="forbid")

    offers: list[dict] = Field(default_factory=list)
    # Giữ dạng dict thô: từng Offer được validate riêng để một Offer sai
    # không làm hỏng cả danh sách (supplier-offer.md mục 11).


class SelectedSupplier(BaseModel):
    """Supplier được chọn (procurement-plan.md mục 5.1)."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: str
    source_agent: str
    quantity: int = Field(gt=0)
    price: int = Field(gt=0)
    total_cost: int = Field(gt=0)
    lead_time: int = Field(ge=0)
    estimated_delivery: AwareDatetime
    offer_timestamp: AwareDatetime


class RejectedOffer(BaseModel):
    """Một Offer bị loại (procurement-plan.md mục 5.4)."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: str | None
    source_agent: str | None
    timestamp: AwareDatetime | None
    reasons: list[RejectReason] = Field(min_length=1)


class ProcurementPlan(BaseModel):
    """Kết quả Procurement Planner, khả thi hoặc không khả thi."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    requested_quantity: int = Field(gt=0)
    available_quantity: int = Field(ge=0)
    shortage: int = Field(gt=0)
    feasible: bool
    selected_supplier: SelectedSupplier | None = None
    total_cost: int | None = None
    currency: Literal["VND"] = "VND"
    reason: InfeasibleReason | None = None
    rejected_offers: list[RejectedOffer] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_consistency(self) -> "ProcurementPlan":
        """Các field phải nhất quán với nhau."""
        if self.shortage != self.requested_quantity - self.available_quantity:
            raise ValueError("shortage phải bằng requested_quantity - available_quantity")
        if self.feasible:
            s = self.selected_supplier
            if s is None or self.total_cost is None:
                raise ValueError("Plan khả thi phải có selected_supplier và total_cost")
            if self.reason is not None:
                raise ValueError("Plan khả thi không được có reason")
            if s.quantity != self.shortage:
                raise ValueError("selected_supplier.quantity phải bằng shortage")
            if s.total_cost != s.price * s.quantity or self.total_cost != s.total_cost:
                raise ValueError("total_cost phải bằng price × shortage")
        else:
            if self.selected_supplier is not None or self.total_cost is not None:
                raise ValueError("Plan không khả thi không có selected_supplier/total_cost")
            if self.reason is None:
                raise ValueError("Plan không khả thi phải có reason")
        return self
