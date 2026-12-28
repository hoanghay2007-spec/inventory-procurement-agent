import asyncio
from uuid import uuid4

from src.distributed.config import settings
from src.distributed.identity import IdentityTokenClient
from src.distributed.broker import BrokerClient


async def main():
    identity = IdentityTokenClient(settings)
    broker = BrokerClient(identity, settings)

    message_id = str(uuid4())
    trace_id = str(uuid4())

    try:
        print("Sender:", settings.agent_id)
        print("Recipient: tin_tuc")
        print("Message ID:", message_id)
        print("Trace ID:", trace_id)

        await broker.send(
            to="tin_tuc",
            message_id=message_id,
            message_type="request",
            payload={"query": "tin tức hôm nay"},
            trace_id=trace_id,
        )

        print("\nBroker send: SUCCESS")
        print("Message ID:", message_id)
        print("Trace ID:", trace_id)

    except Exception as exc:
        print("\nBroker send: FAILED")
        print("Error type:", type(exc).__name__)
        print("Error:", str(exc))

    finally:
        await broker.close()
        await identity.close()


if __name__ == "__main__":
    asyncio.run(main())
