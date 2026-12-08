"""Helper tạo SKU cách ly cho DB tests (TV4) — không chạm dữ liệu dùng chung."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import text

from src.inventory.database import get_db_session


@contextmanager
def isolated_test_sku(
    on_hand: int = 40,
    reserved: int = 0,
    *,
    with_inventory: bool = True,
) -> Iterator[str]:
    """Tạo 1 SKU test riêng biệt và dọn sạch đúng dữ liệu của SKU đó sau khi test kết thúc."""
    sku = f"TEST-TV4-{uuid4().hex[:10].upper()}"
    with get_db_session() as db:
        db.execute(
            text(
                """
                INSERT INTO products (product_id, product_name, category, description, is_active)
                VALUES (:pid, :name, 'test_fixture', 'Isolated TV4 test SKU', TRUE)
                """
            ),
            {"pid": sku, "name": f"Test Product {sku}"},
        )
        if with_inventory:
            db.execute(
                text(
                    """
                    INSERT INTO inventory (product_id, on_hand, reserved)
                    VALUES (:pid, :oh, :res)
                    """
                ),
                {"pid": sku, "oh": on_hand, "res": reserved},
            )
        db.commit()

    try:
        yield sku
    finally:
        with get_db_session() as db:
            res_ids = (
                db.execute(
                    text("SELECT reservation_id FROM reservations WHERE product_id = :pid"),
                    {"pid": sku},
                )
                .scalars()
                .all()
            )
            if res_ids:
                db.execute(
                    text("DELETE FROM reservations WHERE product_id = :pid"),
                    {"pid": sku},
                )
            db.execute(text("DELETE FROM inventory WHERE product_id = :pid"), {"pid": sku})
            db.execute(text("DELETE FROM products WHERE product_id = :pid"), {"pid": sku})
            db.commit()