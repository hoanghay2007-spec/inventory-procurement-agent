"""Business logic cho Product Search và Check Availability (TV4)."""

from sqlalchemy import text
from sqlalchemy.orm import Session

from src.inventory.schemas import AvailabilityResult, ProductInfo


class ProductNotFoundError(Exception):
    """Lỗi khi không tìm thấy product_id trong cơ sở dữ liệu."""

    def __init__(self, product_id: str) -> None:
        self.product_id = product_id
        super().__init__(f"Không tìm thấy sản phẩm với mã SKU: {product_id}")


class InventoryService:
    """Dịch vụ đọc thông tin sản phẩm và kiểm tra tồn kho (read-only)."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_product_by_id(self, product_id: str) -> ProductInfo | None:
        """Tìm chính xác một sản phẩm theo SKU (deterministic lookup)."""
        query = text(
            """
            SELECT product_id, product_name, category, description, is_active
            FROM products
            WHERE product_id = :product_id AND is_active = TRUE
            """
        )
        row = self._db.execute(query, {"product_id": product_id}).mappings().first()
        if row is None:
            return None
        return ProductInfo(**dict(row))

    def search_products(self, keyword: str, limit: int = 10) -> list[ProductInfo]:
        """Tìm sản phẩm theo SKU hoặc tên. Trả danh sách để người dùng làm rõ nếu nhiều kết quả."""
        cleaned = keyword.strip()
        if not cleaned:
            return []

        query = text(
            """
            SELECT product_id, product_name, category, description, is_active
            FROM products
            WHERE is_active = TRUE
              AND (product_id = :exact_id OR product_name LIKE :pattern)
            ORDER BY (product_id = :exact_id) DESC, product_id ASC
            LIMIT :limit
            """
        )
        rows = (
            self._db.execute(
                query,
                {
                    "exact_id": cleaned,
                    "pattern": f"%{cleaned}%",
                    "limit": limit,
                },
            )
            .mappings()
            .all()
        )
        return [ProductInfo(**dict(row)) for row in rows]

    def check_availability(
        self, product_id: str, requested_quantity: int
    ) -> AvailabilityResult:
        """
        Kiểm tra khả năng đáp ứng tồn kho (hoàn toàn read-only).

        Công thức theo contract:
        - available = on_hand - reserved
        - shortage = max(0, requested_quantity - available)
        - procurement_required = shortage > 0
        """
        if requested_quantity <= 0:
            raise ValueError("requested_quantity phải là số nguyên dương lớn hơn 0")

        query = text(
            """
            SELECT p.product_id, i.on_hand, i.reserved
            FROM products p
            INNER JOIN inventory i ON p.product_id = i.product_id
            WHERE p.product_id = :product_id AND p.is_active = TRUE
            """
        )
        row = self._db.execute(query, {"product_id": product_id}).mappings().first()
        if row is None:
            raise ProductNotFoundError(product_id)

        on_hand = int(row["on_hand"])
        reserved = int(row["reserved"])
        available = on_hand - reserved
        shortage = max(0, requested_quantity - available)

        return AvailabilityResult(
            product_id=str(row["product_id"]),
            requested_quantity=requested_quantity,
            on_hand=on_hand,
            reserved=reserved,
            available=available,
            shortage=shortage,
            procurement_required=shortage > 0,
        )