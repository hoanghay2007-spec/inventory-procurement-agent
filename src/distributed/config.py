from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

# Load .env before constructing the module-level settings object.
load_dotenv()


@dataclass(frozen=True)
class Settings:
    agent_id: str = os.getenv("AGENT_ID", "inventory-agent")
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()
    identity_url: str = os.getenv(
        "IDENTITY_URL", "https://identity.truongson.dev"
    ).rstrip("/")
    broker_url: str = os.getenv("BROKER_URL", "").rstrip("/")
    registry_url: str = os.getenv("REGISTRY_URL", "https://103-180-134-53.sslip.io").rstrip("/")
    token_resource: str = os.getenv(
        "TOKEN_RESOURCE", "urn:mi4304:staging:broker"
    )
    scopes: tuple[str, ...] = tuple(
        os.getenv(
            "IDENTITY_SCOPES",
            "broker:send broker:receive broker:ack",
        ).split()
    )
    agent_secret_file: str = os.getenv("AGENT_SECRET_FILE", "")
    request_timeout: float = float(os.getenv("REQUEST_TIMEOUT", "10"))
    broker_poll_wait: int = int(os.getenv("BROKER_POLL_WAIT", "20"))
    broker_reconnect_seconds: float = float(
        os.getenv("BROKER_RECONNECT_SECONDS", "3")
    )
    broker_worker_enabled: bool = os.getenv("BROKER_WORKER_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}

    def __post_init__(self) -> None:
        # Agent ID syntax is defined by the Registry integration guide.
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", self.agent_id):
            raise ValueError("AGENT_ID must match the Registry Agent ID format")

        if not math.isfinite(self.request_timeout) or self.request_timeout <= 0:
            raise ValueError("REQUEST_TIMEOUT must be a finite positive number")
        if not math.isfinite(self.broker_reconnect_seconds) or self.broker_reconnect_seconds <= 0:
            raise ValueError("BROKER_RECONNECT_SECONDS must be a finite positive number")
        if not 1 <= self.broker_poll_wait <= 20:
            raise ValueError("BROKER_POLL_WAIT must be between 1 and 20 seconds")

        valid_log_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if self.log_level not in valid_log_levels:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")

        for name, value in (("IDENTITY_URL", self.identity_url), ("REGISTRY_URL", self.registry_url)):
            parsed = urlsplit(value)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError(f"{name} must be an absolute HTTP(S) URL")

        if self.broker_url:
            parsed = urlsplit(self.broker_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("BROKER_URL must be an absolute HTTP(S) URL")

    def validate_broker_runtime(self) -> None:
        """Fail fast on local Broker configuration without contacting infra."""
        if not self.broker_worker_enabled:
            return
        if not self.broker_url:
            raise RuntimeError("BROKER_URL is required when Broker Worker is enabled")
        # Read and validate the local credential, but never log or retain it here.
        self.credentials

    @property
    def credentials(self) -> tuple[str, str]:
        """Return (agent_id, client_secret); never log this tuple."""
        if not self.agent_secret_file:
            raise RuntimeError("AGENT_SECRET_FILE is not configured")

        path = Path(self.agent_secret_file).expanduser()
        if not path.is_file():
            raise RuntimeError("Agent credential file does not exist")

        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            raise RuntimeError("Agent credential file is empty")

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            lines = [line.strip() for line in raw.splitlines() if line.strip()]
            if len(lines) != 2:
                raise RuntimeError(
                    "Credential file must contain client_id and client_secret"
                )
            client_id, client_secret = lines
        else:
            if not isinstance(data, dict):
                raise RuntimeError("Credential JSON must be an object")
            client_id = data.get("client_id")
            client_secret = data.get("client_secret")

        if not isinstance(client_id, str) or not client_id.strip():
            raise RuntimeError("Credential client_id is invalid")
        if not isinstance(client_secret, str) or not client_secret.strip():
            raise RuntimeError("Credential client_secret is invalid")
        if client_id != self.agent_id:
            raise RuntimeError("Credential client_id must match AGENT_ID")

        # Identity contract: HTTP Basic username is agent_id.
        return self.agent_id, client_secret


settings = Settings()
