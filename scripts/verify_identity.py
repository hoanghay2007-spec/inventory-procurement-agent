import asyncio

from src.distributed.config import settings
from src.distributed.identity import IdentityTokenClient


async def main():
    identity = IdentityTokenClient(settings)

    try:
        token = await identity.get_token()

        print("Identity authentication: SUCCESS")
        print("Agent ID:", settings.agent_id)
        print("JWT received:", bool(token))
        print("JWT length:", len(token))
        print("Scopes:", " ".join(settings.scopes))

    except Exception as exc:
        print("Identity authentication: FAILED")
        print("Error type:", type(exc).__name__)
        print("Error:", str(exc))

    finally:
        await identity.close()


if __name__ == "__main__":
    asyncio.run(main())
