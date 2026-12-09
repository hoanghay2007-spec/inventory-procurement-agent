"""Adapter đăng ký 5 capability của TV4 vào RequestDispatcher (Pair Integration TV3 <-> TV4)."""

from __future__ import annotations

from typing import Any

from src.common.handler import RequestDispatcher
from src.inventory.database import get_db_session
from src.inventory.service import InventoryService
from src.reservation.service import ReservationService

TV4_CAPABILITIES = (
    "search_product",
    "check_availability",
    "reserve_stock",
    "fulfill_reservation",
    "cancel_reservation",
)


def _require_non_empty_str(data: dict[str, Any], *keys: str) -> str:
    for key in keys:
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    raise ValueError(f"Thiếu hoặc không hợp lệ trường bắt buộc: {' / '.join(keys)}")


def _require_positive_int(data: dict[str, Any], *keys: str) -> int:
    for key in keys:
        if key in data and data[key] is not None:
            val = data[key]
            if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
                raise ValueError(f"Trường '{key}' phải là số nguyên dương lớn hơn 0")
            return val
    raise ValueError(f"Thiếu trường bắt buộc: {' / '.join(keys)}")


def _resolve_idempotency_key(
    data: dict[str, Any], idempotency_key: str | None
) -> str:
    key = idempotency_key if idempotency_key is not None else data.get("idempotency_key")
    if not isinstance(key, str) or not key.strip():
        raise ValueError("Thiếu header Idempotency-Key cho thao tác có side-effect")
    return key.strip()


def handle_search_product(data: dict[str, Any]) -> dict[str, Any]:
    """Capability: search_product (read-only)."""
    keyword = _require_non_empty_str(data, "keyword", "query", "product")
    limit = data.get("limit", 20)
    with get_db_session() as db:
        products = InventoryService(db).search_products(keyword, limit=limit)
    return {"products": [item.model_dump() for item in products]}


def handle_check_availability(data: dict[str, Any]) -> dict[str, Any]:
    """Capability: check_availability (read-only)."""
    product_id = _require_non_empty_str(data, "product_id", "product")
    quantity = _require_positive_int(data, "quantity", "requested_quantity")
    with get_db_session() as db:
        result = InventoryService(db).check_availability(product_id, quantity)
    return {"availability": result.model_dump()}


def handle_reserve_stock(
    data: dict[str, Any], *, idempotency_key: str | None = None
) -> dict[str, Any]:
    """Capability: reserve_stock (side-effect, bắt buộc Idempotency-Key)."""
    product_id = _require_non_empty_str(data, "product_id", "product")
    quantity = _require_positive_int(data, "quantity", "requested_quantity")
    key = _resolve_idempotency_key(data, idempotency_key)
    ttl_minutes = data.get("ttl_minutes")
    with get_db_session() as db:
        result = ReservationService(db).reserve_stock(
            product_id=product_id,
            quantity=quantity,
            idempotency_key=key,
            ttl_minutes=ttl_minutes,
        )
    return {"reservation": result.model_dump(mode="json")}


def handle_fulfill_reservation(
    data: dict[str, Any], *, idempotency_key: str | None = None
) -> dict[str, Any]:
    """Capability: fulfill_reservation (side-effect, bắt buộc Idempotency-Key)."""
    reservation_id = _require_non_empty_str(data, "reservation_id")
    key = _resolve_idempotency_key(data, idempotency_key)
    with get_db_session() as db:
        result = ReservationService(db).fulfill_reservation(
            reservation_id=reservation_id,
            idempotency_key=key,
        )
    return {"reservation": result.model_dump(mode="json")}


def handle_cancel_reservation(
    data: dict[str, Any], *, idempotency_key: str | None = None
) -> dict[str, Any]:
    """Capability: cancel_reservation (side-effect, bắt buộc Idempotency-Key)."""
    reservation_id = _require_non_empty_str(data, "reservation_id")
    key = _resolve_idempotency_key(data, idempotency_key)
    with get_db_session() as db:
        result = ReservationService(db).cancel_reservation(
            reservation_id=reservation_id,
            idempotency_key=key,
        )
    return {"reservation": result.model_dump(mode="json")}


def register_tv4_handlers(target_dispatcher: RequestDispatcher) -> None:
    """Đăng ký đủ 5 capability của TV4 vào RequestDispatcher."""
    target_dispatcher.register("search_product", handle_search_product)
    target_dispatcher.register("check_availability", handle_check_availability)
    target_dispatcher.register("reserve_stock", handle_reserve_stock)
    target_dispatcher.register("fulfill_reservation", handle_fulfill_reservation)
    target_dispatcher.register("cancel_reservation", handle_cancel_reservation)


def unregister_tv4_handlers(target_dispatcher: RequestDispatcher) -> None:
    """Gỡ đăng ký 5 capability của TV4 khi shutdown để giữ test isolation."""
    for capability in TV4_CAPABILITIES:
        target_dispatcher.unregister(capability)