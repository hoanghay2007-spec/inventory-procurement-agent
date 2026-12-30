import json
import logging
import os
from datetime import datetime, timezone
from typing import Any


class JsonFormatter(logging.Formatter):
    """Chuyển LogRecord thành một dòng JSON."""

    def format(self, record: logging.LogRecord) -> str:
        exception_type = None
        if record.exc_info and record.exc_info[0] is not None:
            # Keep the exception class for diagnosis without exposing its message
            # or traceback, which may contain request data or credentials.
            exception_type = record.exc_info[0].__name__

        log_data: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", record.getMessage()),
            "trace_id": getattr(record, "trace_id", None),
            "message_id": getattr(record, "message_id", None),
            "conversation_id": getattr(record, "conversation_id", None),
            "agent_id": getattr(record, "agent_id", None),
            "latency_ms": getattr(record, "latency_ms", None),
            "retry_count": getattr(record, "retry_count", 0),
            "error": getattr(record, "error", None),
            "exception_type": exception_type,
            "operation": getattr(record, "operation", None),
            "agent_path": getattr(record, "agent_path", None),
            "http_status": getattr(record, "http_status", None),
            "action": getattr(record, "action", None),
            "outcome": getattr(record, "outcome", None),
            "message_count": getattr(record, "message_count", None),
            "from_agent_id": getattr(record, "from_agent_id", None),
            "to_agent_id": getattr(record, "to_agent_id", None),
        }
        return json.dumps(log_data, ensure_ascii=False)


def configure_logging(level: str | None = None) -> logging.Logger:
    selected_level = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    numeric_level = logging.getLevelName(selected_level)
    if not isinstance(numeric_level, int):
        raise ValueError("LOG_LEVEL must be a valid Python logging level")
    logger = logging.getLogger("inventory_agent")
    logger.setLevel(numeric_level)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    return logger


def log_agent_request(
    logger: logging.Logger,
    *,
    trace_id: str,
    message_id: str,
    latency_ms: float,
    operation: str,
    agent_path: str,
    http_status: int,
    error: str | None = None,
    retry_count: int = 0,
    conversation_id: str | None = None,
    agent_id: str | None = None,
) -> None:
    logger.log(
        logging.WARNING if error else logging.INFO,
        "agent_request_completed",
        extra={
            "event": "agent_request_completed",
            "trace_id": trace_id,
            "message_id": message_id,
            "conversation_id": conversation_id,
            "agent_id": agent_id,
            "latency_ms": latency_ms,
            "retry_count": retry_count,
            "error": error,
            "operation": operation,
            "agent_path": agent_path,
            "http_status": http_status,
        },
    )
