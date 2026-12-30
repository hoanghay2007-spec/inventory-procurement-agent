from __future__ import annotations

import asyncio
import logging
from time import perf_counter
from uuid import uuid4
from typing import Any
from urllib.parse import urlsplit

import httpx

from src.common.schemas import AgentResponse
from src.distributed.config import Settings, settings
from src.distributed.registry import RegistryClient, RegistryError


logger = logging.getLogger(__name__)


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

    # Scope contract: at most two retries after the initial attempt.
    MAX_RETRIES = 2
    RETRYABLE_HTTP_STATUSES = {502, 503, 504}
    BACKOFF_SECONDS = (0.5, 1.0)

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

    @staticmethod
    def _log_retry(
        *,
        agent_id: str,
        caller_agent_id: str,
        capability: str,
        message_id: str,
        conversation_id: str,
        trace_id: str,
        retry_count: int,
        latency_ms: float,
        error: str | None = None,
        http_status: int | None = None,
    ) -> None:
        logger.warning(
            "Retrying transient Agent invocation failure",
            extra={
                "event": "agent_invocation_retry",
                "agent_id": agent_id,
                "from_agent_id": caller_agent_id,
                "to_agent_id": agent_id,
                "agent_path": f"{caller_agent_id}->{agent_id}",
                "operation": capability,
                "message_id": message_id,
                "conversation_id": conversation_id,
                "trace_id": trace_id,
                "latency_ms": latency_ms,
                "retry_count": retry_count,
                "error": error,
                "http_status": http_status,
            },
        )

    @staticmethod
    def _log_invocation_failure(
        *,
        capability: str,
        conversation_id: str,
        trace_id: str,
        started: float,
        error: str,
        caller_agent_id: str = "unknown",
        agent_id: str | None = None,
        message_id: str | None = None,
        http_status: int | None = None,
        retry_count: int = 0,
    ) -> None:
        logger.warning(
            "Direct Agent invocation failed",
            extra={
                "event": "agent_invocation_failed",
                "outcome": "failure",
                "agent_id": agent_id,
                "from_agent_id": caller_agent_id,
                "to_agent_id": agent_id,
                "agent_path": f"{caller_agent_id}->{agent_id}" if agent_id else caller_agent_id,
                "operation": capability,
                "message_id": message_id,
                "conversation_id": conversation_id,
                "trace_id": trace_id,
                "latency_ms": round((perf_counter() - started) * 1000, 2),
                "retry_count": retry_count,
                "http_status": http_status,
                "error": error,
            },
        )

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
        if idempotency_key is not None and (
            not isinstance(idempotency_key, str)
            or not idempotency_key.strip()
            or len(idempotency_key.strip()) > 128
        ):
            raise ValueError("idempotency_key must contain 1-128 non-whitespace characters")
        normalized_key = idempotency_key.strip() if idempotency_key is not None else None
        normalized_conversation_id = conversation_id.strip()
        normalized_trace_id = trace_id.strip()
        normalized_target_agent_id = (
            target_agent_id.strip() if target_agent_id is not None else None
        )
        invocation_started = perf_counter()
        retry_count = 0

        try:
            providers = await self.registry.discover(capability.strip())
        except RegistryError as exc:
            self._log_invocation_failure(
                capability=capability.strip(), conversation_id=normalized_conversation_id,
                trace_id=normalized_trace_id, started=invocation_started,
                error="REGISTRY_UNAVAILABLE",
                caller_agent_id=self.config.agent_id,
            )
            raise AgentUnavailableError(
                "Agent Registry discovery is unavailable"
            ) from exc

        if target_agent_id is not None:
            providers = [
                provider for provider in providers
                if provider.agent_id == normalized_target_agent_id
            ]

        if not providers:
            self._log_invocation_failure(
                capability=capability.strip(), conversation_id=normalized_conversation_id,
                trace_id=normalized_trace_id, started=invocation_started, error="AGENT_NOT_FOUND",
                caller_agent_id=self.config.agent_id,
            )
            raise AgentNotFoundError(
                f"No ONLINE provider found for capability '{capability}'"
            )
        if len(providers) > 1:
            self._log_invocation_failure(
                capability=capability.strip(), conversation_id=normalized_conversation_id,
                trace_id=normalized_trace_id, started=invocation_started, error="AMBIGUOUS_PROVIDER",
                caller_agent_id=self.config.agent_id,
            )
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
            self._log_invocation_failure(
                capability=capability.strip(), conversation_id=normalized_conversation_id,
                trace_id=normalized_trace_id, started=invocation_started,
                error="INVALID_PROVIDER_ENDPOINT", caller_agent_id=self.config.agent_id,
                agent_id=provider.agent_id,
            )
            raise AgentProtocolError(
                "Provider endpoint is not a valid callable HTTP business endpoint"
            )

        headers = {
            "Content-Type": "application/json",
            "X-Trace-Id": normalized_trace_id,
        }
        if normalized_key is not None:
            headers["Idempotency-Key"] = normalized_key

        # POST retry is safe only when the receiver can deduplicate the
        # same business operation using its durable Idempotency-Key.
        retry_enabled = normalized_key is not None
        max_attempts = self.MAX_RETRIES + 1 if retry_enabled else 1

        for attempt in range(max_attempts):
            request_message_id = str(uuid4())
            attempt_started = perf_counter()
            retry_count = attempt
            envelope = {
                "message_id": request_message_id,
                "conversation_id": normalized_conversation_id,
                "trace_id": normalized_trace_id,
                "from": self.config.agent_id,
                "to": provider.agent_id,
                "type": "request",
                "payload": {
                    "capability": capability.strip(),
                    "input": input_data,
                },
            }

            try:
                response = await self.client.post(
                    provider.endpoint,
                    json=envelope,
                    headers=headers,
                    timeout=self.config.external_agent_timeout,
                )
                response.raise_for_status()
            except httpx.TimeoutException as exc:
                if retry_enabled and attempt < self.MAX_RETRIES:
                    self._log_retry(
                        agent_id=provider.agent_id,
                        caller_agent_id=self.config.agent_id,
                        capability=capability.strip(),
                        message_id=request_message_id,
                        conversation_id=normalized_conversation_id,
                        trace_id=normalized_trace_id,
                        retry_count=attempt + 1,
                        latency_ms=round((perf_counter() - attempt_started) * 1000, 2),
                        error="TIMEOUT",
                    )
                    await asyncio.sleep(self.BACKOFF_SECONDS[attempt])
                    continue
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started, error="TIMEOUT",
                    caller_agent_id=self.config.agent_id, agent_id=provider.agent_id,
                    message_id=request_message_id, retry_count=retry_count,
                )
                raise AgentUnavailableError(
                    f"Agent '{provider.agent_id}' timed out"
                ) from exc
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if (
                    retry_enabled
                    and status in self.RETRYABLE_HTTP_STATUSES
                    and attempt < self.MAX_RETRIES
                ):
                    self._log_retry(
                        agent_id=provider.agent_id,
                        caller_agent_id=self.config.agent_id,
                        capability=capability.strip(),
                        message_id=request_message_id,
                        conversation_id=normalized_conversation_id,
                        trace_id=normalized_trace_id,
                        retry_count=attempt + 1,
                        latency_ms=round((perf_counter() - attempt_started) * 1000, 2),
                        http_status=status,
                    )
                    await asyncio.sleep(self.BACKOFF_SECONDS[attempt])
                    continue
                if status >= 500:
                    self._log_invocation_failure(
                        capability=capability.strip(), conversation_id=normalized_conversation_id,
                        trace_id=normalized_trace_id, started=invocation_started,
                        error="AGENT_UNAVAILABLE", caller_agent_id=self.config.agent_id,
                        agent_id=provider.agent_id, message_id=request_message_id,
                        http_status=status, retry_count=retry_count,
                    )
                    raise AgentUnavailableError(
                        f"Agent '{provider.agent_id}' returned HTTP {status}"
                    ) from exc
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started,
                    error="HTTP_REJECTED", caller_agent_id=self.config.agent_id,
                    agent_id=provider.agent_id, message_id=request_message_id,
                    http_status=status, retry_count=retry_count,
                )
                raise AgentProtocolError(
                    f"Agent '{provider.agent_id}' rejected the request with HTTP {status}"
                ) from exc
            except httpx.RequestError as exc:
                if retry_enabled and attempt < self.MAX_RETRIES:
                    self._log_retry(
                        agent_id=provider.agent_id,
                        caller_agent_id=self.config.agent_id,
                        capability=capability.strip(),
                        message_id=request_message_id,
                        conversation_id=normalized_conversation_id,
                        trace_id=normalized_trace_id,
                        retry_count=attempt + 1,
                        latency_ms=round((perf_counter() - attempt_started) * 1000, 2),
                        error=type(exc).__name__,
                    )
                    await asyncio.sleep(self.BACKOFF_SECONDS[attempt])
                    continue
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started,
                    error=type(exc).__name__, caller_agent_id=self.config.agent_id,
                    agent_id=provider.agent_id, message_id=request_message_id,
                    retry_count=retry_count,
                )
                raise AgentUnavailableError(
                    f"Agent '{provider.agent_id}' is unreachable"
                ) from exc

            try:
                body = response.json()
            except ValueError as exc:
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started, error="INVALID_JSON",
                    caller_agent_id=self.config.agent_id, agent_id=provider.agent_id,
                    message_id=request_message_id, http_status=response.status_code,
                    retry_count=retry_count,
                )
                raise AgentProtocolError(
                    "Remote Agent returned invalid JSON"
                ) from exc

            try:
                result = AgentResponse.model_validate(body)
            except Exception as exc:
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started,
                    error="INVALID_RESPONSE_ENVELOPE", caller_agent_id=self.config.agent_id,
                    agent_id=provider.agent_id, message_id=request_message_id,
                    http_status=response.status_code, retry_count=retry_count,
                )
                raise AgentProtocolError(
                    "Remote Agent returned an invalid Response Envelope"
                ) from exc

            if result.reply_to != request_message_id:
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started, error="REPLY_TO_MISMATCH",
                    caller_agent_id=self.config.agent_id, agent_id=provider.agent_id,
                    message_id=request_message_id, http_status=response.status_code,
                    retry_count=retry_count,
                )
                raise AgentProtocolError("Response reply_to does not match request")
            if result.conversation_id != normalized_conversation_id:
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started, error="CONVERSATION_ID_MISMATCH",
                    caller_agent_id=self.config.agent_id, agent_id=provider.agent_id,
                    message_id=request_message_id, http_status=response.status_code,
                    retry_count=retry_count,
                )
                raise AgentProtocolError("Response conversation_id mismatch")
            if result.trace_id != normalized_trace_id:
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started, error="TRACE_ID_MISMATCH",
                    caller_agent_id=self.config.agent_id, agent_id=provider.agent_id,
                    message_id=request_message_id, http_status=response.status_code,
                    retry_count=retry_count,
                )
                raise AgentProtocolError("Response trace_id mismatch")
            if result.from_ != provider.agent_id:
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started, error="SENDER_MISMATCH",
                    caller_agent_id=self.config.agent_id, agent_id=provider.agent_id,
                    message_id=request_message_id, http_status=response.status_code,
                    retry_count=retry_count,
                )
                raise AgentProtocolError("Response sender does not match provider")
            if result.to != self.config.agent_id:
                self._log_invocation_failure(
                    capability=capability.strip(), conversation_id=normalized_conversation_id,
                    trace_id=normalized_trace_id, started=invocation_started, error="RECIPIENT_MISMATCH",
                    caller_agent_id=self.config.agent_id, agent_id=provider.agent_id,
                    message_id=request_message_id, http_status=response.status_code,
                    retry_count=retry_count,
                )
                raise AgentProtocolError("Response recipient does not match caller")

            logger.info(
                "Direct Agent invocation completed",
                extra={
                    "event": "agent_invocation_completed",
                    "outcome": "success",
                    "agent_id": provider.agent_id,
                    "from_agent_id": self.config.agent_id,
                    "to_agent_id": provider.agent_id,
                    "agent_path": f"{self.config.agent_id}->{provider.agent_id}",
                    "operation": capability.strip(),
                    "message_id": request_message_id,
                    "conversation_id": normalized_conversation_id,
                    "trace_id": normalized_trace_id,
                    "latency_ms": round((perf_counter() - invocation_started) * 1000, 2),
                    "retry_count": attempt,
                    "http_status": response.status_code,
                },
            )
            return result

        raise AgentUnavailableError(
            f"Agent '{provider.agent_id}' remained unavailable after retries"
        )
