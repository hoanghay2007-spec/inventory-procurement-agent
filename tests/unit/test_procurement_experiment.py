"""Smoke test cho thực nghiệm 7.8: script chạy được, ghi đủ file, mọi ca đạt."""
import csv
import json

from experiments.procurement_planning import main


def test_experiment_runs_and_all_cases_pass(tmp_path):
    exit_code = main(["--repeats", "5", "--permutations", "5", "--out", str(tmp_path)])
    result = json.loads((tmp_path / "procurement_planning.json").read_text(encoding="utf-8"))
    summary = result["summary"]

    assert exit_code == 0
    assert summary["cases"] == 18                           # 10 kịch bản dataset + 8 ca invalid offer
    assert summary["failed_cases"] == []
    assert summary["correct"] == summary["order_invariant"] == summary["explainable"] == 18
    for tag in ("insufficient_stock", "missed_deadline", "over_budget", "stale_offer",
                "multiple_offers", "tie_condition", "invalid_offer"):
        assert summary["coverage"][tag], tag                # đủ nhóm kiểm thử của mục 7.8

    with open(tmp_path / "procurement_planning.csv", encoding="utf-8-sig") as f:
        assert len(list(csv.DictReader(f))) == 18


def test_nearest_rank_percentile_boundaries():
    from experiments.procurement_planning import _percentile

    values = list(range(1, 101))
    assert _percentile(values, 0) == 1
    assert _percentile(values, 50) == 50
    assert _percentile(values, 95) == 95
    assert _percentile(values, 100) == 100
