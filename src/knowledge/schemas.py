"""Schema Knowledge Item (docs/contracts/knowledge-item.md).

Owner semantics: TV2. Persistence (bảng, index, transaction): TV4.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from src.procurement.schemas import SupplierOffer

KnowledgeType = Literal["supplier_offer"]
KnowledgeStatus = Literal["VALID", "STALE", "REVOKED"]
StatusReason = Literal["EXPIRED", "SUPERSEDED", "CONFLICT"]

ALLOWED_REASONS: dict[str, set[str | None]] = {
    "VALID": {None},
    "STALE": {"EXPIRED"},
    "REVOKED": {"SUPERSEDED", "CONFLICT"},
}


def utc_iso(value: datetime) -> str:
    """Định dạng cố định khi tính khóa: UTC, luôn 6 chữ số micro giây, hậu tố Z.

    Ví dụ: 2026-12-09T09:00:00.000000Z. Cùng một thời điểm -> cùng một chuỗi,
    bất kể đầu vào ghi +07:00 hay Z, có hay không có phần micro giây.
    """
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp identity phải có timezone")
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def canonical_json(value: Any) -> str:
    """Canonical JSON theo knowledge-item.md mục 3.1.

    UTF-8 (giữ nguyên Unicode), sort keys của object, separators "," và ":",
    không cho phép NaN/Infinity. Phần tử array giữ nguyên thứ tự.
    """
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_hex(text: str) -> str:
    """SHA-256 trên byte UTF-8, 64 ký tự hex lowercase."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _identity_parts(*parts: str) -> list[str]:
    for part in parts:
        if not isinstance(part, str) or part == "":
            raise ValueError("Mỗi thành phần identity phải là chuỗi khác rỗng")
    return list(parts)


def make_lineage_key(knowledge_type: str, subject_id: str, source_agent: str, supplier_id: str) -> str:
    """SHA-256 của canonical JSON array [knowledge_type, subject_id, source_agent, supplier_id].

    Không ghép bằng delimiter như "|": (A|B, C) và (A, B|C) sẽ cho cùng chuỗi.
    """
    return sha256_hex(canonical_json(_identity_parts(knowledge_type, subject_id, source_agent, supplier_id)))


def make_knowledge_id(knowledge_type: str, subject_id: str, source_agent: str, supplier_id: str,
                      timestamp: datetime) -> str:
    """SHA-256 của canonical JSON array [knowledge_type, subject_id, source_agent, supplier_id, timestamp_utc]."""
    parts = _identity_parts(knowledge_type, subject_id, source_agent, supplier_id, utc_iso(timestamp))
    return sha256_hex(canonical_json(parts))


def make_content_hash(content: dict[str, Any]) -> str:
    """SHA-256 của canonical JSON object content."""
    return sha256_hex(canonical_json(content))


class Provenance(BaseModel):
    """Nguồn gốc tri thức."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    trace_id: str | None = None
    received_at: AwareDatetime


class KnowledgeItem(BaseModel):
    """Một đơn vị tri thức học được từ Agent khác."""

    model_config = ConfigDict(extra="forbid")

    knowledge_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    knowledge_type: KnowledgeType
    subject_id: str = Field(min_length=1)
    lineage_key: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_agent: str = Field(min_length=1)
    provenance: Provenance
    content: dict[str, Any]
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    version: int = Field(ge=1)
    timestamp: AwareDatetime
    TTL: int = Field(gt=0)
    expires_at: AwareDatetime
    confidence: float | None = Field(default=None, ge=0, le=1)
    status: KnowledgeStatus = "VALID"
    status_reason: StatusReason | None = None

    @model_validator(mode="after")
    def check_integrity(self) -> "KnowledgeItem":
        """Các field suy ra phải khớp nhau, để dữ liệu sai không vào persistence."""
        if self.expires_at != self.timestamp + timedelta(seconds=self.TTL):
            raise ValueError("expires_at phải bằng timestamp + TTL")
        expected_lineage = make_lineage_key(self.knowledge_type, self.subject_id,
                                            self.source_agent, self.provenance.supplier_id)
        if self.lineage_key != expected_lineage:
            raise ValueError("lineage_key không khớp knowledge_type/subject_id/source_agent/supplier_id")
        expected_id = make_knowledge_id(self.knowledge_type, self.subject_id, self.source_agent,
                                        self.provenance.supplier_id, self.timestamp)
        if self.knowledge_id != expected_id:
            raise ValueError("knowledge_id không khớp knowledge_type/subject_id/source_agent/supplier_id/timestamp")
        if self.content_hash != make_content_hash(self.content):
            raise ValueError("content_hash không khớp content")
        # Contract yêu cầu content là đúng 8 field SupplierOffer và phải khớp
        # metadata cấp KnowledgeItem; chỉ hash đúng chưa đủ để bảo đảm semantics.
        expected_fields = set(SupplierOffer.model_fields)
        if set(self.content) != expected_fields:
            raise ValueError("content phải chứa đúng 8 field SupplierOffer")
        offer = SupplierOffer.model_validate(self.content)
        if (
            offer.product_id != self.subject_id
            or offer.source_agent != self.source_agent
            or offer.supplier_id != self.provenance.supplier_id
            or offer.timestamp != self.timestamp
            or offer.TTL != self.TTL
        ):
            raise ValueError("content không nhất quán với subject/source/provenance/timestamp/TTL")
        if self.status_reason not in ALLOWED_REASONS[self.status]:
            raise ValueError(f"status_reason {self.status_reason} không hợp lệ với status {self.status}")
        return self

    def is_valid_at(self, now: datetime) -> bool:
        return self.status == "VALID" and now < self.expires_at
