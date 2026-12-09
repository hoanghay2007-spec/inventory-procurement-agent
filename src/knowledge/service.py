"""Knowledge Logic: receive -> validate -> update -> query -> refresh -> expire.

Theo docs/contracts/knowledge-item.md mục 5–7. Chỉ gọi persistence qua
KnowledgeRepository (TV4), không truy cập Database trực tiếp. Owner: TV2.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from src.knowledge.repository import KnowledgeRepository
from src.knowledge.schemas import (
    KnowledgeItem,
    Provenance,
    make_content_hash,
    make_knowledge_id,
    make_lineage_key,
    utc_iso,
)
from src.procurement.schemas import SupplierOffer

logger = logging.getLogger(__name__)

KNOWLEDGE_TYPE = "supplier_offer"
ReceiveAction = Literal["STORED", "SUPERSEDED", "DUPLICATE", "CONFLICT", "OUT_OF_ORDER", "REJECTED"]


class ReceiveResult(BaseModel):
    """Kết quả xử lý một Offer nhận được."""

    model_config = ConfigDict(extra="forbid")

    action: ReceiveAction
    knowledge_id: str | None = None
    version: int | None = None
    detail: str | None = None


def build_knowledge_item(offer: SupplierOffer, received_at: datetime,
                         capability: str = "get_supplier_offer",
                         trace_id: str | None = None, version: int = 1) -> KnowledgeItem:
    """Chuyển Supplier Offer đã validate thành KnowledgeItem (status VALID)."""
    timestamp = offer.timestamp.astimezone(timezone.utc)
    content = offer.model_dump(mode="json")
    content["timestamp"] = utc_iso(timestamp)   # mục 3.1: UTC, micro giây cố định, hậu tố Z
    lineage_key = make_lineage_key(KNOWLEDGE_TYPE, offer.product_id, offer.source_agent, offer.supplier_id)
    return KnowledgeItem(
        knowledge_id=make_knowledge_id(KNOWLEDGE_TYPE, offer.product_id, offer.source_agent,
                                       offer.supplier_id, timestamp),
        knowledge_type=KNOWLEDGE_TYPE,
        subject_id=offer.product_id,
        lineage_key=lineage_key,
        source_agent=offer.source_agent,
        provenance=Provenance(supplier_id=offer.supplier_id, capability=capability,
                              trace_id=trace_id, received_at=received_at),
        content=content,
        content_hash=make_content_hash(content),
        version=version,
        timestamp=timestamp,
        TTL=offer.TTL,
        expires_at=offer.expires_at.astimezone(timezone.utc),
    )


class KnowledgeService:
    """Logic tri thức của TV2 trên một KnowledgeRepository bất kỳ."""

    def __init__(self, repository: KnowledgeRepository) -> None:
        self.repo = repository

    # ---------- receive -> validate -> update ----------

    def receive_offer(self, raw_offer: Any, received_at: datetime,
                      trace_id: str | None = None) -> ReceiveResult:
        """Nhận một Offer thô; validate rồi cập nhật Knowledge theo mục 6 của contract."""
        try:
            offer = SupplierOffer.model_validate(raw_offer)
        except ValidationError as exc:
            logger.warning("Không lưu Offer sai schema: %s", exc.errors(include_url=False))
            return ReceiveResult(action="REJECTED", detail="INVALID_OFFER")
        if offer.is_future(received_at):
            logger.warning("Không lưu Offer có timestamp ở tương lai: %s", offer.identity_key())
            return ReceiveResult(action="REJECTED", detail="FUTURE_TIMESTAMP")
        if not offer.is_fresh(received_at):
            return ReceiveResult(action="REJECTED", detail="STALE_OFFER")

        item = build_knowledge_item(offer, received_at, trace_id=trace_id)
        self.repo.expire_overdue_knowledge_items(received_at)
        result = self._update(item, received_at)
        if result is None:                       # cập nhật đồng thời: đọc lại và thử thêm một lần
            result = self._update(item, received_at) or ReceiveResult(
                action="REJECTED", detail="CONCURRENT_UPDATE")
        return result

    def _update(self, item: KnowledgeItem, now: datetime) -> ReceiveResult | None:
        """Trả None khi thao tác nguyên tử thất bại do cập nhật đồng thời."""
        existing = self.repo.get_knowledge_item(item.knowledge_id)
        if existing is not None:
            if existing.content_hash == item.content_hash:
                return ReceiveResult(action="DUPLICATE", knowledge_id=existing.knowledge_id,
                                     version=existing.version)
            self.repo.revoke_knowledge_item(existing.knowledge_id, "CONFLICT")
            logger.warning("Conflict Knowledge %s: cùng khóa, khác nội dung", item.knowledge_id)
            return ReceiveResult(action="CONFLICT", knowledge_id=existing.knowledge_id,
                                 detail="cùng knowledge_id nhưng khác content_hash")

        current = self.repo.get_valid_item(item.lineage_key, now)
        if current is None:
            new = item.model_copy(update={"version": self.repo.max_version(item.lineage_key) + 1})
            if not self.repo.insert_knowledge_item(new):
                return None
            return ReceiveResult(action="STORED", knowledge_id=new.knowledge_id, version=new.version)

        if item.timestamp > current.timestamp:
            new = item.model_copy(update={"version": current.version + 1})
            if not self.repo.replace_knowledge_item(current.knowledge_id, new):
                return None
            return ReceiveResult(action="SUPERSEDED", knowledge_id=new.knowledge_id, version=new.version)

        logger.info("Bỏ Offer cũ đến muộn cho lineage %s", item.lineage_key)
        return ReceiveResult(action="OUT_OF_ORDER", knowledge_id=current.knowledge_id,
                             version=current.version)

    # ---------- query -> refresh -> expire ----------

    def query_valid_offers(self, product_id: str, now: datetime) -> list[dict[str, Any]]:
        """Offer còn hiệu lực cho Product (dạng dict, đưa thẳng vào Procurement Planner)."""
        self.repo.expire_overdue_knowledge_items(now)
        items = self.repo.find_knowledge_items(KNOWLEDGE_TYPE, subject_id=product_id, valid_at=now)
        return [item.content for item in items]

    def needs_refresh(self, product_id: str, now: datetime) -> bool:
        """True khi không còn Offer VALID: cần gọi lại get_supplier_offer qua Agent Core."""
        return not self.query_valid_offers(product_id, now)
