from __future__ import annotations

import asyncio
import math
import time
from dataclasses import dataclass

import httpx

from src.distributed.config import Settings, settings


TOKEN_REFRESH_MARGIN = 30


@dataclass
class CachedToken:
    value: str
    expires_at: float
    refresh_at: float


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
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=self.config.request_timeout)

    async def close(self) -> None:
        async with self._lock:
            if self.client is not None and self._owned_client:
                await self.client.aclose()
                self.client = None
            self._token = None

    async def get_token(self) -> str:
        async with self._lock:
            if (
                self._token is not None
                and time.monotonic() < self._token.refresh_at
            ):
                return self._token.value

            if self.client is None:
                await self.start()
            if self.client is None:
                raise IdentityError("Identity HTTP client is unavailable")

            try:
                agent_id, client_secret = self.config.credentials
                response = await self.client.post(
                    f"{self.config.identity_url.rstrip('/')}/oauth/token",
                    data={
                        "grant_type": "client_credentials",
                        "resource": self.config.token_resource,
                        "scope": " ".join(self.config.scopes),
                    },
                    auth=httpx.BasicAuth(agent_id, client_secret),
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict):
                    raise IdentityError("Identity response must be a JSON object")

                token = body.get("access_token")
                if not isinstance(token, str) or not token.strip():
                    raise IdentityError("Identity response is missing access_token")
                # Bearer credentials must not retain accidental surrounding whitespace.
                token = token.strip()

                token_type = body.get("token_type")
                if not isinstance(token_type, str) or token_type.lower() != "bearer":
                    raise IdentityError("Identity response token_type must be Bearer")

                raw_expires = body.get("expires_in")
                if isinstance(raw_expires, bool):
                    raise IdentityError("Identity response has invalid expires_in")
                try:
                    expires_in = float(raw_expires)
                except (TypeError, ValueError) as exc:
                    raise IdentityError(
                        "Identity response has invalid expires_in"
                    ) from exc
                if not math.isfinite(expires_in) or expires_in <= 0:
                    raise IdentityError("Identity response has invalid expires_in")

                raw_scope = body.get("scope")
                if not isinstance(raw_scope, str):
                    raise IdentityError("Identity response is missing scope")
                granted_scopes = set(raw_scope.split())
                missing_scopes = set(self.config.scopes) - granted_scopes
                if missing_scopes:
                    raise IdentityError(
                        "Identity token is missing required scopes"
                    )

                # For very short-lived tokens, avoid a refresh loop caused by
                # the normal 30s margin; cache only while still valid.
                now = time.monotonic()
                refresh_margin = min(TOKEN_REFRESH_MARGIN, expires_in * 0.1)
                self._token = CachedToken(
                    value=token,
                    expires_at=now + expires_in,
                    refresh_at=now + expires_in - refresh_margin,
                )
                return token

            except IdentityError:
                raise
            except (httpx.HTTPError, ValueError, TypeError, RuntimeError) as exc:
                raise IdentityError(
                    "Unable to obtain access token from Identity"
                ) from exc

    async def invalidate(self, rejected_token: str | None = None) -> None:
        async with self._lock:
            if self._token is None:
                return
            if rejected_token is None or self._token.value == rejected_token:
                self._token = None
