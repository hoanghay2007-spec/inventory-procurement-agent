from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from src.distributed.config import Settings, settings


class RegistryError(RuntimeError):
    """Registry transport or protocol error."""


@dataclass(frozen=True)
class Provider:
    agent_id: str
    status: str
    endpoint: str
    capabilities: tuple[str, ...] = ()


class RegistryClient:
    """Public Registry v1 read client.

    Discovery/status are public GET operations. Registration and heartbeat
    are intentionally delegated to the official Registry Lifecycle Companion.
    """

    def __init__(
        self,
        config: Settings = settings,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.config = config
        self.client = client or httpx.AsyncClient(
            timeout=config.request_timeout
        )
        self._owns_client = client is None

    async def close(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def discover(self, capability: str) -> list[Provider]:
        if not isinstance(capability, str) or not capability.strip():
            raise ValueError("capability must be a non-empty string")

        url = f"{self.config.registry_url}/v1/agents"
        try:
            response = await self.client.get(
                url, params={"capability": capability.strip()}
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RegistryError("Registry discovery request failed") from exc

        if not isinstance(body, list):
            raise RegistryError("Registry discovery response must be an array")

        providers: list[Provider] = []
        for item in body:
            if not isinstance(item, dict):
                raise RegistryError("Registry provider entry must be an object")
            agent_id = item.get("agent_id")
            status = item.get("status")
            endpoint = item.get("endpoint")
            if not all(
                isinstance(value, str) and value.strip()
                for value in (agent_id, status, endpoint)
            ):
                raise RegistryError("Registry provider entry has invalid fields")

            raw_capabilities = item.get("capabilities", [])
            if not isinstance(raw_capabilities, list) or not all(
                isinstance(value, str) and value.strip()
                for value in raw_capabilities
            ):
                raise RegistryError("Registry provider capabilities are invalid")

            normalized_agent_id = agent_id.strip()
            normalized_status = status.strip().upper()
            normalized_endpoint = endpoint.strip()
            normalized_capabilities = tuple(
                value.strip() for value in raw_capabilities
            )

            # The API query is capability-filtered. If capabilities are
            # included in the card, independently verify the requested item.
            if (
                normalized_capabilities
                and capability.strip() not in normalized_capabilities
            ):
                continue
            if normalized_status != "ONLINE":
                continue

            providers.append(
                Provider(
                    agent_id=normalized_agent_id,
                    status=normalized_status,
                    endpoint=normalized_endpoint,
                    capabilities=normalized_capabilities,
                )
            )
        return providers

    async def get_status(self, agent_id: str) -> dict[str, Any]:
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("agent_id must be a non-empty string")
        normalized_agent_id = agent_id.strip()
        encoded_id = quote(normalized_agent_id, safe="")
        url = f"{self.config.registry_url}/v1/agents/{encoded_id}/status"
        try:
            response = await self.client.get(url)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RegistryError("Registry status request failed") from exc

        if not isinstance(body, dict):
            raise RegistryError("Registry status response must be an object")
        if body.get("agent_id") != normalized_agent_id:
            raise RegistryError("Registry status response agent_id mismatch")
        if not isinstance(body.get("status"), str):
            raise RegistryError("Registry status response has invalid status")
        return body
