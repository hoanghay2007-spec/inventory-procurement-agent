from __future__ import annotations

import pytest
import httpx

from src.api.routes import AGENT_ID
from src.common.schemas import AgentResponse
from src.distributed.agent_client import AgentClient
from src.distributed.config import Settings
from src.distributed.registry import Provider
from src.main import app


class StaticRegistry:
    """Return the local Agent as an ONLINE provider for integration testing."""

    async def discover(self, capability: str) -> list[Provider]:
        return [
            Provider(
                agent_id=AGENT_ID,
                status="ONLINE",
                endpoint="http://inventory-agent/agent",
                capabilities=(capability,),
            )
        ]


@pytest.mark.anyio
async def test_agent_client_invokes_agent_http_endpoint_end_to_end() -> None:
    """Exercise AgentClient against the actual FastAPI /agent route."""

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://inventory-agent",
    ) as http_client:
        agent_client = AgentClient(
            registry=StaticRegistry(),  # type: ignore[arg-type]
            config=Settings(agent_id="integration-caller"),
            client=http_client,
        )

        response = await agent_client.invoke(
            "process_inventory_request",
            {
                "product": "PHY-LAB-01",
                "quantity": 30,
            },
            conversation_id="conversation-integration-001",
            trace_id="trace-integration-001",
        )

    assert isinstance(response, AgentResponse)
    assert response.status == "SUCCESS"
    assert response.reply_to
    assert response.conversation_id == "conversation-integration-001"
    assert response.trace_id == "trace-integration-001"
    assert response.from_ == AGENT_ID
    assert response.to == "integration-caller"
    assert response.payload["capability"] == "process_inventory_request"
    assert response.payload["result"] == "MOCK"
    assert response.payload["input"] == {
        "product": "PHY-LAB-01",
        "quantity": 30,
    }
