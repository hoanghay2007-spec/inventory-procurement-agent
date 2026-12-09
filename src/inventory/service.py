"""Business logic read-only cho module Inventory (TV4)."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from src.inventory.schemas import AvailabilityResult, ProductInfo

MAX_SEARCH_LIMIT = 100


class ProductNotFoundError(Exception):
    """Không tìm thấy sản phẩm theo SKU."""

    def __init__(self, product_id: str) -> None:
        self.error_code = "PRODUCT_NOT_FOUND"
        self.product_id = product_id
        super().__init__(f"Không tìm thấy sản phẩm với mã SKU: {product_id}")


class InventoryDataIntegrityError(RuntimeError):
    """Lỗi toàn vẹn dữ liệu giữa products / inventory / reservations."""

    def __init__(self, product_id: str, message: str | None = None) -> None:
        self.error_code = "INTERNAL_ERROR"
        self.product_id = product_id
        super().__init__(
            message or f"Thiếu bản ghi inventory cho sản phẩm đang hoạt động: {product_id}"
        )


def _validate_non_empty_id(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} phải là chuỗi không rỗng")
    return value.strip()


def _escape_like_literal(keyword: str) -> str:
    """Escape ký tự wildcard SQL LIKE (\\, %, _) để tìm kiếm literal."""
    return keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class InventoryService:
    """Cung cấp các thao tác đọc tồn kho và tìm kiếm sản phẩm (không tạo side-effect)."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_product_by_id(self, product_id: str) -> ProductInfo | None:
        """Tra cứu sản phẩm chính xác theo SKU."""
        normalized_id = _validate_non_empty_id(product_id, "product_id")
        query = text(
            """
            SELECT product_id, product_name, category, description
            FROM products
            WHERE product_id = :product_id AND is_active = TRUE
            """
        )
        row = self._db.execute(query, {"product_id": normalized_id}).mappings().first()
        if row is None:
            return None
        return ProductInfo(**dict(row))

    def search_products(self, keyword: str, limit: int = 20) -> list[ProductInfo]:
        """Tìm kiếm sản phẩm theo từ khóa literal (không cho phép SQL LIKE wildcard)."""
        if not isinstance(keyword, str):
            raise ValueError("keyword phải là chuỗi")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0 or limit > MAX_SEARCH_LIMIT:
            raise ValueError(f"limit phải là số nguyên trong khoảng 1..{MAX_SEARCH_LIMIT}")

        normalized = keyword.strip()
        if not normalized:
            return []

        escaped = _escape_like_literal(normalized)
        pattern = f"%{escaped}%"
        query = text(
            """
            SELECT product_id, product_name, category, description
            FROM products
            WHERE is_active = TRUE
              AND (
                  product_id LIKE :pattern ESCAPE '\\\\'
                  OR product_name LIKE :pattern ESCAPE '\\\\'
                  OR category LIKE :pattern ESCAPE '\\\\'
              )
            ORDER BY product_id ASC
            LIMIT :limit
            """
        )
        rows = self._db.execute(query, {"pattern": pattern, "limit": limit}).mappings().all()
        return [ProductInfo(**dict(row)) for row in rows]

    def check_availability(
        self, product_id: str, requested_quantity: int
    ) -> AvailabilityResult:
        """Kiểm tra tồn kho (read-only), phân biệt ProductNotFound và thiếu bản ghi inventory."""
        normalized_id = _validate_non_empty_id(product_id, "product_id")
        if (
            isinstance(requested_quantity, bool)
            or not isinstance(requested_quantity, int)
            or requested_quantity <= 0
        ):
            raise ValueError("requested_quantity phải là số nguyên dương lớn hơn 0")

        prod_row = (
            self._db.execute(
                text("SELECT product_id FROM products WHERE product_id = :pid AND is_active = TRUE"),
                {"pid": normalized_id},
            )
            .mappings()
            .first()
        )
        if prod_row is None:
            raise ProductNotFoundError(normalized_id)

        inv_row = (
            self._db.execute(
                text("SELECT on_hand, reserved FROM inventory WHERE product_id = :pid"),
                {"pid": normalized_id},
            )
            .mappings()
            .first()
        )
        if inv_row is None:
            raise InventoryDataIntegrityError(normalized_id)

        on_hand = int(inv_row["on_hand"])
        reserved = int(inv_row["reserved"])
        available = on_hand - reserved
        shortage = max(0, requested_quantity - available)

        return AvailabilityResult(
            product_id=normalized_id,
            requested_quantity=requested_quantity,
            on_hand=on_hand,
            reserved=reserved,
            available=available,
            shortage=shortage,
            procurement_required=shortage > 0,
        )