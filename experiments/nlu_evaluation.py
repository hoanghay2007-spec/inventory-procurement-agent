"""Thực nghiệm 7.7 – NLU: rule-based so với LLM (Ollama) (Owner: TV2).

Chạy src.ai.nlu.parse_request trên bộ câu có nhãn data/samples/nlu_eval_sentences.json
ở hai chế độ:
  - rule_based: use_llm=False;
  - llm: use_llm=True, OllamaClient.from_env() (OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT).
    Nguyên tắc "LLM đề xuất, code kiểm chứng": LLM lỗi/timeout -> tự fallback về luật.

Chỉ số:
  1. Exact match: toàn bộ kết quả đúng nhãn (đủ field, hoặc đúng lý do clarification).
  2. Trên các câu có nhãn request: tỷ lệ hệ thống trả lời (answer rate) và độ chính xác
     từng field trên những câu đã trả lời (hỏi lại thì không tính là trả lời).
  3. Phân loại lỗi theo mức an toàn:
       correct              – đúng nhãn
       safe_clarification   – lẽ ra hiểu được nhưng hệ thống hỏi lại (an toàn, kém tiện)
       wrong_clarification  – hỏi lại nhưng sai lý do
       wrong_value          – trả request với field sai (KHÔNG an toàn: hành động sai)
       missed_clarification – lẽ ra phải hỏi lại nhưng lại trả request (KHÔNG an toàn)
  4. Latency P50/P95/max; số lần LLM lỗi (fallback); cold start của lần gọi LLM đầu tiên.

NOW cố định (theo file nhãn) để quy đổi "thứ 6", "ngày mai" lặp lại được.

Chạy:  python -m experiments.nlu_evaluation                  (cả hai chế độ, cần Ollama)
       python -m experiments.nlu_evaluation --modes rule_based (không cần Ollama)
Kết quả: experiments/results/nlu_evaluation.json và nlu_evaluation.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import platform
import statistics
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from src.ai.catalog import ProductCatalog
from src.ai.nlu import parse_request

ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = ROOT / "data" / "samples" / "nlu_eval_sentences.json"
RESULTS_DIR = Path(__file__).resolve().parent / "results"
REQUEST_FIELDS = ("product", "quantity", "deadline", "budget", "allow_substitute", "require_reservation")
UNSAFE = ("wrong_value", "missed_clarification")


def load_cases(path: Path = DATASET_PATH) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _actual(result: Any) -> dict[str, Any]:
    if result.clarification is not None:
        return {"type": "clarification", "reason": result.clarification.reason,
                "candidates": result.clarification.candidates}
    req = result.request.model_dump(mode="json")
    return {"type": "request", **{f: req[f] for f in REQUEST_FIELDS}}


def _same_deadline(expected: str | None, actual: str | None) -> bool:
    if expected is None or actual is None:
        return expected is actual
    return datetime.fromisoformat(expected) == datetime.fromisoformat(actual)


def compare(expected: dict[str, Any], actual: dict[str, Any]) -> tuple[str, dict[str, bool]]:
    """Trả (outcome, đúng/sai từng field)."""
    if expected["type"] == "clarification":
        if actual["type"] == "request":
            return "missed_clarification", {}
        return ("correct" if actual["reason"] == expected["reason"] else "wrong_clarification"), {}
    if actual["type"] == "clarification":
        return "safe_clarification", {f: False for f in REQUEST_FIELDS}
    fields = {f: (_same_deadline(expected[f], actual[f]) if f == "deadline" else expected[f] == actual[f])
              for f in REQUEST_FIELDS}
    return ("correct" if all(fields.values()) else "wrong_value"), fields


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


def run_mode(mode: str, dataset: dict[str, Any], catalog: ProductCatalog, llm: Any = None) -> dict[str, Any]:
    now = datetime.fromisoformat(dataset["now"].replace("Z", "+00:00"))
    use_llm = mode == "llm"
    cold_start: dict[str, Any] | None = None
    if use_llm:                                   # lần gọi đầu có thể phải nạp model (cold start)
        warm = parse_request("Tôi cần 1 cuốn PHY-LAB-01", now=now, llm=llm, use_llm=True, catalog=catalog)
        # Nếu warm-up hết OLLAMA_TIMEOUT thì latency chỉ là timeout, không phải thời gian nạp model thật.
        cold_start = {"latency_ms": warm.latency_ms, "method": warm.method, "llm_error": warm.llm_error}

    rows = []
    for case in dataset["cases"]:
        started = time.perf_counter()
        result = parse_request(case["text"], now=now, llm=llm, use_llm=use_llm, catalog=catalog)
        wall_ms = (time.perf_counter() - started) * 1000
        actual = _actual(result)
        outcome, fields = compare(case["expected"], actual)
        rows.append({"id": case["id"], "group": case["group"], "text": case["text"],
                     "expected": case["expected"], "actual": actual, "outcome": outcome, "fields": fields,
                     "method": result.method, "llm_error": result.llm_error,
                     "latency_ms": round(wall_ms, 2), "notes": result.notes})

    latencies = [r["latency_ms"] for r in rows]
    request_rows = [r for r in rows if r["expected"]["type"] == "request"]
    answered = [r for r in request_rows if r["actual"]["type"] == "request"]
    field_accuracy = {f: sum(r["fields"][f] for r in answered) / len(answered)
                      for f in REQUEST_FIELDS} if answered else {}
    by_group: dict[str, dict[str, int]] = {}
    for r in rows:
        g = by_group.setdefault(r["group"], {"cases": 0, "correct": 0})
        g["cases"] += 1
        g["correct"] += r["outcome"] == "correct"
    outcomes = {k: sum(r["outcome"] == k for r in rows)
                for k in ("correct", "safe_clarification", "wrong_clarification", *UNSAFE)}
    return {
        "mode": mode,
        "summary": {
            "cases": len(rows),
            "exact_match": outcomes["correct"],
            "exact_match_rate": outcomes["correct"] / len(rows),
            "outcomes": outcomes,
            "unsafe_errors": sum(outcomes[k] for k in UNSAFE),
            "request_cases": len(request_rows),
            "answered_request_cases": len(answered),
            "answer_rate": len(answered) / len(request_rows) if request_rows else None,
            "field_accuracy_when_answered": field_accuracy,
            "by_group": by_group,
            "llm_used": sum(r["method"] == "llm" for r in rows),
            "llm_fallbacks": sum(r["llm_error"] is not None for r in rows),
            "latency_ms": {"p50": statistics.median(latencies), "p95": _percentile(latencies, 95),
                           "max": max(latencies)},
            "cold_start": cold_start,
        },
        "cases": rows,
    }


def write_outputs(result: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, csv_path = out_dir / "nlu_evaluation.json", out_dir / "nlu_evaluation.csv"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["mode", "id", "group", "text", "expected_type", "expected", "actual_type",
                         "actual", "outcome", "method", "llm_error", "latency_ms"])
        for mode in result["modes"]:
            for r in mode["cases"]:
                exp, act = r["expected"], r["actual"]
                show = lambda d: d["reason"] if d["type"] == "clarification" else \
                    " | ".join(f"{k}={d[k]}" for k in REQUEST_FIELDS)
                writer.writerow([mode["mode"], r["id"], r["group"], r["text"], exp["type"], show(exp),
                                 act["type"], show(act), r["outcome"], r["method"], r["llm_error"] or "",
                                 r["latency_ms"]])
    return json_path, csv_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Thực nghiệm 7.7 – NLU rule-based vs LLM")
    parser.add_argument("--modes", nargs="+", choices=["rule_based", "llm"], default=["rule_based", "llm"])
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--out", type=Path, default=RESULTS_DIR)
    ns = parser.parse_args(argv)
    logging.getLogger("src.ai").setLevel(logging.ERROR)      # cảnh báo fallback đã được đếm trong kết quả

    dataset = load_cases(ns.dataset)
    catalog = ProductCatalog.load()
    modes = [run_mode(m, dataset, catalog) for m in ns.modes]
    result = {
        "experiment": "7.7 NLU – rule-based vs LLM",
        "now": dataset["now"],
        "dataset": str(ns.dataset.relative_to(ROOT)) if ns.dataset.is_relative_to(ROOT) else str(ns.dataset),
        "settings": {"ollama_base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
                     "ollama_model": os.getenv("OLLAMA_MODEL", "qwen2.5:3b"),
                     "ollama_timeout": os.getenv("OLLAMA_TIMEOUT", "20")},
        "environment": {"python": platform.python_version(), "platform": platform.platform()},
        "modes": modes,
    }
    json_path, csv_path = write_outputs(result, ns.out)

    for m in modes:
        s = m["summary"]
        print(f"\n=== {m['mode']} ===")
        print(f"{'id':<5}{'group':<20}{'outcome':<22}{'method':<12}{'ms':>9}")
        for r in m["cases"]:
            print(f"{r['id']:<5}{r['group']:<20}{r['outcome']:<22}{r['method']:<12}{r['latency_ms']:>9.1f}")
        print(f"Exact match: {s['exact_match']}/{s['cases']} ({s['exact_match_rate']:.0%}) | "
              f"lỗi không an toàn: {s['unsafe_errors']} | outcomes: {s['outcomes']}")
        print(f"Câu request được trả lời: {s['answered_request_cases']}/{s['request_cases']} | "
              "độ chính xác field khi trả lời: "
              + ", ".join(f"{k}={v:.0%}" for k, v in s["field_accuracy_when_answered"].items()))
        print(f"Latency P50={s['latency_ms']['p50']:.1f} ms, P95={s['latency_ms']['p95']:.1f} ms, "
              f"max={s['latency_ms']['max']:.1f} ms | LLM dùng: {s['llm_used']}, fallback: {s['llm_fallbacks']}"
              + (f" | cold start: {s['cold_start']['latency_ms']:.0f} ms ({s['cold_start']['method']}"
                 + (f", lỗi: {s['cold_start']['llm_error']}" if s['cold_start']['llm_error'] else "") + ")"
                 if s["cold_start"] is not None else ""))
        if m["mode"] == "llm" and s["llm_fallbacks"] == s["cases"]:
            print("CẢNH BÁO: mọi câu đều fallback – Ollama chưa chạy hoặc sai OLLAMA_BASE_URL/OLLAMA_MODEL.")
    print(f"\nĐã ghi: {json_path}\n        {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
