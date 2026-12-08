"""Concurrent request generator, to support TV4's concurrency testing.

From pccv-htpt.docx (TV1 "Load Generator"): send many concurrent requests
through the Agent API (never straight to the Database) so TV4 can observe
the Inventory invariant ``0 <= reserved <= on_hand`` under contention, and
TV3/TV4 can observe idempotency behaviour under a shared key.

Examples
--------

    # 20 concurrent reserve_stock calls for the same SKU, each with its own
    # idempotency key (expected: at most `available // quantity` succeed,
    # the rest get a business shortage/error -- never overbooking):
    python -m src.client.load_generator \\
        --capability reserve_stock --product PHY-LAB-01 --quantity 1 \\
        --concurrency 20

    # Same key reused by every request (expected: at most one side effect,
    # the rest replay the stored response -- idempotency.md section 3):
    python -m src.client.load_generator \\
        --capability reserve_stock --product PHY-LAB-01 --quantity 1 \\
        --concurrency 20 --idempotency-mode shared

This script only drives the Agent API as a normal client; it is not a
substitute for TV4's own database-level correctness tests.
"""
from __future__ import annotations

import argparse
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from .api_client import DEFAULT_BASE_URL, AgentError, InventoryAgentClient
from .envelope import new_id


@dataclass
class CallOutcome:
    ok: bool
    status: str
    error_code: str | None
    latency_ms: float


def _run_one(
    base_url: str,
    agent_id: str,
    client_id: str,
    capability: str,
    input_data: dict[str, Any],
    idempotency_key: str | None,
) -> CallOutcome:
    # One httpx.Client per worker call keeps this script simple (KISS) and
    # avoids sharing connection state across threads.
    with InventoryAgentClient(base_url=base_url, agent_id=agent_id, client_id=client_id) as client:
        started = time.perf_counter()
        try:
            result = client.call(capability, input_data, idempotency_key=idempotency_key)
            latency_ms = (time.perf_counter() - started) * 1000
            return CallOutcome(ok=True, status=result.status, error_code=None, latency_ms=latency_ms)
        except AgentError as exc:
            latency_ms = (time.perf_counter() - started) * 1000
            return CallOutcome(
                ok=False, status="ERROR", error_code=exc.error_code, latency_ms=latency_ms
            )


def run_load(
    *,
    base_url: str,
    agent_id: str,
    client_id: str,
    capability: str,
    product: str,
    quantity: int,
    concurrency: int,
    idempotency_mode: str,
) -> list[CallOutcome]:
    shared_key = new_id("idem") if idempotency_mode == "shared" else None
    input_data = {"product": product, "quantity": quantity, "require_reservation": True}

    outcomes: list[CallOutcome] = []
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [
            pool.submit(
                _run_one,
                base_url,
                agent_id,
                client_id,
                capability,
                input_data,
                shared_key if idempotency_mode == "shared" else new_id("idem"),
            )
            for _ in range(concurrency)
        ]
        for future in as_completed(futures):
            outcomes.append(future.result())
    return outcomes


def print_summary(outcomes: list[CallOutcome]) -> None:
    total = len(outcomes)
    status_counts = Counter(o.status for o in outcomes)
    error_counts = Counter(o.error_code for o in outcomes if o.error_code)
    latencies = sorted(o.latency_ms for o in outcomes)

    print(f"requests: {total}")
    print(f"by status: {dict(status_counts)}")
    if error_counts:
        print(f"by error_code: {dict(error_counts)}")
    if latencies:
        p95_index = max(0, int(len(latencies) * 0.95) - 1)
        print(
            "latency ms: "
            f"min={latencies[0]:.1f} "
            f"avg={statistics.mean(latencies):.1f} "
            f"p95={latencies[p95_index]:.1f} "
            f"max={latencies[-1]:.1f}"
        )
    print(
        "\nNote: with real TV4 handlers wired, 'by status' / 'by error_code' is what to\n"
        "check against the Inventory invariant and the idempotency contract -- this\n"
        "script only reports what the Agent API returned, it does not inspect the DB."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.client.load_generator")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--agent-id", default="inventory-agent")
    parser.add_argument("--client-id", default="load-generator")
    parser.add_argument(
        "--capability",
        default="reserve_stock",
        choices=["reserve_stock", "fulfill_reservation", "cancel_reservation", "check_availability"],
    )
    parser.add_argument("--product", default="PHY-LAB-01")
    parser.add_argument("--quantity", type=int, default=1)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument(
        "--idempotency-mode",
        choices=["unique", "shared"],
        default="unique",
        help="'unique': every request gets its own key. "
        "'shared': every request reuses the same key (idempotency replay test).",
    )
    args = parser.parse_args(argv)

    outcomes = run_load(
        base_url=args.base_url,
        agent_id=args.agent_id,
        client_id=args.client_id,
        capability=args.capability,
        product=args.product,
        quantity=args.quantity,
        concurrency=args.concurrency,
        idempotency_mode=args.idempotency_mode,
    )
    print_summary(outcomes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
