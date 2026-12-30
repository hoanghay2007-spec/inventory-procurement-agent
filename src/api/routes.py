import asyncio
from time import perf_counter
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from src.common.handler import dispatch_request as handle_request
from src.common.observability import configure_logging, log_agent_request
from src.common.schemas import AgentRequest, AgentResponse
from src.distributed.config import settings
from src.inventory.service import (
    InventoryDataIntegrityError,
    ProductNotFoundError as InventoryProductNotFoundError,
)
from src.procurement.errors import TV2BusinessError
from src.reservation.exceptions import (
    IdempotencyConflictError,
    InsufficientStockError,
    InvalidReservationStateError,
    ProductNotFoundError as ReservationProductNotFoundError,
    ReservationExpiredError,
    ReservationNotFoundError,
)


router = APIRouter()
logger = configure_logging(settings.log_level)
AGENT_ID = settings.agent_id


def build_error_response(
    request: AgentRequest,
    error_code: str,
    message: str,
    http_status: int = 400,
    details: dict[str, Any] | None = None,
    business_payload: dict[str, Any] | None = None,
) -> JSONResponse:
    """Build the canonical Agent Response Envelope for application errors."""
    error_obj: dict[str, Any] = {
        "error_code": error_code,
        "message": message,
    }
    if details:
        error_obj["details"] = details

    response = AgentResponse(
        message_id=str(uuid4()),
        conversation_id=request.conversation_id,
        trace_id=request.trace_id,
        reply_to=request.message_id,
        **{"from": AGENT_ID, "to": request.from_},
        status="ERROR",
        payload={**(business_payload or {}), "error": error_obj},
    )
    return JSONResponse(
        status_code=http_status,
        content=response.model_dump(by_alias=True),
    )


@router.get("/health")
async def health():
    return {"status": "healthy", "agent_id": AGENT_ID}


@router.post("/agent", response_model=AgentResponse)
async def process_agent_message(
    request: AgentRequest,
    http_request: Request,
):
    started_at = perf_counter()
    http_request.state.trace_id = request.trace_id
    idempotency_key = http_request.headers.get("Idempotency-Key")
    error_code = None

    if request.to != AGENT_ID:
        response = build_error_response(
            request,
            "INVALID_REQUEST",
            f"Message destination must be '{AGENT_ID}'.",
        )
        error_code = "INVALID_REQUEST"
    else:
        try:
            result = await asyncio.to_thread(
                handle_request,
                request.payload.capability,
                request.payload.input,
                idempotency_key=idempotency_key,
            )
            response = AgentResponse(
                message_id=str(uuid4()),
                conversation_id=request.conversation_id,
                trace_id=request.trace_id,
                reply_to=request.message_id,
                **{"from": AGENT_ID, "to": request.from_},
                status="SUCCESS",
                payload=result,
            )
        except (
            InventoryProductNotFoundError,
            ReservationProductNotFoundError,
        ) as exc:
            details = getattr(exc, "details", None)
            if not details:
                product_id = getattr(exc, "product_id", None)
                details = {"product_id": product_id} if product_id is not None else {}
            response = build_error_response(
                request,
                "PRODUCT_NOT_FOUND",
                str(exc),
                http_status=404,
                details=details,
            )
            error_code = "PRODUCT_NOT_FOUND"
        except ReservationNotFoundError as exc:
            response = build_error_response(
                request,
                "RESERVATION_NOT_FOUND",
                str(exc),
                http_status=404,
                details=exc.details,
            )
            error_code = "RESERVATION_NOT_FOUND"
        except (
            InsufficientStockError,
            InvalidReservationStateError,
            ReservationExpiredError,
            IdempotencyConflictError,
        ) as exc:
            response = build_error_response(
                request,
                exc.error_code,
                str(exc),
                http_status=409,
                details=exc.details,
            )
            error_code = exc.error_code
        except InventoryDataIntegrityError:
            logger.exception(
                "Inventory data integrity error while processing agent request",
                extra={
                    "event": "inventory_data_integrity_error",
                    "trace_id": request.trace_id,
                    "message_id": request.message_id,
                    "operation": request.payload.capability,
                },
            )
            response = build_error_response(
                request,
                "INTERNAL_ERROR",
                "An internal data consistency error occurred while processing the request.",
                http_status=500,
            )
            error_code = "INTERNAL_ERROR"
        except TV2BusinessError as exc:
            response = build_error_response(
                request,
                exc.error_code,
                exc.message,
                details=exc.details,
                business_payload=getattr(exc, "business_payload", None),
            )
            error_code = exc.error_code
        except ValueError:
            response = build_error_response(
                request,
                "INVALID_REQUEST",
                "Unsupported capability or invalid input.",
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
                request,
                "INTERNAL_ERROR",
                "An internal error occurred while processing the request.",
                http_status=500,
            )
            error_code = "INTERNAL_ERROR"

    http_status = (
        response.status_code if isinstance(response, JSONResponse) else 200
    )
    log_agent_request(
        logger,
        trace_id=request.trace_id,
        message_id=request.message_id,
        latency_ms=round((perf_counter() - started_at) * 1000, 2),
        retry_count=0,
        error=error_code,
        operation=request.payload.capability,
        agent_path=f"{request.from_}->{AGENT_ID}",
        http_status=http_status,
        conversation_id=request.conversation_id,
        agent_id=AGENT_ID,
    )
    return response
