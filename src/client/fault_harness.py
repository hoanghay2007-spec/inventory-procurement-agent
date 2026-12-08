"""Simple Fault Test Harness (pccv-htpt.docx: TV1, with TV3).

Demonstrates how the HTTP client behaves under three scenarios:

    offline    Agent process is not reachable at all -> AGENT_UNAVAILABLE.
    timeout    Agent responds slower than client timeout -> TIMEOUT
               (uses a deterministic local slow HTTP server by default).
    duplicate  Same request (same Idempotency-Key) sent twice, to observe
               replay vs. a second side effect once TV4 is wired.

Usage
-----

    python -m src.client.fault_harness offline
    python -m src.client.fault_harness timeout
    python -m src.client.fault_harness timeout --base-url http://127.0.0.1:8000 --timeout 0.001
    python -m src.client.fault_harness duplicate --base-url http://127.0.0.1:8000

Lost-reply / message-redelivery scenarios (Broker ack lost, response sent
but ACK fails) require cooperation from TV3's Broker transport and are out
of scope for a client-only harness -- see
docs/integration/implementation-status.md, "Broker duplicate delivery".
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

import httpx

from .api_client import DEFAULT_BASE_URL, AgentError, InventoryAgentClient
from .display import format_error, format_result
from .envelope import new_id

SAMPLE_INPUT = {"product": "PHY-LAB-01", "quantity": 1, "require_reservation": True}


class _SlowServer:
    """Deterministic local HTTP server that delays responses past client timeout."""

    def __init__(self, delay_seconds: float = 0.5) -> None:
        self.delay_seconds = delay_seconds
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> "_SlowServer":
        delay = self.delay_seconds

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length > 0:
                    self.rfile.read(length)
                time.sleep(delay)
                body = json.dumps({"status": "delayed"}).encode("utf-8")
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2.0)


def scenario_offline(
    base_url: str = "http://127.0.0.1:59999",
    *,
    transport: Optional[httpx.BaseTransport] = None,
) -> Optional[AgentError]:
    """Point the client at an unlistening port and expect AGENT_UNAVAILABLE."""
    print(f"[offline] calling {base_url} (expected: AGENT_UNAVAILABLE)")
    client = InventoryAgentClient(
        base_url=base_url,
        timeout=3.0,
        max_retries=1,
        backoff_seconds=(0.05,),
        transport=transport,
    )
    try:
        client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})
        print("Unexpected: call succeeded. Is something listening on that port?")
        return None
    except AgentError as exc:
        print(format_error(exc))
        return exc
    finally:
        client.close()


def scenario_timeout(
    base_url: Optional[str] = None,
    *,
    timeout: float = 0.05,
    server_delay: float = 0.5,
    transport: Optional[httpx.BaseTransport] = None,
) -> Optional[AgentError]:
    """Trigger deterministic ReadTimeout via a local slow server (or target base_url)."""
    if base_url is None and transport is None:
        with _SlowServer(delay_seconds=server_delay) as slow_server:
            print(
                f"[timeout] calling local slow server {slow_server.url} "
                f"(server_delay={server_delay}s, client_timeout={timeout}s)"
            )
            client = InventoryAgentClient(
                base_url=slow_server.url,
                timeout=timeout,
                max_retries=1,
                backoff_seconds=(0.01,),
            )
            try:
                client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})
                print("Unexpected: call succeeded before timeout.")
                return None
            except AgentError as exc:
                print(format_error(exc))
                return exc
            finally:
                client.close()

    target_url = base_url or DEFAULT_BASE_URL
    print(f"[timeout] calling {target_url} with timeout={timeout}s")
    client = InventoryAgentClient(
        base_url=target_url,
        timeout=timeout,
        max_retries=1,
        backoff_seconds=(0.01,),
        transport=transport,
    )
    try:
        client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})
        print("Unexpected: call succeeded within timeout.")
        return None
    except AgentError as exc:
        print(format_error(exc))
        return exc
    finally:
        client.close()


def scenario_duplicate(
    base_url: str,
    *,
    transport: Optional[httpx.BaseTransport] = None,
) -> list[str]:
    """Send the same side-effect request twice with the same Idempotency-Key."""
    key = new_id("idem")
    print(f"[duplicate] sending reserve_stock twice with Idempotency-Key={key}")
    outcomes: list[str] = []
    client = InventoryAgentClient(base_url=base_url, transport=transport)
    try:
        for attempt in (1, 2):
            print(f"\n-- attempt {attempt} --")
            try:
                result = client.call("reserve_stock", SAMPLE_INPUT, idempotency_key=key)
                outcomes.append(result.status)
                print(format_result(result))
            except AgentError as exc:
                outcomes.append(exc.error_code)
                print(format_error(exc))
        print(
            "\nExpected once TV4's idempotency store is wired: attempt 2 replays the "
            "stored response from attempt 1, with at most one business side effect "
            "(idempotency.md section 4). While TV3's MOCK handler is active, replay is not active."
        )
        return outcomes
    finally:
        client.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.client.fault_harness")
    parser.add_argument(
        "--base-url",
        default=None,
        help="Target Agent URL (for 'timeout', omitting starts a deterministic local slow server)",
    )
    parser.add_argument("--timeout", type=float, default=0.05)
    parser.add_argument("--server-delay", type=float, default=0.5)
    parser.add_argument(
        "scenario",
        choices=["offline", "timeout", "duplicate"],
    )
    args = parser.parse_args(argv)

    if args.scenario == "offline":
        err = scenario_offline("http://127.0.0.1:59999")
        return 0 if (err is not None and err.error_code == "AGENT_UNAVAILABLE") else 1
    if args.scenario == "timeout":
        err = scenario_timeout(
            args.base_url,
            timeout=args.timeout,
            server_delay=args.server_delay,
        )
        return 0 if (err is not None and err.error_code == "TIMEOUT") else 1

    scenario_duplicate(args.base_url or DEFAULT_BASE_URL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())