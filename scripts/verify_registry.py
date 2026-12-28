from __future__ import annotations

import argparse
import asyncio
import sys
from urllib.parse import urlsplit

import httpx

from src.distributed.config import settings
from src.distributed.registry import RegistryClient, RegistryError


async def verify_registry(capability: str) -> bool:
    agent_id = settings.agent_id
    registry_url = settings.registry_url

    print("=" * 60)
    print("REGISTRY VERIFICATION")
    print("=" * 60)
    print(f"Agent ID    : {agent_id}")
    print(f"Registry URL: {registry_url}")
    print(f"Capability  : {capability}")
    print()

    all_passed = True

    # 1. Kiểm tra Registry health endpoint.
    print("[1] Checking Registry health...")
    try:
        async with httpx.AsyncClient(
            timeout=settings.request_timeout
        ) as http:
            response = await http.get(f"{registry_url}/v1/health")
            response.raise_for_status()

        print(f"PASS - Registry returned HTTP {response.status_code}")
    except httpx.HTTPError as exc:
        print(f"FAIL - Registry health request failed: {type(exc).__name__}")
        return False

    # 2. Kiểm tra trạng thái đăng ký của Agent.
    print("\n[2] Checking Agent registration status...")
    registry = RegistryClient(config=settings)

    try:
        status_info = await registry.get_status(agent_id)
        actual_status = status_info["status"].upper()

        print(f"Agent ID: {status_info['agent_id']}")
        print(f"Status  : {actual_status}")

        if actual_status == "ONLINE":
            print("PASS - Agent is ONLINE in Registry")
        else:
            print("FAIL - Agent is not ONLINE")
            all_passed = False

    except (RegistryError, ValueError) as exc:
        print(f"FAIL - Cannot verify Agent status: {type(exc).__name__}")
        all_passed = False

    # 3. Kiểm tra Service Discovery.
    print("\n[3] Checking capability discovery...")
    try:
        providers = await registry.discover(capability)

        own_agent = next(
            (provider for provider in providers
             if provider.agent_id == agent_id),
            None,
        )

        if own_agent is None:
            print(f"FAIL - {agent_id} was not found in discovery results")
            print(f"Online providers returned: {len(providers)}")
            all_passed = False
        else:
            parsed_endpoint = urlsplit(own_agent.endpoint)

            print(f"Discovered Agent: {own_agent.agent_id}")
            print(f"Status          : {own_agent.status}")
            print(f"Endpoint        : {own_agent.endpoint}")
            print(f"Capabilities    : {own_agent.capabilities}")

            if parsed_endpoint.scheme not in {"http", "https"} or not parsed_endpoint.netloc:
                print("FAIL - Invalid Agent endpoint")
                all_passed = False
            elif capability not in own_agent.capabilities:
                print("FAIL - Capability is not confirmed in Agent Card")
                all_passed = False
            else:
                print("PASS - Agent found with the requested capability")

    except (RegistryError, ValueError) as exc:
        print(f"FAIL - Discovery request failed: {type(exc).__name__}")
        all_passed = False

    finally:
        await registry.close()

    print("\n" + "=" * 60)
    if all_passed:
        print("RESULT: REGISTRY VERIFICATION PASSED")
    else:
        print("RESULT: REGISTRY VERIFICATION FAILED")
    print("=" * 60)

    return all_passed


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify this Agent's real Registry registration and discovery."
    )
    parser.add_argument(
        "--capability",
        required=True,
        help="A capability actually registered in this Agent's Agent Card.",
    )
    args = parser.parse_args()

    try:
        passed = asyncio.run(verify_registry(args.capability))
        return 0 if passed else 1
    except KeyboardInterrupt:
        print("\nVerification interrupted.")
        return 130


if __name__ == "__main__":
    sys.exit(main())