"""Pydantic schemas cho module Reservation theo Shared Contract."""

from enum import Enum

from pydantic import BaseModel, Field


class ReservationStatus(str, Enum):
    """4 trạng thái hợp lệ duy nhất của Reservation State Machine."""

    HELD = "HELD"
    FULFILLED = "FULFILLED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class ReservationProduct(BaseModel):
    """Thông tin tóm tắt sản phẩm gắn với Reservation."""

    product_id: str
    product_name: str


class ReservationTimestamps(BaseModel):
    """Các mốc thời gian chuẩn ISO-8601 UTC của Reservation."""

    created_at: str
    expires_at: str
    updated_at: str
    status_changed_at: str


class InventorySnapshot(BaseModel):
    """Snapshot tồn kho tại thời điểm trả response."""

    on_hand: int = Field(ge=0)
    reserved: int = Field(ge=0)
    available: int = Field(ge=0)


class ReservationResult(BaseModel):
    """Cấu trúc object reservation chuẩn theo Phụ lục Contract."""

    reservation_id: str
    product: ReservationProduct
    quantity: int = Field(gt=0)
    status: ReservationStatus
    timestamps: ReservationTimestamps
    inventory_snapshot: InventorySnapshot