"""Shared Message Envelope helpers for the Client side.

Implements docs/contracts/message-envelope.md from the Client's point of
view only: building outbound ``request`` envelopes and validating/parsing
inbound ``response`` envelopes. No business logic lives here.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Optional

from .exceptions import ProtocolError

VALID_MESSAGE_TYPES = frozenset({"request", "response", "final"})
VALID_RESPONSE_STATUSES = frozenset({"SUCCESS", "PARTIAL", "ERROR"})
REQUIRED_STRING_FIELDS = (
    "message_id",
    "conversation_id",
    "trace_id",
    "from",
    "to",
    "type",
)


def new_id(prefix: str) -> str:
    """Generate a short, readable unique id, e.g. ``msg-3f9a2c1b4d5e``."""
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


@dataclass
class MessageEnvelope:
    """Shared Message Envelope (message-envelope.md, section 2.1)."""

    message_id: str
    conversation_id: str
    trace_id: str
    from_: str
    to: str
    type: str
    payload: dict[str, Any]
    reply_to: Optional[str] = None
    status: Optional[str] = None

    def to_wire(self) -> dict[str, Any]:
        """Serialize to the exact JSON shape the API Contract expects."""
        body: dict[str, Any] = {
            "message_id": self.message_id,
            "conversation_id": self.conversation_id,
            "trace_id": self.trace_id,
            "from": self.from_,
            "to": self.to,
            "type": self.type,
            "payload": self.payload,
        }
        if self.reply_to is not None:
            body["reply_to"] = self.reply_to
        if self.status is not None:
            body["status"] = self.status
        return body

    @classmethod
    def request(
        cls,
        *,
        capability: str,
        input_data: dict[str, Any],
        from_: str,
        to: str,
        conversation_id: Optional[str] = None,
        trace_id: Optional[str] = None,
        message_id: Optional[str] = None,
    ) -> "MessageEnvelope":
        """Build a ``request`` envelope per api-contract.md section 3.2."""
        return cls(
            message_id=message_id or new_id("msg"),
            conversation_id=conversation_id or new_id("conv"),
            trace_id=trace_id or new_id("trace"),
            from_=from_,
            to=to,
            type="request",
            payload={"capability": capability, "input": input_data},
        )

    @classmethod
    def from_wire(
        cls,
        body: Any,
        *,
        request: Optional["MessageEnvelope"] = None,
        expect_type: Optional[str] = None,
    ) -> "MessageEnvelope":
        """Parse and validate a Message Envelope received from the Agent.

        Raises ``ProtocolError`` if required fields are missing/empty, types are
        invalid, ``status`` is invalid, or correlation with ``request`` fails.
        """
        if not isinstance(body, dict):
            raise ProtocolError("Envelope must be a JSON object")

        cleaned: dict[str, str] = {}
        for field_name in REQUIRED_STRING_FIELDS:
            if field_name not in body:
                raise ProtocolError(
                    f"Missing required envelope field: '{field_name}'",
                    details={"field": field_name},
                )
            value = body[field_name]
            if not isinstance(value, str) or not value.strip():
                raise ProtocolError(
                    f"Envelope field '{field_name}' must be a non-empty string",
                    details={"field": field_name},
                )
            cleaned[field_name] = value.strip()

        msg_type = cleaned["type"]
        if msg_type not in VALID_MESSAGE_TYPES:
            raise ProtocolError(
                f"Invalid envelope type: {msg_type!r}",
                details={"field": "type", "value": msg_type},
            )

        if expect_type is not None and msg_type != expect_type:
            raise ProtocolError(
                f"Expected envelope type {expect_type!r}, got {msg_type!r}",
                details={"field": "type", "expected": expect_type, "actual": msg_type},
            )

        if "payload" not in body or not isinstance(body["payload"], dict):
            raise ProtocolError(
                "Envelope field 'payload' must be a JSON object",
                details={"field": "payload"},
            )
        payload = body["payload"]

        raw_reply_to = body.get("reply_to")
        reply_to: Optional[str] = None
        if raw_reply_to is not None:
            if not isinstance(raw_reply_to, str) or not raw_reply_to.strip():
                raise ProtocolError(
                    "Envelope field 'reply_to' must be a non-empty string when present",
                    details={"field": "reply_to"},
                )
            reply_to = raw_reply_to.strip()

        raw_status = body.get("status")
        status: Optional[str] = None
        if msg_type == "response":
            if reply_to is None:
                raise ProtocolError(
                    "Response envelope missing required field 'reply_to'",
                    details={"field": "reply_to"},
                )
            if not isinstance(raw_status, str) or raw_status.strip() not in VALID_RESPONSE_STATUSES:
                raise ProtocolError(
                    f"Response envelope status must be one of "
                    f"{sorted(VALID_RESPONSE_STATUSES)}, got {raw_status!r}",
                    details={"field": "status", "value": raw_status},
                )
            status = raw_status.strip()
            if status == "ERROR":
                err_obj = payload.get("error")
                if not isinstance(err_obj, dict):
                    raise ProtocolError(
                        "ERROR response envelope must contain a JSON object at payload.error",
                        details={"field": "payload.error"},
                        payload=payload,
                        envelope_status=status,
                    )
                err_code = err_obj.get("error_code") or err_obj.get("code")
                if not isinstance(err_code, str) or not err_code.strip():
                    raise ProtocolError(
                        "ERROR response payload.error must contain a non-empty error_code",
                        details={"field": "payload.error.error_code"},
                        payload=payload,
                        envelope_status=status,
                    )
        elif raw_status is not None:
            # The shared contract defines status as the outcome of a response.
            # Do not silently extend that field to request/final messages.
            raise ProtocolError(
                f"Envelope type {msg_type!r} must not contain 'status'",
                details={"field": "status", "type": msg_type},
            )

        envelope = cls(
            message_id=cleaned["message_id"],
            conversation_id=cleaned["conversation_id"],
            trace_id=cleaned["trace_id"],
            from_=cleaned["from"],
            to=cleaned["to"],
            type=msg_type,
            payload=payload,
            reply_to=reply_to,
            status=status,
        )

        if request is not None:
            envelope.validate_correlation(request)

        return envelope

    def validate_correlation(self, request: "MessageEnvelope") -> None:
        """Verify response correlation fields against the outbound ``request``."""
        if self.type != "response":
            raise ProtocolError(
                f"Expected response envelope for correlation, got {self.type!r}",
                details={"field": "type", "value": self.type},
                envelope_status=self.status,
            )

        mismatches: dict[str, dict[str, Any]] = {}
        if self.conversation_id != request.conversation_id:
            mismatches["conversation_id"] = {
                "expected": request.conversation_id,
                "actual": self.conversation_id,
            }
        if self.trace_id != request.trace_id:
            mismatches["trace_id"] = {
                "expected": request.trace_id,
                "actual": self.trace_id,
            }
        if self.reply_to != request.message_id:
            mismatches["reply_to"] = {
                "expected": request.message_id,
                "actual": self.reply_to,
            }
        if self.from_ != request.to:
            mismatches["from"] = {
                "expected": request.to,
                "actual": self.from_,
            }
        if self.to != request.from_:
            mismatches["to"] = {
                "expected": request.from_,
                "actual": self.to,
            }

        if mismatches:
            raise ProtocolError(
                f"Response correlation mismatch: {', '.join(sorted(mismatches))}",
                details={"mismatches": mismatches},
                payload=self.payload,
                envelope_status=self.status,
            )