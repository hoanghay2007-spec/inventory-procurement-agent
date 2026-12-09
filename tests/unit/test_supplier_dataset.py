"""Kiểm tra cấu trúc data/suppliers/supplier_offers.json (dataset validation).

Chỉ kiểm tra dữ liệu, không chạy Procurement Planner. Kết quả mong đợi của
các scenario được kiểm chứng ở unit test của Planner.
"""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT / "data" / "suppliers" / "supplier_offers.json").read_text(encoding="utf-8"))
PRODUCTS = {p["product_id"] for p in json.loads(
    (ROOT / "data" / "products" / "products.json").read_text(encoding="utf-8"))["products"]}

TEMPLATE_FIELDS = {"supplier_id", "product_id", "price", "available_stock", "lead_time", "TTL", "age_seconds"}
ALLOWED_FIELDS = TEMPLATE_FIELDS | {"test_note"}
LEGACY_FIELDS = {"unit_price", "lead_time_days", "ttl_seconds", "offer_id", "version", "reliability",
                 "currency", "timestamp", "source_agent"}
TEMPLATES = DATA["offer_templates"]
SCENARIOS = DATA["test_scenarios"]


def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def test_root_metadata():
    assert DATA["currency"] == "VND"
    assert isinstance(DATA["version"], str)
    supplier_ids = [s["supplier_id"] for s in DATA["suppliers"]]
    assert len(supplier_ids) == len(set(supplier_ids))


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: f"{t['product_id']}-{t['supplier_id']}")
def test_template_fields_and_types(template):
    assert TEMPLATE_FIELDS <= set(template) <= ALLOWED_FIELDS
    assert not LEGACY_FIELDS & set(template)
    assert isinstance(template["supplier_id"], str) and template["supplier_id"]
    assert template["product_id"] in PRODUCTS
    assert is_int(template["price"]) and template["price"] > 0
    assert is_int(template["available_stock"]) and template["available_stock"] >= 0
    assert is_int(template["lead_time"]) and template["lead_time"] >= 0
    assert is_int(template["TTL"]) and template["TTL"] > 0
    assert is_int(template["age_seconds"])


def test_template_suppliers_are_declared():
    declared = {s["supplier_id"] for s in DATA["suppliers"]}
    assert {t["supplier_id"] for t in TEMPLATES} <= declared


def test_scenario_ids_unique_and_complete():
    ids = [s["id"] for s in SCENARIOS]
    assert len(ids) == len(set(ids))
    required = {"id", "product_id", "requested_quantity", "available_quantity",
                "deadline_days_from_now", "budget", "expected"}
    for s in SCENARIOS:
        assert required <= set(s)
        assert s["product_id"] in PRODUCTS
        assert s["requested_quantity"] > s["available_quantity"] >= 0
        expected = s["expected"]
        if expected["feasible"]:
            assert {"selected_supplier", "total_cost"} <= set(expected)
        else:
            assert "reason" in expected


def test_expected_suppliers_exist_in_templates():
    for s in SCENARIOS:
        suppliers = {t["supplier_id"] for t in TEMPLATES if t["product_id"] == s["product_id"]}
        expected = s["expected"]
        mentioned = set(expected.get("rejected", {})) | set(expected.get("not_rejected", []))
        if expected["feasible"]:
            mentioned.add(expected["selected_supplier"])
        assert mentioned <= suppliers, s["id"]


def _templates(product_id, supplier_id):
    return [t for t in TEMPLATES if t["product_id"] == product_id and t["supplier_id"] == supplier_id]


def _business(template):
    return {k: template[k] for k in ("price", "available_stock", "lead_time", "TTL")}


def test_sc7_duplicate_templates_are_identical():
    a1, a2 = _templates("TXT-PHY-02", "supplier-A")
    assert a1["age_seconds"] == a2["age_seconds"] and _business(a1) == _business(a2)


def test_sc8_conflict_templates_share_identity_but_differ():
    d1, d2 = _templates("PAPER-A4-80", "supplier-D")
    assert d1["age_seconds"] == d2["age_seconds"]
    assert _business(d1) != _business(d2)


def test_sc9_superseded_templates_have_different_age():
    newer, older = sorted(_templates("CALC-570VN", "supplier-E"), key=lambda t: t["age_seconds"])
    assert newer["age_seconds"] < older["age_seconds"]


def test_sc6_clock_skew_boundaries_present():
    ages = sorted(t["age_seconds"] for t in TEMPLATES if t["product_id"] == "REF-PHY-01" and t["age_seconds"] < 0)
    assert ages == [-1200, -301, -300, -299]
