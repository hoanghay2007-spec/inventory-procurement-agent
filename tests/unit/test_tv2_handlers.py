"""Test tích hợp S11: 3 capability TV2 trên RequestDispatcher thật, TV4 được thay bằng handler giả.

Không cần MySQL hay Ollama: check_availability / reserve_stock là handler giả đăng ký vào cùng
Dispatcher (đúng ranh giới: TV2 chỉ gọi TV4 qua Dispatcher), NLU chạy rule-based.
"""
from datetime import datetime, timedelta, timezone

import pytest

from src.common.handler import RequestDispatcher
from src.inventory.service import InventoryDataIntegrityError, ProductNotFoundError
from src.procurement.errors import AvailabilityLookupError, ClarificationRequired, ProcurementInfeasibleError
from src.procurement.handlers import TV2_CAPABILITIES, register_tv2_handlers, unregister_tv2_handlers
from src.procurement.offer_source import DatasetOfferSource, RemoteAgentOfferSource
from src.reservation.exceptions import InsufficientStockError

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)          # thứ Tư; "thứ 6" = 11/12
STOCK = {"PHY-LAB-01": 18, "CALC-570VN": 5, "CALC-580VNX": 20, "CALC-VN570": 15,
         "CALC-BASIC": 50, "TXT-MATH-01": 3, "PEN-BLUE-TL": 200, "LABCOAT-L": 0}


class FakeTV4:
    """check_availability / reserve_stock giả, ghi lại mọi lần gọi."""

    def __init__(self, stock=None, reserve_error=None, availability_error=None):
        self.stock = dict(STOCK if stock is None else stock)
        self.reserve_error = reserve_error
        self.availability_error = availability_error
        self.availability_calls: list[dict] = []
        self.reserve_calls: list[tuple[dict, str | None]] = []

    def check_availability(self, data):
        self.availability_calls.append(dict(data))
        if self.availability_error is not None:
            raise self.availability_error
        product_id, quantity = data["product_id"], data["quantity"]
        if product_id not in self.stock:
            raise ProductNotFoundError(product_id)
        available = self.stock[product_id]
        return {"availability": {
            "product_id": product_id, "requested_quantity": quantity, "on_hand": available + 2,
            "reserved": 2, "available": available, "shortage": max(0, quantity - available),
            "procurement_required": quantity > available}}

    def reserve_stock(self, data, *, idempotency_key=None):
        self.reserve_calls.append((dict(data), idempotency_key))
        if self.reserve_error is not None:
            raise self.reserve_error
        return {"reservation": {"reservation_id": "res-001", "product_id": data["product_id"],
                                "quantity": data["quantity"], "status": "HELD"}}


def make(tv4=None, offer_source=None, register_tv4=True):
    dispatcher = RequestDispatcher()
    tv4 = tv4 or FakeTV4()
    if register_tv4:
        dispatcher.register("check_availability", tv4.check_availability)
        dispatcher.register("reserve_stock", tv4.reserve_stock)
    register_tv2_handlers(dispatcher, clock=lambda: NOW, use_llm=False, offer_source=offer_source)
    return dispatcher, tv4


def structured(**overrides):
    data = {"product": "PHY-LAB-01", "quantity": 10}
    data.update(overrides)
    return data


def deadline(days):
    return (NOW + timedelta(days=days)).isoformat()


# ---------- Đăng ký / lifecycle ----------

def test_three_capabilities_no_longer_mock():
    dispatcher, _ = make()
    for capability in TV2_CAPABILITIES:
        assert dispatcher.has_handler(capability)
    result = dispatcher.dispatch("process_inventory_request", structured())
    assert result.get("result") != "MOCK" and "availability" in result


def test_unregister_removes_only_tv2():
    dispatcher, _ = make()
    unregister_tv2_handlers(dispatcher)
    assert not any(dispatcher.has_handler(c) for c in TV2_CAPABILITIES)
    assert dispatcher.has_handler("check_availability") and dispatcher.has_handler("reserve_stock")
    assert dispatcher.dispatch("build_procurement_plan", {})["result"] == "MOCK"


def test_double_registration_rejected_without_overwriting():
    dispatcher, _ = make()
    before = dispatcher._handlers["process_inventory_request"]
    with pytest.raises(RuntimeError, match="không ghi đè"):
        register_tv2_handlers(dispatcher, use_llm=False)
    assert dispatcher._handlers["process_inventory_request"] is before


