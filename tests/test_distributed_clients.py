from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from src.distributed.broker import BrokerClient, BrokerError
from src.distributed.config import Settings
from src.distributed.identity import IdentityTokenClient


@pytest.fixture
def anyio_backend():
    # The project currently has AnyIO but not pytest-asyncio.
    return "asyncio"


def make_settings(tmp_path, **overrides):
    credentials = tmp_path / "agent-credentials.json"
    credentials.write_text(
        json.dumps({
            "client_id": "inventory-agent",
            "client_secret": "test-secret",
        }),
        encoding="utf-8",
    )
    values = {
        "agent_id": "inventory-agent",
        "identity_url": "https://identity.test",
        "broker_url": "https://broker.test",
        "token_resource": "urn:mi4304:staging:broker",
        "scopes": ("broker:send", "broker:receive", "broker:ack"),
        "agent_secret_file": str(credentials),
        "request_timeout": 2.0,
        "broker_poll_wait": 20,
        "broker_reconnect_seconds": 0.1,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.mark.anyio
async def test_identity_fetches_token_and_sends_contract_fields(tmp_path):
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "access_token": "token-1",
                "token_type": "Bearer",
                "expires_in": 300,
                "scope": "broker:send broker:receive broker:ack",
            },
        )

    config = make_settings(tmp_path)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    identity = IdentityTokenClient(config, client)

    try:
        token = await identity.get_token()
        assert token == "token-1"
        assert len(seen) == 1

        request = seen[0]
        assert request.method == "POST"
        assert str(request.url) == "https://identity.test/oauth/token"
        assert request.headers["content-type"].startswith(
            "application/x-www-form-urlencoded"
        )

        form = parse_qs(request.content.decode())
        assert form["grant_type"] == ["client_credentials"]
        assert form["resource"] == ["urn:mi4304:staging:broker"]
        assert form["scope"] == [
            "broker:send broker:receive broker:ack"
        ]

        # HTTP Basic username must be agent_id.
        assert request.headers["authorization"].startswith("Basic ")
        assert await identity.get_token() == "token-1"
        assert len(seen) == 1  # cached token reused
    finally:
        await identity.close()
        await client.aclose()


@pytest.mark.anyio
async def test_identity_rejects_non_object_or_missing_token(tmp_path):
    responses = iter([
        httpx.Response(200, json=["not", "an", "object"]),
    ])

    def handler(request):
        return next(responses)

    config = make_settings(tmp_path)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    identity = IdentityTokenClient(config, client)

    try:
        with pytest.raises(Exception, match="JSON object"):
            await identity.get_token()
    finally:
        await identity.close()
        await client.aclose()


@pytest.mark.anyio
async def test_identity_wraps_http_error_without_exposing_secret(tmp_path):
    def handler(request):
        return httpx.Response(401, json={"error": "invalid_client"})

    config = make_settings(tmp_path)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    identity = IdentityTokenClient(config, client)

    try:
        with pytest.raises(Exception, match="Unable to obtain access token"):
            await identity.get_token()
    finally:
        await identity.close()
        await client.aclose()


class StubTokenClient:
    def __init__(self, tokens):
        self.tokens = iter(tokens)
        self.invalidated = []

    async def get_token(self):
        return next(self.tokens)

    async def invalidate(self, token=None):
        self.invalidated.append(token)


@pytest.mark.anyio
async def test_broker_send_uses_documented_transport_envelope(tmp_path):
    captured = {}

    def handler(request):
        captured["request"] = request
        captured["json"] = json.loads(request.content)
        return httpx.Response(202, json={"accepted": True})

    config = make_settings(tmp_path)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    tokens = StubTokenClient(["jwt-1"])
    broker = BrokerClient(tokens, config, http)

    try:
        await broker.send(
            to="supplier-agent",
            message_id="msg-001",
            message_type="request",
            payload={"capability": "check_stock", "input": {"sku": "A1"}},
            trace_id="trace-001",
        )

        request = captured["request"]
        body = captured["json"]
        assert request.method == "POST"
        assert request.url.path == "/send"
        assert request.headers["authorization"] == "Bearer jwt-1"
        assert request.headers["x-trace-id"] == "trace-001"

        assert set(body) == {
            "message_id", "timestamp", "from", "to", "type", "payload", "trace_id"
        }
        assert body["message_id"] == "msg-001"
        assert body["from"] == "inventory-agent"
        assert body["to"] == "supplier-agent"
        assert body["type"] == "request"
        assert body["payload"]["capability"] == "check_stock"
        assert body["trace_id"] == "trace-001"
        assert "conversation_id" not in body
        assert "reply_to" not in body
    finally:
        await broker.close()
        await http.aclose()


