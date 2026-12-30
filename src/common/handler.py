from __future__ import annotations

import inspect
from typing import Any, Callable


# Capability names are taken from the agreed Agent Card/API contract.
SUPPORTED_CAPABILITIES = {
    "process_inventory_request",
    "search_product",
    "check_availability",
    "reserve_stock",
    "fulfill_reservation",
    "cancel_reservation",
    "suggest_substitute",
    "build_procurement_plan",
}

BusinessHandler = Callable[..., dict[str, Any]]


class RequestDispatcher:
    """Shared routing boundary for HTTP and Broker ingress.

    TV3 owns dispatch/protocol. TV2 and TV4 register their own business
    handlers during integration; this default implementation deliberately
    returns mock data and performs no business side effects.
    """

    def __init__(self) -> None:
        self._handlers: dict[str, BusinessHandler] = {}

    def register(self, capability: str, handler: BusinessHandler) -> None:
        if capability not in SUPPORTED_CAPABILITIES:
            raise ValueError(f"Unsupported capability: {capability}")
        self._handlers[capability] = handler

    def has_handler(self, capability: str) -> bool:
        """True nếu capability đã có business handler (dùng để tránh đăng ký trùng/ghi đè)."""
        return capability in self._handlers

    def unregister(self, capability: str) -> None:
        self._handlers.pop(capability, None)

    def dispatch(
        self,
        capability: str,
        data: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if capability not in SUPPORTED_CAPABILITIES:
            raise ValueError(f"Unsupported capability: {capability}")

        handler = self._handlers.get(capability)
        if handler is not None:
            params = inspect.signature(handler).parameters
            if "idempotency_key" in params:
                return handler(data, idempotency_key=idempotency_key)
            return handler(data)

        # Development-stage mock. No Inventory/Reservation state is changed.
        return {
            "capability": capability,
            "result": "MOCK",
            "input": data,
        }


dispatcher = RequestDispatcher()


def dispatch_request(
    capability: str,
    data: dict[str, Any],
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Entry point shared by HTTP API and Broker Worker."""
    return dispatcher.dispatch(
        capability, data, idempotency_key=idempotency_key
    )


# Backward-compatible alias for existing local callers.
handle_request = dispatch_request