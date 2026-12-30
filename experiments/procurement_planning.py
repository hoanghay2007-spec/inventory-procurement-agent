"""Thực nghiệm 7.8 – Procurement Planning Experiment (Owner: TV2).

Chạy Procurement Planner (src/procurement/planner.py) trên:
  A. 10 kịch bản có nhãn trong data/suppliers/supplier_offers.json (Offer sinh bằng Mock Supplier);
  B. các ca Offer không hợp lệ dựng tay (invalid offer bị loại, không làm hỏng Offer khác);
và đo:
  1. Correctness: feasible, selected_supplier, total_cost, reason, lý do loại từng Supplier so với nhãn.
  2. Order invariance: hoán vị thứ tự Offer đầu vào, kết quả phải giống hệt (ranking deterministic).
  3. Explainability: plan khả thi có selected_supplier; plan không khả thi có reason hợp lệ;
     mọi phần tử rejected_offers có ít nhất một reason.
  4. Latency của build_procurement_plan (pure business logic, không gồm network/LLM).

Một giá trị NOW cố định để kết quả lặp lại được. Không gọi network, Registry, Broker hay DB.

Chạy:  python -m experiments.procurement_planning
Kết quả: experiments/results/procurement_planning.json và procurement_planning.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import platform
import random
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.procurement.mock_offers import generate_offers, load_dataset
from src.procurement.planner import build_procurement_plan

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)
RESULTS_DIR = Path(__file__).resolve().parent / "results"
INFEASIBLE_CODES = {
    "NO_OFFERS", "NO_VALID_OFFERS", "ALL_OFFERS_STALE", "INSUFFICIENT_SUPPLIER_STOCK",
    "NO_SUPPLIER_MEETS_DEADLINE", "NO_SUPPLIER_WITHIN_BUDGET", "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS",
}

# Kịch bản dataset -> nhóm kiểm thử của mục 7.8 trong khung báo cáo.
SCENARIO_TAGS: dict[str, list[str]] = {
    "SC1": ["multiple_offers", "insufficient_stock", "missed_deadline", "over_budget", "stale_offer"],
    "SC2": ["tie_condition"],
    "SC3": ["stale_offer"],
    "SC4": ["mixed_constraints"],
    "SC5": ["no_offers"],
    "SC6": ["future_timestamp"],
    "SC7": ["duplicate"],
    "SC8": ["conflict"],
    "SC9": ["superseded"],
    "SC10": ["boundary_deadline"],
}


def _base_offer(**overrides: Any) -> dict[str, Any]:
    data = {
        "supplier_id": "supplier-A", "product_id": "PHY-LAB-01", "price": 65000,
        "available_stock": 50, "lead_time": 2,
        "timestamp": (NOW - timedelta(hours=1)).isoformat(), "TTL": 86400,
        "source_agent": "mock-supplier-agent",
    }
    data.update(overrides)
    return data


def _without(field: str, **overrides: Any) -> dict[str, Any]:
    data = _base_offer(**overrides)
    data.pop(field)
    return data


def _legacy_names() -> dict[str, Any]:
    data = _base_offer(supplier_id="supplier-X7")
    data["unit_price"] = data.pop("price")
    return data


# Ca dựng tay: mỗi ca có một Offer tốt (supplier-OK) và một Offer sai; Offer sai phải bị
# loại với INVALID_OFFER và Offer tốt vẫn được chọn.
INVALID_CASES: list[tuple[str, dict[str, Any]]] = [
    ("INV1_negative_price", _base_offer(supplier_id="supplier-X1", price=-1)),
    ("INV2_zero_price", _base_offer(supplier_id="supplier-X2", price=0)),
    ("INV3_price_as_string", _base_offer(supplier_id="supplier-X3", price="65000")),
    ("INV4_float_stock", _base_offer(supplier_id="supplier-X4", available_stock=50.0)),
    ("INV5_missing_TTL", _without("TTL", supplier_id="supplier-X5")),
    ("INV6_naive_timestamp", _base_offer(supplier_id="supplier-X6", timestamp="2026-12-09T08:00:00")),
    ("INV7_legacy_field_names", _legacy_names()),
    ("INV8_not_an_object", "not-an-offer"),
]


def _plan_json(plan: Any) -> Any:
    return None if plan is None else plan.model_dump(mode="json")


def _reasons_by_supplier(plan_json: dict[str, Any]) -> dict[str, list[list[str]]]:
    out: dict[str, list[list[str]]] = {}
    for item in plan_json["rejected_offers"]:
        out.setdefault(item["supplier_id"], []).append(item["reasons"])
    return out


def _explainable(plan_json: dict[str, Any]) -> bool:
    if plan_json["feasible"] and plan_json["selected_supplier"] is None:
        return False
    if not plan_json["feasible"] and plan_json["reason"] not in INFEASIBLE_CODES:
        return False
    return all(len(item["reasons"]) >= 1 for item in plan_json["rejected_offers"])


def _order_invariant(args: tuple, offers: list[Any], permutations: int, rng: random.Random) -> bool:
    product_id, requested, available, deadline, budget = args
    reference = _plan_json(build_procurement_plan(product_id, requested, available, offers, NOW, deadline, budget))
    for _ in range(permutations):
        shuffled = offers[:]
        rng.shuffle(shuffled)
        again = _plan_json(build_procurement_plan(product_id, requested, available, shuffled, NOW, deadline, budget))
        if again != reference:
            return False
    return True


def _latency_ms(args: tuple, offers: list[Any], repeats: int) -> list[float]:
    product_id, requested, available, deadline, budget = args
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        build_procurement_plan(product_id, requested, available, offers, NOW, deadline, budget)
        samples.append((time.perf_counter() - start) * 1000)
    return samples


def _percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile; p=0 returns the minimum observation."""
    import math

    if not values:
        raise ValueError("percentile requires at least one observation")
    if not 0 <= p <= 100:
        raise ValueError("percentile p must be between 0 and 100")
    ordered = sorted(values)
    if p == 0:
        return ordered[0]
    rank = math.ceil((p / 100) * len(ordered))
    return ordered[max(0, rank - 1)]


