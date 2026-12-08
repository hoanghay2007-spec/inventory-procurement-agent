"""Simple Fault Test Harness (pccv-htpt.docx: TV1, with TV3).

Per the doc, this is intentionally NOT a full network proxy -- just enough
to demo how the client behaves under three scenarios:

    offline    Agent process is not reachable at all.
    timeout    Agent does not respond within the client's timeout.
    duplicate  Same request (same Idempotency-Key) sent twice, to see
               replay vs. a second side effect.

Usage
-----

    python -m src.client.fault_harness offline
    python -m src.client.fault_harness timeout --base-url http://127.0.0.1:8000
    python -m src.client.fault_harness duplicate --base-url http://127.0.0.1:8000

Lost-reply / message-redelivery scenarios (Broker ack lost, response sent
but ACK fails) require cooperation from TV3's Broker transport and are out
of scope for a client-only harness -- see
docs/integration/implementation-status.md, "Broker duplicate delivery".
"""
from __future__ import annotations

import argparse

from .api_client import AgentError, InventoryAgentClient
from .display import format_error, format_result
from .envelope import new_id

SAMPLE_INPUT = {"product": "PHY-LAB-01", "quantity": 1, "require_reservation": True}


def scenario_offline(base_url: str) -> None:
    """Point the client at a port nothing listens on."""
    print(f"[offline] calling {base_url} (expected: nothing is listening there)")
    client = InventoryAgentClient(base_url=base_url, timeout=3.0, max_retries=1)
    try:
        client.call("check_availability", SAMPLE_INPUT)
        print("Unexpected: call succeeded. Is something really running there?")
    except AgentError as exc:
        print(format_error(exc))
    finally:
        client.close()


def scenario_timeout(base_url: str) -> None:
    """Use a near-zero timeout against a real (reachable) Agent."""
    print(f"[timeout] calling {base_url} with timeout=0.001s")
    client = InventoryAgentClient(base_url=base_url, timeout=0.001, max_retries=1)
    try:
        client.call("check_availability", SAMPLE_INPUT)
        print("Unexpected: call succeeded within 0.001s.")
    except AgentError as exc:
        print(format_error(exc))
    finally:
        client.close()


def scenario_duplicate(base_url: str) -> None:
    """Send the same side-effect request twice with the same Idempotency-Key."""
    key = new_id("idem")
    print(f"[duplicate] sending reserve_stock twice with Idempotency-Key={key}")
    client = InventoryAgentClient(base_url=base_url)
    try:
        for attempt in (1, 2):
            print(f"\n-- attempt {attempt} --")
            try:
                result = client.call("reserve_stock", SAMPLE_INPUT, idempotency_key=key)
                print(format_result(result))
            except AgentError as exc:
                print(format_error(exc))
        print(
            "\nExpected once TV4's idempotency store is wired: attempt 2 replays the "
            "stored response from attempt 1, with at most one business side effect "
            "(idempotency.md section 3). Today's MOCK handler cannot show that yet."
        )
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.client.fault_harness")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "scenario",
        choices=["offline", "timeout", "duplicate"],
    )
    args = parser.parse_args(argv)

    if args.scenario == "offline":
        # Ignore --base-url for this scenario: offline must target a port
        # that is guaranteed to refuse connections (a high, unprivileged
        # loopback port with nothing bound to it, rather than a very low
        # port number, which some environments silently drop instead of
        # refusing -- that looks like a hang, not "offline").
        scenario_offline("http://127.0.0.1:59999")
    elif args.scenario == "timeout":
        scenario_timeout(args.base_url)
    else:
        scenario_duplicate(args.base_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
