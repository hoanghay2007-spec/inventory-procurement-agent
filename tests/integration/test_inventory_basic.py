"""Integration tests cơ bản cho module Inventory (read-only) – TV4."""

import os

import pytest
from dotenv import load_dotenv

from src.inventory.database import get_db_session
from src.inventory.service import InventoryService, ProductNotFoundError
from tests.integration._tv4_test_utils import isolated_test_sku

load_dotenv()
pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL"),
    reason="Bỏ qua DB integration tests khi môi trường CI chưa cấu hình DATABASE_URL",
)


def test_check_availability_shortage_case() -> None:
    """Khi thiếu hàng: shortage > 0 và procurement_required = True."""
    with isolated_test_sku(on_hand=18, reserved=0) as sku:
        with get_db_session() as db:
            service = InventoryService(db)
            result = service.check_availability(sku, requested_quantity=30)

    assert result.product_id == sku
    assert result.requested_quantity == 30
    assert result.on_hand == 18
    assert result.reserved == 0
    assert result.available == 18
    assert result.shortage == 12
    assert result.procurement_required is True


def test_check_availability_enough_stock() -> None:
    """Khi đủ hàng: shortage = 0 và procurement_required = False."""
    with isolated_test_sku(on_hand=40, reserved=0) as sku:
        with get_db_session() as db:
            service = InventoryService(db)
            result = service.check_availability(sku, requested_quantity=10)

    assert result.product_id == sku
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