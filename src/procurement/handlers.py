"""Adapter đăng ký 3 capability của TV2 vào RequestDispatcher (S11, tích hợp TV2 <-> TV3/TV4).

- process_inventory_request: NLU/Structured Request -> Availability (TV4) -> Reservation (TV4)
  khi đủ hàng và được yêu cầu, hoặc Substitution + Procurement khi thiếu hàng.
- suggest_substitute: đề xuất sản phẩm thay thế (không tự Reservation).
- build_procurement_plan: lập kế hoạch thu mua cho phần Shortage.

Ranh giới:
- Availability và Reservation chỉ gọi qua Dispatcher (handler của TV4); TV2 không đọc DB.
- Supplier Offer lấy qua OfferSource; Planner không biết nguồn Offer.
- Kết quả cần Error Envelope -> raise ProcurementInfeasibleError / ClarificationRequired;
  TV3 map sang Envelope. Input sai -> ValueError (INVALID_REQUEST).
- Idempotency-Key nhận được chuyển nguyên vẹn cho reserve_stock; không tự sinh key.

Theo docs/contracts/business-flow.md mục 3–4, structured-request.md, procurement-plan.md.
Owner: TV2.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable

from pydantic import ValidationError

from src.ai.nlu import parse_request
from src.ai.schemas import NaturalLanguageInput, StructuredRequest
from src.common.handler import RequestDispatcher
from src.procurement.availability import DispatcherAvailability
from src.procurement.errors import ClarificationRequired, ProcurementInfeasibleError
from src.procurement.offer_source import DatasetOfferSource, OfferSource
from src.procurement.planner import build_procurement_plan
from src.procurement.substitution import DEFAULT_LIMIT, SubstitutionEngine

logger = logging.getLogger(__name__)

TV2_CAPABILITIES = ("process_inventory_request", "suggest_substitute", "build_procurement_plan")

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ---------- Validate input tại ranh giới ----------

def _require_dict(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("input phải là object")
    return data


def _require_product_id(data: dict[str, Any]) -> str:
    for key in ("product_id", "product"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    raise ValueError("Thiếu hoặc không hợp lệ trường bắt buộc: product_id / product")


def _require_positive_int(data: dict[str, Any], *keys: str) -> int:
    for key in keys:
        if key in data and data[key] is not None:
            value = data[key]
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"Trường '{key}' phải là số nguyên dương")
            return value
    raise ValueError(f"Thiếu trường bắt buộc: {' / '.join(keys)}")


def _optional_deadline(data: dict[str, Any]) -> datetime | None:
    value = data.get("deadline")
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("deadline phải là datetime ISO-8601") from exc
    else:
        raise ValueError("deadline phải là datetime ISO-8601")
    if parsed.utcoffset() is None:
        raise ValueError("deadline phải có timezone")
    return parsed


def _optional_budget(data: dict[str, Any]) -> int | None:
    value = data.get("budget")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("budget phải là số nguyên VND không âm hoặc null")
    return value


class TV2Handlers:
    """Handler TV2 gắn với một Dispatcher; phụ thuộc được inject để test không cần DB/LLM."""

    def __init__(
        self,
        dispatcher: RequestDispatcher,
        *,
        offer_source: OfferSource | None = None,
        engine: SubstitutionEngine | None = None,
        clock: Clock = _utc_now,
        use_llm: bool = True,
        llm: Any = None,
    ) -> None:
        self._dispatcher = dispatcher
        self._availability = DispatcherAvailability(dispatcher.dispatch)
        self._offers = offer_source or DatasetOfferSource()
        self._engine = engine or SubstitutionEngine.load()
        self._clock = clock
        self._use_llm = use_llm
        self._llm = llm

    # ---------- Các bước dùng chung ----------

    def _substitution(self, product_id: str, quantity: int, limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
        try:
            result = self._engine.suggest_substitute(product_id, quantity, self._availability, limit=limit)
        except KeyError as exc:
            # SKU có trong Inventory nhưng không có trong Product Dataset của TV2 -> không có luật thay thế.
            raise ValueError(f"Không có Substitution Rules cho sản phẩm {product_id}") from exc
        return result.model_dump(mode="json")

    def _procurement(self, product_id: str, requested: int, available: int, now: datetime,
                     deadline: datetime | None, budget: int | None):
        offers = self._offers.get_offers(product_id, now)
        return build_procurement_plan(product_id, requested, available, offers, now, deadline, budget)

    def _to_structured(self, data: dict[str, Any], now: datetime) -> StructuredRequest:
        if "text" in data:
            try:
                nl = NaturalLanguageInput.model_validate(data)
            except ValidationError as exc:
                raise ValueError("Natural Language Input chỉ gồm field 'text' (chuỗi không rỗng)") from exc
            result = parse_request(nl.text, now=now, llm=self._llm, use_llm=self._use_llm)
            logger.info("NLU method=%s latency_ms=%s llm_error=%s",
                        result.method, result.latency_ms, result.llm_error)
            if result.clarification is not None:
                raise ClarificationRequired(result.clarification)
            return result.request
        try:
            return StructuredRequest.model_validate(data)
        except ValidationError as exc:
            fields = sorted({str(err["loc"][0]) for err in exc.errors() if err.get("loc")})
            raise ValueError(f"Structured Request không hợp lệ: {', '.join(fields)}") from exc

    # ---------- Capability ----------

    def handle_process_inventory_request(
        self, data: dict[str, Any], *, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        """Luồng tổng thể business-flow.md mục 3: NLU -> Inventory -> Substitution/Procurement -> Reservation."""
        data = _require_dict(data)
        now = self._clock()                                  # một `now` cho cả lần xử lý
        request = self._to_structured(data, now)
        product_id, quantity = request.product, request.quantity

        availability = self._availability.check(product_id, quantity)   # lỗi TV4 propagate nguyên vẹn
        available = availability["available"]
        payload: dict[str, Any] = {
            "structured_request": request.model_dump(mode="json"),
            "availability": availability,
            "substitution": None,
            "procurement_plan": None,
            "reservation": None,
        }

        if available >= quantity:                            # 4.3: đủ hàng
            if request.require_reservation:
                if not isinstance(idempotency_key, str) or not idempotency_key.strip():
                    raise ValueError("Thiếu Idempotency-Key cho Reservation")
                reserved = self._dispatcher.dispatch(
                    "reserve_stock", {"product_id": product_id, "quantity": quantity},
                    idempotency_key=idempotency_key,         # chuyển nguyên vẹn, không sinh key mới
                )
                payload["reservation"] = reserved.get("reservation")
            return payload

        # 4.4: thiếu hàng -> không Reservation (kể cả một phần), dù require_reservation = true.
        if request.allow_substitute:                         # 4.5: chỉ đề xuất
            payload["substitution"] = self._substitution(product_id, quantity)
        plan = self._procurement(product_id, quantity, available, now, request.deadline, request.budget)
        payload["procurement_plan"] = plan.model_dump(mode="json")
        if not plan.feasible:                                # 4.7
            raise ProcurementInfeasibleError(plan, payload)
        return payload

    def handle_suggest_substitute(self, data: dict[str, Any]) -> dict[str, Any]:
        data = _require_dict(data)
        product_id = _require_product_id(data)
        quantity = _require_positive_int(data, "quantity", "requested_quantity")
        limit = data.get("limit", DEFAULT_LIMIT)
        return {"substitution": self._substitution(product_id, quantity, limit)}

    def handle_build_procurement_plan(self, data: dict[str, Any]) -> dict[str, Any]:
        data = _require_dict(data)
        product_id = _require_product_id(data)
        quantity = _require_positive_int(data, "quantity", "requested_quantity")
        deadline, budget = _optional_deadline(data), _optional_budget(data)
        now = self._clock()

        availability = self._availability.check(product_id, quantity)
        plan = self._procurement(product_id, quantity, availability["available"], now, deadline, budget)
        payload = {"availability": availability,
                   "procurement_plan": None if plan is None else plan.model_dump(mode="json")}
        if plan is not None and not plan.feasible:
            raise ProcurementInfeasibleError(plan, payload)
        return payload                                      # plan None: không thiếu hàng, không cần thu mua


def register_tv2_handlers(target_dispatcher: RequestDispatcher, **options: Any) -> TV2Handlers:
    """Đăng ký 3 capability TV2. Không ghi đè handler đã có (ví dụ của TV4 hoặc đăng ký trùng)."""
    taken = [c for c in TV2_CAPABILITIES if target_dispatcher.has_handler(c)]
    if taken:
        raise RuntimeError(f"Capability đã có handler, không ghi đè: {', '.join(taken)}")
    handlers = TV2Handlers(target_dispatcher, **options)
    target_dispatcher.register("process_inventory_request", handlers.handle_process_inventory_request)
    target_dispatcher.register("suggest_substitute", handlers.handle_suggest_substitute)
    target_dispatcher.register("build_procurement_plan", handlers.handle_build_procurement_plan)
    return handlers


def unregister_tv2_handlers(target_dispatcher: RequestDispatcher) -> None:
    """Gỡ 3 capability TV2 khi shutdown; không đụng tới capability của TV4."""
    for capability in TV2_CAPABILITIES:
        target_dispatcher.unregister(capability)
