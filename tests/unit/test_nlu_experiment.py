"""Smoke test cho thực nghiệm 7.7 (chế độ rule_based, không cần Ollama)."""
import json

from experiments.nlu_evaluation import compare, load_cases, main


def test_dataset_is_well_formed():
    data = load_cases()
    ids = [c["id"] for c in data["cases"]]
    assert len(ids) == len(set(ids)) >= 40
    for case in data["cases"]:
        assert case["text"].strip() and case["expected"]["type"] in {"request", "clarification"}


def test_rule_based_run_writes_results_and_has_no_unsafe_errors(tmp_path):
    assert main(["--modes", "rule_based", "--out", str(tmp_path)]) == 0
    result = json.loads((tmp_path / "nlu_evaluation.json").read_text(encoding="utf-8"))
    summary = result["modes"][0]["summary"]
    assert summary["cases"] >= 40
    assert summary["unsafe_errors"] == 0          # luật không bao giờ đoán sai: hoặc đúng, hoặc hỏi lại
    assert (tmp_path / "nlu_evaluation.csv").exists()


def test_compare_classifies_safety():
    request = {"type": "request", "product": "P", "quantity": 1, "deadline": None, "budget": None,
               "allow_substitute": False, "require_reservation": False}
    clarify = {"type": "clarification", "reason": "MISSING_QUANTITY"}
    assert compare(request, dict(request))[0] == "correct"
    assert compare(request, {**request, "quantity": 2})[0] == "wrong_value"
    assert compare(request, clarify)[0] == "safe_clarification"
    assert compare(clarify, request)[0] == "missed_clarification"
    assert compare(clarify, {"type": "clarification", "reason": "AMBIGUOUS_DEADLINE"})[0] == "wrong_clarification"
    assert compare({**request, "deadline": "2026-12-11T17:00:00+07:00"},
                   {**request, "deadline": "2026-12-11T10:00:00Z"})[0] == "correct"   # cùng thời điểm


def test_nearest_rank_percentile_boundaries():
    from experiments.nlu_evaluation import _percentile

    values = list(range(1, 101))
    assert _percentile(values, 0) == 1
    assert _percentile(values, 50) == 50
    assert _percentile(values, 95) == 95
    assert _percentile(values, 100) == 100
