import asyncio
import json

from src.distributed.config import settings
from src.distributed.identity import IdentityTokenClient
from src.distributed.broker import BrokerClient

REQUEST_ID = "59bcd7d7-81e6-447e-be05-117c48574ce0"


async def main():
    identity = IdentityTokenClient(settings)
    broker = BrokerClient(identity, settings)

    try:
        print("Polling Broker for responses...")
        messages = await broker.receive(wait=20)

        if not messages:
            print("No messages received.")
            return

        print(f"Received {len(messages)} message(s).")

        matched = 0

        for message in messages:
            print("\n--- MESSAGE ---")
            print("From:", message.get("from"))
            print("Type:", message.get("type"))
            print("Message ID:", message.get("message_id"))
            print("Reply to:", message.get("reply_to"))
            print("Trace ID:", message.get("trace_id"))
            print("Payload:")
            print(json.dumps(
                message.get("payload"),
                ensure_ascii=False,
                indent=2
            ))

            if message.get("reply_to") != REQUEST_ID:
                print("Skipped ACK: unrelated message.")
                continue

            await broker.ack(
                message_id=message["message_id"],
                status="success"
            )
            matched += 1
            print("ACK: SUCCESS")

        print(f"\nMatched responses: {matched}")

    except Exception as exc:
        print("Broker receive failed:", type(exc).__name__, str(exc))

    finally:
        await broker.close()
        await identity.close()


if __name__ == "__main__":
    asyncio.run(main())
