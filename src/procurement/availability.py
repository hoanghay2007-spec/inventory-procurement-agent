"""Nguồn số lượng khả dụng (available) cho Substitution.

Availability thực tế thuộc module Inventory của TV4. File này có:
- AvailabilityProvider: interface TV2 cần (Product -> số lượng khả dụng).
- SeedAvailability: bản giả đọc data/products/inventory_seed.json để TV2 phát triển
  và kiểm thử độc lập.
- DispatcherAvailability: bản thật khi tích hợp (S11), gọi capability check_availability
  của TV4 qua RequestDispatcher; TV2 không đọc Inventory Database trực tiếp.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Protocol

from src.procurement.errors import AvailabilityLookupError

SEED_PATH = Path(__file__).resolve().parents[2] / "data" / "products" / "inventory_seed.json"


class AvailabilityProvider(Protocol):
    def available_quantity(self, product_id: str) -> int:
        """Số lượng khả dụng = on_hand - reserved.

        Bản thật: SKU không tồn tại hoặc lỗi DB/integrity phải raise, KHÔNG chuyển thành 0.
        """
        ...


class SeedAvailability:
    """Bản giả: available = on_hand - reserved từ inventory_seed.json (chỉ đọc)."""

    def __init__(self, path: Path = SEED_PATH) -> None:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self._available = {
            row["product_id"]: max(row["on_hand"] - row["reserved"], 0) for row in data["inventory"]
        }

    def available_quantity(self, product_id: str) -> int:
        return self._available.get(product_id, 0)  # Seed/mock: SKU chưa có trong seed được xem là không có tồn


Dispatch = Callable[..., dict[str, Any]]


class DispatcherAvailability:
    """AvailabilityProvider gọi TV4 qua Dispatcher: dispatch("check_availability", ...).

    - Lỗi của TV4 (ProductNotFoundError, InventoryDataIntegrityError, lỗi DB) được propagate
      nguyên vẹn khi gọi check() cho Product người dùng yêu cầu.
    - available_quantity() dùng cho SKU ứng viên của Substitution: ứng viên không có trong
      Inventory là lỗi dữ liệu giữa Product Dataset và DB -> AvailabilityLookupError,
      không coi là hết hàng.
    """

    def __init__(self, dispatch: Dispatch) -> None:
        self._dispatch = dispatch

    def check(self, product_id: str, quantity: int) -> dict[str, Any]:
        """Kết quả check_availability đầy đủ của TV4 (on_hand, reserved, available, shortage, ...)."""
        result = self._dispatch("check_availability", {"product_id": product_id, "quantity": quantity})
        availability = result.get("availability") if isinstance(result, dict) else None
        available = availability.get("available") if isinstance(availability, dict) else None
        if isinstance(available, bool) or not isinstance(available, int) or available < 0:
            raise AvailabilityLookupError(product_id, f"check_availability trả dữ liệu sai dạng: {result!r}")
        return availability

    def available_quantity(self, product_id: str) -> int:
        from src.inventory.service import ProductNotFoundError   # chỉ import kiểu exception của TV4
        try:
            return self.check(product_id, 1)["available"]
        except ProductNotFoundError as exc:
            raise AvailabilityLookupError(product_id, "SKU có trong Product Dataset nhưng không có trong Inventory") from exc
