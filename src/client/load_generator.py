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
    # the rest replay the stored response -- idempotency.md section 4):
    python -m src.client.load_generator \\
        --capability reserve_stock --product PHY-LAB-01 --quantity 1 \\
        --concurrency 20 --idempotency-mode shared

This script only drives the Agent API as a normal client; it measures HTTP
latency and status/error distribution and is NOT a substitute for TV4's
database-level invariant checks.
"""
from __future__ import annotations

import argparse
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from .api_client import (
    DEFAULT_BASE_URL,
    SIDE_EFFECT_CAPABILITIES,
    AgentError,
    InventoryAgentClient,
)
from .envelope import new_id

LOAD_CAPABILITIES = (
    "reserve_stock",
    "fulfill_reservation",
    "cancel_reservation",
    "check_availability",
)


@dataclass
class CallOutcome:
    ok: bool
    status: str
    error_code: str | None
    latency_ms: float


def validate_load_params(
    *,
    capability: str,
    product: str,
    quantity: int,
    concurrency: int,
    idempotency_mode: str,
    reservation_id: Optional[str] = None,
) -> None:
    """Validate load-generator parameters before dispatching requests."""
    if capability not in LOAD_CAPABILITIES:
        raise ValueError(f"Unsupported capability for load test: {capability!r}")
    if isinstance(concurrency, bool) or not isinstance(concurrency, int) or concurrency <= 0:
        raise ValueError("concurrency must be a positive integer (> 0)")
    if idempotency_mode not in ("unique", "shared"):
        raise ValueError("idempotency_mode must be 'unique' or 'shared'")

    if capability in ("reserve_stock", "check_availability"):
        if not isinstance(product, str) or not product.strip():
            raise ValueError(f"Capability '{capability}' requires a non-empty product")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError(f"Capability '{capability}' requires quantity > 0")
    else:
        if not isinstance(reservation_id, str) or not reservation_id.strip():
            raise ValueError(f"Capability '{capability}' requires a non-empty --reservation-id")


def build_payload(
    capability: str,
    *,
    product: str,
    quantity: int,
    reservation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Build capability-specific payload matching the API/Structured Request contract."""
    if capability == "reserve_stock":
        return {
            "product": product.strip(),
            "quantity": quantity,
            "require_reservation": True,
        }
    if capability == "check_availability":
        return {
            "product": product.strip(),
            "quantity": quantity,
        }
    if capability in ("fulfill_reservation", "cancel_reservation"):
        assert reservation_id is not None
        return {"reservation_id": reservation_id.strip()}
    raise ValueError(f"Unsupported capability: {capability!r}")


def _run_one(
    base_url: str,
    agent_id: str,
    client_id: str,
    capability: str,
    input_data: dict[str, Any],
    idempotency_key: str | None,
    transport: httpx.BaseTransport | None = None,
) -> CallOutcome:
    with InventoryAgentClient(
        base_url=base_url,
        agent_id=agent_id,
        client_id=client_id,
        transport=transport,
    ) as client:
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
    reservation_id: Optional[str] = None,
    transport: Optional[httpx.BaseTransport] = None,
) -> list[CallOutcome]:
    validate_load_params(
        capability=capability,
        product=product,
        quantity=quantity,
        concurrency=concurrency,
        idempotency_mode=idempotency_mode,
        reservation_id=reservation_id,
    )
    input_data = build_payload(
        capability,
        product=product,
        quantity=quantity,
        reservation_id=reservation_id,
    )

    is_side_effect = capability in SIDE_EFFECT_CAPABILITIES
    shared_key = new_id("idem") if (is_side_effect and idempotency_mode == "shared") else None

    def _key_for_attempt() -> str | None:
        if not is_side_effect:
            return None
        return shared_key if idempotency_mode == "shared" else new_id("idem")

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
                _key_for_attempt(),
                transport,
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
        "\nNote: this tool reports HTTP-layer status/latency only. With real TV4 handlers\n"
        "wired, TV4 must independently verify the DB invariant (0 <= reserved <= on_hand)\n"
        "and durable idempotency persistence."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.client.load_generator")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--agent-id", default="inventory-agent")
    parser.add_argument("--client-id", default="load-generator")
    parser.add_argument(
        "--capability",
        default="reserve_stock",
        choices=list(LOAD_CAPABILITIES),
    )
    parser.add_argument("--product", default="PHY-LAB-01")
    parser.add_argument("--quantity", type=int, default=1)
    parser.add_argument("--reservation-id", default=None)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument(
        "--idempotency-mode",
        choices=["unique", "shared"],
        default="unique",
        help="'unique': every request gets its own key. "
        "'shared': every request reuses the same key (idempotency replay test).",
    )
    args = parser.parse_args(argv)

    try:
        outcomes = run_load(
            base_url=args.base_url,
            agent_id=args.agent_id,
            client_id=args.client_id,
            capability=args.capability,
            product=args.product,
            quantity=args.quantity,
            concurrency=args.concurrency,
            idempotency_mode=args.idempotency_mode,
            reservation_id=args.reservation_id,
        )
    except ValueError as exc:
        parser.error(str(exc))

    print_summary(outcomes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())