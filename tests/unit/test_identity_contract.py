from __future__ import annotations

import json

import httpx
import pytest

from src.distributed.identity import IdentityError, IdentityTokenClient
from src.distributed.config import Settings


@pytest.fixture
def anyio_backend():
    return "asyncio"


def make_settings(tmp_path):
    credentials = tmp_path / "credentials.json"
    credentials.write_text(
        json.dumps({
            "client_id": "inventory-agent",
            "client_secret": "test-secret",
        }),
        encoding="utf-8",
    )
    return Settings(
        agent_id="inventory-agent",
        identity_url="https://identity.test",
        broker_url="https://broker.test",
        token_resource="urn:mi4304:staging:broker",
        scopes=("broker:send", "broker:receive", "broker:ack"),
        agent_secret_file=str(credentials),
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    "body",
    [
        {"access_token": "jwt", "token_type": "MAC", "expires_in": 300,
         "scope": "broker:send broker:receive broker:ack"},
        {"access_token": "jwt", "token_type": "Bearer", "expires_in": 0,
         "scope": "broker:send broker:receive broker:ack"},
        {"access_token": "jwt", "token_type": "Bearer", "expires_in": 300,
         "scope": "broker:send broker:receive"},
    ],
)
async def test_identity_rejects_invalid_token_metadata(tmp_path, body):
    config = make_settings(tmp_path)
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=body)
        )
    )
    identity = IdentityTokenClient(config, http)
    try:
        with pytest.raises(IdentityError):
            await identity.get_token()
    finally:
        await http.aclose()


@pytest.mark.anyio
async def test_identity_normalizes_access_token_whitespace(tmp_path):
    config = make_settings(tmp_path)
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "access_token": "  jwt-normalized  ",
                    "token_type": "Bearer",
                    "expires_in": 300,
                    "scope": "broker:send broker:receive broker:ack",
                },
            )
        )
    )
    identity = IdentityTokenClient(config, http)
    try:
        assert await identity.get_token() == "jwt-normalized"
    finally:
        await http.aclose()


@pytest.mark.anyio
async def test_identity_coalesces_concurrent_token_requests(tmp_path):
    import asyncio

    config = make_settings(tmp_path)
    calls = 0

    async def handler(request):
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        return httpx.Response(
            200,
            json={
                "access_token": "shared-jwt",
                "token_type": "Bearer",
                "expires_in": 300,
                "scope": "broker:send broker:receive broker:ack",
            },
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    identity = IdentityTokenClient(config, http)
    try:
        tokens = await asyncio.gather(*(identity.get_token() for _ in range(12)))
        assert tokens == ["shared-jwt"] * 12
        assert calls == 1
    finally:
        await http.aclose()
