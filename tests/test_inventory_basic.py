"""Kiểm thử cơ bản cho kết nối MySQL và chức năng Inventory (read-only)."""

import pytest

from src.inventory.database import get_db_session
from src.inventory.service import InventoryService, ProductNotFoundError


def test_check_availability_shortage_case() -> None:
    """Kiểm tra đúng ví dụ trong Phụ lục Contract: PHY-LAB-01 (on_hand=50, reserved=32, req=30)."""
    with get_db_session() as db:
        service = InventoryService(db)
        result = service.check_availability("PHY-LAB-01", requested_quantity=30)

    assert result.product_id == "PHY-LAB-01"
    assert result.on_hand == 50
    assert result.reserved == 32
    assert result.available == 18
    assert result.shortage == 12
    assert result.procurement_required is True


def test_check_availability_enough_stock() -> None:
    """Khi đủ hàng: shortage = 0 và procurement_required = False."""
    with get_db_session() as db:
        service = InventoryService(db)
        result = service.check_availability("PHY-LAB-02", requested_quantity=10)

    assert result.available == 40
    assert result.shortage == 0
    assert result.procurement_required is False


def test_check_availability_product_not_found() -> None:
    """SKU không tồn tại phải báo lỗi ProductNotFoundError."""
    with get_db_session() as db:
        service = InventoryService(db)
        with pytest.raises(ProductNotFoundError):
            service.check_availability("SKU-KHONG-TON-TAI", requested_quantity=5)


def test_search_products_by_keyword() -> None:
    """Tìm theo từ khóa chung trả về nhiều SKU để yêu cầu người dùng làm rõ."""
    with get_db_session() as db:
        service = InventoryService(db)
        results = service.search_products("Vật lý")

    product_ids = {item.product_id for item in results}
    assert {"PHY-LAB-01", "PHY-LAB-02", "PHY-LAB-03"}.issubset(product_ids)