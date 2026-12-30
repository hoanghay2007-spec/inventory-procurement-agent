import json
import logging
import sys

import pytest

from src.common.observability import JsonFormatter, configure_logging


def test_configure_logging_uses_requested_level():
    assert configure_logging("DEBUG").level == logging.DEBUG


def test_configure_logging_rejects_unknown_level():
    with pytest.raises(ValueError, match="LOG_LEVEL"):
        configure_logging("VERBOSE")


def test_json_formatter_records_exception_type_without_sensitive_details():
    try:
        raise ValueError("sensitive request payload")
    except ValueError:
        record = logging.LogRecord(
            name="inventory_agent.api",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="request processing failed",
            args=(),
            exc_info=sys.exc_info(),
        )
        record.event = "agent_processing_error"
        record.trace_id = "trace-001"
        record.message_id = "message-001"

    rendered = JsonFormatter().format(record)
    payload = json.loads(rendered)

    assert payload["exception_type"] == "ValueError"
    assert payload["event"] == "agent_processing_error"
    assert payload["trace_id"] == "trace-001"
    assert payload["message_id"] == "message-001"
    assert "sensitive request payload" not in rendered
    assert "Traceback" not in rendered
