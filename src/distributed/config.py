from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load .env before constructing the module-level settings object.
load_dotenv()


@dataclass(frozen=True)
class Settings:
    agent_id: str = os.getenv("AGENT_ID", "inventory-agent")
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
    broker_poll_wait: int = min(
        max(int(os.getenv("BROKER_POLL_WAIT", "20")), 1), 20
    )
    broker_reconnect_seconds: float = max(
        float(os.getenv("BROKER_RECONNECT_SECONDS", "3")), 0.1
    )
    broker_worker_enabled: bool = os.getenv("BROKER_WORKER_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}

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
