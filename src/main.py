import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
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

    app.state.broker_worker = None
    app.state.broker_agent_client = None
    app.state.pending_requests = None

    try:
        if os.getenv("DATABASE_URL", "").strip():
            register_tv4_handlers(dispatcher)
            tv4_registered = True
            expired_count = await asyncio.to_thread(_run_startup_expiration_sweep)
            logger.info(
                "TV4 handlers registered and startup expiration sweep completed",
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
        # 1. Stop Worker gracefully.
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

        # Stop accepting Broker work before removing TV4 handlers.
        # Otherwise an in-flight poll during shutdown could fall back to the mock dispatcher.
        if tv4_registered:
            unregister_tv4_handlers(dispatcher)

        # 2. Close Broker HTTP client.
        if broker_client is not None:
            try:
                await broker_client.close()
            except Exception:
                logger.exception("Failed to close BrokerClient")

        # 3. Close Registry discovery HTTP client.
        if registry_client is not None:
            try:
                await registry_client.close()
            except Exception:
                logger.exception("Failed to close RegistryClient")

        # 4. Close Identity HTTP client.
        if token_client is not None:
            try:
                await token_client.close()
            except Exception:
                logger.exception("Failed to close IdentityTokenClient")

        app.state.broker_worker = None
        app.state.broker_agent_client = None
        app.state.pending_requests = None

        if tv4_registered:
            unregister_tv4_handlers(dispatcher)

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

# Middleware phải được đăng ký trên app.
app.add_middleware(TraceIdMiddleware)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):
    trace_id = getattr(request.state, "trace_id", None)

    logger.warning(
        "Request validation failed",
        extra={
            "event": "api_validation_error",
            "trace_id": trace_id,
            "message_id": None,
            "latency_ms": None,
            "retry_count": 0,
            "error": "VALIDATION_ERROR",
            "operation": "request_validation",
            "agent_path": None,
            "http_status": 422,
        },
    )

    return JSONResponse(
        status_code=422,
        content={
            "detail": jsonable_encoder(exc.errors())
        },
    )


app.include_router(router)