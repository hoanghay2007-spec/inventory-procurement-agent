from __future__ import annotations

from uuid import uuid4
from urllib.parse import urlsplit
from typing import Any

import httpx

from src.common.schemas import AgentResponse
from src.distributed.config import Settings, settings
from src.distributed.registry import RegistryClient, RegistryError


class AgentInvocationError(RuntimeError):
    """Base error for Agent-to-Agent invocation."""


class AgentNotFoundError(AgentInvocationError):
    """No online provider exposes the requested capability."""


class AmbiguousProviderError(AgentInvocationError):
    """More than one provider matches and no target was specified."""


class AgentUnavailableError(AgentInvocationError):
    """The selected Agent cannot be reached."""


class AgentProtocolError(AgentInvocationError):
    """The remote Agent returned an invalid response."""


class AgentClient:
    """Direct HTTP client for invoking Agents discovered via Registry."""

    def __init__(
        self,
        registry: RegistryClient,
        config: Settings = settings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.registry = registry
        self.config = config
        self.client = client or httpx.AsyncClient(timeout=config.request_timeout)
        self._owns_client = client is None

    async def close(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def invoke(
        self,
        capability: str,
        input_data: dict[str, Any],
        *,
        conversation_id: str,
        trace_id: str,
        target_agent_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> AgentResponse:
        """Discover, invoke and validate one remote Agent response."""
        if not isinstance(capability, str) or not capability.strip():
            raise ValueError("capability must be a non-empty string")
        if not isinstance(input_data, dict):
            raise ValueError("input_data must be an object")
        if not isinstance(conversation_id, str) or not conversation_id.strip():
            raise ValueError("conversation_id must be a non-empty string")
        if not isinstance(trace_id, str) or not trace_id.strip():
            raise ValueError("trace_id must be a non-empty string")
        if target_agent_id is not None and (
            not isinstance(target_agent_id, str) or not target_agent_id.strip()
        ):
            raise ValueError("target_agent_id must be a non-empty string when set")

        try:
            providers = await self.registry.discover(capability.strip())
        except RegistryError as exc:
            raise AgentUnavailableError(
                "Agent Registry discovery is unavailable"
            ) from exc

        if target_agent_id is not None:
            providers = [
                provider for provider in providers
                if provider.agent_id == target_agent_id
            ]

        if not providers:
            raise AgentNotFoundError(
                f"No ONLINE provider found for capability '{capability}'"
            )
        if len(providers) > 1:
            raise AmbiguousProviderError(
                "Multiple providers found; specify target_agent_id"
            )

        provider = providers[0]
        parsed = urlsplit(provider.endpoint)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.hostname == "pull.invalid"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise AgentProtocolError(
                "Provider endpoint is not a valid callable HTTP business endpoint"
            )

        request_message_id = str(uuid4())
        envelope = {
            "message_id": request_message_id,
            "conversation_id": conversation_id,
            "trace_id": trace_id,
            "from": self.config.agent_id,
            "to": provider.agent_id,
            "type": "request",
            "payload": {
                "capability": capability.strip(),
                "input": input_data,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "X-Trace-Id": trace_id,
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        try:
            response = await self.client.post(
                provider.endpoint,
                json=envelope,
                headers=headers,
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise AgentUnavailableError(
                f"Agent '{provider.agent_id}' timed out"
            ) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status >= 500:
                raise AgentUnavailableError(
                    f"Agent '{provider.agent_id}' returned HTTP {status}"
                ) from exc
            raise AgentProtocolError(
                f"Agent '{provider.agent_id}' rejected the request with HTTP {status}"
            ) from exc
        except httpx.RequestError as exc:
            raise AgentUnavailableError(
                f"Agent '{provider.agent_id}' is unreachable"
            ) from exc

        try:
            body = response.json()
        except ValueError as exc:
            raise AgentProtocolError(
                "Remote Agent returned invalid JSON"
            ) from exc

        try:
            result = AgentResponse.model_validate(body)
        except Exception as exc:
            # Pydantic validation errors vary by installed major version.
            raise AgentProtocolError(
                "Remote Agent returned an invalid Response Envelope"
            ) from exc

        if result.reply_to != request_message_id:
            raise AgentProtocolError("Response reply_to does not match request")
        if result.conversation_id != conversation_id:
            raise AgentProtocolError("Response conversation_id mismatch")
        if result.trace_id != trace_id:
            raise AgentProtocolError("Response trace_id mismatch")
        if result.from_ != provider.agent_id:
            raise AgentProtocolError("Response sender does not match provider")
        if result.to != self.config.agent_id:
            raise AgentProtocolError("Response recipient does not match caller")

        return result
