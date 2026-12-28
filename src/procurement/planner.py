"""Procurement Planner: lọc Supplier Offer và chọn một Supplier.

Theo docs/contracts/procurement-plan.md và supplier-offer.md
(quy tắc TV2 đề xuất, TV3 xác nhận ngày 08/12/2026).

Đây là pure business logic: không gọi network, Registry, Broker hay Database.
Owner: TV2.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from src.procurement.schemas import (
    InfeasibleReason,
    ProcurementPlan,
    RejectedOffer,
    RejectReason,
    SelectedSupplier,
    SupplierOffer,
)

logger = logging.getLogger(__name__)

# Khi mọi Offer còn lại bị loại vì cùng một lý do -> reason tương ứng của Plan.
SINGLE_REASON_TO_PLAN_REASON: dict[str, InfeasibleReason] = {
    "STALE_OFFER": "ALL_OFFERS_STALE",
    "INSUFFICIENT_STOCK": "INSUFFICIENT_SUPPLIER_STOCK",
    "MISSES_DEADLINE": "NO_SUPPLIER_MEETS_DEADLINE",
    "OVER_BUDGET": "NO_SUPPLIER_WITHIN_BUDGET",
}


def _rejected_from_raw(raw: Any, reason: RejectReason) -> RejectedOffer:
    """Tạo RejectedOffer cho dữ liệu thô không validate được."""
    data = raw if isinstance(raw, dict) else {}
    supplier_id = data.get("supplier_id")
    source_agent = data.get("source_agent")
    return RejectedOffer(
        supplier_id=supplier_id if isinstance(supplier_id, str) and supplier_id else None,
        source_agent=source_agent if isinstance(source_agent, str) and source_agent else None,
        timestamp=None,
        reasons=[reason],
    )


def _rejected_from_offer(offer: SupplierOffer, reasons: list[RejectReason]) -> RejectedOffer:
    return RejectedOffer(
        supplier_id=offer.supplier_id,
        source_agent=offer.source_agent,
        timestamp=offer.timestamp.astimezone(timezone.utc),
        reasons=reasons,
    )


def validate_offers(raw_offers: list[Any]) -> tuple[list[SupplierOffer], list[RejectedOffer]]:
    """Bước 1: validate từng Offer riêng; Offer sai không làm hỏng các Offer khác."""
    valid: list[SupplierOffer] = []
    rejected: list[RejectedOffer] = []
    for raw in raw_offers:
        try:
            valid.append(SupplierOffer.model_validate(raw))
        except ValidationError as exc:
            logger.warning("Loại Offer không hợp lệ: %s", exc.errors(include_url=False))
            rejected.append(_rejected_from_raw(raw, "INVALID_OFFER"))
    return valid, rejected


def filter_clock_and_product(
    offers: list[SupplierOffer], product_id: str, now: datetime,
) -> tuple[list[SupplierOffer], list[RejectedOffer]]:
    """Bước 2–3: loại FUTURE_TIMESTAMP rồi PRODUCT_MISMATCH, TRƯỚC khi gộp.

    Nhờ vậy một Offer có timestamp tương lai hoặc sai Product không thể
    "thay thế" (supersede) Offer hợp lệ cũ hơn của cùng Supplier.
    """
    kept: list[SupplierOffer] = []
    rejected: list[RejectedOffer] = []
    for offer in offers:
        if offer.is_future(now):
            rejected.append(_rejected_from_offer(offer, ["FUTURE_TIMESTAMP"]))
        elif offer.product_id != product_id:
            rejected.append(_rejected_from_offer(offer, ["PRODUCT_MISMATCH"]))
        else:
            kept.append(offer)
    return kept, rejected


def group_key(offer: SupplierOffer) -> tuple[str, str, str]:
    """supplier-offer.md mục 8.2: (source_agent, supplier_id, product_id).

    Có source_agent nên Offer từ hai Agent nguồn khác nhau không thay thế nhau.
    """
    return (offer.source_agent, offer.supplier_id, offer.product_id)


def resolve_duplicates_and_conflicts(
    offers: list[SupplierOffer],
) -> tuple[list[SupplierOffer], list[RejectedOffer]]:
    """Bước 4–5: duplicate/conflict theo identity_key, rồi giữ bản mới nhất theo group_key.

    - Trùng identity_key + trùng nội dung: duplicate, giữ một bản (không vào rejected_offers).
    - Trùng identity_key + khác nội dung: conflict, loại mọi bản; một phần tử CONFLICTING_OFFER.
    - Cùng group_key: chỉ dùng timestamp mới nhất; bản cũ là SUPERSEDED.
    - Bản mới nhất của group bị conflict: loại cả group, không quay lại bản cũ.
    """
    rejected: list[RejectedOffer] = []

    by_identity: dict[tuple, list[SupplierOffer]] = {}
    for offer in offers:
        by_identity.setdefault(offer.identity_key(), []).append(offer)

    unique: dict[tuple, SupplierOffer] = {}
    conflicted: set[tuple] = set()
    for key, group in by_identity.items():
        first = group[0]
        if all(o == first for o in group):
            if len(group) > 1:
                logger.info("Bỏ %d Offer duplicate của khóa %s", len(group) - 1, key)
            unique[key] = first
        else:
            logger.warning("Conflict: %d Offer trùng khóa %s nhưng khác nội dung", len(group), key)
            conflicted.add(key)
            rejected.append(_rejected_from_offer(first, ["CONFLICTING_OFFER"]))

    groups: dict[tuple[str, str, str], list[tuple]] = {}
    for key, group in by_identity.items():
        groups.setdefault(group_key(group[0]), []).append(key)

    candidates: list[SupplierOffer] = []
    for gkey, keys in groups.items():
        keys.sort(key=lambda k: k[3], reverse=True)          # timestamp giảm dần
        newest, older = keys[0], keys[1:]
        if newest in conflicted:
            logger.warning("Bản mới nhất của %s bị conflict: không quay lại bản cũ", gkey)
        else:
            candidates.append(unique[newest])
        for k in older:
            if k in unique:
                rejected.append(_rejected_from_offer(unique[k], ["SUPERSEDED"]))
    return candidates, rejected


def check_offer(
    offer: SupplierOffer,
    shortage: int,
    now: datetime,
    deadline: datetime | None,
    budget: int | None,
) -> list[RejectReason]:
    """Bước 6: xét ĐỦ 4 điều kiện, không dừng ở điều kiện đầu tiên.

    Danh sách rỗng nghĩa là Offer khả thi. FUTURE_TIMESTAMP và PRODUCT_MISMATCH
    đã được loại ở bước 2–3 (filter_clock_and_product).
    """
    reasons: list[RejectReason] = []
    if not offer.is_fresh(now):
        reasons.append("STALE_OFFER")
    if offer.available_stock < shortage:
        reasons.append("INSUFFICIENT_STOCK")
    if deadline is not None and offer.estimated_delivery(now) > deadline:
        reasons.append("MISSES_DEADLINE")
    if budget is not None and offer.price * shortage > budget:
        reasons.append("OVER_BUDGET")
    return reasons


def ranking_key(offer: SupplierOffer, shortage: int) -> tuple[int, int, str, str]:
    """Mục 4: total_cost -> lead_time -> supplier_id -> source_agent (deterministic)."""
    return (offer.price * shortage, offer.lead_time, offer.supplier_id, offer.source_agent)


def infeasible_reason(raw_count: int, evaluated: list[list[RejectReason]]) -> InfeasibleReason:
    """Mục 5.3: R = Offer thô, E = Offer vào bước 6, U = hợp mọi reason của E."""
    if raw_count == 0:
        return "NO_OFFERS"
    if not evaluated:
        return "NO_VALID_OFFERS"
    union = {reason for reasons in evaluated for reason in reasons}
    if len(union) == 1:
        return SINGLE_REASON_TO_PLAN_REASON[next(iter(union))]
    return "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS"


def _null_last(value: Any) -> tuple[bool, Any]:
    return (value is None, value if value is not None else "")


def sort_rejected(rejected: list[RejectedOffer]) -> list[RejectedOffer]:
    """Mục 5.4: supplier_id, source_agent, timestamp, reason đầu tiên; null xếp sau cùng."""
    return sorted(rejected, key=lambda r: (
        _null_last(r.supplier_id), _null_last(r.source_agent),
        _null_last(r.timestamp), r.reasons[0],
    ))


def build_procurement_plan(
    product_id: str,
    requested_quantity: int,
    available_quantity: int,
    offers: list[Any],
    now: datetime,
    deadline: datetime | None = None,
    budget: int | None = None,
) -> ProcurementPlan | None:
    """Lập Procurement Plan; trả None nếu không thiếu hàng (shortage <= 0).

    `offers` là danh sách Offer thô (dict) như nhận từ payload {"offers": [...]}.
    `now` và `deadline` phải có timezone.
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("now phải là datetime có timezone")
    if deadline is not None and (
        not isinstance(deadline, datetime) or deadline.utcoffset() is None
    ):
        raise ValueError("deadline phải là datetime có timezone")
    if not isinstance(product_id, str) or not product_id.strip():
        raise ValueError("product_id phải là chuỗi không rỗng")
    if isinstance(requested_quantity, bool) or not isinstance(requested_quantity, int) or requested_quantity <= 0:
        raise ValueError("requested_quantity phải là số nguyên dương")
    if isinstance(available_quantity, bool) or not isinstance(available_quantity, int) or available_quantity < 0:
        raise ValueError("available_quantity phải là số nguyên không âm")
    if budget is not None and (isinstance(budget, bool) or not isinstance(budget, int) or budget < 0):
        raise ValueError("budget phải là số nguyên không âm hoặc None")
    if not isinstance(offers, list):
        raise ValueError("offers phải là list")

    shortage = requested_quantity - available_quantity
    if shortage <= 0:
        return None

    valid, rejected = validate_offers(offers)                                  # bước 1
    in_scope, rejected_scope = filter_clock_and_product(valid, product_id, now)  # bước 2–3
    candidates, rejected_dup = resolve_duplicates_and_conflicts(in_scope)      # bước 4–5
    rejected.extend(rejected_scope)
    rejected.extend(rejected_dup)

    feasible: list[SupplierOffer] = []
    evaluated: list[list[RejectReason]] = []                                   # tập E của mục 5.3
    for offer in candidates:                                                   # bước 6
        reasons = check_offer(offer, shortage, now, deadline, budget)
        if reasons:
            evaluated.append(reasons)
            rejected.append(_rejected_from_offer(offer, reasons))
        else:
            feasible.append(offer)
    rejected = sort_rejected(rejected)

    base = {
        "product_id": product_id,
        "requested_quantity": requested_quantity,
        "available_quantity": available_quantity,
        "shortage": shortage,
        "rejected_offers": rejected,
    }

    if not feasible:
        reason = infeasible_reason(len(offers), evaluated)
        logger.info("Procurement không khả thi cho %s: %s", product_id, reason)
        return ProcurementPlan(**base, feasible=False, reason=reason)

    best = min(feasible, key=lambda o: ranking_key(o, shortage))
    total_cost = best.price * shortage
    selected = SelectedSupplier(
        supplier_id=best.supplier_id,
        source_agent=best.source_agent,
        quantity=shortage,
        price=best.price,
        total_cost=total_cost,
        lead_time=best.lead_time,
        estimated_delivery=best.estimated_delivery(now).astimezone(timezone.utc),
        offer_timestamp=best.timestamp.astimezone(timezone.utc),
    )
    logger.info("Chọn %s cho %s, total_cost=%d", best.supplier_id, product_id, total_cost)
    return ProcurementPlan(**base, feasible=True, selected_supplier=selected, total_cost=total_cost)
