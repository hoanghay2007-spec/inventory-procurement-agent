"""Pydantic schemas cho module Inventory theo Shared Contract."""

from pydantic import BaseModel, Field


class ProductInfo(BaseModel):
    """Thông tin sản phẩm trả về từ Product Search."""

    product_id: str
    product_name: str
    category: str | None = None
    description: str | None = None
    is_active: bool = True


class AvailabilityResult(BaseModel):
    """Kết quả kiểm tra tồn kho (read-only) theo Phụ lục Contract."""

    product_id: str
    requested_quantity: int = Field(gt=0)
    on_hand: int = Field(ge=0)
    reserved: int = Field(ge=0)
    available: int = Field(ge=0)
    shortage: int = Field(ge=0)
    procurement_required: bool