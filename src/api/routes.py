
import asyncio
import logging
from time import perf_counter
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.common.handler import handle_request
from src.common.observability import configure_logging, log_agent_request
from src.common.schemas import AgentRequest, AgentResponse
from src.distributed.config import settings


router = APIRouter()
logger = configure_logging()

AGENT_ID = settings.agent_id


def build_error_response(
    request: AgentRequest,
    error_code: str,
    message: str,
    http_status: int = 400,
) -> JSONResponse:
    """Build a standard Agent Response Envelope for errors."""

    response = AgentResponse(
        message_id=str(uuid4()),
        conversation_id=request.conversation_id,
        trace_id=request.trace_id,
        reply_to=request.message_id,
        **{
            "from": AGENT_ID,
            "to": request.from_,
        },
        status="ERROR",
        payload={
            "error": {
                "code": error_code,
                "message": message,
            }
        },
    )

    return JSONResponse(
        status_code=http_status,
        content=response.model_dump(by_alias=True),
    )


@router.get("/health")
async def health():
    """Liveness check: confirms that the API process is running."""

    return {
        "status": "healthy",
        "agent_id": AGENT_ID,
    }


@router.post("/agent", response_model=AgentResponse)
async def process_agent_message(
    request: AgentRequest,
    http_request: Request,
):
    started_at = perf_counter()

    # Keep the request Trace ID available to middleware/logging.
    http_request.state.trace_id = request.trace_id

    error_code = None

    if request.to != AGENT_ID:
        response = build_error_response(
            request=request,
            error_code="INVALID_REQUEST",
            message=f"Message destination must be '{AGENT_ID}'.",
            http_status=400,
        )
        error_code = "INVALID_REQUEST"

    else:
        try:
            # handle_request is synchronous, so execute it in a worker thread.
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
                    "from": AGENT_ID,
                    "to": request.from_,
                },
                status="SUCCESS",
                payload=result,
            )

        except ValueError:
            response = build_error_response(
                request=request,
                error_code="INVALID_REQUEST",
                message="Unsupported capability or invalid input.",
                http_status=400,
            )
            error_code = "INVALID_REQUEST"

        except Exception:
            logger.exception(
                "Unexpected error while processing agent request",
                extra={
                    "event": "agent_processing_error",
                    "trace_id": request.trace_id,
                    "message_id": request.message_id,
                    "operation": request.payload.capability,
                },
            )

            response = build_error_response(
                request=request,
                error_code="INTERNAL_ERROR",
                message="An internal error occurred while processing the request.",
                http_status=500,
            )
            error_code = "INTERNAL_ERROR"

    latency_ms = round((perf_counter() - started_at) * 1000, 2)

    http_status = (
        response.status_code
        if isinstance(response, JSONResponse)
        else 200
    )

    log_agent_request(
        logger,
        trace_id=request.trace_id,
        message_id=request.message_id,
        latency_ms=latency_ms,
        retry_count=0,
        error=error_code,
        operation=request.payload.capability,
        agent_path=f"{request.from_}->{AGENT_ID}",
        http_status=http_status,
    )

    return response
