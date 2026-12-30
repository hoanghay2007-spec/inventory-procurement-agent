
from __future__ import annotations

import logging
from datetime import datetime, timezone
from time import perf_counter
from typing import Any
from urllib.parse import quote

import httpx

from src.distributed.config import Settings, settings
from src.distributed.identity import IdentityError, IdentityTokenClient


logger = logging.getLogger("inventory_agent.broker")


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

        base_headers = dict(kwargs.pop("headers", {}))
        body = kwargs.get("json")
        message_id = body.get("message_id") if isinstance(body, dict) else None
        if message_id is None and "/messages/" in path:
            message_id = path.split("/messages/", 1)[1].split("/", 1)[0]

        if path == "/send":
            action = "send"
        elif path.startswith("/receive"):
            action = "receive"
        elif "/ack" in path:
            action = "ack"
        else:
            action = method.lower()

        conversation_id = body.get("conversation_id") if isinstance(body, dict) else None
        from_agent_id = None
        to_agent_id = None
        if action == "send" and isinstance(body, dict):
            from_agent_id = body.get("from")
            to_agent_id = body.get("to")
        elif action == "receive":
            to_agent_id = self.config.agent_id
        elif action == "ack":
            from_agent_id = self.config.agent_id

        log_context = {
            "trace_id": trace_id,
            "message_id": message_id,
            "conversation_id": conversation_id,
            "agent_id": self.config.agent_id,
            "from_agent_id": from_agent_id,
            "to_agent_id": to_agent_id,
        }
        started = perf_counter()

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
                logger.warning(
                    "Broker authentication setup failed",
                    extra={
                        "event": "broker_operation_failed",
                        "action": action,
                        **log_context,
                        "latency_ms": round((perf_counter() - started) * 1000, 2),
                        "retry_count": attempt,
                        "error": "IDENTITY_ERROR",
                    },
                )
                raise BrokerError(
                    "Broker authentication setup failed"
                ) from exc

            except httpx.HTTPError as exc:
                logger.warning(
                    "Broker network request failed",
                    extra={
                        "event": "broker_operation_failed",
                        "action": action,
                        **log_context,
                        "latency_ms": round((perf_counter() - started) * 1000, 2),
                        "retry_count": attempt,
                        "error": type(exc).__name__,
                    },
                )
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
                logger.warning(
                    "Broker operation returned an error",
                    extra={
                        "event": "broker_operation_failed",
                        "action": action,
                        **log_context,
                        "latency_ms": round((perf_counter() - started) * 1000, 2),
                        "retry_count": attempt,
                        "http_status": response.status_code,
                        "error": f"HTTP_{response.status_code}",
                    },
                )
                # Never expose response body or Authorization in errors.
                raise BrokerError(
                    f"Broker {method} {path} failed with HTTP "
                    f"{response.status_code}"
                )

            logger.info(
                "Broker operation completed",
                extra={
                    "event": "broker_operation_completed",
                    "action": action,
                    **log_context,
                    "latency_ms": round((perf_counter() - started) * 1000, 2),
                    "retry_count": attempt,
                    "http_status": response.status_code,
                    "outcome": "success",
                },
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

        if trace_id is not None:
            body["trace_id"] = trace_id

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

        parse_started = perf_counter()
        try:
            body = response.json()
        except ValueError as exc:
            logger.warning(
                "Broker receive returned invalid JSON",
                extra={
                    "event": "broker_operation_failed",
                    "action": "receive",
                    "agent_id": self.config.agent_id,
                    "to_agent_id": self.config.agent_id,
                    "latency_ms": round((perf_counter() - parse_started) * 1000, 2),
                    "retry_count": 0,
                    "http_status": response.status_code,
                    "error": "INVALID_JSON",
                    "outcome": "failure",
                },
            )
            raise BrokerError(
                "Broker receive returned invalid JSON"
            ) from exc

        if isinstance(body, list):
            messages = body
        elif isinstance(body, dict):
            messages = body.get("messages")
            if messages is None and not body:
                messages = []
        else:
            messages = None

        if not isinstance(messages, list):
            logger.warning(
                "Broker receive returned an unsupported response shape",
                extra={
                    "event": "broker_operation_failed",
                    "action": "receive",
                    "agent_id": self.config.agent_id,
                    "to_agent_id": self.config.agent_id,
                    "latency_ms": round((perf_counter() - parse_started) * 1000, 2),
                    "retry_count": 0,
                    "http_status": response.status_code,
                    "error": "INVALID_RESPONSE_SHAPE",
                    "outcome": "failure",
                },
            )
            raise BrokerError(
                "Broker receive response must be a list "
                "or contain a messages list"
            )

        logger.info(
            "Broker receive batch parsed",
            extra={
                "event": "broker_receive_batch",
                "action": "receive",
                "agent_id": self.config.agent_id,
                "to_agent_id": self.config.agent_id,
                "message_count": len(messages),
                "outcome": "success",
            },
        )
        return messages

    async def ack(
        self,
        message_id: str,
        status: str = "success",
        *,
        trace_id: str | None = None,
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
            trace_id=trace_id,
        )
