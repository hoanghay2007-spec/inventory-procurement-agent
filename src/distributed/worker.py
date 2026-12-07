from __future__ import annotations

import asyncio
import inspect
from time import perf_counter
from typing import Any, Awaitable, Callable
from uuid import uuid4

from pydantic import ValidationError

from src.common.handler import handle_request
from src.common.observability import configure_logging
from src.common.schemas import AgentRequest, AgentResponse
from src.distributed.broker import BrokerClient
from src.distributed.config import Settings, settings


logger = configure_logging()

ResponseHandler = Callable[[dict[str, Any]], Awaitable[None] | None]


class BrokerWorker:
    """Broker Pull worker.

    Persistent idempotency/deduplication remains the responsibility of TV4.
    A response callback can be supplied to consume inbound response messages.

    Broker transport contract:
    - Broker message envelope carries message_id/from/to/type/payload.
    - Trace correlation is transported through X-Trace-Id on HTTP requests.
    - conversation_id and application response-envelope placement must be
      agreed by participating Agents; this worker preserves them when present.
    """

    def __init__(
        self,
        broker: BrokerClient,
        config: Settings = settings,
        response_handler: ResponseHandler | None = None,
    ):
        self.broker = broker
        self.config = config
        self.response_handler = response_handler
        self._stop = asyncio.Event()

    def stop(self) -> None:
        """Request a graceful stop after the current message is completed."""
        self._stop.set()

    async def run(self) -> None:
        """Continuously pull messages until stop() is called or task is cancelled."""
        while not self._stop.is_set():
            try:
                messages = await self.broker.receive()

                for message in messages:
                    if self._stop.is_set():
                        break
                    await self._process(message)

            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "Broker polling failed",
                    extra={
                        "event": "broker_poll_failed",
                        "error": type(exc).__name__,
                    },
                )
                try:
                    await asyncio.wait_for(
                        self._stop.wait(),
                        timeout=self.config.broker_reconnect_seconds,
                    )
                except asyncio.TimeoutError:
                    pass

    async def _process(self, raw: dict[str, Any]) -> None:
        """Process one Broker message; ACK only after its handling succeeds."""
        if not isinstance(raw, dict):
            logger.warning(
                "Broker returned a non-object message",
                extra={"event": "broker_message_invalid"},
            )
            return

        message_id = raw.get("message_id")
        if not isinstance(message_id, str) or not message_id.strip():
            logger.warning(
                "Broker message has no message_id",
                extra={
                    "event": "broker_message_invalid",
                    "error": "MISSING_MESSAGE_ID",
                },
            )
            # Without a valid Broker message identifier, this message cannot
            # be acknowledged through the documented ACK endpoint.
            return

        # The Broker guide carries trace correlation in X-Trace-Id. Some
        # application integrations may also include trace_id in the payload
        # or delivered message; preserve it when available.
        trace_id = str(raw.get("trace_id") or uuid4())
        started = perf_counter()

        try:
            message_type = raw.get("type")

            if message_type == "response":
                if self.response_handler is None:
                    logger.error(
                        "Received response without a response handler",
                        extra={
                            "event": "broker_response_unhandled",
                            "trace_id": trace_id,
                            "message_id": message_id,
                        },
                    )
                    # Do not ACK and silently discard an unhandled response.
                    return

                callback_result = self.response_handler(raw)
                if inspect.isawaitable(callback_result):
                    await callback_result

                await self.broker.ack(message_id, "success")
                return

            if message_type != "request":
                raise ValueError("Unsupported Broker message type")

            request = AgentRequest.model_validate(
                {
                    "message_id": message_id,
                    # Broker transport does not define conversation_id.
                    # Preserve it if the agreed application payload supplies
                    # it; otherwise use message_id as a local fallback.
                    "conversation_id": raw.get("conversation_id") or message_id,
                    "trace_id": trace_id,
                    "from": raw.get("from"),
                    "to": raw.get("to"),
                    "type": message_type,
                    "payload": raw.get("payload"),
                }
            )

            if request.to != self.config.agent_id:
                raise ValueError("Message addressed to another Agent")

            # handle_request is synchronous. Run it outside the event loop.
            # Cancellation of to_thread does not terminate the underlying
            # thread; persistent idempotency is therefore still required
            # before production use for side-effecting handlers.
            result = await asyncio.to_thread(
                handle_request,
                request.payload.capability,
                request.payload.input,
            )

            response = AgentResponse(
                message_id=str(uuid4()),
                conversation_id=request.conversation_id,
                trace_id=request.trace_id,
                reply_to=request.message_id,
                **{
                    "from": self.config.agent_id,
                    "to": request.from_,
                },
                status="SUCCESS",
                payload=result,
            )

            # Application-level response envelope is carried inside Broker
            # payload. This must match the receiving Agent's agreed contract.
            await self.broker.send(
                to=request.from_,
                message_id=response.message_id,
                message_type="response",
                payload=response.model_dump(by_alias=True),
                trace_id=request.trace_id,
            )

            # ACK only after Broker confirms the response send request.
            # A send-success/ACK-failure window can cause redelivery and a
            # duplicate response; TV4's persistent idempotency must address it.
            await self.broker.ack(message_id, "success")

            logger.info(
                "Broker message processed",
                extra={
                    "event": "broker_message_processed",
                    "trace_id": trace_id,
                    "message_id": message_id,
                    "latency_ms": round(
                        (perf_counter() - started) * 1000, 2
                    ),
                    "operation": request.payload.capability,
                    "status": "SUCCESS",
                },
            )

        except (ValidationError, ValueError) as exc:
            logger.warning(
                "Broker message rejected",
                extra={
                    "event": "broker_message_rejected",
                    "trace_id": trace_id,
                    "message_id": message_id,
                    "error": type(exc).__name__,
                },
            )
            # The Broker guide permits failed ACK, but its redelivery and
            # dead-letter semantics must be confirmed with Broker Infra.
            await self.broker.ack(message_id, "failed")

        except asyncio.CancelledError:
            # Leave the message unacknowledged so Broker delivery policy can
            # recover it. Note that a running to_thread handler may continue.
            raise

        except Exception as exc:
            logger.warning(
                "Broker message processing failed",
                extra={
                    "event": "broker_message_processing_failed",
                    "trace_id": trace_id,
                    "message_id": message_id,
                    "error": type(exc).__name__,
                },
            )
            # Do not ACK transient processing/send failures. Confirm Broker's
            # unacknowledged-message redelivery policy with Team 2.
            return
