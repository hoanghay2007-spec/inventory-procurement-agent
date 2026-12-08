"""Minimal CLI client for the Inventory & Procurement Planning Agent.

Covers the TV1 "Frontend/Client tối giản" requirement from pccv-htpt.docx:
send a request, show availability / substitution / procurement result /
reservation status / error / partial result / trace id.

Usage examples
--------------

    python -m src.client.cli health

    python -m src.client.cli call check_availability \\
        --input src/client/samples/check_availability.json

    python -m src.client.cli call reserve_stock \\
        --input src/client/samples/reserve_stock.json \\
        --idempotency-key demo-key-1

    # Free-typed input instead of a sample file:
    python -m src.client.cli call search_product --product "may tinh" --quantity 1

This intentionally does NOT implement natural-language parsing: turning
free text into a Structured Request is TV2's AI/NLU job
(structured-request.md, section 8 "Ownership"). This client only sends
already-structured input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .api_client import (
    DEFAULT_BASE_URL,
    SIDE_EFFECT_CAPABILITIES,
    AgentError,
    InventoryAgentClient,
)
from .display import format_error, format_result
from .envelope import new_id

RESERVATION_ID_CAPABILITIES = frozenset({"fulfill_reservation", "cancel_reservation"})
PRODUCT_QUANTITY_CAPABILITIES = frozenset(
    {
        "process_inventory_request",
        "check_availability",
        "reserve_stock",
        "build_procurement_plan",
    }
)


def _is_positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def validate_input_data(capability: str, data: Any) -> dict[str, Any]:
    """Validate structured input for the selected capability before sending."""
    if not isinstance(data, dict):
        raise ValueError("Input payload must be a JSON object")

    for flag in ("allow_substitute", "require_reservation"):
        if flag in data and not isinstance(data[flag], bool):
            raise ValueError(f"Field '{flag}' must be a boolean")

    if "budget" in data and data["budget"] is not None:
        budget = data["budget"]
        if isinstance(budget, bool) or not isinstance(budget, (int, float)) or budget < 0:
            raise ValueError("Field 'budget' must be a non-negative number")

    if capability in RESERVATION_ID_CAPABILITIES:
        res_id = data.get("reservation_id")
        if not isinstance(res_id, str) or not res_id.strip():
            raise ValueError(f"Capability '{capability}' requires a non-empty 'reservation_id'")
        return data

    if capability == "search_product":
        has_query = any(
            isinstance(data.get(k), str) and data[k].strip()
            for k in ("product", "keyword", "query")
        )
        if not has_query:
            raise ValueError(
                "Capability 'search_product' requires a non-empty 'product' (or 'keyword'/'query')"
            )
        if "quantity" in data and data["quantity"] is not None:
            if not _is_positive_int(data["quantity"]):
                raise ValueError("Field 'quantity' must be an integer > 0")
        return data

    # Product-based capabilities (structured-request.md)
    product = data.get("product")
    if not isinstance(product, str) or not product.strip():
        raise ValueError(f"Capability '{capability}' requires a non-empty 'product'")

    if capability in PRODUCT_QUANTITY_CAPABILITIES:
        if not _is_positive_int(data.get("quantity")):
            raise ValueError(
                f"Capability '{capability}' requires 'quantity' as an integer > 0"
            )
    elif "quantity" in data and data["quantity"] is not None:
        if not _is_positive_int(data["quantity"]):
            raise ValueError("Field 'quantity' must be an integer > 0")

    return data


def _load_input(args: argparse.Namespace) -> dict[str, Any]:
    if args.input:
        path = Path(args.input)
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"Cannot read --input file '{args.input}': {exc}") from exc

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON in --input file '{args.input}': {exc}") from exc

        return validate_input_data(args.capability, data)

    data: dict[str, Any] = {}
    if args.product is not None:
        data["product"] = args.product
    if args.quantity is not None:
        data["quantity"] = args.quantity
    if args.allow_substitute:
        data["allow_substitute"] = True
    if args.require_reservation:
        data["require_reservation"] = True
    if args.reservation_id is not None:
        data["reservation_id"] = args.reservation_id

    return validate_input_data(args.capability, data)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m src.client.cli")
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"Inventory Agent base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--agent-id", default="inventory-agent", help="Envelope 'to' (default: inventory-agent)"
    )
    parser.add_argument(
        "--client-id", default="cli-client", help="Envelope 'from' (default: cli-client)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="GET /health")

    call = sub.add_parser("call", help="POST /agent for one capability")
    call.add_argument(
        "capability",
        choices=sorted(
            {
                "process_inventory_request",
                "search_product",
                "check_availability",
                "reserve_stock",
                "fulfill_reservation",
                "cancel_reservation",
                "suggest_substitute",
                "build_procurement_plan",
            }
        ),
    )
    call.add_argument("--input", help="Path to a JSON file with payload.input")
    call.add_argument("--product", help="Structured Request field: product")
    call.add_argument("--quantity", type=int, help="Structured Request field: quantity")
    call.add_argument("--reservation-id", help="For fulfill/cancel reservation capabilities")
    call.add_argument(
        "--allow-substitute", action="store_true", help="Structured Request field: allow_substitute"
    )
    call.add_argument(
        "--require-reservation",
        action="store_true",
        help="Structured Request field: require_reservation",
    )
    call.add_argument(
        "--idempotency-key",
        help="Reuse to demo replay/conflict behaviour; default is a fresh key per call",
    )
    call.add_argument("--conversation-id", help="Keep stable across a multi-step workflow demo")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    client = InventoryAgentClient(
        base_url=args.base_url, agent_id=args.agent_id, client_id=args.client_id
    )
    try:
        if args.command == "health":
            try:
                print(json.dumps(client.health(), indent=2, ensure_ascii=False))
                return 0
            except AgentError as exc:
                print(format_error(exc))
                return 1

        try:
            input_data = _load_input(args)
        except ValueError as exc:
            print(f"INPUT ERROR: {exc}", file=sys.stderr)
            return 2

        idempotency_key = args.idempotency_key
        if idempotency_key is None and args.capability in SIDE_EFFECT_CAPABILITIES:
            idempotency_key = new_id("idem")
            print(f"(generated idempotency key: {idempotency_key})", file=sys.stderr)

        try:
            result = client.call(
                args.capability,
                input_data,
                idempotency_key=idempotency_key,
                conversation_id=args.conversation_id,
            )
            print(format_result(result))
            return 0
        except AgentError as exc:
            print(format_error(exc))
            return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())