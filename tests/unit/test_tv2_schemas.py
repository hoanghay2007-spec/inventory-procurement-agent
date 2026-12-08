"""Unit test cho schema của TV2 (AI/NLU, Supplier Offer, Procurement Plan)."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.ai.schemas import Clarification, NaturalLanguageInput, StructuredRequest
from src.procurement.schemas import ProcurementPlan, SupplierOffer, SupplierOfferResponse

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)


def offer_data(**overrides) -> dict:
    """Supplier Offer hợp lệ mẫu; overrides để sửa từng field."""
    data = {
        "supplier_id": "supplier-A",
        "product_id": "PHY-LAB-01",
        "price": 65000,
        "available_stock": 50,
        "lead_time": 2,
        "timestamp": "2026-12-08T08:00:00Z",
        "TTL": 86400,
        "source_agent": "mock-supplier-agent",
    }
    data.update(overrides)
    return data


# ---------- StructuredRequest ----------

def test_structured_request_defaults():
    req = StructuredRequest(product="PHY-LAB-01", quantity=30)
    assert req.currency == "VND"
    assert req.allow_substitute is False
    assert req.require_reservation is False
    assert req.constraints == {}
    assert req.deadline is None and req.budget is None


@pytest.mark.parametrize("quantity", [0, -5, "30", 30.5])
def test_structured_request_rejects_bad_quantity(quantity):
    with pytest.raises(ValidationError):
        StructuredRequest(product="PHY-LAB-01", quantity=quantity)


def test_structured_request_budget_zero_is_allowed():
    assert StructuredRequest(product="PHY-LAB-01", quantity=1, budget=0).budget == 0


def test_structured_request_rejects_negative_budget_and_other_currency():
    with pytest.raises(ValidationError):
        StructuredRequest(product="PHY-LAB-01", quantity=1, budget=-1)
    with pytest.raises(ValidationError):
        StructuredRequest(product="PHY-LAB-01", quantity=1, currency="USD")


def test_structured_request_rejects_deadline_without_timezone():
    with pytest.raises(ValidationError):
        StructuredRequest(product="PHY-LAB-01", quantity=1, deadline="2026-12-20T17:00:00")


def test_structured_request_has_no_intent_field():
    with pytest.raises(ValidationError):
        StructuredRequest(product="PHY-LAB-01", quantity=1, intent="reserve_stock")


def test_natural_language_input_rejects_mixed_payload():
    assert NaturalLanguageInput(text="Tôi cần 30 cuốn").text == "Tôi cần 30 cuốn"
    with pytest.raises(ValidationError):
        NaturalLanguageInput(text="Tôi cần 30 cuốn", product="PHY-LAB-01", quantity=30)
    with pytest.raises(ValidationError):
        NaturalLanguageInput(text="")


def test_clarification_valid():
    c = Clarification(reason="AMBIGUOUS_PRODUCT", missing_fields=["product"],
                      clarification_question="Bạn cần tài liệu Vật lý 1, 2 hay 3?",
                      candidates=["PHY-LAB-01", "PHY-LAB-02", "PHY-LAB-03"])
    assert len(c.candidates) == 3


# ---------- SupplierOffer ----------

def test_offer_valid_and_helpers():
    offer = SupplierOffer(**offer_data())
    assert offer.expires_at == datetime(2026, 12, 9, 8, 0, tzinfo=timezone.utc)
    assert offer.is_fresh(NOW)
    assert not offer.is_future(NOW)
    assert offer.estimated_delivery(NOW) == NOW + timedelta(days=2)
    assert offer.identity_key() == ("mock-supplier-agent", "supplier-A", "PHY-LAB-01",
                                    datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc))


def test_offer_stale_exactly_at_expiry():
    offer = SupplierOffer(**offer_data())
    assert offer.is_fresh(offer.expires_at) is False


def test_offer_future_timestamp_tolerance():
    within = SupplierOffer(**offer_data(timestamp="2026-12-08T09:04:00Z"))
    beyond = SupplierOffer(**offer_data(timestamp="2026-12-08T09:06:00Z"))
    assert within.is_future(NOW) is False
    assert beyond.is_future(NOW) is True


def test_offer_timestamp_in_other_timezone_is_compared_in_utc():
    offer = SupplierOffer(**offer_data(timestamp="2026-12-08T15:00:00+07:00"))
    assert offer.timestamp == datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("field,value", [
    ("price", 0), ("price", "65000"), ("price", 65000.5),
    ("available_stock", -1), ("lead_time", -1), ("TTL", 0),
    ("supplier_id", ""), ("source_agent", ""), ("timestamp", "2026-12-08T08:00:00"),
])
def test_offer_rejects_invalid_values(field, value):
    with pytest.raises(ValidationError):
        SupplierOffer(**offer_data(**{field: value}))


@pytest.mark.parametrize("legacy", ["unit_price", "lead_time_days", "ttl_seconds"])
def test_offer_rejects_legacy_field_names(legacy):
    data = offer_data()
    mapping = {"unit_price": "price", "lead_time_days": "lead_time", "ttl_seconds": "TTL"}
    data[legacy] = data.pop(mapping[legacy])
    with pytest.raises(ValidationError):
        SupplierOffer(**data)


def test_offer_ignores_extra_fields():
    offer = SupplierOffer(**offer_data(age_seconds=3600, note="x"))
    assert not hasattr(offer, "age_seconds")


def test_identical_offers_have_same_identity_key():
    a = SupplierOffer(**offer_data())
    b = SupplierOffer(**offer_data())
    c = SupplierOffer(**offer_data(price=60000))
    assert a == b
    assert a.identity_key() == c.identity_key() and a != c   # cùng khóa, khác nội dung = conflict


def test_supplier_offer_response_allows_empty_list():
    assert SupplierOfferResponse(offers=[]).offers == []
    with pytest.raises(ValidationError):
        SupplierOfferResponse(offer=[])


# ---------- ProcurementPlan ----------

def feasible_plan(**overrides) -> dict:
    data = {
        "product_id": "PHY-LAB-01",
        "requested_quantity": 30,
        "available_quantity": 18,
        "shortage": 12,
        "feasible": True,
        "selected_supplier": {
            "supplier_id": "supplier-A", "source_agent": "mock-supplier-agent",
            "quantity": 12, "price": 65000, "total_cost": 780000, "lead_time": 2,
            "estimated_delivery": "2026-12-10T09:00:00Z",
            "offer_timestamp": "2026-12-08T08:00:00Z",
        },
        "total_cost": 780000,
        "reason": None,
        "rejected_offers": [{"supplier_id": "supplier-B", "source_agent": "mock-supplier-agent",
                             "timestamp": "2026-12-08T08:00:00Z",
                             "reasons": ["INSUFFICIENT_STOCK"]}],
    }
    data.update(overrides)
    return data


def infeasible_plan(**overrides) -> dict:
    data = feasible_plan(feasible=False, selected_supplier=None, total_cost=None,
                         reason="NO_SUPPLIER_MEETS_DEADLINE")
    data.update(overrides)
    return data


def test_plan_feasible_valid():
    assert ProcurementPlan(**feasible_plan()).total_cost == 780000


def test_plan_infeasible_valid():
    assert ProcurementPlan(**infeasible_plan()).reason == "NO_SUPPLIER_MEETS_DEADLINE"


@pytest.mark.parametrize("overrides", [
    {"shortage": 10},
    {"selected_supplier": None},
    {"reason": "NO_OFFERS"},
    {"total_cost": 700000},
])
def test_plan_feasible_inconsistent_rejected(overrides):
    with pytest.raises(ValidationError):
        ProcurementPlan(**feasible_plan(**overrides))


def test_plan_infeasible_without_reason_rejected():
    with pytest.raises(ValidationError):
        ProcurementPlan(**infeasible_plan(reason=None))


def test_plan_rejects_unknown_reason_code():
    with pytest.raises(ValidationError):
        ProcurementPlan(**infeasible_plan(reason="SOMETHING_ELSE"))


def test_rejected_offer_needs_at_least_one_reason():
    plan = feasible_plan()
    plan["rejected_offers"][0]["reasons"] = []
    with pytest.raises(ValidationError):
        ProcurementPlan(**plan)