def test_register_again_after_unregister():
    dispatcher, _ = make()
    unregister_tv2_handlers(dispatcher)
    register_tv2_handlers(dispatcher, clock=lambda: NOW, use_llm=False)
    assert all(dispatcher.has_handler(c) for c in TV2_CAPABILITIES)


# ---------- process_inventory_request: Structured Request ----------

def test_enough_stock_without_reservation():
    dispatcher, tv4 = make()
    r = dispatcher.dispatch("process_inventory_request", structured(quantity=10))
    assert r["availability"]["available"] == 18 and r["reservation"] is None
    assert r["procurement_plan"] is None and r["substitution"] is None
    assert tv4.availability_calls == [{"product_id": "PHY-LAB-01", "quantity": 10}]
    assert tv4.reserve_calls == []


def test_enough_stock_with_reservation_passes_idempotency_key_unchanged():
    dispatcher, tv4 = make()
    r = dispatcher.dispatch("process_inventory_request", structured(quantity=18, require_reservation=True),
                            idempotency_key="key-abc-123")
    assert r["reservation"]["status"] == "HELD"
    assert tv4.reserve_calls == [({"product_id": "PHY-LAB-01", "quantity": 18}, "key-abc-123")]


@pytest.mark.parametrize("key", [None, "", "   "])
def test_reservation_without_idempotency_key_rejected(key):
    dispatcher, tv4 = make()
    with pytest.raises(ValueError, match="Idempotency-Key"):
        dispatcher.dispatch("process_inventory_request", structured(require_reservation=True), idempotency_key=key)
    assert tv4.reserve_calls == []


def test_shortage_never_reserves_and_builds_feasible_plan():
    dispatcher, tv4 = make()
    r = dispatcher.dispatch("process_inventory_request",
                            structured(quantity=30, require_reservation=True, deadline=deadline(3), budget=1_000_000),
                            idempotency_key="key-1")
    assert tv4.reserve_calls == []                       # không Partial Reservation
    assert r["reservation"] is None
    plan = r["procurement_plan"]
    assert plan["feasible"] and plan["shortage"] == 12
    assert plan["selected_supplier"]["supplier_id"] == "supplier-A" and plan["total_cost"] == 780000


def test_infeasible_procurement_raises_with_business_payload():
    dispatcher, tv4 = make()
    with pytest.raises(ProcurementInfeasibleError) as info:
        dispatcher.dispatch("process_inventory_request",
                            structured(quantity=30, require_reservation=True, deadline=deadline(3), budget=1))
    err = info.value
    assert err.error_code == "NO_FEASIBLE_PROCUREMENT"
    assert err.details == {"product_id": "PHY-LAB-01", "reason": "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS"}
    assert err.business_payload["availability"]["available"] == 18
    assert err.business_payload["availability"]["shortage"] == 12
    assert err.business_payload["procurement_plan"]["feasible"] is False
    assert err.business_payload["procurement_plan"]["reason"] == "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS"   # B thiếu hàng, C trễ, D stale, A/E vượt budget
    assert err.business_payload["procurement_plan"]["rejected_offers"]
    assert tv4.reserve_calls == []


def test_substitution_only_when_allowed():
    dispatcher, _ = make()
    without = dispatcher.dispatch("process_inventory_request", structured(product="CALC-570VN", quantity=10))
    assert without["substitution"] is None
    allowed = dispatcher.dispatch("process_inventory_request",
                                  structured(product="CALC-570VN", quantity=10, allow_substitute=True))
    sub = allowed["substitution"]
    assert [p["product_id"] for p in sub["suggested_products"]] == ["CALC-580VNX", "CALC-VN570"]
    assert sub["user_confirmation_required"] is True
    assert allowed["procurement_plan"]["feasible"] is True     # Substitution chỉ đề xuất, vẫn lập Procurement


@pytest.mark.parametrize("bad", [
    {"quantity": 10},                                    # thiếu product
    {"product": "PHY-LAB-01", "quantity": "10"},         # sai kiểu
    {"product": "PHY-LAB-01", "quantity": 0},
    {"product": "PHY-LAB-01", "quantity": 5, "deadline": "2026-12-11T17:00:00"},   # không timezone
    {"product": "PHY-LAB-01", "quantity": 5, "budget": 1.5},
    {"product": "PHY-LAB-01", "quantity": 5, "currency": "USD"},
])
def test_invalid_structured_request(bad):
    dispatcher, tv4 = make()
    with pytest.raises(ValueError):
        dispatcher.dispatch("process_inventory_request", bad)
    assert tv4.availability_calls == []                  # validate trước khi gọi TV4


