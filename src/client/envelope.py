"""Shared Message Envelope helpers for the Client side.

Implements docs/contracts/message-envelope.md from the Client's point of
view only: building outbound ``request`` envelopes and parsing inbound
``response`` envelopes. No business logic lives here.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Optional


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
    def from_wire(cls, body: dict[str, Any]) -> "MessageEnvelope":
        """Parse a ``response`` envelope received from the Agent."""
        return cls(
            message_id=body.get("message_id", ""),
            conversation_id=body.get("conversation_id", ""),
            trace_id=body.get("trace_id", ""),
            from_=body.get("from", ""),
            to=body.get("to", ""),
            type=body.get("type", ""),
            payload=body.get("payload", {}) or {},
            reply_to=body.get("reply_to"),
            status=body.get("status"),
        )
