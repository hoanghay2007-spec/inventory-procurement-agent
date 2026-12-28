"""Unit test cho Procurement Planner (S5)."""
from datetime import datetime, timedelta, timezone

import pytest

from src.procurement.mock_offers import generate_offers, load_dataset
from src.procurement.planner import build_procurement_plan

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)


def offer(**overrides) -> dict:
    data = {
        "supplier_id": "supplier-A",
        "product_id": "PHY-LAB-01",
        "price": 65000,
        "available_stock": 50,
        "lead_time": 2,
        "timestamp": (NOW - timedelta(hours=1)).isoformat(),
        "TTL": 86400,
        "source_agent": "mock-supplier-agent",
    }
    data.update(overrides)
    return data


def plan(offers, requested=30, available=18, deadline_days=3, budget=None, product="PHY-LAB-01"):
    deadline = NOW + timedelta(days=deadline_days) if deadline_days is not None else None
    return build_procurement_plan(product, requested, available, offers, NOW, deadline, budget)


def reasons_of(p, supplier_id):
    return [r.reasons for r in p.rejected_offers if r.supplier_id == supplier_id]


# ---------- Shortage ----------

@pytest.mark.parametrize("available", [30, 40])
def test_no_plan_when_no_shortage(available):
    assert plan([offer()], requested=30, available=available) is None


def test_naive_datetime_rejected():
    with pytest.raises(ValueError):
        build_procurement_plan("PHY-LAB-01", 30, 18, [], datetime(2026, 12, 9, 9, 0))


# ---------- Feasibility ----------

def test_single_feasible_offer_selected():
    p = plan([offer()])
    assert p.feasible and p.selected_supplier.supplier_id == "supplier-A"
    assert p.total_cost == 65000 * 12
    assert p.selected_supplier.estimated_delivery == NOW + timedelta(days=2)


@pytest.mark.parametrize("overrides,deadline_days,budget,expected", [
    ({"product_id": "PHY-LAB-02"}, 3, None, ["PRODUCT_MISMATCH"]),
    ({"available_stock": 11}, 3, None, ["INSUFFICIENT_STOCK"]),
    ({"lead_time": 4}, 3, None, ["MISSES_DEADLINE"]),
    ({}, 3, 779999, ["OVER_BUDGET"]),
    ({"timestamp": (NOW - timedelta(days=2)).isoformat()}, 3, None, ["STALE_OFFER"]),
    ({"timestamp": (NOW + timedelta(minutes=6)).isoformat()}, 3, None, ["FUTURE_TIMESTAMP"]),
])
def test_offer_rejected_for_each_rule(overrides, deadline_days, budget, expected):
    p = plan([offer(**overrides)], deadline_days=deadline_days, budget=budget)
    assert not p.feasible
    assert reasons_of(p, "supplier-A") == [expected]


def test_boundaries_are_inclusive_where_contract_says_so():
    # stock đúng bằng shortage, giao đúng deadline, chi phí đúng bằng budget: vẫn khả thi
    p = plan([offer(available_stock=12, lead_time=3)], deadline_days=3, budget=780000)
    assert p.feasible


def test_future_timestamp_within_tolerance_is_accepted():
    assert plan([offer(timestamp=(NOW + timedelta(minutes=4)).isoformat())]).feasible


def test_stale_exactly_at_expiry():
    p = plan([offer(timestamp=(NOW - timedelta(seconds=86400)).isoformat())])
    assert reasons_of(p, "supplier-A") == [["STALE_OFFER"]]


def test_no_deadline_and_no_budget_means_no_limit():
    p = plan([offer(lead_time=30, price=10_000_000)], deadline_days=None, budget=None)
    assert p.feasible


def test_budget_zero_is_zero_budget_not_unlimited():
    assert not plan([offer()], budget=0).feasible


def test_invalid_offer_does_not_break_others():
    bad = offer(supplier_id="supplier-X", price=-1)
    p = plan([bad, offer()])
    assert p.feasible and p.selected_supplier.supplier_id == "supplier-A"
    assert reasons_of(p, "supplier-X") == [["INVALID_OFFER"]]


def test_legacy_field_names_are_invalid():
    legacy = offer()
    legacy["unit_price"] = legacy.pop("price")
    p = plan([legacy])
    assert not p.feasible and p.reason == "NO_VALID_OFFERS"


# ---------- Ranking ----------

