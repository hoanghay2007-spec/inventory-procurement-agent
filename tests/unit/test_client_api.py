
from __future__ import annotations

import json

import httpx
import pytest

from src.client import cli, fault_harness, load_generator
from src.client.api_client import (
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_MAX_RETRIES,
    AgentError,
    InventoryAgentClient,
    ProtocolError,
)
from src.client.envelope import MessageEnvelope


# ---------------------------------------------------------------------------
# Envelope validation & correlation (P0 2.1)
# ---------------------------------------------------------------------------


def _valid_response_body(**overrides) -> dict:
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
    body.update(overrides)
    return body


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
    body = _valid_response_body()
    envelope = MessageEnvelope.from_wire(body)

    assert envelope.reply_to == "msg-001"
    assert envelope.status == "SUCCESS"
    assert envelope.payload == {"availability": {"available": 10}}


@pytest.mark.parametrize(
    "missing_field",
    ["message_id", "conversation_id", "trace_id", "from", "to", "type", "payload", "reply_to", "status"],
)
def test_envelope_from_wire_rejects_missing_required_fields(missing_field):
    body = _valid_response_body()
    del body[missing_field]

    with pytest.raises(ProtocolError) as excinfo:
        MessageEnvelope.from_wire(body)

    assert excinfo.value.error_code == "INTERNAL_ERROR"
    assert excinfo.value.retryable is False


@pytest.mark.parametrize(
    "field",
    ["message_id", "conversation_id", "trace_id", "from", "to", "type", "reply_to"],
)
@pytest.mark.parametrize("bad_value", ["", "   ", None, 123, []])
def test_envelope_from_wire_rejects_empty_or_non_string_fields(field, bad_value):
    body = _valid_response_body(**{field: bad_value})

    with pytest.raises(ProtocolError):
        MessageEnvelope.from_wire(body)


@pytest.mark.parametrize("bad_body", [None, [], "not-an-object", 42])
def test_envelope_from_wire_rejects_non_object_body(bad_body):
    with pytest.raises(ProtocolError):
        MessageEnvelope.from_wire(bad_body)


@pytest.mark.parametrize("bad_payload", [None, [], "string", 123, True])
def test_envelope_from_wire_rejects_malformed_payload(bad_payload):
    body = _valid_response_body(payload=bad_payload)

    with pytest.raises(ProtocolError):
        MessageEnvelope.from_wire(body)


@pytest.mark.parametrize("bad_status", ["OK", "FAILED", "MOCK", "", None, 200])
def test_envelope_from_wire_rejects_invalid_response_status(bad_status):
    body = _valid_response_body(status=bad_status)

    with pytest.raises(ProtocolError):
        MessageEnvelope.from_wire(body)


def test_envelope_from_wire_rejects_error_response_without_error_object():
    body = _valid_response_body(status="ERROR", payload={})

    with pytest.raises(ProtocolError):
        MessageEnvelope.from_wire(body)


@pytest.mark.parametrize(
    "override",
    [
        {"conversation_id": "conv-wrong"},
        {"trace_id": "trace-wrong"},
        {"reply_to": "msg-wrong"},
        {"from": "wrong-agent"},
        {"to": "wrong-client"},
    ],
)
def test_envelope_correlation_mismatch_raises_protocol_error(override):
    req = MessageEnvelope.request(
        capability="check_availability",
        input_data={"product": "PHY-LAB-01", "quantity": 1},
        from_="client",
        to="inventory-agent",
        conversation_id="conv-001",
        trace_id="trace-001",
        message_id="msg-001",
    )
    body = _valid_response_body(**override)

    with pytest.raises(ProtocolError, match="correlation mismatch"):
        MessageEnvelope.from_wire(body, request=req, expect_type="response")


# ---------------------------------------------------------------------------
# API Client -- HTTP vs Envelope status separation & retry policy (P0 2.2)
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


def test_retry_defaults_match_adr_0005():
    assert DEFAULT_MAX_RETRIES == 3
    assert DEFAULT_BACKOFF_SECONDS == (0.5, 1.0, 2.0)


