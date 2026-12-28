
from __future__ import annotations

import asyncio
import inspect
from time import perf_counter
from typing import Any, Awaitable, Callable
from uuid import uuid4

from pydantic import ValidationError

from src.common.handler import dispatch_request as handle_request
from src.common.observability import configure_logging
from src.common.schemas import AgentRequest, AgentResponse
from src.distributed.broker import BrokerClient
from src.distributed.config import Settings, settings


logger = configure_logging(settings.log_level)

ResponseHandler = Callable[
    [dict[str, Any]],
    Awaitable[None] | None,
]


class BrokerWorker:
    """Broker Pull worker using the same dispatcher as Direct HTTP.

    Persistent business idempotency and side-effect protection belong to TV4.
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
        """Request graceful shutdown."""
        self._stop.set()

    async def _receive_or_stop(
        self,
    ) -> list[dict[str, Any]] | None:
        """Wait for Broker messages or stop signal.

        Returns None when shutdown is requested.
        Cancelling the HTTP receive request does not ACK any message.
        """

        if self._stop.is_set():
            return None

        receive_task = asyncio.create_task(
            self.broker.receive(),
            name="broker-receive",
        )
        stop_task = asyncio.create_task(
            self._stop.wait(),
            name="broker-stop-wait",
        )

        try:
            done, _ = await asyncio.wait(
                {receive_task, stop_task},
                return_when=asyncio.FIRST_COMPLETED,
            )

            # Prefer shutdown if both tasks complete at nearly the same time.
            if stop_task in done and self._stop.is_set():
                receive_task.cancel()

                await asyncio.gather(
                    receive_task,
                    return_exceptions=True,
                )

                return None

            return await receive_task

        finally:
            for task in (receive_task, stop_task):
                if not task.done():
                    task.cancel()

            await asyncio.gather(
                receive_task,
                stop_task,
                return_exceptions=True,
            )

    async def run(self) -> None:
        """Continuously pull and process Broker messages."""

        while not self._stop.is_set():
            try:
                messages = await self._receive_or_stop()

                if messages is None:
                    break

                for message in messages:
                    if self._stop.is_set():
                        break

                    await self._process(message)

            except asyncio.CancelledError:
                logger.info(
                    "Broker Worker cancelled",
                    extra={"event": "broker_worker_cancelled"},
                )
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

        logger.info(
            "Broker Worker stopped",
            extra={
                "event": "broker_worker_stopped",
                "agent_id": self.config.agent_id,
            },
        )

    async def _process(self, raw: dict[str, Any]) -> None:
        """Validate, dispatch, respond, and ACK one Broker message."""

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
            return

        trace_id = str(raw.get("trace_id") or uuid4())
        started = perf_counter()

        try:
            message_type = raw.get("type")

            # Handle response messages only when a response handler exists.
            if message_type == "response":
                if self.response_handler is None:
                    # A response without a correlation consumer cannot become
                    # processable through redelivery. Discard it terminally to
                    # avoid a poison-message loop (Broker retries failed work).
                    logger.warning(
                        "Discarding Broker response without a response handler",
                        extra={
                            "event": "broker_response_unhandled",
                            "trace_id": trace_id,
                            "message_id": message_id,
                        },
                    )
                    await self.broker.ack(message_id, "success")
                    return

                callback_result = self.response_handler(raw)

                if inspect.isawaitable(callback_result):
                    await callback_result

                await self.broker.ack(message_id, "success")
                return

            if message_type != "request":
                raise ValueError("Unsupported Broker message type")

            # Validate incoming request against the shared Agent schema.
            request = AgentRequest.model_validate(
                {
                    "message_id": message_id,
                    "conversation_id": (
                        raw.get("conversation_id") or message_id
                    ),
                    "trace_id": trace_id,
                    "from": raw.get("from"),
                    "to": raw.get("to"),
                    "type": message_type,
                    "payload": raw.get("payload"),
                }
            )

            if request.to != self.config.agent_id:
                raise ValueError(
                    "Message addressed to another Agent"
                )

            # Broker guide defines the envelope but leaves payload fields to
            # Agent teams. Carry the business operation key in payload, without
            # changing the shared Broker transport envelope.
            result = await asyncio.to_thread(
                handle_request,
                request.payload.capability,
                request.payload.input,
                idempotency_key=request.payload.idempotency_key,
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

            # Send response before acknowledging the original request.
            await self.broker.send(
                to=request.from_,
                message_id=response.message_id,
                message_type="response",
                payload=response.model_dump(by_alias=True),
                trace_id=request.trace_id,
                conversation_id=request.conversation_id,
                reply_to=request.message_id,
            )

            # If ACK fails after response delivery, Broker may redeliver.
            # TV4 must provide durable idempotency for side-effecting actions.
            await self.broker.ack(message_id, "success")

            logger.info(
                "Broker message processed",
                extra={
                    "event": "broker_message_processed",
                    "trace_id": trace_id,
                    "message_id": message_id,
                    "conversation_id": request.conversation_id,
                    "agent_id": self.config.agent_id,
                    "latency_ms": round(
                        (perf_counter() - started) * 1000,
                        2,
                    ),
                    "retry_count": 0,
                    "operation": request.payload.capability,
                    "agent_path": (
                        f"{request.from_}->{self.config.agent_id}"
                    ),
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
                    "retry_count": 0,
                },
            )

            await self.broker.ack(message_id, "failed")

        except asyncio.CancelledError:
            raise

        except Exception as exc:
            logger.warning(
                "Broker message processing failed",
                extra={
                    "event": "broker_message_processing_failed",
                    "trace_id": trace_id,
                    "message_id": message_id,
                    "error": type(exc).__name__,
                    "retry_count": 0,
                },
            )

            # Do not ACK. Broker owns the redelivery policy.
            return