def test_ranking_by_total_cost_then_lead_time_then_supplier_id():
    offers = [
        offer(supplier_id="supplier-C", price=60000, lead_time=1),
        offer(supplier_id="supplier-B", price=60000, lead_time=1),
        offer(supplier_id="supplier-A", price=60000, lead_time=2),
        offer(supplier_id="supplier-D", price=61000, lead_time=0),
    ]
    assert plan(offers).selected_supplier.supplier_id == "supplier-B"


def test_ranking_is_independent_of_input_order():
    offers = [offer(supplier_id=s, price=60000, lead_time=1) for s in ("supplier-C", "supplier-B")]
    assert plan(offers).selected_supplier.supplier_id == plan(offers[::-1]).selected_supplier.supplier_id


# ---------- Duplicate / conflict / superseded ----------

def test_duplicate_counted_once():
    p = plan([offer(), offer()])
    assert p.feasible and p.rejected_offers == []


def test_conflict_excludes_supplier():
    p = plan([offer(price=65000), offer(price=60000), offer(supplier_id="supplier-B", price=70000)])
    assert p.selected_supplier.supplier_id == "supplier-B"
    assert reasons_of(p, "supplier-A") == [["CONFLICTING_OFFER"]]


def test_newer_offer_supersedes_older():
    old = offer(price=50000, timestamp=(NOW - timedelta(hours=3)).isoformat())
    new = offer(price=65000)
    p = plan([old, new])
    assert p.selected_supplier.price == 65000
    assert reasons_of(p, "supplier-A") == [["SUPERSEDED"]]


def test_newest_conflicted_does_not_fall_back_to_older():
    old = offer(price=50000, timestamp=(NOW - timedelta(hours=3)).isoformat())
    p = plan([old, offer(price=65000), offer(price=60000)])
    assert not p.feasible and p.reason == "NO_VALID_OFFERS"


# ---------- Reason ----------

def test_reason_no_offers():
    assert plan([]).reason == "NO_OFFERS"


def test_reason_mixed_constraints():
    p = plan([offer(available_stock=1), offer(supplier_id="supplier-B", lead_time=9)])
    assert p.reason == "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS"


# ---------- 9 kịch bản trong data/suppliers/supplier_offers.json ----------

DATASET = load_dataset()


@pytest.mark.parametrize("scenario", DATASET["test_scenarios"], ids=lambda s: s["id"])
def test_dataset_scenario(scenario):
    payload = generate_offers(scenario["product_id"], NOW, dataset=DATASET)
    deadline = NOW + timedelta(days=scenario["deadline_days_from_now"])
    p = build_procurement_plan(
        scenario["product_id"], scenario["requested_quantity"], scenario["available_quantity"],
        payload["offers"], NOW, deadline, scenario["budget"],
    )
    expected = scenario["expected"]
    assert p.feasible is expected["feasible"]
    if expected["feasible"]:
        assert p.selected_supplier.supplier_id == expected["selected_supplier"]
        assert p.total_cost == expected["total_cost"]
    else:
        assert p.reason == expected["reason"]
    for supplier_id, reasons in expected.get("rejected", {}).items():
        assert reasons in reasons_of(p, supplier_id)


def test_mock_offers_only_contain_contract_fields():
    payload = generate_offers("PHY-LAB-01", NOW, dataset=DATASET)
    expected_fields = {"supplier_id", "product_id", "price", "available_stock",
                       "lead_time", "timestamp", "TTL", "source_agent"}
    assert payload["offers"] and all(set(o) == expected_fields for o in payload["offers"])

@pytest.mark.parametrize("requested,available,budget", [
    (0, 0, None),
    (10, -1, None),
    (10, 0, -1),
    (10, 0, True),
])
def test_invalid_planner_numeric_inputs_rejected(requested, available, budget):
    with pytest.raises(ValueError):
        build_procurement_plan(
            "PHY-LAB-01", requested, available, [offer()], NOW, None, budget
        )


def test_planner_rejects_non_list_offers():
    with pytest.raises(ValueError, match="offers"):
        build_procurement_plan("PHY-LAB-01", 30, 18, None, NOW)  # type: ignore[arg-type]


def test_mixed_invalid_and_constraint_rejections_classify_constraint_reason():
    p = plan(
        [
            offer(supplier_id="supplier-invalid", price=-10),
            offer(supplier_id="supplier-low-stock", available_stock=1),
        ]
    )
    assert not p.feasible
    assert p.reason == "INSUFFICIENT_SUPPLIER_STOCK"


def test_multiple_constraint_types_classify_as_all_constraints():
    p = plan(
        [
            offer(supplier_id="supplier-stock", available_stock=1),
            offer(supplier_id="supplier-deadline", lead_time=10),
        ]
    )
    assert p.reason == "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS"