def test_call_success_returns_agent_result():
    captured: list = []
    transport = httpx.MockTransport(
        _responder(200, "SUCCESS", {"availability": {"available": 10}}, captured)
    )
    client = InventoryAgentClient(transport=transport)

    result = client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 5})

    assert result.status == "SUCCESS"
    assert result.http_status == 200
    assert result.payload == {"availability": {"available": 10}}

    sent_request, sent_body = captured[0]
    assert sent_body["payload"]["capability"] == "check_availability"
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
        trace_id="trace-fixed",
    )

    sent_request, sent_body = captured[0]
    assert sent_request.headers["Idempotency-Key"] == "fixed-key-1"
    assert sent_request.headers["X-Trace-Id"] == "trace-fixed"
    assert sent_body["conversation_id"] == "conv-fixed"
    assert sent_body["trace_id"] == "trace-fixed"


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
    assert result.http_status == 200


def test_call_business_error_raises_agent_error_with_error_code_field():
    captured: list = []
    client = InventoryAgentClient(
        transport=httpx.MockTransport(
            _responder(
                400,
                "ERROR",
                {"error": {"error_code": "PRODUCT_NOT_FOUND", "message": "SKU not found"}},
                captured,
            )
        )
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("check_availability", {"product": "DOES-NOT-EXIST", "quantity": 1})

    assert excinfo.value.error_code == "PRODUCT_NOT_FOUND"
    assert excinfo.value.http_status == 400
    assert excinfo.value.envelope_status == "ERROR"


def test_call_business_error_also_reads_current_implementation_code_field():
    captured: list = []
    client = InventoryAgentClient(
        transport=httpx.MockTransport(
            _responder(
                400,
                "ERROR",
                {"error": {"code": "INVALID_REQUEST", "message": "bad input"}},
                captured,
            )
        )
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("search_product", {"product": ""})

    assert excinfo.value.error_code == "INVALID_REQUEST"


def test_call_preserves_business_data_alongside_error():
    captured: list = []
    client = InventoryAgentClient(
        transport=httpx.MockTransport(
            _responder(
                400,
                "ERROR",
                {
                    "error": {"error_code": "NO_FEASIBLE_PROCUREMENT", "message": "no supplier"},
                    "availability": {"available": 18, "shortage": 12},
                },
                captured,
            )
        )
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("build_procurement_plan", {"product": "PHY-LAB-01", "quantity": 30})

    assert excinfo.value.payload["availability"]["shortage"] == 12


def test_http_4xx_with_success_envelope_raises_protocol_error():
    captured: list = []
    client = InventoryAgentClient(
        transport=httpx.MockTransport(
            _responder(400, "SUCCESS", {"availability": {"available": 1}}, captured)
        ),
        max_retries=2,
    )

    with pytest.raises(ProtocolError) as excinfo:
        client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})

    assert excinfo.value.http_status == 400
    assert len(captured) == 1


def test_http_422_fastapi_validation_error_is_non_retryable():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(422, json={"detail": [{"loc": ["body", "trace_id"]}]})

    client = InventoryAgentClient(
        transport=httpx.MockTransport(handler),
        max_retries=3,
        backoff_seconds=(0, 0, 0),
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})

    assert excinfo.value.error_code == "INVALID_REQUEST"
    assert excinfo.value.http_status == 422
    assert calls["count"] == 1


def test_http_200_with_error_envelope_raises_agent_error():
    captured: list = []
    client = InventoryAgentClient(
        transport=httpx.MockTransport(
            _responder(
                200,
                "ERROR",
                {"error": {"error_code": "INVALID_RESERVATION_STATE", "message": "already cancelled"}},
                captured,
            )
        ),
        max_retries=3,
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("fulfill_reservation", {"reservation_id": "res-1"})

    assert excinfo.value.error_code == "INVALID_RESERVATION_STATE"
    assert excinfo.value.http_status == 200
    assert excinfo.value.envelope_status == "ERROR"
    assert len(captured) == 1


def test_http_500_internal_error_is_not_retried():
    captured: list = []
    client = InventoryAgentClient(
        transport=httpx.MockTransport(
            _responder(
                500,
                "ERROR",
                {"error": {"error_code": "INTERNAL_ERROR", "message": "boom"}},
                captured,
            )
        ),
        max_retries=3,
        backoff_seconds=(0, 0, 0),
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("reserve_stock", {"product": "PHY-LAB-01", "quantity": 1})

    assert excinfo.value.error_code == "INTERNAL_ERROR"
    assert excinfo.value.http_status == 500
    assert len(captured) == 1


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

    client = InventoryAgentClient(transport=httpx.MockTransport(handler), max_retries=3)

    with pytest.raises(AgentError):
        client.call("search_product", {"product": ""})

    assert calls["count"] == 1


def test_http_200_correlation_mismatch_is_protocol_error_and_not_retried():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "message_id": "msg-resp",
                "conversation_id": body["conversation_id"],
                "trace_id": "wrong-trace",
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": "SUCCESS",
                "payload": {"ok": True},
            },
        )

    client = InventoryAgentClient(
        transport=httpx.MockTransport(handler),
        max_retries=3,
        backoff_seconds=(0, 0, 0),
    )

    with pytest.raises(ProtocolError):
        client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})

    assert calls["count"] == 1


