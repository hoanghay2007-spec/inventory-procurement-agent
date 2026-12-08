"""Integration tests cơ bản cho module Inventory (read-only) – TV4."""

import os

import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from src.inventory.database import get_db_session
from src.inventory.service import InventoryService, ProductNotFoundError

load_dotenv()
pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="Bỏ qua DB integration tests khi môi trường CI chưa cấu hình DATABASE_URL",
)


def _reset_sku(product_id: str, on_hand: int, reserved: int = 0) -> None:
    """Đưa tồn kho của 1 SKU về trạng thái chuẩn để test không phụ thuộc lần chạy trước."""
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


def test_check_availability_shortage_case() -> None:
    """Kiểm tra thiếu hàng theo seed 31 SKU mới: PHY-LAB-01 (on_hand=18, reserved=0, req=30)."""
    _reset_sku("PHY-LAB-01", on_hand=18, reserved=0)

    with get_db_session() as db:
        service = InventoryService(db)
        result = service.check_availability("PHY-LAB-01", requested_quantity=30)

    assert result.product_id == "PHY-LAB-01"
    assert result.requested_quantity == 30
    assert result.on_hand == 18
    assert result.reserved == 0
    assert result.available == 18
    assert result.shortage == 12
    assert result.procurement_required is True


def test_check_availability_enough_stock() -> None:
    """Khi đủ hàng: shortage = 0 và procurement_required = False."""
    _reset_sku("PHY-LAB-02", on_hand=40, reserved=0)

    with get_db_session() as db:
        service = InventoryService(db)
        result = service.check_availability("PHY-LAB-02", requested_quantity=10)

    assert result.product_id == "PHY-LAB-02"
    assert result.on_hand == 40
    assert result.reserved == 0
    assert result.available == 40
    assert result.shortage == 0
    assert result.procurement_required is False


def test_check_availability_product_not_found() -> None:
    """SKU không tồn tại phải ném ProductNotFoundError."""
    with get_db_session() as db:
        service = InventoryService(db)
        with pytest.raises(ProductNotFoundError):
            service.check_availability("SKU-KHONG-TON-TAI", requested_quantity=5)


def test_search_products_by_keyword() -> None:
    """Tìm kiếm theo từ khóa 'Vật lý' phải trả về đầy đủ 3 SKU PHY-LAB."""
    with get_db_session() as db:
        service = InventoryService(db)
        results = service.search_products("Vật lý")

    product_ids = {item.product_id for item in results}
    assert {"PHY-LAB-01", "PHY-LAB-02", "PHY-LAB-03"}.issubset(product_ids)