@pytest.mark.anyio
async def test_broker_send_includes_optional_correlation_metadata(tmp_path):
    captured = {}

    def handler(request):
        captured["request"] = request
        captured["json"] = json.loads(request.content)
        return httpx.Response(202, json={"accepted": True})

    config = make_settings(tmp_path)
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    )
    tokens = StubTokenClient(["jwt-1"])
    broker = BrokerClient(tokens, config, http)

    try:
        await broker.send(
            to="procurement-agent",
            message_id="response-001",
            message_type="response",
            payload={"status": "SUCCESS"},
            trace_id="trace-001",
            conversation_id="conv-001",
            reply_to="request-001",
        )

        body = captured["json"]

        assert captured["request"].method == "POST"
        assert captured["request"].url.path == "/send"

        assert body["message_id"] == "response-001"
        assert body["conversation_id"] == "conv-001"
        assert body["reply_to"] == "request-001"
        assert body["from"] == "inventory-agent"
        assert body["to"] == "procurement-agent"
        assert body["type"] == "response"
        assert body["payload"] == {"status": "SUCCESS"}

        assert body["trace_id"] == "trace-001"
        assert captured["request"].headers["x-trace-id"] == "trace-001"

    finally:
        await broker.close()
        await http.aclose()


@pytest.mark.anyio
async def test_broker_receive_and_ack_contract(tmp_path):
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(
                200,
                json=[{
                    "message_id": "msg-002",
                    "trace_id": "trace-002",
                    "from": "supplier-agent",
                    "to": "inventory-agent",
                    "type": "request",
                    "payload": {},
                }],
            )
        return httpx.Response(200, json={"ok": True})

    config = make_settings(tmp_path)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    broker = BrokerClient(StubTokenClient(["jwt-1", "jwt-1"]), config, http)

    try:
        messages = await broker.receive(wait=999)
        assert len(messages) == 1
        assert requests[0].url.path == "/receive"
        assert requests[0].url.params["agent_id"] == "inventory-agent"
        assert requests[0].url.params["wait"] == "20"

        await broker.ack("msg-002", "success")
        ack_request = requests[1]
        assert ack_request.method == "POST"
        assert ack_request.url.path == "/messages/msg-002/ack"
        assert json.loads(ack_request.content) == {
            "agent_id": "inventory-agent",
            "status": "success",
        }
    finally:
        await broker.close()
        await http.aclose()


@pytest.mark.anyio
async def test_broker_retries_once_after_401_with_refreshed_token(tmp_path):
    auth_headers = []

    def handler(request):
        auth_headers.append(request.headers.get("authorization"))
        if len(auth_headers) == 1:
            return httpx.Response(401)
        return httpx.Response(202)

    config = make_settings(tmp_path)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    tokens = StubTokenClient(["old-jwt", "new-jwt"])
    broker = BrokerClient(tokens, config, http)

    try:
        await broker.send(
            to="peer-agent",
            message_id="msg-003",
            message_type="request",
            payload={"capability": "ping", "input": {}},
        )
        assert auth_headers == ["Bearer old-jwt", "Bearer new-jwt"]
        assert tokens.invalidated == ["old-jwt"]
    finally:
        await broker.close()
        await http.aclose()


@pytest.mark.anyio
async def test_broker_does_not_retry_non_401_http_error(tmp_path):
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return httpx.Response(503)

    config = make_settings(tmp_path)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    broker = BrokerClient(StubTokenClient(["jwt-1"]), config, http)

    try:
        with pytest.raises(BrokerError, match="HTTP 503"):
            await broker.send(
                to="peer-agent",
                message_id="msg-004",
                message_type="request",
                payload={},
            )
        assert calls == 1
    finally:
        await broker.close()
        await http.aclose()


@pytest.mark.anyio
async def test_broker_rejects_unconfigured_scope(tmp_path):
    config = make_settings(tmp_path, scopes=("broker:receive",))
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={})
        )
    )
    broker = BrokerClient(StubTokenClient(["jwt-1"]), config, http)

    try:
        with pytest.raises(BrokerError, match="broker:send"):
            await broker.send(
                to="peer-agent",
                message_id="msg-005",
                message_type="request",
                payload={},
            )
    finally:
        await broker.close()
        await http.aclose()


@pytest.mark.anyio
async def test_broker_wraps_network_timeout(tmp_path):
    def handler(request):
        raise httpx.ConnectTimeout("simulated timeout")

    config = make_settings(tmp_path)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    broker = BrokerClient(StubTokenClient(["jwt-1"]), config, http)

    try:
        with pytest.raises(BrokerError, match="network request failed"):
            await broker.send(
                to="peer-agent",
                message_id="msg-006",
                message_type="request",
                payload={},
            )
    finally:
        await broker.close()
        await http.aclose()
