"""Sinh Supplier Offer từ dataset cho Mock Supplier và kiểm thử.

Chỉ dùng development/test; không phải real cross-team integration.
Owner: TV2 (data + offer logic). Service shell của Mock Supplier: TV3.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DATASET_PATH = Path(__file__).resolve().parents[2] / "data" / "suppliers" / "supplier_offers.json"
OFFER_FIELDS = ("supplier_id", "product_id", "price", "available_stock", "lead_time", "TTL")


def load_dataset(path: Path = DATASET_PATH) -> dict[str, Any]:
    """Đọc supplier_offers.json (UTF-8) và kiểm tra cấu trúc top-level."""
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, dict) or not isinstance(data.get("offer_templates"), list):
        raise ValueError("Supplier dataset phải chứa offer_templates dạng list")
    return data


def generate_offers(
    product_id: str,
    now: datetime,
    source_agent: str = "mock-supplier-agent",
    dataset: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Trả payload {offers: [...]} gồm đúng 8 field của contract.

    timestamp = now - age_seconds; age_seconds và test_note không được gửi ra ngoài.
    Một giá trị now cho cả request để các Offer trùng có cùng timestamp.
    """
    if not isinstance(product_id, str) or not product_id.strip():
        raise ValueError("product_id phải là chuỗi không rỗng")
    if not isinstance(source_agent, str) or not source_agent.strip():
        raise ValueError("source_agent phải là chuỗi không rỗng")
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now phải là datetime có timezone")

    data = dataset if dataset is not None else load_dataset()
    if not isinstance(data, dict) or not isinstance(data.get("offer_templates"), list):
        raise ValueError("Supplier dataset phải chứa offer_templates dạng list")

    # Normalize once so timestamp output is UTC and timezone-independent.
    now_utc = now.astimezone(timezone.utc)
    offers: list[dict[str, Any]] = []
    for index, template in enumerate(data["offer_templates"]):
        if not isinstance(template, dict):
            raise ValueError(f"offer_templates[{index}] phải là object")
        if template.get("product_id") != product_id:
            continue
        missing = [field for field in OFFER_FIELDS if field not in template]
        if missing:
            raise ValueError("offer_templates[{}] thiếu field: {}".format(index, ", ".join(missing)))
        age_seconds = template.get("age_seconds")
        if isinstance(age_seconds, bool) or not isinstance(age_seconds, int):
            raise ValueError(f"offer_templates[{index}].age_seconds phải là số nguyên")

        offer = {field: template[field] for field in OFFER_FIELDS}
        timestamp = now_utc - timedelta(seconds=age_seconds)
        offer["timestamp"] = timestamp.isoformat().replace("+00:00", "Z")
        offer["source_agent"] = source_agent.strip()
        offers.append(offer)
    return {"offers": offers}