def test_same_supplier_same_timestamp_conflict_is_order_independent():
    offers = [offer(price=65000), offer(price=60000)]
    first = plan(offers)
    second = plan(offers[::-1])
    assert first.reason == second.reason == "NO_VALID_OFFERS"
    assert reasons_of(first, "supplier-A") == reasons_of(second, "supplier-A")


def test_mock_offer_generator_validates_clock_and_source_agent():
    with pytest.raises(ValueError, match="timezone"):
        generate_offers("PHY-LAB-01", datetime(2026, 12, 9, 9, 0), dataset=DATASET)
    with pytest.raises(ValueError, match="source_agent"):
        generate_offers("PHY-LAB-01", NOW, source_agent=" ", dataset=DATASET)


def test_mock_offer_generator_emits_utc_timestamp_for_non_utc_now():
    local_now = NOW.astimezone(timezone(timedelta(hours=7)))
    payload = generate_offers("PHY-LAB-01", local_now, dataset=DATASET)
    assert payload["offers"][0]["timestamp"].endswith("Z")


def test_mock_offer_generator_rejects_malformed_template():
    malformed = {"offer_templates": [{"product_id": "PHY-LAB-01"}]}
    with pytest.raises(ValueError, match="thiếu field"):
        generate_offers("PHY-LAB-01", NOW, dataset=malformed)


# ---------- Contract v2 (procurement-plan.md mục 3, 4, 5.3, 5.4, 8) ----------

def summary(p):
    """(supplier_id, source_agent, reasons) theo đúng thứ tự trong rejected_offers."""
    return [(r.supplier_id, r.source_agent, r.reasons) for r in p.rejected_offers]


def test_one_offer_gets_all_four_feasibility_reasons():          # mục 8.3
    stale = (NOW - timedelta(days=2)).isoformat()
    p = plan([offer(timestamp=stale, available_stock=1, lead_time=9)], budget=1)
    assert reasons_of(p, "supplier-A") == [["STALE_OFFER", "INSUFFICIENT_STOCK", "MISSES_DEADLINE", "OVER_BUDGET"]]
    assert p.reason == "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS"


@pytest.mark.parametrize("offers,budget,expected", [               # mục 8.4: đủ 7 mã
    ([], None, "NO_OFFERS"),
    ([{"price": "x"}], None, "NO_VALID_OFFERS"),
    ([offer(timestamp=(NOW - timedelta(days=2)).isoformat()),
      offer(supplier_id="supplier-B", timestamp=(NOW - timedelta(days=3)).isoformat())], None, "ALL_OFFERS_STALE"),
    ([offer(available_stock=1), offer(supplier_id="supplier-B", available_stock=2)], None,
     "INSUFFICIENT_SUPPLIER_STOCK"),
    ([offer(lead_time=9), offer(supplier_id="supplier-B", lead_time=4)], None, "NO_SUPPLIER_MEETS_DEADLINE"),
    ([offer(), offer(supplier_id="supplier-B", price=70000)], 100000, "NO_SUPPLIER_WITHIN_BUDGET"),
    ([offer(available_stock=1, lead_time=9)], None, "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS"),
])
def test_every_infeasible_reason(offers, budget, expected):
    assert plan(offers, budget=budget).reason == expected


def test_rejected_only_before_step_6_is_no_valid_offers():
    p = plan([offer(timestamp=(NOW + timedelta(hours=1)).isoformat()), offer(product_id="PHY-LAB-02")])
    assert p.reason == "NO_VALID_OFFERS"


@pytest.mark.parametrize("skew,accepted", [                       # mục 8.5
    (timedelta(minutes=4, seconds=59), True),
    (timedelta(minutes=5), True),
    (timedelta(minutes=5, seconds=1), False),
])
def test_clock_skew_threshold(skew, accepted):
    p = plan([offer(timestamp=(NOW + skew).isoformat())])
    assert p.feasible is accepted
    if not accepted:
        assert reasons_of(p, "supplier-A") == [["FUTURE_TIMESTAMP"]]


def test_duplicate_same_instant_in_two_timezones_processed_once():  # mục 8.6
    ts = NOW - timedelta(hours=1)
    utc = offer(timestamp=ts.isoformat().replace("+00:00", "Z"))
    vn = offer(timestamp=ts.astimezone(timezone(timedelta(hours=7))).isoformat())
    p = plan([utc, vn])
    assert p.feasible and p.rejected_offers == []