def test_http_503_non_json_retries_and_preserves_idempotency_key():
    attempts: list[tuple[str | None, str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        attempts.append(
            (
                request.headers.get("Idempotency-Key"),
                body["conversation_id"],
                body["trace_id"],
                body["message_id"],
            )
        )
        if len(attempts) < 3:
            return httpx.Response(503, text="Service Temporarily Unavailable")
        return httpx.Response(
            200,
            json={
                "message_id": "msg-resp",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": "SUCCESS",
                "payload": {"reservation": {"status": "HELD"}},
            },
        )

    client = InventoryAgentClient(
        transport=httpx.MockTransport(handler),
        max_retries=3,
        backoff_seconds=(0, 0, 0),
    )

    result = client.call("reserve_stock", {"product": "PHY-LAB-01", "quantity": 1})

    assert result.status == "SUCCESS"
    assert len(attempts) == 3
    keys = {a[0] for a in attempts}
    convs = {a[1] for a in attempts}
    traces = {a[2] for a in attempts}
    msg_ids = [a[3] for a in attempts]
    assert len(keys) == 1 and next(iter(keys)) is not None
    assert len(convs) == 1
    assert len(traces) == 1
    assert len(set(msg_ids)) == 3  # fresh message_id per retry attempt


def test_http_504_retries_then_raises_timeout():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(504, text="Gateway Timeout")

    client = InventoryAgentClient(
        transport=httpx.MockTransport(handler),
        max_retries=3,
        backoff_seconds=(0, 0, 0),
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})

    assert excinfo.value.error_code == "TIMEOUT"
    assert excinfo.value.http_status == 504
    assert calls["count"] == 4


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
    assert calls["count"] == 3


def test_timeout_exception_is_retried_then_raises_timeout():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ReadTimeout("timed out", request=request)

    client = InventoryAgentClient(
        transport=httpx.MockTransport(handler),
        max_retries=2,
        backoff_seconds=(0, 0),
    )

    with pytest.raises(AgentError) as excinfo:
        client.call("check_availability", {"product": "PHY-LAB-01", "quantity": 1})

    assert excinfo.value.error_code == "TIMEOUT"
    assert calls["count"] == 3


# ---------------------------------------------------------------------------
# Health endpoint validation
# ---------------------------------------------------------------------------


def test_health_endpoint():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "healthy", "agent_id": "inventory-agent"})

    client = InventoryAgentClient(transport=httpx.MockTransport(handler))
    assert client.health()["status"] == "healthy"


def test_health_timeout_raises_agent_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("health timeout", request=request)

    client = InventoryAgentClient(transport=httpx.MockTransport(handler))
    with pytest.raises(AgentError) as excinfo:
        client.health()
    assert excinfo.value.error_code == "TIMEOUT"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="not-json"),
        httpx.Response(200, json=["not", "an", "object"]),
        httpx.Response(200, json={"agent_id": "inventory-agent"}),
        httpx.Response(200, json={"status": "   "}),
    ],
)
def test_health_malformed_response_raises_protocol_error(response):
    client = InventoryAgentClient(transport=httpx.MockTransport(lambda req: response))
    with pytest.raises(ProtocolError):
        client.health()


