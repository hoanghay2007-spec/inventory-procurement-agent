"""Procurement Planner: lọc Supplier Offer và chọn một Supplier.

Theo docs/contracts/procurement-plan.md và supplier-offer.md
(quy tắc TV2 đề xuất, TV3 xác nhận ngày 08/12/2026).

Đây là pure business logic: không gọi network, Registry, Broker hay Database.
Owner: TV2.
"""
from __future__ import annotations

import logging
from datetime import datetime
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

# Lý do khiến Offer "không hợp lệ" (khác với hợp lệ nhưng không đáp ứng điều kiện).
INVALID_REASONS: set[str] = {
    "INVALID_OFFER",
    "FUTURE_TIMESTAMP",
    "PRODUCT_MISMATCH",
    "CONFLICTING_OFFER",
    "SUPERSEDED",
}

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
        timestamp=offer.timestamp,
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


def resolve_duplicates_and_conflicts(
    offers: list[SupplierOffer],
) -> tuple[list[SupplierOffer], list[RejectedOffer]]:
    """Bước 2: duplicate, conflict và nhiều Offer cùng Supplier (supplier-offer.md mục 8).

    - Trùng khóa + trùng nội dung: duplicate, giữ một bản.
    - Trùng khóa + khác nội dung: conflict, loại tất cả bản của khóa đó.
    - Cùng supplier_id + product_id: chỉ dùng timestamp mới nhất; bản cũ là SUPERSEDED.
    - Nếu bản mới nhất của Supplier bị conflict: loại Supplier đó, không quay lại bản cũ.
    """
    rejected: list[RejectedOffer] = []

    groups: dict[tuple, list[SupplierOffer]] = {}
    for offer in offers:
        groups.setdefault(offer.identity_key(), []).append(offer)

    unique: list[SupplierOffer] = []
    conflicted_keys: set[tuple] = set()
    for key, group in groups.items():
        first = group[0]
        if all(o == first for o in group):
            if len(group) > 1:
                logger.info("Bỏ %d Offer duplicate của khóa %s", len(group) - 1, key)
            unique.append(first)
        else:
            logger.warning("Conflict: %d Offer trùng khóa %s nhưng khác nội dung", len(group), key)
            conflicted_keys.add(key)
            rejected.append(_rejected_from_offer(first, ["CONFLICTING_OFFER"]))

    # Gom theo (supplier_id, product_id), gồm cả khóa bị conflict để biết bản nào mới nhất.
    by_supplier: dict[tuple[str, str], list[tuple]] = {}
    for key in list(groups):
        _, supplier_id, product_id, _ = key
        by_supplier.setdefault((supplier_id, product_id), []).append(key)

    unique_by_key = {o.identity_key(): o for o in unique}
    candidates: list[SupplierOffer] = []
    for keys in by_supplier.values():
        keys.sort(key=lambda k: k[3], reverse=True)          # timestamp giảm dần
        newest = keys[0]
        if newest in conflicted_keys:
            logger.warning("Bản mới nhất của Supplier %s bị conflict: loại Supplier", newest[1])
            older_keys = keys[1:]
        else:
            candidates.append(unique_by_key[newest])
            older_keys = keys[1:]
        for k in older_keys:
            if k in unique_by_key:
                rejected.append(_rejected_from_offer(unique_by_key[k], ["SUPERSEDED"]))
    return candidates, rejected


def check_offer(
    offer: SupplierOffer,
    product_id: str,
    shortage: int,
    now: datetime,
    deadline: datetime | None,
    budget: int | None,
) -> list[RejectReason]:
    """Bước 3: trả danh sách lý do loại; danh sách rỗng nghĩa là Offer khả thi."""
    if offer.is_future(now):
        return ["FUTURE_TIMESTAMP"]
    if offer.product_id != product_id:
        return ["PRODUCT_MISMATCH"]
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


def ranking_key(offer: SupplierOffer, shortage: int) -> tuple[int, int, str]:
    """Bước 4: total_cost -> lead_time -> supplier_id (deterministic)."""
    return (offer.price * shortage, offer.lead_time, offer.supplier_id)


def infeasible_reason(raw_count: int, rejected: list[RejectedOffer]) -> InfeasibleReason:
    """Suy ra reason theo nhóm Offer còn lại như procurement-plan.md mục 5.3."""
    if raw_count == 0:
        return "NO_OFFERS"

    # Invalid / superseded / conflicted offers do not represent failed
    # feasibility constraints. Only constraint-rejected offers are considered.
    remaining = [
        item for item in rejected
        if not any(reason in INVALID_REASONS for reason in item.reasons)
    ]
    if not remaining:
        return "NO_VALID_OFFERS"

    reason_sets = {frozenset(item.reasons) for item in remaining}
    if len(reason_sets) == 1:
        only = next(iter(reason_sets))
        if len(only) == 1:
            single = next(iter(only))
            return SINGLE_REASON_TO_PLAN_REASON[single]
    return "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS"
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

    valid, rejected = validate_offers(offers)
    candidates, rejected_dup = resolve_duplicates_and_conflicts(valid)
    rejected.extend(rejected_dup)

    feasible: list[SupplierOffer] = []
    for offer in candidates:
        reasons = check_offer(offer, product_id, shortage, now, deadline, budget)
        if reasons:
            rejected.append(_rejected_from_offer(offer, reasons))
        else:
            feasible.append(offer)

    base = {
        "product_id": product_id,
        "requested_quantity": requested_quantity,
        "available_quantity": available_quantity,
        "shortage": shortage,
        "rejected_offers": rejected,
    }

    if not feasible:
        reason = infeasible_reason(len(offers), rejected)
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
        estimated_delivery=best.estimated_delivery(now),
        offer_timestamp=best.timestamp,
    )
    logger.info("Chọn %s cho %s, total_cost=%d", best.supplier_id, product_id, total_cost)
    return ProcurementPlan(**base, feasible=True, selected_supplier=selected, total_cost=total_cost)