def run_dataset_scenario(scenario: dict[str, Any], dataset: dict[str, Any],
                         permutations: int, repeats: int, rng: random.Random) -> dict[str, Any]:
    offers = generate_offers(scenario["product_id"], NOW, dataset=dataset)["offers"]
    deadline = NOW + timedelta(days=scenario["deadline_days_from_now"])
    args = (scenario["product_id"], scenario["requested_quantity"], scenario["available_quantity"],
            deadline, scenario["budget"])
    plan = _plan_json(build_procurement_plan(*args[:3], offers, NOW, args[3], args[4]))
    expected = scenario["expected"]

    checks = {"feasible": plan["feasible"] is expected["feasible"]}
    if expected["feasible"]:
        selected = plan["selected_supplier"] or {}
        checks["selected_supplier"] = selected.get("supplier_id") == expected["selected_supplier"]
        checks["total_cost"] = plan["total_cost"] == expected["total_cost"]
    else:
        checks["reason"] = plan["reason"] == expected["reason"]
    actual_rejected = _reasons_by_supplier(plan)
    for supplier_id, reasons in expected.get("rejected", {}).items():
        checks[f"rejected:{supplier_id}"] = reasons in actual_rejected.get(supplier_id, [])

    samples = _latency_ms(args, offers, repeats)
    return {
        "case_id": scenario["id"],
        "group": "dataset",
        "tags": SCENARIO_TAGS.get(scenario["id"], []),
        "product_id": scenario["product_id"],
        "input_offers": len(offers),
        "expected": expected,
        "actual": {
            "feasible": plan["feasible"],
            "selected_supplier": (plan["selected_supplier"] or {}).get("supplier_id"),
            "total_cost": plan["total_cost"],
            "reason": plan["reason"],
            "rejected": [[r["supplier_id"], r["reasons"]] for r in plan["rejected_offers"]],
        },
        "checks": checks,
        "correct": all(checks.values()),
        "order_invariant": _order_invariant(args, offers, permutations, rng),
        "explainable": _explainable(plan),
        "latency_ms": {"p50": statistics.median(samples), "p95": _percentile(samples, 95),
                       "max": max(samples), "runs": repeats},
    }


def run_invalid_case(case_id: str, bad: Any, permutations: int, repeats: int,
                     rng: random.Random) -> dict[str, Any]:
    good = _base_offer(supplier_id="supplier-OK")
    offers = [bad, good]
    args = ("PHY-LAB-01", 30, 18, NOW + timedelta(days=3), None)
    try:
        plan = _plan_json(build_procurement_plan(*args[:3], offers, NOW, args[3], args[4]))
        crashed = None
    except Exception as exc:                          # thực nghiệm phải ghi lại, không dừng giữa chừng
        plan, crashed = None, f"{type(exc).__name__}: {exc}"

    checks: dict[str, bool] = {"no_crash": crashed is None}
    if plan is not None:
        selected = (plan["selected_supplier"] or {}).get("supplier_id")
        checks["good_offer_selected"] = plan["feasible"] and selected == "supplier-OK"
        invalid = [r for r in plan["rejected_offers"] if r["reasons"] == ["INVALID_OFFER"]]
        checks["bad_offer_rejected_as_INVALID_OFFER"] = len(invalid) == 1
        checks["invalid_timestamp_is_null"] = all(r["timestamp"] is None for r in invalid)
    samples = _latency_ms(args, offers, repeats) if crashed is None else []
    return {
        "case_id": case_id,
        "group": "invalid_offer",
        "tags": ["invalid_offer"],
        "product_id": "PHY-LAB-01",
        "input_offers": len(offers),
        "expected": {"feasible": True, "selected_supplier": "supplier-OK", "rejected": "INVALID_OFFER"},
        "actual": None if plan is None else {
            "feasible": plan["feasible"],
            "selected_supplier": (plan["selected_supplier"] or {}).get("supplier_id"),
            "rejected": [[r["supplier_id"], r["reasons"]] for r in plan["rejected_offers"]],
        },
        "error": crashed,
        "checks": checks,
        "correct": all(checks.values()),
        "order_invariant": crashed is None and _order_invariant(args, offers, permutations, rng),
        "explainable": plan is not None and _explainable(plan),
        "latency_ms": None if not samples else {
            "p50": statistics.median(samples), "p95": _percentile(samples, 95),
            "max": max(samples), "runs": repeats},
    }


