
from fastapi.testclient import TestClient

from src.main import app
from src.distributed.config import settings

client = TestClient(app)


def make_payload(
    capability="check_availability",
    destination=None,
):
    if destination is None:
        destination = settings.agent_id

    return {
        "message_id": "msg-001",
        "conversation_id": "conv-001",
        "trace_id": "trace-001",
        "from": "test-client",
        "to": destination,
        "type": "request",
        "payload": {
            "capability": capability,
            "input": {
                "product": "PHY-LAB-01",
                "quantity": 10,
            },
        },
    }


def test_health():
    response = client.get(
        "/health",
        headers={"X-Trace-Id": "health-trace-001"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
    assert response.headers["X-Trace-Id"] == "health-trace-001"


def test_health_generates_trace_id_when_missing():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.headers.get("X-Trace-Id")
    assert len(response.headers["X-Trace-Id"]) > 0


def test_agent_request():
    response = client.post(
        "/agent",
        json=make_payload(),
    )

    assert response.status_code == 200

    body = response.json()

    assert body["status"] == "SUCCESS"
    assert body["type"] == "response"
    assert body["trace_id"] == "trace-001"
    assert response.headers["X-Trace-Id"] == "trace-001"
    assert body["conversation_id"] == "conv-001"
    assert body["reply_to"] == "msg-001"
    assert body["from"] == settings.agent_id
    assert body["to"] == "test-client"


def test_unsupported_capability_returns_error_envelope():
    response = client.post(
        "/agent",
        json=make_payload(capability="unknown_capability"),
    )

    assert response.status_code == 400

    body = response.json()

    assert body["type"] == "response"
    assert body["status"] == "ERROR"
    assert body["trace_id"] == "trace-001"
    assert body["reply_to"] == "msg-001"
    assert body["payload"]["error"]["error_code"] == "INVALID_REQUEST"


def test_wrong_destination_returns_error_envelope():
    response = client.post(
        "/agent",
        json=make_payload(destination="another-agent"),
    )

    assert response.status_code == 400

    body = response.json()

    assert body["status"] == "ERROR"
    assert body["payload"]["error"]["error_code"] == "INVALID_REQUEST"


def test_missing_trace_id_returns_validation_error():
    payload = make_payload()
    del payload["trace_id"]

    response = client.post("/agent", json=payload)

    assert response.status_code == 422
    assert response.headers.get("X-Trace-Id")
    body = response.json()
    assert body["type"] == "response"
    assert body["status"] == "ERROR"
    assert body["payload"]["error"]["error_code"] == "INVALID_REQUEST"
    assert body["reply_to"] == "msg-001"
    assert body["conversation_id"] == "conv-001"


def test_missing_trace_id_uses_incoming_header():
    payload = make_payload()
    del payload["trace_id"]

    response = client.post(
        "/agent",
        json=payload,
        headers={"X-Trace-Id": "incoming-trace-001"},
    )

    assert response.status_code == 422
    assert response.headers["X-Trace-Id"] == "incoming-trace-001"
    body = response.json()
    assert body["status"] == "ERROR"
    assert body["trace_id"] == "incoming-trace-001"
    assert body["payload"]["error"]["error_code"] == "INVALID_REQUEST"


def test_internal_error_returns_error_envelope(monkeypatch):
    def raise_unexpected_error(*args, **kwargs):
        raise RuntimeError("Simulated internal failure")

    monkeypatch.setattr(
        "src.api.routes.handle_request",
        raise_unexpected_error,
    )

    response = client.post(
        "/agent",
        json={
            "message_id": "msg-500",
            "conversation_id": "conv-500",
            "trace_id": "trace-500",
            "from": "client",
            "to": settings.agent_id,
            "type": "request",
            "payload": {
                "capability": "search_product",
                "input": {"keyword": "laptop"},
            },
        },
    )

    assert response.status_code == 500

    body = response.json()

    assert body["type"] == "response"
    assert body["status"] == "ERROR"
    assert body["trace_id"] == "trace-500"
    assert response.headers["X-Trace-Id"] == "trace-500"
    assert body["reply_to"] == "msg-500"
    assert body["payload"]["error"]["error_code"] == "INTERNAL_ERROR"