def test_non_object_input_rejected():
    dispatcher, _ = make()
    with pytest.raises(ValueError):
        dispatcher.dispatch("process_inventory_request", ["PHY-LAB-01", 30])


# ---------- process_inventory_request: Natural Language Input ----------

def test_natural_language_input_becomes_structured_request():
    dispatcher, tv4 = make()
    r = dispatcher.dispatch("process_inventory_request",
                            {"text": "Tôi cần 30 cuốn PHY-LAB-01 trước 17h thứ 6, ngân sách 2 triệu"})
    req = r["structured_request"]
    assert (req["product"], req["quantity"], req["budget"]) == ("PHY-LAB-01", 30, 2_000_000)
    assert req["deadline"] == "2026-12-11T17:00:00+07:00"
    assert tv4.availability_calls == [{"product_id": "PHY-LAB-01", "quantity": 30}]
    assert r["procurement_plan"]["shortage"] == 12


def test_clarification_required_for_date_without_time():
    dispatcher, tv4 = make()
    with pytest.raises(ClarificationRequired) as info:
        dispatcher.dispatch("process_inventory_request", {"text": "Tôi cần 30 cuốn PHY-LAB-01 trước thứ 6"})
    err = info.value
    assert err.error_code == "INVALID_REQUEST"
    assert err.details["clarification"]["reason"] == "AMBIGUOUS_DEADLINE"
    assert err.details["clarification"]["clarification_question"]
    assert tv4.availability_calls == []                  # chưa rõ thì không gọi TV4


def test_clarification_required_for_missing_quantity():
    dispatcher, _ = make()
    with pytest.raises(ClarificationRequired) as info:
        dispatcher.dispatch("process_inventory_request", {"text": "Cho mình PHY-LAB-01"})
    assert info.value.details["clarification"]["reason"] == "MISSING_QUANTITY"


@pytest.mark.parametrize("bad", [{"text": ""}, {"text": "30 PHY-LAB-01", "quantity": 30}, {"text": 30}])
def test_invalid_natural_language_input(bad):
    dispatcher, _ = make()
    with pytest.raises(ValueError):
        dispatcher.dispatch("process_inventory_request", bad)


# ---------- Lỗi dependency ----------

def test_unknown_product_propagates_product_not_found():
    dispatcher, _ = make()
    for capability, data in [("process_inventory_request", structured(product="ABC-999")),
                             ("build_procurement_plan", {"product_id": "ABC-999", "quantity": 1})]:
        with pytest.raises(ProductNotFoundError):
            dispatcher.dispatch(capability, data)


@pytest.mark.parametrize("error", [InventoryDataIntegrityError("PHY-LAB-01"), RuntimeError("database unavailable")])
def test_inventory_errors_propagate_not_zero(error):
    dispatcher, tv4 = make(FakeTV4(availability_error=error))
    with pytest.raises(type(error)):
        dispatcher.dispatch("process_inventory_request", structured(quantity=30))


def test_reservation_failure_propagates():
    tv4 = FakeTV4(reserve_error=InsufficientStockError("PHY-LAB-01", 18, 10))   # bị giữ chỗ đồng thời
    dispatcher, _ = make(tv4)
    with pytest.raises(InsufficientStockError):
        dispatcher.dispatch("process_inventory_request", structured(quantity=18, require_reservation=True),
                            idempotency_key="key-1")
    assert len(tv4.reserve_calls) == 1                   # gọi đúng một lần, không retry, không đổi key


def test_substitute_candidate_missing_in_inventory_is_error_not_zero():
    stock = dict(STOCK)
    del stock["CALC-VN570"]                              # có trong Product Dataset, thiếu trong Inventory
    dispatcher, _ = make(FakeTV4(stock=stock))
    with pytest.raises(AvailabilityLookupError, match="CALC-VN570"):
        dispatcher.dispatch("suggest_substitute", {"product_id": "CALC-570VN", "quantity": 10})


def test_tv4_not_registered_is_error_not_zero():
    dispatcher, _ = make(register_tv4=False)            # check_availability trả MOCK
    with pytest.raises(AvailabilityLookupError):
        dispatcher.dispatch("process_inventory_request", structured())


def test_remote_offer_source_not_silently_empty():
    dispatcher, _ = make(offer_source=RemoteAgentOfferSource())
    with pytest.raises(NotImplementedError):
        dispatcher.dispatch("build_procurement_plan", {"product_id": "PHY-LAB-01", "quantity": 30})


