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
from src.procurement.errors import TV2BusinessError
from src.inventory.service import (
    InventoryDataIntegrityError,
    ProductNotFoundError as InventoryProductNotFoundError,
)
from src.reservation.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidReservationStateError,
    ProductNotFoundError as ReservationProductNotFoundError,
    ReservationExpiredError,
    ReservationNotFoundError,
)


logger = configure_logging(settings.log_level)

ResponseHandler = Callable[
    [dict[str, Any]],
    Awaitable[None] | None,
]


def _terminal_error(
    exc: Exception,
) -> tuple[str, str, dict[str, Any]] | None:
    """Return a safe, canonical error tuple for non-retryable request errors."""
    if isinstance(exc, TV2BusinessError):
        return exc.error_code, exc.message, exc.details

    if isinstance(exc, (InventoryProductNotFoundError, ReservationProductNotFoundError)):
        details = getattr(exc, "details", None)
        if not details:
            product_id = getattr(exc, "product_id", None)
            details = {"product_id": product_id} if product_id is not None else {}
        return "PRODUCT_NOT_FOUND", str(exc), details

    if isinstance(exc, ReservationNotFoundError):
        return "RESERVATION_NOT_FOUND", str(exc), exc.details

    if isinstance(exc, InsufficientStockError):
        return "INSUFFICIENT_STOCK", str(exc), exc.details

    if isinstance(exc, InvalidReservationStateError):
        return "INVALID_RESERVATION_STATE", str(exc), exc.details

    if isinstance(exc, ReservationExpiredError):
        return "RESERVATION_EXPIRED", str(exc), exc.details

    if isinstance(exc, IdempotencyConflictError):
        return "IDEMPOTENCY_CONFLICT", str(exc), exc.details

    if isinstance(exc, InventoryDataIntegrityError):
        # Never expose database or internal consistency details to the caller.
        return (
            "INTERNAL_ERROR",
            "An internal data consistency error occurred while processing the request.",
            {},
        )

    if isinstance(exc, (ValidationError, ValueError)):
        return (
            "INVALID_REQUEST",
            "Unsupported capability or invalid request input.",
            {},
        )

    return None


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

        Returns None when shutdown is requested. Cancelling receive does not ACK.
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

            if stop_task in done and self._stop.is_set():
                receive_task.cancel()
                await asyncio.gather(receive_task, return_exceptions=True)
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

    async def _send_error_response(
        self,
        request: AgentRequest,
        error_code: str,
        message: str,
        details: dict[str, Any] | None = None,
        business_payload: dict[str, Any] | None = None,
    ) -> None:
        error: dict[str, Any] = {
            "error_code": error_code,
            "message": message,
        }
        if details:
            error["details"] = details

        response = AgentResponse(
            message_id=str(uuid4()),
            conversation_id=request.conversation_id,
            trace_id=request.trace_id,
            reply_to=request.message_id,
            **{"from": self.config.agent_id, "to": request.from_},
            status="ERROR",
            payload={**(business_payload or {}), "error": error},
        )
        await self.broker.send(
            to=request.from_,
            message_id=response.message_id,
            message_type="response",
            payload=response.model_dump(by_alias=True),
            trace_id=request.trace_id,
            conversation_id=request.conversation_id,
            reply_to=request.message_id,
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
        request: AgentRequest | None = None

        try:
            message_type = raw.get("type")

            if message_type == "response":
                if self.response_handler is None:
                    logger.warning(
                        "Discarding Broker response without a response handler",
                        extra={
                            "event": "broker_response_unhandled",
                            "trace_id": trace_id,
                            "message_id": message_id,
                        },
                    )
                    await self.broker.ack(message_id, "success", trace_id=trace_id)
                    return

                callback_result = self.response_handler(raw)
                if inspect.isawaitable(callback_result):
                    await callback_result
                await self.broker.ack(message_id, "success", trace_id=trace_id)
                return

            if message_type != "request":
                raise ValueError("Unsupported Broker message type")

            request = AgentRequest.model_validate(
                {
                    "message_id": message_id,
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

            try:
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
                    **{"from": self.config.agent_id, "to": request.from_},
                    status="SUCCESS",
                    payload=result,
                )
                error_code = None
            except Exception as exc:
                mapped = _terminal_error(exc)
                if mapped is None:
                    raise
                error_code, error_message, error_details = mapped
                await self._send_error_response(
                    request,
                    error_code,
                    error_message,
                    error_details,
                    getattr(exc, "business_payload", None),
                )
                # ACK success means the transport message was handled and a
                # terminal application response was delivered, not business success.
                await self.broker.ack(message_id, "success", trace_id=trace_id)
                logger.warning(
                    "Broker request completed with terminal application error",
                    extra={
                        "event": "broker_message_error_response_sent",
                        "trace_id": trace_id,
                        "message_id": message_id,
                        "conversation_id": request.conversation_id,
                        "agent_id": self.config.agent_id,
                        "latency_ms": round((perf_counter() - started) * 1000, 2),
                        "retry_count": 0,
                        "error": error_code,
                        "operation": request.payload.capability,
                        "agent_path": f"{request.from_}->{self.config.agent_id}",
                        "status": "ERROR",
                    },
                )
                return

            await self.broker.send(
                to=request.from_,
                message_id=response.message_id,
                message_type="response",
                payload=response.model_dump(by_alias=True),
                trace_id=request.trace_id,
                conversation_id=request.conversation_id,
                reply_to=request.message_id,
            )
            await self.broker.ack(message_id, "success", trace_id=trace_id)

            logger.info(
                "Broker message processed",
                extra={
                    "event": "broker_message_processed",
                    "trace_id": trace_id,
                    "message_id": message_id,
                    "conversation_id": request.conversation_id,
                    "agent_id": self.config.agent_id,
                    "latency_ms": round((perf_counter() - started) * 1000, 2),
                    "retry_count": 0,
                    "operation": request.payload.capability,
                    "agent_path": f"{request.from_}->{self.config.agent_id}",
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
            if request is None:
                # A malformed payload can still receive a correlated terminal
                # response when the Broker envelope identifies this Agent and
                # supplies a trustworthy sender.
                sender = raw.get("from")
                sender_is_trustworthy = isinstance(sender, str) and bool(sender.strip())
                addressed_to_this_agent = raw.get("to") == self.config.agent_id

                if sender_is_trustworthy and addressed_to_this_agent:
                    conversation_id = raw.get("conversation_id")
                    if not isinstance(conversation_id, str) or not conversation_id.strip():
                        conversation_id = message_id

                    details: dict[str, Any] = {}
                    if isinstance(exc, ValidationError):
                        details["validation_errors"] = [
                            {
                                "field": ".".join(str(part) for part in item.get("loc", ())),
                                "type": item.get("type", "validation_error"),
                            }
                            for item in exc.errors()
                        ]
                    else:
                        details["field"] = "type"

                    response = AgentResponse(
                        message_id=str(uuid4()),
                        conversation_id=conversation_id,
                        trace_id=trace_id,
                        reply_to=message_id,
                        **{"from": self.config.agent_id, "to": sender},
                        status="ERROR",
                        payload={
                            "error": {
                                "error_code": "INVALID_REQUEST",
                                "message": "Broker message does not match the supported request envelope.",
                                "details": details,
                            }
                        },
                    )
                    await self.broker.send(
                        to=sender,
                        message_id=response.message_id,
                        message_type="response",
                        payload=response.model_dump(by_alias=True),
                        trace_id=trace_id,
                        conversation_id=conversation_id,
                        reply_to=message_id,
                    )
                    await self.broker.ack(message_id, "success", trace_id=trace_id)
                    return

                # A terminal malformed message without a safe reply route cannot
                # be answered. ACK success to discard it and prevent poison-message
                # redelivery; transient failures and failed response sends are
                # handled by the outer no-ACK branch instead.
                logger.warning(
                    "Discarding malformed Broker message without a safe reply route",
                    extra={
                        "event": "broker_message_discarded",
                        "trace_id": trace_id,
                        "message_id": message_id,
                        "error": type(exc).__name__,
                    },
                )
                await self.broker.ack(message_id, "success", trace_id=trace_id)
                return

            mapped = _terminal_error(exc)
            assert mapped is not None
            error_code, error_message, error_details = mapped
            await self._send_error_response(
                request,
                error_code,
                error_message,
                error_details,
            )
            await self.broker.ack(message_id, "success", trace_id=trace_id)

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
            # No ACK: transient infrastructure failures remain eligible
            # for Broker redelivery.
            return
