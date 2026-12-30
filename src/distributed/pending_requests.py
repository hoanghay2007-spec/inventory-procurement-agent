
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from src.common.schemas import AgentResponse
from src.distributed.config import Settings, settings

logger = logging.getLogger(__name__)


class ResponseProtocolError(RuntimeError):
    """A Broker response does not match its pending request."""


@dataclass
class PendingRequest:
    future: asyncio.Future[AgentResponse]
    expected_agent_id: str
    conversation_id: str
    trace_id: str


class PendingRequestManager:
    """In-memory correlation registry for Broker request-response calls.

    Pending state is intentionally process-local. Durable recovery after an
    Inventory Agent restart requires persistence and is outside this class.
    """

    def __init__(self, config: Settings = settings) -> None:
        self.config = config
        self._pending: dict[str, PendingRequest] = {}

    @staticmethod
    def _normalize_request_id(request_id: str) -> str:
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("request_id must be a non-empty string")
        return request_id.strip()

    def register(
        self,
        request_id: str,
        *,
        expected_agent_id: str,
        conversation_id: str,
        trace_id: str,
    ) -> asyncio.Future[AgentResponse]:
        identifiers = {
            "request_id": request_id,
            "expected_agent_id": expected_agent_id,
            "conversation_id": conversation_id,
            "trace_id": trace_id,
        }
        normalized: dict[str, str] = {}
        for name, value in identifiers.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
            normalized[name] = value.strip()

        request_id = normalized["request_id"]
        if request_id in self._pending:
            raise ValueError("request_id must be unique")

        loop = asyncio.get_running_loop()
        future: asyncio.Future[AgentResponse] = loop.create_future()

        self._pending[request_id] = PendingRequest(
            future=future,
            expected_agent_id=normalized["expected_agent_id"],
            conversation_id=normalized["conversation_id"],
            trace_id=normalized["trace_id"],
        )

        return future

    def fail(self, request_id: str, error: Exception) -> None:
        """Fail and remove a pending request."""
        request_id = self._normalize_request_id(request_id)
        if not isinstance(error, Exception):
            raise ValueError("error must be an Exception instance")
        pending = self._pending.pop(request_id, None)

        if pending is not None and not pending.future.done():
            pending.future.set_exception(error)

    def discard(
        self,
        request_id: str,
        future: asyncio.Future[AgentResponse] | None = None,
    ) -> None:
        """Remove a pending request and cancel its unresolved Future."""
        request_id = self._normalize_request_id(request_id)
        pending = self._pending.get(request_id)

        if pending is None:
            return

        # Prevent an old caller from deleting a newer request.
        if future is not None and pending.future is not future:
            return

        self._pending.pop(request_id, None)

        if not pending.future.done():
            pending.future.cancel()

    async def wait(
        self,
        request_id: str,
        future: asyncio.Future[AgentResponse],
        *,
        timeout: float,
    ) -> AgentResponse:
        """Wait for a response and always clean up pending state."""
        request_id = self._normalize_request_id(request_id)
        try:
            return await asyncio.wait_for(
                asyncio.shield(future),
                timeout=timeout,
            )
        finally:
            self.discard(request_id, future)

    async def handle_response(self, raw: dict[str, Any]) -> None:
        """Validate and correlate a Broker response before Worker ACKs it.

        Unmatched or invalid responses are logged and discarded. Returning
        normally allows BrokerWorker to ACK them, avoiding infinite redelivery
        of messages that cannot be correlated or repaired by retrying.
        """
        if not isinstance(raw, dict):
            logger.warning(
                "Ignoring non-object Broker response",
                extra={"event": "broker_response_invalid"},
            )
            return

        reply_to = raw.get("reply_to")
        message_id = raw.get("message_id")

        if not isinstance(reply_to, str) or not reply_to.strip():
            logger.warning(
                "Broker response missing reply_to",
                extra={
                    "event": "broker_response_invalid",
                    "message_id": message_id,
                    "trace_id": raw.get("trace_id"),
                },
            )
            return

        # register() stores normalized request IDs; normalize the response
        # correlation key before lookup so harmless surrounding whitespace
        # cannot turn a valid response into an unmatched/ACKed message.
        reply_to = reply_to.strip()
        reply_to = self._normalize_request_id(reply_to)
        pending = self._pending.get(reply_to)

        if pending is None:
            logger.warning(
                "Broker response has no pending request",
                extra={
                    "event": "broker_response_unmatched",
                    "message_id": message_id,
                    "reply_to": reply_to,
                    "trace_id": raw.get("trace_id"),
                },
            )
            return

        # Broker may redeliver a response after the first copy already resolved
        # this Future. Ignore it so the first valid result remains authoritative.
        if pending.future.done():
            logger.warning(
                "Duplicate Broker response ignored",
                extra={
                    "event": "broker_response_duplicate",
                    "message_id": message_id,
                    "reply_to": reply_to,
                    "trace_id": raw.get("trace_id"),
                },
            )
            return

        try:
            # Validate the Broker envelope.
            if raw.get("type") != "response":
                raise ResponseProtocolError("message type is not response")

            if raw.get("from") != pending.expected_agent_id:
                raise ResponseProtocolError("response sender mismatch")

            if raw.get("to") != self.config.agent_id:
                raise ResponseProtocolError("response recipient mismatch")

            if raw.get("conversation_id") != pending.conversation_id:
                raise ResponseProtocolError("conversation_id mismatch")

            if raw.get("trace_id") != pending.trace_id:
                raise ResponseProtocolError("trace_id mismatch")

            if not isinstance(message_id, str) or not message_id.strip():
                raise ResponseProtocolError("response message_id is missing")

            body = raw.get("payload")

            if not isinstance(body, dict):
                raise ResponseProtocolError("response payload must be an object")

            # Option 1: payload contains a complete AgentResponse.
            if body.get("type") == "response" and "reply_to" in body:
                response = AgentResponse.model_validate(body)

                if response.message_id != message_id:
                    raise ResponseProtocolError("nested message_id mismatch")

                if response.reply_to != reply_to:
                    raise ResponseProtocolError("nested reply_to mismatch")

                if response.from_ != pending.expected_agent_id:
                    raise ResponseProtocolError("nested sender mismatch")

                if response.to != self.config.agent_id:
                    raise ResponseProtocolError("nested recipient mismatch")

                if response.conversation_id != pending.conversation_id:
                    raise ResponseProtocolError("nested conversation_id mismatch")

                if response.trace_id != pending.trace_id:
                    raise ResponseProtocolError("nested trace_id mismatch")

            # Option 2: payload contains the business result directly.
            else:
                status = body.get("status", "SUCCESS")
                result_payload = body.get("payload", body)

                response = AgentResponse(
                    message_id=message_id,
                    conversation_id=pending.conversation_id,
                    trace_id=pending.trace_id,
                    reply_to=reply_to,
                    **{"from": pending.expected_agent_id},
                    to=self.config.agent_id,
                    status=status,
                    payload=result_payload,
                )

        except (ValidationError, ValueError, TypeError, KeyError) as exc:
            error = ResponseProtocolError(
                "response does not match the shared AgentResponse contract"
            )

            if not pending.future.done():
                pending.future.set_exception(error)

            logger.warning(
                "Broker response rejected",
                extra={
                    "event": "broker_response_rejected",
                    "message_id": message_id,
                    "reply_to": reply_to,
                    "trace_id": raw.get("trace_id"),
                    "error": type(exc).__name__,
                },
            )
            return

        except ResponseProtocolError as exc:
            if not pending.future.done():
                pending.future.set_exception(exc)

            logger.warning(
                "Broker response rejected",
                extra={
                    "event": "broker_response_rejected",
                    "message_id": message_id,
                    "reply_to": reply_to,
                    "trace_id": raw.get("trace_id"),
                    "error": type(exc).__name__,
                },
            )
            return

        if not pending.future.done():
            pending.future.set_result(response)

        logger.info(
            "Broker response correlated",
            extra={
                "event": "broker_response_correlated",
                "message_id": message_id,
                "reply_to": reply_to,
                "trace_id": pending.trace_id,
                "agent_path": (
                    f"{self.config.agent_id}<-{pending.expected_agent_id}"
                ),
            },
        )
