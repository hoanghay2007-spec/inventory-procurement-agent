from __future__ import annotations

import pytest

from src.common.handler import (
    SUPPORTED_CAPABILITIES,
    RequestDispatcher,
    dispatch_request,
)


def test_dispatcher_returns_mock_for_contract_capability():
    result = dispatch_request(
        "check_availability",
        {"product": "PHY-LAB-01", "quantity": 2},
    )

    assert result == {
        "capability": "check_availability",
        "result": "MOCK",
        "input": {"product": "PHY-LAB-01", "quantity": 2},
    }


def test_dispatcher_accepts_all_declared_contract_capabilities():
    dispatcher = RequestDispatcher()

    for capability in SUPPORTED_CAPABILITIES:
        assert dispatcher.dispatch(capability, {})["result"] == "MOCK"


def test_dispatcher_routes_registered_business_handler():
    dispatcher = RequestDispatcher()
    dispatcher.register(
        "search_product",
        lambda data: {"owner": "test-handler", "query": data["query"]},
    )

    assert dispatcher.dispatch(
        "search_product", {"query": "PHY"}
    ) == {"owner": "test-handler", "query": "PHY"}


def test_dispatcher_rejects_unknown_capability():
    with pytest.raises(ValueError, match="Unsupported capability"):
        dispatch_request("unknown", {})