def test_health_http_503_raises_agent_unavailable():
    client = InventoryAgentClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(503, json={"status": "down"}))
    )
    with pytest.raises(AgentError) as excinfo:
        client.health()
    assert excinfo.value.error_code == "AGENT_UNAVAILABLE"
    assert excinfo.value.http_status == 503


# ---------------------------------------------------------------------------
# CLI / Load Generator / Fault Harness
# ---------------------------------------------------------------------------


def test_cli_handles_missing_and_invalid_json_files(tmp_path, capsys):
    code_missing = cli.main(["call", "check_availability", "--input", str(tmp_path / "missing.json")])
    assert code_missing == 2
    assert "INPUT ERROR" in capsys.readouterr().err

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    code_bad_json = cli.main(["call", "check_availability", "--input", str(bad_json)])
    assert code_bad_json == 2
    assert "Invalid JSON" in capsys.readouterr().err

    non_obj = tmp_path / "list.json"
    non_obj.write_text("[1, 2, 3]", encoding="utf-8")
    code_non_obj = cli.main(["call", "check_availability", "--input", str(non_obj)])
    assert code_non_obj == 2


def test_cli_validates_capability_inputs(capsys):
    assert cli.main(["call", "reserve_stock", "--product", "PHY-LAB-01", "--quantity", "0"]) == 2
    assert cli.main(["call", "fulfill_reservation"]) == 2
    assert cli.main(["call", "search_product"]) == 2
    capsys.readouterr()


def test_load_generator_builds_capability_specific_payloads():
    assert load_generator.build_payload("reserve_stock", product="A", quantity=2) == {
        "product": "A",
        "quantity": 2,
        "require_reservation": True,
    }
    assert load_generator.build_payload("check_availability", product="A", quantity=2) == {
        "product": "A",
        "quantity": 2,
    }
    assert load_generator.build_payload(
        "fulfill_reservation", product="", quantity=0, reservation_id="res-1"
    ) == {"reservation_id": "res-1"}
    assert load_generator.build_payload(
        "cancel_reservation", product="", quantity=0, reservation_id="res-2"
    ) == {"reservation_id": "res-2"}


@pytest.mark.parametrize(
    "kwargs",
    [
        {"capability": "reserve_stock", "product": "", "quantity": 1, "concurrency": 2, "idempotency_mode": "unique"},
        {"capability": "reserve_stock", "product": "A", "quantity": 0, "concurrency": 2, "idempotency_mode": "unique"},
        {"capability": "reserve_stock", "product": "A", "quantity": 1, "concurrency": 0, "idempotency_mode": "unique"},
        {"capability": "fulfill_reservation", "product": "A", "quantity": 1, "concurrency": 2, "idempotency_mode": "unique", "reservation_id": ""},
    ],
)
def test_load_generator_validates_parameters(kwargs):
    with pytest.raises(ValueError):
        load_generator.validate_load_params(**kwargs)


def test_load_generator_shared_vs_read_only_keys():
    captured: list = []
    outcomes = load_generator.run_load(
        base_url="http://test",
        agent_id="inventory-agent",
        client_id="load-generator",
        capability="reserve_stock",
        product="PHY-LAB-01",
        quantity=1,
        concurrency=3,
        idempotency_mode="shared",
        transport=httpx.MockTransport(
            _responder(200, "SUCCESS", {"reservation": {"status": "HELD"}}, captured)
        ),
    )
    assert len(outcomes) == 3
    assert all(o.ok for o in outcomes)
    keys = {req.headers.get("Idempotency-Key") for req, _ in captured}
    assert len(keys) == 1 and next(iter(keys)) is not None

    read_captured: list = []
    load_generator.run_load(
        base_url="http://test",
        agent_id="inventory-agent",
        client_id="load-generator",
        capability="check_availability",
        product="PHY-LAB-01",
        quantity=1,
        concurrency=2,
        idempotency_mode="unique",
        transport=httpx.MockTransport(
            _responder(200, "SUCCESS", {"availability": {"available": 5}}, read_captured)
        ),
    )
    assert all("Idempotency-Key" not in req.headers for req, _ in read_captured)


def test_fault_harness_timeout_is_deterministic():
    err = fault_harness.scenario_timeout(timeout=0.05, server_delay=0.25)
    assert err is not None
    assert err.error_code == "TIMEOUT"

