
import logging
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder

from src.api.routes import router
from src.common.observability import configure_logging
from src.common.trace_middleware import TraceIdMiddleware
from src.distributed.config import settings
from src.distributed.identity import IdentityTokenClient
from src.distributed.broker import BrokerClient
from src.distributed.worker import BrokerWorker


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker_task = None
    token_client = None
    broker_client = None

    try:
        if settings.broker_worker_enabled:
            # Validate local configuration before starting background polling.
            # Token acquisition remains lazy so a temporary Identity outage does
            # not prevent the HTTP API from starting.
            settings.validate_broker_runtime()
            token_client = IdentityTokenClient(settings)
            await token_client.start()

            broker_client = BrokerClient(token_client, settings)
            worker = BrokerWorker(broker_client, settings)

            app.state.broker_worker = worker
            worker_task = asyncio.create_task(
                worker.run(),
                name="broker-pull-worker",
            )

        yield

    finally:
        if worker_task:
            app.state.broker_worker.stop()

            try:
                await asyncio.wait_for(worker_task, timeout=5)
            except asyncio.TimeoutError:
                worker_task.cancel()
                try:
                    await worker_task
                except asyncio.CancelledError:
                    pass

        if broker_client:
            await broker_client.close()

        if token_client:
            await token_client.close()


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