def test_conflict_produces_exactly_one_rejected_element():       # mục 8.7
    p = plan([offer(price=65000), offer(price=60000), offer(price=61000)])
    assert summary(p) == [("supplier-A", "mock-supplier-agent", ["CONFLICTING_OFFER"])]


def test_future_offer_cannot_supersede_older_valid_offer():       # mục 3: bước 2 trước bước 5
    older = offer(price=65000)
    future = offer(price=50000, timestamp=(NOW + timedelta(hours=1)).isoformat())
    p = plan([future, older])
    assert p.feasible and p.selected_supplier.price == 65000
    assert reasons_of(p, "supplier-A") == [["FUTURE_TIMESTAMP"]]   # không có SUPERSEDED


def test_two_source_agents_same_supplier_do_not_supersede_each_other():   # mục 8.9
    a = offer(source_agent="agent-B", timestamp=(NOW - timedelta(hours=1)).isoformat())
    b = offer(source_agent="agent-A", timestamp=(NOW - timedelta(hours=3)).isoformat())
    for offers in ([a, b], [b, a]):
        p = plan(offers)
        assert p.rejected_offers == []                              # không ai bị SUPERSEDED
        assert p.selected_supplier.source_agent == "agent-A"        # hòa hết -> source_agent


def test_ranking_source_agent_is_last_tie_break():               # mục 8.11
    offers = [
        offer(supplier_id="supplier-B", source_agent="agent-A", price=60000),
        offer(supplier_id="supplier-A", source_agent="agent-Z", price=60000),
        offer(supplier_id="supplier-A", source_agent="agent-Y", price=60000),
    ]
    for order in (offers, offers[::-1]):
        s = plan(order).selected_supplier
        assert (s.supplier_id, s.source_agent) == ("supplier-A", "agent-Y")


def test_rejected_offers_full_content_and_order():               # mục 8.12
    old_ts = (NOW - timedelta(hours=3)).isoformat()
    offers = [
        {"price": "x"},                                                      # INVALID, không có supplier_id
        offer(supplier_id="supplier-C", available_stock=1),
        offer(supplier_id="supplier-B", price=60000),
        offer(supplier_id="supplier-B", price=61000),                        # conflict với dòng trên
        offer(supplier_id="supplier-A", source_agent="agent-2", lead_time=9),
        offer(supplier_id="supplier-A", source_agent="agent-1", price=50000, timestamp=old_ts),
        offer(supplier_id="supplier-A", source_agent="agent-1", product_id="PHY-LAB-02"),
        offer(supplier_id="supplier-A", source_agent="agent-1"),             # bản mới nhất, khả thi
    ]
    p = plan(offers)
    assert p.selected_supplier.source_agent == "agent-1" and p.selected_supplier.price == 65000
    assert summary(p) == [
        ("supplier-A", "agent-1", ["SUPERSEDED"]),            # timestamp cũ hơn
        ("supplier-A", "agent-1", ["PRODUCT_MISMATCH"]),
        ("supplier-A", "agent-2", ["MISSES_DEADLINE"]),
        ("supplier-B", "mock-supplier-agent", ["CONFLICTING_OFFER"]),
        ("supplier-C", "mock-supplier-agent", ["INSUFFICIENT_STOCK"]),
        (None, None, ["INVALID_OFFER"]),                      # null xếp sau cùng
    ]
    assert plan(offers[::-1]).rejected_offers == p.rejected_offers


def test_output_timestamps_are_utc():
    vn = timezone(timedelta(hours=7))
    p = plan([offer(timestamp=(NOW - timedelta(hours=1)).astimezone(vn).isoformat()),
              offer(supplier_id="supplier-B", available_stock=1,
                    timestamp=(NOW - timedelta(hours=1)).astimezone(vn).isoformat())])
    assert p.selected_supplier.offer_timestamp.utcoffset() == timedelta(0)
    assert all(r.timestamp.utcoffset() == timedelta(0) for r in p.rejected_offers)


def test_estimated_delivery_is_normalized_to_utc():
    local_now = NOW.astimezone(timezone(timedelta(hours=7)))
    local_deadline = local_now + timedelta(days=3)
    result = build_procurement_plan(
        "PHY-LAB-01", 30, 18, [offer()], local_now, local_deadline, None
    )
    assert result is not None and result.selected_supplier is not None
    assert result.selected_supplier.estimated_delivery.utcoffset() == timedelta(0)
    assert result.selected_supplier.estimated_delivery == NOW + timedelta(days=2)
