"""API Client for the Inventory & Procurement Planning Agent.

Implements, from the Client side, the contracts owned jointly by TV1/TV3
and TV3:

- docs/contracts/api-contract.md  (endpoints, headers, status mapping,
  timeout/retry boundary, idempotency key transmission)
- docs/contracts/error-model.md   (error codes, preserving business data
  alongside an ERROR response)
- docs/contracts/message-envelope.md (via envelope.py)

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

# Communication-layer failures only. Business errors (INVALID_REQUEST,
# PRODUCT_NOT_FOUND, INVALID_RESERVATION_STATE, IDEMPOTENCY_CONFLICT, ...)
# must never be retried blindly -- api-contract.md section 7.2.
RETRYABLE_ERROR_CODES = {"TIMEOUT", "AGENT_UNAVAILABLE"}

# Pending confirmation with TV3 (api-contract.md section 12, item 2):
# these are reasonable local defaults for demo/dev, not a finalized value.
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_BACKOFF_SECONDS = (0.5, 1.0)  # mirrors docs/decisions/0005-reliability-policy.md retry backoff

# Capabilities that have a side effect per idempotency.md section 1 (Scope).
SIDE_EFFECT_CAPABILITIES = {
    "reserve_stock",
    "fulfill_reservation",
    "cancel_reservation",
}


class AgentError(Exception):
    """Raised for an ERROR envelope, or an unrecoverable transport failure.

    ``payload`` keeps whatever business data the response still carried
    (error-model.md 4.3, "Preserve Business Data") so a caller can still
    show availability/shortage even when the overall call failed.
    """

    def __init__(
        self,
        error_code: str,
        message: str,
        details: Optional[dict[str, Any]] = None,
        payload: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(f"{error_code}: {message}")
        self.error_code = error_code
        self.message = message
        self.details = details or {}
        self.payload = payload or {}


@dataclass
class AgentResult:
    """Successful (SUCCESS or PARTIAL) outcome of a capability call."""

    status: str
    payload: dict[str, Any] = field(default_factory=dict)
    envelope: Optional[MessageEnvelope] = None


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
        self.agent_id = agent_id
        self.client_id = client_id
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self._http = httpx.Client(base_url=base_url, timeout=timeout, transport=transport)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "InventoryAgentClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def health(self) -> dict[str, Any]:
        """GET /health -- no side effect, no business operation (api-contract.md 9)."""
        response = self._http.get("/health")
        response.raise_for_status()
        return response.json()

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

        Retries communication-layer failures only, keeping
        ``conversation_id``/``trace_id``/``idempotency_key`` stable across
        attempts and issuing a fresh ``message_id`` each time, per
        api-contract.md section 7.2.
        """
        conversation_id = conversation_id or new_id("conv")
        trace_id = trace_id or new_id("trace")
        if capability in SIDE_EFFECT_CAPABILITIES and idempotency_key is None:
            idempotency_key = new_id("idem")

        attempt = 0
        last_error: Optional[BaseException] = None
        while attempt <= self.max_retries:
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
                if exc.error_code not in RETRYABLE_ERROR_CODES or attempt == self.max_retries:
                    raise
                last_error = exc
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                if attempt == self.max_retries:
                    raise AgentError(
                        "AGENT_UNAVAILABLE",
                        f"Inventory Agent unreachable: {exc}",
                    ) from exc
                last_error = exc

            time.sleep(self.backoff_seconds[min(attempt, len(self.backoff_seconds) - 1)])
            attempt += 1

        raise AgentError("AGENT_UNAVAILABLE", str(last_error))  # pragma: no cover - defensive

    def _send(
        self, envelope: MessageEnvelope, idempotency_key: Optional[str]
    ) -> AgentResult:
        headers = {"X-Trace-Id": envelope.trace_id}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        http_response = self._http.post("/agent", json=envelope.to_wire(), headers=headers)

        try:
            body = http_response.json()
        except ValueError as exc:
            raise AgentError(
                "INTERNAL_ERROR",
                f"Non-JSON response (HTTP {http_response.status_code})",
            ) from exc

        status = body.get("status")
        payload = body.get("payload", {}) or {}
        response_envelope = MessageEnvelope.from_wire(body)

        if status == "ERROR":
            error = payload.get("error", {}) or {}
            # NOTE for TV1/TV3: error-model.md names this field `error_code`,
            # but the current src/api/routes.py implementation emits `code`
            # (see build_error_response). Read both until the mismatch is
            # resolved with TV3 -- do not silently "fix" their module.
            error_code = error.get("error_code") or error.get("code") or "INTERNAL_ERROR"
            raise AgentError(
                error_code,
                error.get("message", "Unknown error"),
                details=error.get("details"),
                payload=payload,
            )

        if status not in ("SUCCESS", "PARTIAL"):
            raise AgentError(
                "INTERNAL_ERROR",
                f"Unexpected response status: {status!r}",
                payload=payload,
            )

        return AgentResult(status=status, payload=payload, envelope=response_envelope)
