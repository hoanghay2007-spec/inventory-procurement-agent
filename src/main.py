import asyncio
import logging
import os
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.api.routes import router
from src.common.handler import dispatcher
from src.common.observability import configure_logging
from src.common.trace_middleware import TraceIdMiddleware
from src.distributed.broker import BrokerClient
from src.distributed.broker_agent_client import BrokerAgentClient
from src.distributed.config import settings
from src.distributed.identity import IdentityTokenClient
from src.distributed.pending_requests import PendingRequestManager
from src.distributed.registry import RegistryClient
from src.distributed.worker import BrokerWorker
from src.inventory.database import get_db_session
from src.procurement.handlers import register_tv2_handlers, unregister_tv2_handlers
from src.reservation.handlers import register_tv4_handlers, unregister_tv4_handlers
from src.reservation.service import ReservationService


def _run_startup_expiration_sweep() -> int:
    with get_db_session() as db:
        return ReservationService(db).expire_overdue_reservations()


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker_task = None
    token_client = None
    broker_client = None
    registry_client = None
    pending_requests = None
    tv4_registered = False
    tv2_registered = False

    app.state.broker_worker = None
    app.state.broker_agent_client = None
    app.state.pending_requests = None

    try:
        if os.getenv("DATABASE_URL", "").strip():
            register_tv4_handlers(dispatcher)
            tv4_registered = True
            # TV2 cần check_availability / reserve_stock của TV4 qua Dispatcher, nên chỉ đăng ký
            # khi TV4 đã đăng ký; nếu không, 3 capability TV2 vẫn rơi về MOCK như trước.
            register_tv2_handlers(dispatcher)
            tv2_registered = True
            expired_count = await asyncio.to_thread(_run_startup_expiration_sweep)
            logger.info(
                "TV4 and TV2 handlers registered and startup expiration sweep completed",
                extra={
                    "event": "tv4_startup_completed",
                    "expired_reservations": expired_count,
                },
            )

        if settings.broker_worker_enabled:
            settings.validate_broker_runtime()

            token_client = IdentityTokenClient(settings)
            await token_client.start()

            broker_client = BrokerClient(token_client, settings)
            registry_client = RegistryClient(settings)
            pending_requests = PendingRequestManager(settings)
            broker_agent_client = BrokerAgentClient(
                registry=registry_client,
                broker=broker_client,
                pending=pending_requests,
                config=settings,
            )
            worker = BrokerWorker(
                broker_client,
                settings,
                response_handler=pending_requests.handle_response,
            )

            app.state.broker_agent_client = broker_agent_client
            app.state.pending_requests = pending_requests
            app.state.broker_worker = worker

            worker_task = asyncio.create_task(
                worker.run(),
                name="broker-pull-worker",
            )

            logger.info(
                "Broker Worker started",
                extra={
                    "event": "broker_worker_started",
                    "agent_id": settings.agent_id,
                },
            )

        yield

    finally:
        if worker_task is not None:
            app.state.broker_worker.stop()

            try:
                await asyncio.wait_for(
                    worker_task,
                    timeout=5,
                )

            except asyncio.TimeoutError:
                logger.warning(
                    "Broker Worker shutdown timed out",
                    extra={"event": "broker_worker_shutdown_timeout"},
                )

                worker_task.cancel()

                try:
                    await worker_task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    logger.exception(
                        "Broker Worker failed during cancellation"
                    )

            except asyncio.CancelledError:
                logger.warning(
                    "Broker Worker was cancelled",
                    extra={"event": "broker_worker_cancelled"},
                )

            except Exception:
                logger.exception(
                    "Broker Worker exited with an exception",
                    extra={"event": "broker_worker_failed"},
                )

        if tv2_registered:
            unregister_tv2_handlers(dispatcher)

        if tv4_registered:
            unregister_tv4_handlers(dispatcher)

        if broker_client is not None:
            try:
                await broker_client.close()
            except Exception:
                logger.exception("Failed to close BrokerClient")

        if registry_client is not None:
            try:
                await registry_client.close()
            except Exception:
                logger.exception("Failed to close RegistryClient")

        if token_client is not None:
            try:
                await token_client.close()
            except Exception:
                logger.exception("Failed to close IdentityTokenClient")

        app.state.broker_worker = None
        app.state.broker_agent_client = None
        app.state.pending_requests = None

        logger.info(
            "Inventory Agent shutdown completed",
            extra={"event": "agent_shutdown"},
        )


logger = configure_logging(settings.log_level)

app = FastAPI(
    title="Inventory Procurement Agent",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(TraceIdMiddleware)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):
    trace_id = getattr(request.state, "trace_id", None) or str(uuid4())
    try:
        incoming = await request.json()
    except Exception:
        incoming = {}
    if not isinstance(incoming, dict):
        incoming = {}

    incoming_message_id = incoming.get("message_id")
    incoming_conversation_id = incoming.get("conversation_id")
    incoming_trace_id = incoming.get("trace_id")
    sender = incoming.get("from")

    message_id = (
        incoming_message_id
        if isinstance(incoming_message_id, str) and incoming_message_id.strip()
        else str(uuid4())
    )
    conversation_id = (
        incoming_conversation_id
        if isinstance(incoming_conversation_id, str) and incoming_conversation_id.strip()
        else message_id
    )
    trace_id = (
        incoming_trace_id
        if isinstance(incoming_trace_id, str) and incoming_trace_id.strip()
        else trace_id
    )
    recipient = (
        sender
        if isinstance(sender, str) and sender.strip()
        else "unknown"
    )

    # Expose only field locations and error types, never raw input values.
    validation_details = [
        {
            "field": ".".join(str(part) for part in error.get("loc", ())),
            "type": error.get("type", "validation_error"),
        }
        for error in exc.errors()
    ]

    logger.warning(
        "Request validation failed",
        extra={
            "event": "api_validation_error",
            "trace_id": trace_id,
            "message_id": message_id,
            "latency_ms": None,
            "retry_count": 0,
            "error": "INVALID_REQUEST",
            "operation": "request_validation",
            "agent_path": None,
            "http_status": 422,
        },
    )

    return JSONResponse(
        status_code=422,
        headers={"X-Trace-Id": trace_id},
        content={
            "message_id": str(uuid4()),
            "conversation_id": conversation_id,
            "trace_id": trace_id,
            "reply_to": message_id,
            "from": settings.agent_id,
            "to": recipient,
            "type": "response",
            "status": "ERROR",
            "payload": {
                "error": {
                    "error_code": "INVALID_REQUEST",
                    "message": "Request does not match the Agent Request schema.",
                    "details": {"validation_errors": validation_details},
                }
            },
        },
    )


app.include_router(router)
