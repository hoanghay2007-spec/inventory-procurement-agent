"""Nguồn số lượng khả dụng (available) cho Substitution.

Availability thực tế thuộc module Inventory của TV4. File này có:
- AvailabilityProvider: interface TV2 cần (Product -> số lượng khả dụng).
- SeedAvailability: bản giả đọc data/products/inventory_seed.json để TV2 phát triển
  và kiểm thử độc lập; sẽ được thay bằng hàm thật của TV4 khi tích hợp (S11).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

SEED_PATH = Path(__file__).resolve().parents[2] / "data" / "products" / "inventory_seed.json"


class AvailabilityProvider(Protocol):
    def available_quantity(self, product_id: str) -> int:
        """Số lượng khả dụng = on_hand - reserved; 0 nếu SKU không tồn tại. Lỗi DB/integrity phải được propagate, không chuyển thành 0."""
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
