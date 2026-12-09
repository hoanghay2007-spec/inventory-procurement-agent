
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

from src.distributed.config import Settings, settings
from src.distributed.identity import IdentityError, IdentityTokenClient


class BrokerError(RuntimeError):
    """Raised when a Broker operation fails."""


class BrokerClient:
    def __init__(
        self,
        token_client: IdentityTokenClient,
        config: Settings = settings,
        client: httpx.AsyncClient | None = None,
    ):
        self.token_client = token_client
        self.config = config

        self.client = (
            client
            if client is not None
            else httpx.AsyncClient(
                timeout=config.request_timeout
            )
        )

        self._owned_client = client is None

    async def close(self) -> None:
        """Close only the HTTP client owned by this BrokerClient."""

        if self._owned_client:
            await self.client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        scope: str,
        *,
        trace_id: str | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        if not self.config.broker_url:
            raise BrokerError(
                "BROKER_URL is not configured"
            )

        if scope not in self.config.scopes:
            raise BrokerError(
                f"Required scope is not configured: {scope}"
            )

        url = (
            f"{self.config.broker_url.rstrip('/')}{path}"
        )

        base_headers = dict(
            kwargs.pop("headers", {})
        )

        # Retry exactly once after HTTP 401.
        # Do not blindly retry network failures because POST /send
        # may have been accepted by Broker before a timeout occurred.
        for attempt in range(2):
            try:
                token = await self.token_client.get_token()

                headers = dict(base_headers)
                headers["Authorization"] = (
                    f"Bearer {token}"
                )

                if trace_id:
                    headers["X-Trace-Id"] = trace_id

                response = await self.client.request(
                    method,
                    url,
                    headers=headers,
                    **kwargs,
                )

            except IdentityError as exc:
                raise BrokerError(
                    "Broker authentication setup failed"
                ) from exc

            except httpx.HTTPError as exc:
                raise BrokerError(
                    f"Broker {method} {path} network request failed"
                ) from exc

            # asyncio.CancelledError is intentionally not caught.
            # Cancellation must propagate to the Worker during shutdown.

            if response.status_code == 401 and attempt == 0:
                # Invalidate the token used by this request.
                await self.token_client.invalidate(token)
                continue

            if response.status_code >= 400:
                # Never expose response body or Authorization in errors.
                raise BrokerError(
                    f"Broker {method} {path} failed with HTTP "
                    f"{response.status_code}"
                )

            return response

        raise BrokerError(
            "Broker authentication failed after one refresh"
        )

    async def send(
        self,
        *,
        to: str,
        message_id: str,
        message_type: str,
        payload: dict[str, Any],
        trace_id: str | None = None,
        conversation_id: str | None = None,
        reply_to: str | None = None,
    ) -> None:
        """Publish one message using the documented Broker envelope."""

        body: dict[str, Any] = {
            "message_id": message_id,
            "timestamp": datetime.now(
                timezone.utc
            ).isoformat(),
            "from": self.config.agent_id,
            "to": to,
            "type": message_type,
            "payload": payload,
        }

        # Optional correlation metadata belongs at envelope level.
        if conversation_id is not None:
            body["conversation_id"] = conversation_id

        if reply_to is not None:
            body["reply_to"] = reply_to

        await self._request(
            "POST",
            "/send",
            "broker:send",
            json=body,
            trace_id=trace_id,
        )

    async def receive(
        self,
        wait: int | None = None,
    ) -> list[dict[str, Any]]:
        """Pull messages using Broker long polling."""

        configured_wait = (
            self.config.broker_poll_wait
            if wait is None
            else wait
        )

        # Broker long-poll wait is limited to 1..20 seconds.
        poll_wait = min(
            max(int(configured_wait), 1),
            20,
        )

        query = (
            f"/receive?agent_id="
            f"{quote(self.config.agent_id, safe='')}"
            f"&wait={poll_wait}"
        )

        # HTTP timeout must exceed Broker long-poll wait.
        response = await self._request(
            "GET",
            query,
            "broker:receive",
            timeout=float(poll_wait + 5),
        )

        try:
            body = response.json()
        except ValueError as exc:
            raise BrokerError(
                "Broker receive returned invalid JSON"
            ) from exc

        if isinstance(body, list):
            return body

        if isinstance(body, dict):
            messages = body.get("messages")

            if isinstance(messages, list):
                return messages

            if not body:
                return []

        raise BrokerError(
            "Broker receive response must be a list "
            "or contain a messages list"
        )

    async def ack(
        self,
        message_id: str,
        status: str = "success",
    ) -> None:
        """Acknowledge one delivered message."""

        if status not in {"success", "failed"}:
            raise ValueError(
                "ACK status must be 'success' or 'failed'"
            )

        await self._request(
            "POST",
            f"/messages/{quote(message_id, safe='')}/ack",
            "broker:ack",
            json={
                "agent_id": self.config.agent_id,
                "status": status,
            },
        )
