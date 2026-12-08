
from __future__ import annotations

import json

import httpx
import pytest

from src.client.api_client import AgentError, InventoryAgentClient
from src.client.envelope import MessageEnvelope


# ---------------------------------------------------------------------------
# Envelope
# ---------------------------------------------------------------------------


def test_envelope_request_round_trip():
    envelope = MessageEnvelope.request(
        capability="check_availability",
        input_data={"product": "PHY-LAB-01", "quantity": 5},
        from_="client",
        to="inventory-agent",
    )
    wire = envelope.to_wire()

    assert wire["from"] == "client"
    assert wire["to"] == "inventory-agent"
    assert wire["type"] == "request"
    assert wire["payload"] == {
        "capability": "check_availability",
        "input": {"product": "PHY-LAB-01", "quantity": 5},
    }
    assert wire["message_id"]
    assert wire["conversation_id"]
    assert wire["trace_id"]
    assert "reply_to" not in wire


def test_envelope_from_wire_parses_response():
    body = {
        "message_id": "msg-002",
        "conversation_id": "conv-001",
        "trace_id": "trace-001",
        "reply_to": "msg-001",
        "from": "inventory-agent",
        "to": "client",
        "type": "response",
        "status": "SUCCESS",
        "payload": {"availability": {"available": 10}},
    }
    envelope = MessageEnvelope.from_wire(body)

    assert envelope.reply_to == "msg-001"
    assert envelope.status == "SUCCESS"
    assert envelope.payload == {"availability": {"available": 10}}


# ---------------------------------------------------------------------------
# API Client -- success / business error / transport failure
# ---------------------------------------------------------------------------


def _responder(status_code: int, envelope_status: str, payload: dict, request_capture: list):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        request_capture.append((request, body))
        return httpx.Response(
            status_code,
            json={
                "message_id": "msg-resp",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": envelope_status,
                "payload": payload,
            },
        )

    return handler


def test_call_success_returns_agent_result():
    captured: list = []
    transport = httpx.MockTransport(
        _responder(200, "SUCCESS", {"availability": {"available": 10}}, captured)
    )
    client = InventoryAgentClient(transport=transport)

    result = client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 5})

    assert result.status == "SUCCESS"
    assert result.payload == {"availability": {"available": 10}}

    sent_request, sent_body = captured[0]
    assert sent_body["payload"]["capability"] == "check_availability"
    # Read-only capability: no Idempotency-Key required (idempotency.md 1).
    assert "Idempotency-Key" not in sent_request.headers


def test_call_side_effect_capability_sends_idempotency_key():
    captured: list = []
    transport = httpx.MockTransport(
        _responder(200, "SUCCESS", {"reservation": {"status": "HELD"}}, captured)
    )
    client = InventoryAgentClient(transport=transport)

    client.call("reserve_stock", {"product": "PHY-LAB-01", "quantity": 1})

    sent_request, _ = captured[0]
    assert sent_request.headers.get("Idempotency-Key")


def test_call_preserves_given_idempotency_key_and_ids():
    captured: list = []
    transport = httpx.MockTransport(
        _responder(200, "SUCCESS", {"reservation": {"status": "HELD"}}, captured)
    )
    client = InventoryAgentClient(transport=transport)

    client.call(
        "reserve_stock",
        {"product": "PHY-LAB-01", "quantity": 1},
        idempotency_key="fixed-key-1",
        conversation_id="conv-fixed",
    )

    sent_request, sent_body = captured[0]
    assert sent_request.headers["Idempotency-Key"] == "fixed-key-1"
    assert sent_body["conversation_id"] == "conv-fixed"


def test_call_partial_status_is_not_an_error():
    captured: list = []
    transport = httpx.MockTransport(
        _responder(
            200,
            "PARTIAL",
            {"availability": {"available": 10}, "procurement_plan": None},
            captured,
        )
    )
    client = InventoryAgentClient(transport=transport)

    result = client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 5})

    assert result.status == "PARTIAL"


def test_call_business_error_raises_agent_error_with_error_code_field():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            400,
            json={
                "message_id": "msg-resp",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": "ERROR",
                "payload": {
                    "error": {
                        "error_code": "PRODUCT_NOT_FOUND",
                        "message": "SKU not found",
                    }
                },
            },
        )

    client = InventoryAgentClient(transport=httpx.MockTransport(handler))

    with pytest.raises(AgentError) as excinfo:
        client.call("check_availability", {"product": "DOES-NOT-EXIST", "quantity": 1})

    assert excinfo.value.error_code == "PRODUCT_NOT_FOUND"
    assert not isinstance(excinfo.value.error_code, type(None))


def test_call_business_error_also_reads_current_implementation_code_field():
    """Guards against the error-model.md ('error_code') vs. routes.py
    (build_error_response uses 'code') mismatch silently breaking the client.
    See the NOTE in api_client.py._send.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            400,
            json={
                "message_id": "msg-resp",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": "ERROR",
                "payload": {"error": {"code": "INVALID_REQUEST", "message": "bad input"}},
            },
        )

    client = InventoryAgentClient(transport=httpx.MockTransport(handler))

    with pytest.raises(AgentError) as excinfo:
        client.call("search_product", {"product": ""})

    assert excinfo.value.error_code == "INVALID_REQUEST"


def test_call_preserves_business_data_alongside_error():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            400,
            json={
                "message_id": "msg-resp",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": "ERROR",
                "payload": {
                    "error": {"error_code": "NO_FEASIBLE_PROCUREMENT", "message": "no supplier"},
                    "availability": {"available": 18, "shortage": 12},
                },
            },
        )

    client = InventoryAgentClient(transport=httpx.MockTransport(handler))

    with pytest.raises(AgentError) as excinfo:
        client.call("build_procurement_plan", {"product": "PHY-LAB-01", "quantity": 30})

    assert excinfo.value.payload["availability"]["shortage"] == 12


def test_business_error_is_never_retried():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        body = json.loads(request.content)
        return httpx.Response(
            400,
            json={
                "message_id": "msg-resp",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": "ERROR",
                "payload": {"error": {"error_code": "INVALID_REQUEST", "message": "bad"}},
            },
        )

    client = InventoryAgentClient(transport=httpx.MockTransport(handler), max_retries=2)

    with pytest.raises(AgentError):
        client.call("search_product", {"product": ""})

    assert calls["count"] == 1


def test_connect_error_is_retried_then_raises_agent_unavailable():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ConnectError("connection refused", request=request)

    client = InventoryAgentClient(
        transport=httpx.MockTransport(handler),
        max_retries=2,
        backoff_seconds=(0, 0),
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})

    assert excinfo.value.error_code == "AGENT_UNAVAILABLE"
    assert calls["count"] == 3  # initial attempt + 2 retries


def test_health_endpoint():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "healthy", "agent_id": "inventory-agent"})

    client = InventoryAgentClient(transport=httpx.MockTransport(handler))
    assert client.health()["status"] == "healthy"
