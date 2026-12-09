"""Sinh Supplier Offer từ dataset cho Mock Supplier và kiểm thử.

Chỉ dùng development/test; không phải real cross-team integration.
Owner: TV2 (data + offer logic). Service shell của Mock Supplier: TV3.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

DATASET_PATH = Path(__file__).resolve().parents[2] / "data" / "suppliers" / "supplier_offers.json"
OFFER_FIELDS = ("supplier_id", "product_id", "price", "available_stock", "lead_time", "TTL")


def load_dataset(path: Path = DATASET_PATH) -> dict[str, Any]:
    """Đọc supplier_offers.json (UTF-8)."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def generate_offers(
    product_id: str,
    now: datetime,
    source_agent: str = "mock-supplier-agent",
    dataset: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Trả payload {"offers": [...]} gồm đúng 8 field của contract.

    timestamp = now - age_seconds; age_seconds và test_note không được gửi ra ngoài.
    Một giá trị `now` cho cả request để các Offer trùng có cùng timestamp.
    """
    data = dataset if dataset is not None else load_dataset()
    offers = []
    for template in data["offer_templates"]:
        if template["product_id"] != product_id:
            continue
        offer = {field: template[field] for field in OFFER_FIELDS}
        timestamp = now - timedelta(seconds=template["age_seconds"])
        offer["timestamp"] = timestamp.isoformat()
        offer["source_agent"] = source_agent
        offers.append(offer)
    return {"offers": offers}
