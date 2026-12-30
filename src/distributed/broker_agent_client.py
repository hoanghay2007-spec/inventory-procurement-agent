
from __future__ import annotations

import asyncio
import math
from typing import Any
from uuid import uuid4

from src.common.schemas import AgentResponse
from src.distributed.broker import BrokerClient, BrokerError
from src.distributed.config import Settings, settings
from src.distributed.pending_requests import (
    PendingRequestManager,
    ResponseProtocolError,
)
from src.distributed.registry import RegistryClient, RegistryError


class BrokerInvocationError(RuntimeError):
    """Base error for Broker-based Agent invocation."""


class BrokerAgentNotFoundError(BrokerInvocationError):
    """No ONLINE Agent provides the requested capability."""


class BrokerAmbiguousProviderError(BrokerInvocationError):
    """More than one provider matches the requested capability."""


class BrokerAgentUnavailableError(BrokerInvocationError):
    """Registry, Broker, or remote Agent is unavailable."""


SIDE_EFFECT_CAPABILITIES = {
    "reserve_stock",
    "fulfill_reservation",
    "cancel_reservation",
}


class BrokerAgentClient:
    """Request-response client using Registry discovery and Broker Pull."""

    def __init__(
        self,
        registry: RegistryClient,
        broker: BrokerClient,
        pending: PendingRequestManager,
        config: Settings = settings,
    ) -> None:
        self.registry = registry
        self.broker = broker
        self.pending = pending
        self.config = config

    async def invoke(
        self,
        capability: str,
        input_data: dict[str, Any],
        *,
        conversation_id: str,
        trace_id: str,
        timeout: float | None = None,
        target_agent_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> AgentResponse:
        # 1. Validate input.
        if not isinstance(capability, str) or not capability.strip():
            raise ValueError("capability must be a non-empty string")

        if not isinstance(input_data, dict):
            raise ValueError("input_data must be an object")

        if idempotency_key is not None:
            if (
                not isinstance(idempotency_key, str)
                or not idempotency_key.strip()
                or len(idempotency_key.strip()) > 128
            ):
                raise ValueError(
                    "idempotency_key must contain 1-128 non-whitespace characters"
                )
            idempotency_key = idempotency_key.strip()

        if capability.strip() in SIDE_EFFECT_CAPABILITIES and idempotency_key is None:
            raise ValueError(
                f"idempotency_key is required for {capability.strip()}"
            )

        if (
            not isinstance(conversation_id, str)
            or not conversation_id.strip()
        ):
            raise ValueError(
                "conversation_id must be a non-empty string"
            )
        conversation_id = conversation_id.strip()

        if not isinstance(trace_id, str) or not trace_id.strip():
            raise ValueError("trace_id must be a non-empty string")
        trace_id = trace_id.strip()

        if target_agent_id is not None:
            if (
                not isinstance(target_agent_id, str)
                or not target_agent_id.strip()
            ):
                raise ValueError(
                    "target_agent_id must be a non-empty string"
                )
            target_agent_id = target_agent_id.strip()

        # 2. Validate effective timeout.
        effective_timeout = (
            self.config.request_timeout if timeout is None else timeout
        )

        if (
            isinstance(effective_timeout, bool)
            or not isinstance(effective_timeout, (int, float))
            or not math.isfinite(effective_timeout)
            or effective_timeout <= 0
        ):
            raise ValueError(
                "timeout must be a finite positive number"
            )

        # 3. Discover provider through Registry.
        try:
            providers = await self.registry.discover(
                capability.strip()
            )
        except RegistryError as exc:
            raise BrokerAgentUnavailableError(
                "Registry discovery is unavailable"
            ) from exc

        if target_agent_id is not None:
            providers = [
                provider
                for provider in providers
                if isinstance(provider.agent_id, str)
                and provider.agent_id.strip() == target_agent_id
            ]

        if not providers:
            raise BrokerAgentNotFoundError(
                f"No ONLINE provider found for capability "
                f"'{capability.strip()}'"
            )

        if len(providers) > 1:
            raise BrokerAmbiguousProviderError(
                "Multiple providers found; specify target_agent_id"
            )

        provider = providers[0]

        # Broker Pull agents use the Registry card for identity/discovery only.
        # The endpoint (often https://pull.invalid) is not an HTTP invocation URL.

        # 4. Validate discovered provider.
        provider_agent_id = provider.agent_id

        if (
            not isinstance(provider_agent_id, str)
            or not provider_agent_id.strip()
        ):
            raise BrokerInvocationError(
                "Registry returned a provider with invalid agent_id"
            )
        provider_agent_id = provider_agent_id.strip()

        # 5. Register pending request BEFORE sending.
        request_id = str(uuid4())

        future = self.pending.register(
            request_id,
            expected_agent_id=provider_agent_id,
            conversation_id=conversation_id,
            trace_id=trace_id,
        )

        try:
            # 6. Send request through Broker.
            try:
                await self.broker.send(
                    to=provider_agent_id,
                    message_id=request_id,
                    message_type="request",
                    payload={
                        "capability": capability.strip(),
                        "input": input_data,
                        **(
                            {"idempotency_key": idempotency_key}
                            if idempotency_key is not None
                            else {}
                        ),
                    },
                    trace_id=trace_id,
                    conversation_id=conversation_id,
                )
            except BrokerError as exc:
                raise BrokerAgentUnavailableError(
                    "Broker request send failed"
                ) from exc

            # 7. Wait for correlated response.
            try:
                return await self.pending.wait(
                    request_id,
                    future,
                    timeout=float(effective_timeout),
                )

            except asyncio.TimeoutError as exc:
                raise BrokerAgentUnavailableError(
                    f"Agent '{provider_agent_id}' response timed out"
                ) from exc

            except ResponseProtocolError as exc:
                raise BrokerInvocationError(
                    str(exc)
                ) from exc

        finally:
            # 8. Always cleanup pending state.
            # Safe even if PendingRequestManager.wait() already cleaned it.
            self.pending.discard(request_id, future)