def summarize(cases: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [c["latency_ms"]["p95"] for c in cases if c["latency_ms"]]
    coverage: dict[str, list[str]] = {}
    for c in cases:
        for tag in c["tags"]:
            coverage.setdefault(tag, []).append(c["case_id"])
    n = len(cases)
    return {
        "cases": n,
        "correct": sum(c["correct"] for c in cases),
        "order_invariant": sum(c["order_invariant"] for c in cases),
        "explainable": sum(c["explainable"] for c in cases),
        "correct_rate": sum(c["correct"] for c in cases) / n,
        "worst_case_p95_latency_ms": max(latencies) if latencies else None,
        "coverage": coverage,
        "failed_cases": [c["case_id"] for c in cases if not (c["correct"] and c["order_invariant"] and c["explainable"])],
    }


def write_outputs(result: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "procurement_planning.json"
    csv_path = out_dir / "procurement_planning.csv"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:     # utf-8-sig: Excel đọc đúng tiếng Việt
        writer = csv.writer(f)
        writer.writerow(["case_id", "group", "tags", "input_offers", "expected_feasible", "actual_feasible",
                         "expected_selected", "actual_selected", "expected_total_cost", "actual_total_cost",
                         "expected_reason", "actual_reason", "correct", "order_invariant", "explainable",
                         "p50_ms", "p95_ms"])
        for c in result["cases"]:
            exp, act, lat = c["expected"], c["actual"] or {}, c["latency_ms"] or {}
            writer.writerow([
                c["case_id"], c["group"], " ".join(c["tags"]), c["input_offers"],
                exp.get("feasible"), act.get("feasible"),
                exp.get("selected_supplier"), act.get("selected_supplier"),
                exp.get("total_cost"), act.get("total_cost"),
                exp.get("reason"), act.get("reason"),
                c["correct"], c["order_invariant"], c["explainable"],
                round(lat["p50"], 4) if lat else "", round(lat["p95"], 4) if lat else "",
            ])
    return json_path, csv_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Thực nghiệm 7.8 – Procurement Planning")
    parser.add_argument("--permutations", type=int, default=50, help="số hoán vị thứ tự Offer mỗi ca")
    parser.add_argument("--repeats", type=int, default=1000, help="số lần chạy mỗi ca để đo latency")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=RESULTS_DIR)
    ns = parser.parse_args(argv)
    # Planner ghi log WARNING cho mỗi conflict/duplicate; tắt khi chạy lặp để không làm sai số đo latency.
    logging.getLogger("src.procurement").setLevel(logging.ERROR)

    rng = random.Random(ns.seed)
    dataset = load_dataset()
    cases = [run_dataset_scenario(s, dataset, ns.permutations, ns.repeats, rng)
             for s in dataset["test_scenarios"]]
    cases += [run_invalid_case(cid, bad, ns.permutations, ns.repeats, rng) for cid, bad in INVALID_CASES]

    result = {
        "experiment": "7.8 Procurement Planning",
        "now": NOW.isoformat(),
        "dataset_version": dataset.get("version"),
        "settings": {"permutations": ns.permutations, "repeats": ns.repeats, "seed": ns.seed},
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "summary": summarize(cases),
        "cases": cases,
    }
    json_path, csv_path = write_outputs(result, ns.out)

    s = result["summary"]
    print(f"{'case':<26}{'correct':>9}{'order':>7}{'explain':>9}{'p95 ms':>10}")
    for c in cases:
        p95 = f"{c['latency_ms']['p95']:.4f}" if c["latency_ms"] else "-"
        print(f"{c['case_id']:<26}{str(c['correct']):>9}{str(c['order_invariant']):>7}"
              f"{str(c['explainable']):>9}{p95:>10}")
    print(f"\nĐúng: {s['correct']}/{s['cases']} | order-invariant: {s['order_invariant']}/{s['cases']} | "
          f"explainable: {s['explainable']}/{s['cases']} | P95 xấu nhất: {s['worst_case_p95_latency_ms']:.4f} ms")
    print(f"Ca lỗi: {s['failed_cases'] or 'không có'}")
    print(f"Đã ghi: {json_path}\n        {csv_path}")
    return 0 if not s["failed_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