# ---------- suggest_substitute ----------

def test_suggest_substitute_uses_tv4_availability():
    dispatcher, tv4 = make()
    r = dispatcher.dispatch("suggest_substitute", {"product_id": "CALC-570VN", "quantity": 16})
    assert [p["product_id"] for p in r["substitution"]["suggested_products"]] == ["CALC-580VNX"]
    assert {c["product_id"] for c in tv4.availability_calls} == {"CALC-580VNX", "CALC-VN570"}


def test_suggest_substitute_not_substitutable():
    dispatcher, _ = make()
    r = dispatcher.dispatch("suggest_substitute", {"product": "PHY-LAB-01", "quantity": 5})
    assert r["substitution"]["reason"] == "NOT_SUBSTITUTABLE" and r["substitution"]["suggested_products"] == []


@pytest.mark.parametrize("bad", [{"product_id": "CALC-570VN", "quantity": 0},
                                 {"product_id": "CALC-570VN", "quantity": True},
                                 {"product_id": "CALC-570VN", "quantity": 1, "limit": 4},
                                 {"product_id": "ZZZ-NOT-IN-DATASET", "quantity": 1},
                                 {"quantity": 1}])
def test_suggest_substitute_invalid_input(bad):
    dispatcher, _ = make()
    with pytest.raises(ValueError):
        dispatcher.dispatch("suggest_substitute", bad)


# ---------- build_procurement_plan ----------

def test_build_plan_no_shortage_returns_null_plan():
    dispatcher, _ = make()
    r = dispatcher.dispatch("build_procurement_plan", {"product_id": "PHY-LAB-01", "quantity": 18})
    assert r["procurement_plan"] is None and r["availability"]["shortage"] == 0


def test_build_plan_feasible_matches_dataset_scenario_sc1():
    dispatcher, _ = make()
    r = dispatcher.dispatch("build_procurement_plan", {"product_id": "PHY-LAB-01", "quantity": 30,
                                                       "deadline": deadline(3), "budget": 1_000_000})
    assert r["procurement_plan"]["selected_supplier"]["supplier_id"] == "supplier-A"
    assert r["procurement_plan"]["total_cost"] == 780000


def test_build_plan_infeasible_raises():
    dispatcher, _ = make()
    with pytest.raises(ProcurementInfeasibleError) as info:
        dispatcher.dispatch("build_procurement_plan", {"product_id": "LABCOAT-L", "quantity": 5})
    assert info.value.details["reason"] == "NO_OFFERS"
    assert info.value.business_payload["procurement_plan"]["reason"] == "NO_OFFERS"


@pytest.mark.parametrize("bad", [{"product_id": "PHY-LAB-01", "quantity": 30, "deadline": "2026-12-11"},
                                 {"product_id": "PHY-LAB-01", "quantity": 30, "deadline": "ngày mai"},
                                 {"product_id": "PHY-LAB-01", "quantity": 30, "budget": True},
                                 {"product_id": "PHY-LAB-01", "quantity": 30, "budget": -1},
                                 {"product_id": " ", "quantity": 30}])
def test_build_plan_invalid_input(bad):
    dispatcher, _ = make()
    with pytest.raises(ValueError):
        dispatcher.dispatch("build_procurement_plan", bad)


def test_offer_source_is_injected_and_planner_independent_of_it():
    class OneOffer:
        def __init__(self):
            self.calls = []

        def get_offers(self, product_id, now):
            self.calls.append((product_id, now))
            return [{"supplier_id": "supplier-Z", "product_id": product_id, "price": 1000,
                     "available_stock": 100, "lead_time": 0, "timestamp": now.isoformat(),
                     "TTL": 3600, "source_agent": "test-agent"}]

    source = OneOffer()
    dispatcher, _ = make(offer_source=source)
    r = dispatcher.dispatch("build_procurement_plan", {"product_id": "PHY-LAB-01", "quantity": 30})
    assert r["procurement_plan"]["selected_supplier"]["supplier_id"] == "supplier-Z"
    assert source.calls == [("PHY-LAB-01", NOW)]


def test_dataset_offer_source_returns_contract_fields_only():
    offers = DatasetOfferSource().get_offers("PHY-LAB-01", NOW)
    assert offers and all(set(o) == {"supplier_id", "product_id", "price", "available_stock",
                                     "lead_time", "timestamp", "TTL", "source_agent"} for o in offers)
