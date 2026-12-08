"""Client-side exception hierarchy for the Inventory Agent HTTP client."""
from __future__ import annotations

from typing import Any, Optional

# Communication-layer failures only. Business errors (INVALID_REQUEST,
# PRODUCT_NOT_FOUND, INVALID_RESERVATION_STATE, IDEMPOTENCY_CONFLICT, ...)
# must never be retried blindly -- api-contract.md section 7.2.
RETRYABLE_ERROR_CODES = frozenset({"TIMEOUT", "AGENT_UNAVAILABLE"})


class AgentError(Exception):
    """Raised for an ERROR envelope, HTTP failure, or unrecoverable transport error.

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
        *,
        http_status: Optional[int] = None,
        envelope_status: Optional[str] = None,
        retryable: Optional[bool] = None,
    ) -> None:
        super().__init__(f"{error_code}: {message}")
        self.error_code = error_code
        self.message = message
        self.details = details or {}
        self.payload = payload or {}
        self.http_status = http_status
        self.envelope_status = envelope_status
        if retryable is None:
            self.retryable = error_code in RETRYABLE_ERROR_CODES
        else:
            self.retryable = retryable


class ProtocolError(AgentError):
    """Raised when a response violates Message Envelope or HTTP/Envelope contracts."""

    def __init__(
        self,
        message: str,
        details: Optional[dict[str, Any]] = None,
        payload: Optional[dict[str, Any]] = None,
        *,
        http_status: Optional[int] = None,
        envelope_status: Optional[str] = None,
    ) -> None:
        merged_details = {"reason": "PROTOCOL_ERROR", **(details or {})}
        super().__init__(
            "INTERNAL_ERROR",
            message,
            details=merged_details,
            payload=payload,
            http_status=http_status,
            envelope_status=envelope_status,
            retryable=False,
        )