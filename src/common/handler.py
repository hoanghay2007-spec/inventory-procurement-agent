from typing import Any


SUPPORTED_CAPABILITIES = {
    "process_inventory_request",
    "search_product",
    "check_availability",
}


def handle_request(capability: str, data: dict[str, Any]) -> dict[str, Any]:
    if capability not in SUPPORTED_CAPABILITIES:
        raise ValueError(f"Unsupported capability: {capability}")

    # Mock response: thay bằng module nghiệp vụ của TV2/TV4 khi tích hợp.
    return {
        "capability": capability,
        "result": "MOCK",
        "input": data,
    }
