"""API Client for the Inventory & Procurement Planning Agent.

Implements, from the Client side, the contracts owned jointly by TV1/TV3
and TV3:

- docs/contracts/api-contract.md  (endpoints, headers, status mapping,
  timeout/retry boundary, idempotency key transmission)
- docs/contracts/error-model.md   (error codes, preserving business data
  alongside an ERROR response)
- docs/contracts/message-envelope.md (via envelope.py)
- docs/decisions/0005-reliability-policy.md (max 3 retries, exponential backoff)

Scope boundary (CONTRIBUTING.md / CODEOWNERS): this module only builds
requests and interprets responses. It must never implement Inventory,
Reservation, Procurement or AI/NLU business logic -- that belongs to
TV2/TV4, which currently still return the ``MOCK`` envelope documented in
src/common/handler.py.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

from .envelope import MessageEnvelope, new_id
from .exceptions import RETRYABLE_ERROR_CODES, AgentError, ProtocolError

RETRYABLE_HTTP_STATUSES = frozenset({502, 503, 504})

# Pending confirmation with TV3 (api-contract.md section 12, item 2):
# timeout is a local dev default; retry count & exponential backoff follow
# docs/decisions/0005-reliability-policy.md (max 3 retries, exponential backoff).
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_SECONDS = (0.5, 1.0, 2.0)

# Capabilities that have a side effect per idempotency.md section 2.1 (Scope).
SIDE_EFFECT_CAPABILITIES = {
    "reserve_stock",
    "fulfill_reservation",
    "cancel_reservation",
}

__all__ = [
    "AgentError",
    "AgentResult",
    "DEFAULT_BACKOFF_SECONDS",
    "DEFAULT_BASE_URL",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_TIMEOUT_SECONDS",
    "InventoryAgentClient",
    "ProtocolError",
    "RETRYABLE_ERROR_CODES",
    "RETRYABLE_HTTP_STATUSES",
    "SIDE_EFFECT_CAPABILITIES",
]


@dataclass
class AgentResult:
    """Successful (SUCCESS or PARTIAL) outcome of a capability call."""

    status: str
    payload: dict[str, Any] = field(default_factory=dict)
    envelope: Optional[MessageEnvelope] = None
    http_status: int = 200


class InventoryAgentClient:
    """Thin, contract-compliant HTTP client for ``POST /agent`` / ``GET /health``."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        agent_id: str = "inventory-agent",
        client_id: str = "client",
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_seconds: tuple[float, ...] = DEFAULT_BACKOFF_SECONDS,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be a positive number")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
            raise ValueError("max_retries must be an integer >= 0")
        if not isinstance(backoff_seconds, (tuple, list)):
            raise ValueError("backoff_seconds must be a tuple or list of non-negative numbers")
        if any(
            isinstance(delay, bool) or not isinstance(delay, (int, float)) or delay < 0
            for delay in backoff_seconds
        ):
            raise ValueError("backoff_seconds values must be non-negative numbers")
        if max_retries > 0 and not backoff_seconds:
            raise ValueError("backoff_seconds must not be empty when retries are enabled")
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("agent_id must be a non-empty string")
        if not isinstance(client_id, str) or not client_id.strip():
            raise ValueError("client_id must be a non-empty string")
        self.agent_id = agent_id.strip()
        self.client_id = client_id.strip()
        self.max_retries = max_retries
        self.backoff_seconds = tuple(float(delay) for delay in backoff_seconds)
        self._http = httpx.Client(base_url=base_url, timeout=float(timeout), transport=transport)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "InventoryAgentClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def health(self) -> dict[str, Any]:
        """GET /health -- no side effect, no business operation (api-contract.md 9)."""
        try:
            response = self._http.get("/health")
        except httpx.TimeoutException as exc:
            raise AgentError(
                "TIMEOUT",
                f"Health check timed out: {exc}",
                details={"cause": type(exc).__name__},
                retryable=False,
            ) from exc
        except httpx.HTTPError as exc:
            raise AgentError(
                "AGENT_UNAVAILABLE",
                f"Inventory Agent unreachable during health check: {exc}",
                details={"cause": type(exc).__name__},
                retryable=False,
            ) from exc

        http_status = response.status_code
        try:
            body = response.json()
        except ValueError as exc:
            raise ProtocolError(
                f"Health check returned non-JSON response (HTTP {http_status})",
                http_status=http_status,
            ) from exc

        if not isinstance(body, dict):
            raise ProtocolError(
                f"Health check response must be a JSON object (HTTP {http_status})",
                http_status=http_status,
            )

        if http_status >= 400:
            error_code = (
                "TIMEOUT"
                if http_status == 504
                else ("AGENT_UNAVAILABLE" if http_status in (502, 503) else "INTERNAL_ERROR")
            )
            raise AgentError(
                error_code,
                f"Health check failed with HTTP {http_status}",
                details={"body": body},
                http_status=http_status,
                retryable=False,
            )

        status_val = body.get("status")
        if not isinstance(status_val, str) or not status_val.strip():
            raise ProtocolError(
                "Health check response missing non-empty 'status' field",
                details={"body": body},
                http_status=http_status,
            )

        return body

    def call(
        self,
        capability: str,
        input_data: dict[str, Any],
        *,
        idempotency_key: Optional[str] = None,
        conversation_id: Optional[str] = None,
        trace_id: Optional[str] = None,
    ) -> AgentResult:
        """Call one capability through ``POST /agent``.

        Retries transient transport/gateway failures only, keeping
        ``conversation_id`` / ``trace_id`` / ``idempotency_key`` stable across
        attempts and issuing a fresh ``message_id`` each time, per
        api-contract.md section 7.2 and ADR-0005.
        """
        if not isinstance(capability, str) or not capability.strip():
            raise ValueError("capability must be a non-empty string")
        if not isinstance(input_data, dict):
            raise ValueError("input_data must be a dict")

        conversation_id = conversation_id or new_id("conv")
        trace_id = trace_id or new_id("trace")
        if idempotency_key is not None:
            if not isinstance(idempotency_key, str) or not idempotency_key.strip():
                raise ValueError("idempotency_key must be a non-empty string when provided")
            idempotency_key = idempotency_key.strip()
        if capability in SIDE_EFFECT_CAPABILITIES and idempotency_key is None:
            idempotency_key = new_id("idem")

        attempt = 0
        while True:
            envelope = MessageEnvelope.request(
                capability=capability,
                input_data=input_data,
                from_=self.client_id,
                to=self.agent_id,
                conversation_id=conversation_id,
                trace_id=trace_id,
            )
            try:
                return self._send(envelope, idempotency_key)
            except AgentError as exc:
                if not exc.retryable or attempt >= self.max_retries:
                    raise

            if self.backoff_seconds:
                delay = self.backoff_seconds[min(attempt, len(self.backoff_seconds) - 1)]
                if delay > 0:
                    time.sleep(delay)
            attempt += 1

    def _send(
        self, envelope: MessageEnvelope, idempotency_key: Optional[str]
    ) -> AgentResult:
        headers = {"X-Trace-Id": envelope.trace_id}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        try:
            http_response = self._http.post("/agent", json=envelope.to_wire(), headers=headers)
        except httpx.TimeoutException as exc:
            raise AgentError(
                "TIMEOUT",
                f"Inventory Agent request timed out: {exc}",
                details={"cause": type(exc).__name__},
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise AgentError(
                "AGENT_UNAVAILABLE",
                f"Inventory Agent unreachable: {exc}",
                details={"cause": type(exc).__name__},
                retryable=True,
            ) from exc

        http_status = http_response.status_code

        try:
            body = http_response.json()
        except ValueError as exc:
            if http_status == 504:
                raise AgentError(
                    "TIMEOUT",
                    f"Gateway timeout (HTTP {http_status})",
                    http_status=http_status,
                    retryable=True,
                ) from exc
            if http_status in (502, 503):
                raise AgentError(
                    "AGENT_UNAVAILABLE",
                    f"Service unavailable (HTTP {http_status})",
                    http_status=http_status,
                    retryable=True,
                ) from exc
            raise ProtocolError(
                f"Non-JSON response (HTTP {http_status})",
                http_status=http_status,
            ) from exc

        # FastAPI RequestValidationError (src/main.py) returns HTTP 422 {"detail": ...}
        # without a Message Envelope. Treat as a non-retryable INVALID_REQUEST.
        if http_status == 422 and isinstance(body, dict) and "detail" in body and "type" not in body:
            raise AgentError(
                "INVALID_REQUEST",
                "Request failed schema validation (HTTP 422)",
                details={"detail": body["detail"]},
                http_status=http_status,
                retryable=False,
            )

        # Transient proxy/gateway 502/503/504 without an Envelope body.
        if http_status in RETRYABLE_HTTP_STATUSES and not (
            isinstance(body, dict) and "type" in body
        ):
            code = "TIMEOUT" if http_status == 504 else "AGENT_UNAVAILABLE"
            raise AgentError(
                code,
                f"Transient HTTP failure (HTTP {http_status})",
                details={"body": body} if isinstance(body, dict) else {},
                http_status=http_status,
                retryable=True,
            )

        # Layer 2: validate Message Envelope & correlation with outbound request.
        try:
            response_envelope = MessageEnvelope.from_wire(
                body,
                request=envelope,
                expect_type="response",
            )
        except ProtocolError as exc:
            exc.http_status = http_status
            raise

        env_status = response_envelope.status
        payload = response_envelope.payload

        # Separate HTTP Status (transport outcome) from Envelope Status (agent outcome).
        if 200 <= http_status < 300:
            if env_status in ("SUCCESS", "PARTIAL"):
                return AgentResult(
                    status=env_status,
                    payload=payload,
                    envelope=response_envelope,
                    http_status=http_status,
                )
            error_code, message, details = self._extract_error(payload)
            raise AgentError(
                error_code,
                message,
                details=details,
                payload=payload,
                http_status=http_status,
                envelope_status=env_status,
                retryable=error_code in RETRYABLE_ERROR_CODES,
            )

        if http_status >= 400:
            if env_status != "ERROR":
                raise ProtocolError(
                    f"HTTP {http_status} cannot carry non-ERROR envelope status {env_status!r}",
                    payload=payload,
                    http_status=http_status,
                    envelope_status=env_status,
                )
            error_code, message, details = self._extract_error(payload)
            # A valid Agent Error Envelope is retried only when BOTH the
            # HTTP gateway status and the canonical transient error code agree.
            # A generic HTTP 500 must never become retryable merely because its
            # payload happens to contain TIMEOUT / AGENT_UNAVAILABLE.
            is_retryable = (
                http_status in RETRYABLE_HTTP_STATUSES
                and error_code in RETRYABLE_ERROR_CODES
            )
            raise AgentError(
                error_code,
                message,
                details=details,
                payload=payload,
                http_status=http_status,
                envelope_status=env_status,
                retryable=is_retryable,
            )

        raise ProtocolError(
            f"Unexpected HTTP status {http_status}",
            payload=payload,
            http_status=http_status,
            envelope_status=env_status,
        )

    @staticmethod
    def _extract_error(payload: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
        error = payload.get("error", {}) or {}
        # NOTE for TV1/TV3: error-model.md names this field `error_code`,
        # but the current src/api/routes.py implementation emits `code`.
        # Read both until the mismatch is resolved with TV3.
        raw_code = error.get("error_code") or error.get("code") or "INTERNAL_ERROR"
        error_code = raw_code.strip() if isinstance(raw_code, str) else "INTERNAL_ERROR"
        if not error_code:
            error_code = "INTERNAL_ERROR"
        raw_message = error.get("message")
        message = (
            raw_message
            if isinstance(raw_message, str) and raw_message.strip()
            else "Unknown error"
        )
        raw_details = error.get("details")
        details = raw_details if isinstance(raw_details, dict) else {}
        return error_code, message, details