
from __future__ import annotations

import asyncio
from uuid import uuid4

from src.distributed.agent_client import AgentClient
from src.distributed.config import settings
from src.distributed.registry import RegistryClient


async def main() -> None:
    registry = RegistryClient(settings)
    agent_client = AgentClient(registry, settings)

    try:
        print(f"Caller Agent ID: {settings.agent_id}")
        print("Discovering capability: check_availability")

        response = await agent_client.invoke(
            capability="check_availability",
            input_data={
                "product": "PHY-LAB-01",
                "quantity": 10,
            },
            conversation_id=str(uuid4()),
            trace_id=str(uuid4()),
            target_agent_id="inventory-agent-",
        )

        print("\nAgentClient invocation successful")
        print(f"Status: {response.status}")
        print(f"From: {response.from_}")
        print(f"To: {response.to}")
        print(f"Reply to: {response.reply_to}")
        print(f"Trace ID: {response.trace_id}")
        print(f"Payload: {response.payload}")

    finally:
        await agent_client.close()
        await registry.close()


if __name__ == "__main__":
    asyncio.run(main())