# ---------------------------------------------------------------------------
# Regression tests for configuration, idempotency and retry edge cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"timeout": 0},
        {"timeout": -1},
        {"timeout": True},
        {"max_retries": -1},
        {"max_retries": 1.5},
        {"max_retries": True},
        {"backoff_seconds": (-0.1,)},
        {"backoff_seconds": (0.5, -1)},
        {"backoff_seconds": ()},
    ],
)
def test_client_rejects_invalid_configuration(kwargs):
    with pytest.raises(ValueError):
        InventoryAgentClient(**kwargs)


def test_empty_backoff_is_allowed_when_retries_disabled():
    client = InventoryAgentClient(max_retries=0, backoff_seconds=())
    client.close()


def test_side_effect_operation_generates_idempotency_key_when_omitted():
    captured: list = []
    client = InventoryAgentClient(
        transport=httpx.MockTransport(
            _responder(200, "SUCCESS", {"reservation": {"status": "HELD"}}, captured)
        )
    )
    client.call("reserve_stock", {"product": "PHY-LAB-01", "quantity": 1})
    sent_request, _ = captured[0]
    assert sent_request.headers.get("Idempotency-Key", "").strip()


@pytest.mark.parametrize("key", ["", "   "])
def test_blank_idempotency_key_is_rejected_for_side_effect_operation(key):
    client = InventoryAgentClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    )
    with pytest.raises(ValueError, match="idempotency_key"):
        client.call(
            "reserve_stock",
            {"product": "PHY-LAB-01", "quantity": 1},
            idempotency_key=key,
        )


def test_whitespace_idempotency_key_is_rejected_for_read_operation():
    client = InventoryAgentClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={})
        )
    )
    with pytest.raises(ValueError, match="idempotency_key"):
        client.call("check_availability", {"product": "A", "quantity": 1}, idempotency_key="   ")


def test_http_500_with_timeout_error_code_is_not_retried():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        body = json.loads(request.content)
        return httpx.Response(
            500,
            json={
                "message_id": "msg-resp",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": "ERROR",
                "payload": {"error": {"error_code": "TIMEOUT", "message": "internal timeout"}},
            },
        )

    client = InventoryAgentClient(
        transport=httpx.MockTransport(handler),
        max_retries=3,
        backoff_seconds=(0, 0, 0),
    )
    with pytest.raises(AgentError) as excinfo:
        client.call("reserve_stock", {"product": "PHY-LAB-01", "quantity": 1})
    assert excinfo.value.error_code == "TIMEOUT"
    assert calls["count"] == 1


def test_http_503_with_retryable_error_envelope_is_retried():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        body = json.loads(request.content)
        if calls["count"] == 1:
            return httpx.Response(
                503,
                json={
                    "message_id": "msg-resp",
                    "conversation_id": body["conversation_id"],
                    "trace_id": body["trace_id"],
                    "reply_to": body["message_id"],
                    "from": "inventory-agent",
                    "to": body["from"],
                    "type": "response",
                    "status": "ERROR",
                    "payload": {"error": {"error_code": "AGENT_UNAVAILABLE", "message": "unavailable"}},
                },
            )
        return httpx.Response(
            200,
            json={
                "message_id": "msg-resp-2",
                "conversation_id": body["conversation_id"],
                "trace_id": body["trace_id"],
                "reply_to": body["message_id"],
                "from": "inventory-agent",
                "to": body["from"],
                "type": "response",
                "status": "SUCCESS",
                "payload": {"ok": True},
            },
        )

    client = InventoryAgentClient(
        transport=httpx.MockTransport(handler),
        max_retries=1,
        backoff_seconds=(0,),
    )
    result = client.call("check_availability", {"product": "A", "quantity": 1})
    assert result.status == "SUCCESS"
    assert calls["count"] == 2


def test_request_envelope_must_not_contain_response_status():
    body = {
        "message_id": "msg-1",
        "conversation_id": "conv-1",
        "trace_id": "trace-1",
        "from": "client",
        "to": "inventory-agent",
        "type": "request",
        "status": "SUCCESS",
        "payload": {"capability": "check_availability", "input": {"product": "A"}},
    }
    with pytest.raises(ProtocolError, match="must not contain 'status'"):
        MessageEnvelope.from_wire(body)
