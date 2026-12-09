"""Interface persistence của Knowledge Item (knowledge-item.md mục 9).

TV4 cài đặt bản thật trên Database. File này có:
- KnowledgeRepository: interface (Protocol) mà bản thật của TV4 phải tuân theo.
- InMemoryKnowledgeRepository: bản trong RAM để TV2 phát triển và kiểm thử độc lập,
  KHÔNG phải persistence thật (mất dữ liệu khi tắt chương trình).
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Protocol

from src.knowledge.schemas import KnowledgeItem, StatusReason


class KnowledgeRepository(Protocol):
    def insert_knowledge_item(self, item: KnowledgeItem) -> bool: ...
    def replace_knowledge_item(self, old_knowledge_id: str, new_item: KnowledgeItem) -> bool: ...
    def revoke_knowledge_item(self, knowledge_id: str, reason: StatusReason) -> bool: ...
    def expire_overdue_knowledge_items(self, now: datetime | None = None) -> int: ...
    def get_knowledge_item(self, knowledge_id: str) -> KnowledgeItem | None: ...
    def get_valid_item(self, lineage_key: str, now: datetime) -> KnowledgeItem | None: ...
    def find_knowledge_items(self, knowledge_type: str, subject_id: str | None = None,
                             status: str | None = None, source_agent: str | None = None,
                             valid_at: datetime | None = None, limit: int = 100) -> list[KnowledgeItem]: ...
    def max_version(self, lineage_key: str) -> int: ...


class InMemoryKnowledgeRepository:
    """Bản giả trong RAM; mọi thao tác ghi được khóa để mô phỏng tính nguyên tử."""

    def __init__(self) -> None:
        self._items: dict[str, KnowledgeItem] = {}
        self._lock = threading.Lock()

    def _set_status(self, knowledge_id: str, status: str, reason: str | None) -> None:
        self._items[knowledge_id] = self._items[knowledge_id].model_copy(
            update={"status": status, "status_reason": reason})

    def insert_knowledge_item(self, item: KnowledgeItem) -> bool:
        with self._lock:
            if item.knowledge_id in self._items:
                return False
            # Mô phỏng hai unique constraint MySQL để test semantics nhất quán:
            # (lineage_key, version) và tối đa một VALID trên mỗi lineage.
            if any(i.lineage_key == item.lineage_key and i.version == item.version
                   for i in self._items.values()):
                return False
            if item.status == "VALID" and any(
                i.lineage_key == item.lineage_key and i.status == "VALID"
                for i in self._items.values()
            ):
                return False
            self._items[item.knowledge_id] = item
            return True

    def replace_knowledge_item(self, old_knowledge_id: str, new_item: KnowledgeItem) -> bool:
        with self._lock:
            old = self._items.get(old_knowledge_id)
            if (old is None or old.status != "VALID" or old.lineage_key != new_item.lineage_key
                    or new_item.status != "VALID" or new_item.knowledge_id in self._items):
                return False
            if any(
                i.knowledge_id != old_knowledge_id
                and i.lineage_key == new_item.lineage_key
                and i.version == new_item.version
                for i in self._items.values()
            ):
                return False
            self._set_status(old_knowledge_id, "REVOKED", "SUPERSEDED")
            self._items[new_item.knowledge_id] = new_item
            return True

    def revoke_knowledge_item(self, knowledge_id: str, reason: StatusReason) -> bool:
        if reason not in ("SUPERSEDED", "CONFLICT"):
            raise ValueError("revoke chỉ nhận reason SUPERSEDED hoặc CONFLICT")
        with self._lock:
            item = self._items.get(knowledge_id)
            if item is None or item.status != "VALID":
                return False
            self._set_status(knowledge_id, "REVOKED", reason)
            return True

    def expire_overdue_knowledge_items(self, now: datetime | None = None) -> int:
        now = now or datetime.now(timezone.utc)
        with self._lock:
            overdue = [k for k, i in self._items.items() if i.status == "VALID" and i.expires_at <= now]
            for k in overdue:
                self._set_status(k, "STALE", "EXPIRED")
            return len(overdue)

    def get_knowledge_item(self, knowledge_id: str) -> KnowledgeItem | None:
        with self._lock:
            return self._items.get(knowledge_id)

    def get_valid_item(self, lineage_key: str, now: datetime) -> KnowledgeItem | None:
        with self._lock:
            for item in self._items.values():
                if item.lineage_key == lineage_key and item.is_valid_at(now):
                    return item
            return None

    def find_knowledge_items(self, knowledge_type: str, subject_id: str | None = None,
                             status: str | None = None, source_agent: str | None = None,
                             valid_at: datetime | None = None, limit: int = 100) -> list[KnowledgeItem]:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit phải là số nguyên dương")
        with self._lock:
            result = [
                i for i in self._items.values()
                if i.knowledge_type == knowledge_type
                and (subject_id is None or i.subject_id == subject_id)
                and (status is None or i.status == status)
                and (source_agent is None or i.source_agent == source_agent)
                and (valid_at is None or i.is_valid_at(valid_at))
            ]
            return sorted(result, key=lambda i: i.timestamp, reverse=True)[:limit]

    def max_version(self, lineage_key: str) -> int:
        with self._lock:
            return max((i.version for i in self._items.values() if i.lineage_key == lineage_key), default=0)
