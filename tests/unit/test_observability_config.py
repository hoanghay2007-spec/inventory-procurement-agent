import logging
import pytest

from src.common.observability import configure_logging


def test_configure_logging_uses_requested_level():
    assert configure_logging("DEBUG").level == logging.DEBUG


def test_configure_logging_rejects_unknown_level():
    with pytest.raises(ValueError, match="LOG_LEVEL"):
        configure_logging("VERBOSE")
