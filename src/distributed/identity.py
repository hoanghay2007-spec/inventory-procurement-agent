from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import httpx

from src.distributed.config import Settings, settings


TOKEN_REFRESH_MARGIN = 30


@dataclass
class CachedToken:
    value: str
    expires_at: float


class IdentityError(RuntimeError):
    """Raised when Identity token acquisition fails."""


class IdentityTokenClient:
    """OAuth2 Client Credentials client with an in-memory token cache."""

    def __init__(
        self,
        config: Settings = settings,
        client: httpx.AsyncClient | None = None,
    ):
        self.config = config
        self.client = client
        self._owned_client = client is None
        self._token: CachedToken | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Create the HTTP client when this instance owns its lifecycle."""
        if self.client is None:
            self.client = httpx.AsyncClient(
                timeout=self.config.request_timeout
            )

    async def close(self) -> None:
        """Close an owned HTTP client and clear the in-memory token cache."""
        async with self._lock:
            if self.client is not None and self._owned_client:
                await self.client.aclose()
                self.client = None
            self._token = None

    async def get_token(self) -> str:
        """Return a cached token or acquire a fresh one from Identity."""
        async with self._lock:
            if (
                self._token is not None
                and self._token.expires_at - time.monotonic()
                > TOKEN_REFRESH_MARGIN
            ):
                return self._token.value

            if self.client is None:
                await self.start()

            if self.client is None:
                raise IdentityError("Identity HTTP client is unavailable")

            try:
                # Identity contract: HTTP Basic username is agent_id,
                # password is client_secret (not an arbitrary client_id).
                agent_id, client_secret = self.config.credentials

                response = await self.client.post(
                    f"{self.config.identity_url.rstrip('/')}/oauth/token",
                    data={
                        "grant_type": "client_credentials",
                        "resource": self.config.token_resource,
                        "scope": " ".join(self.config.scopes),
                    },
                    auth=httpx.BasicAuth(agent_id, client_secret),
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded"
                    },
                )
                response.raise_for_status()
                body = response.json()

                if not isinstance(body, dict):
                    raise IdentityError(
                        "Identity response must be a JSON object"
                    )

                token = body.get("access_token")
                if not isinstance(token, str) or not token:
                    raise IdentityError(
                        "Identity response is missing access_token"
                    )

                try:
                    expires_in = max(int(body.get("expires_in", 300)), 1)
                except (TypeError, ValueError) as exc:
                    raise IdentityError(
                        "Identity response has invalid expires_in"
                    ) from exc

                self._token = CachedToken(
                    value=token,
                    expires_at=time.monotonic() + expires_in,
                )
                return token

            except IdentityError:
                raise
            except (
                httpx.HTTPError,
                ValueError,
                TypeError,
                RuntimeError,
            ) as exc:
                # Do not expose response bodies, credentials, or token values.
                raise IdentityError(
                    "Unable to obtain access token from Identity"
                ) from exc

    async def invalidate(
        self, rejected_token: str | None = None
    ) -> None:
        """Invalidate only the rejected token, avoiding cache races."""
        async with self._lock:
            if self._token is None:
                return

            if (
                rejected_token is None
                or self._token.value == rejected_token
            ):
                self._token = None
