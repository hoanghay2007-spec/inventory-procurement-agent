"""Unit test Knowledge Logic (S10) trên InMemoryKnowledgeRepository.

Kiểm tra semantics của TV2 theo knowledge-item.md mục 10; persistence thật
(restart, DB transaction) do TV4 kiểm thử trên bản cài đặt của TV4.
"""
import hashlib
import threading
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.knowledge.repository import InMemoryKnowledgeRepository
from src.knowledge.schemas import (
    KnowledgeItem, canonical_json, make_knowledge_id, make_lineage_key, utc_iso,
)
from src.knowledge.service import KnowledgeService, build_knowledge_item
from src.procurement.schemas import SupplierOffer

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=timezone.utc)


def offer(**overrides) -> dict:
    data = {
        "supplier_id": "supplier-A", "product_id": "PHY-LAB-01", "price": 65000,
        "available_stock": 50, "lead_time": 2,
        "timestamp": (NOW - timedelta(hours=1)).isoformat(), "TTL": 86400,
        "source_agent": "supplier-agent-A",
    }
    data.update(overrides)
    return data


@pytest.fixture
def service():
    return KnowledgeService(InMemoryKnowledgeRepository())


def items(service, **filters):
    return service.repo.find_knowledge_items("supplier_offer", **filters)


# ---------- Schema ----------

def test_build_item_fields():
    item = build_knowledge_item(SupplierOffer(**offer()), NOW, trace_id="trace-1")
    assert item.status == "VALID" and item.version == 1
    assert item.subject_id == "PHY-LAB-01"
    assert item.lineage_key == make_lineage_key("supplier_offer", "PHY-LAB-01", "supplier-agent-A", "supplier-A")
    assert len(item.lineage_key) == 64
    assert item.expires_at == item.timestamp + timedelta(seconds=86400)
    assert item.provenance.trace_id == "trace-1" and item.provenance.received_at == NOW
    assert len(item.knowledge_id) == 64 and len(item.content_hash) == 64


def test_same_offer_in_other_timezone_has_same_id_and_hash():
    utc = build_knowledge_item(SupplierOffer(**offer(timestamp="2026-12-09T08:00:00+00:00")), NOW)
    vn = build_knowledge_item(SupplierOffer(**offer(timestamp="2026-12-09T15:00:00+07:00")), NOW)
    assert utc.knowledge_id == vn.knowledge_id and utc.content_hash == vn.content_hash


# ---------- Canonical JSON & identity (knowledge-item.md mục 3.1) ----------

def test_canonical_json_rules():
    assert canonical_json({"b": 1, "a": "Sách"}) == '{"a":"Sách","b":1}'   # sort keys, UTF-8, không khoảng trắng
    assert canonical_json(["b", "a"]) == '["b","a"]'                       # array giữ thứ tự
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


def test_lineage_key_is_sha256_of_json_array():
    expected = hashlib.sha256('["supplier_offer","P","agent","sup"]'.encode("utf-8")).hexdigest()
    assert make_lineage_key("supplier_offer", "P", "agent", "sup") == expected


def test_knowledge_id_is_sha256_of_json_array_with_timestamp():
    raw = '["supplier_offer","P","agent","sup","2026-12-09T09:00:00.000000Z"]'
    assert make_knowledge_id("supplier_offer", "P", "agent", "sup", NOW) == \
        hashlib.sha256(raw.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("a,b", [
    (("supplier_offer", "A|B", "C", "D"), ("supplier_offer", "A", "B|C", "D")),
    (("supplier_offer", 'A","B', "C", "D"), ("supplier_offer", "A", "B", 'C","D')),
    (("supplier_offer", "A\\", "B", "C"), ("supplier_offer", "A", "\\B", "C")),
])
def test_different_components_never_collide(a, b):
    assert make_lineage_key(*a) != make_lineage_key(*b)
    assert make_knowledge_id(*a, NOW) != make_knowledge_id(*b, NOW)


def test_old_pipe_encoding_would_collide():
    a = ("supplier_offer", "A|B", "C", "D")
    b = ("supplier_offer", "A", "B|C", "D")
    assert "|".join(a) == "|".join(b)            # lỗi của cách cũ
    assert make_lineage_key(*a) != make_lineage_key(*b)


def test_empty_component_rejected():
    with pytest.raises(ValueError):
        make_lineage_key("supplier_offer", "", "agent", "sup")


def test_timestamp_encoding_is_fixed_format():
    t2 = datetime(2026, 12, 9, 16, 0, tzinfo=timezone(timedelta(hours=7)))
    assert utc_iso(NOW) == utc_iso(t2) == "2026-12-09T09:00:00.000000Z"
    assert make_knowledge_id("supplier_offer", "P", "a", "s", NOW) == make_knowledge_id("supplier_offer", "P", "a", "s", t2)
    assert make_knowledge_id("supplier_offer", "P", "a", "s", NOW) != \
        make_knowledge_id("supplier_offer", "P", "a", "s", NOW + timedelta(microseconds=1))


# Test vector chung TV2/TV4 (mục 3.1): TV4 dùng đúng các giá trị này để kiểm tra MySQLKnowledgeRepository.
VECTOR_OFFER = {
    "supplier_id": "supplier-A", "product_id": "PHY-LAB-01", "price": 65000, "available_stock": 50,
    "lead_time": 2, "timestamp": "2026-12-09T09:00:00Z", "TTL": 86400, "source_agent": "supplier-agent-A",
}

VECTOR_LINEAGE_KEY = "ec7239c4c9567e1c62ca28d013c8b0a198c749a8f98303d3d70c5cd45cb9befb"
VECTOR_KNOWLEDGE_ID = "c6f1b86c58e7a10cb89c1cdf68f0e8271d2b1d4cf6bc171a1e93cf9c791234df"
VECTOR_CONTENT_HASH = "1f2891f3048e14beb9ed45eb7909d820e68e5f655f737bd8bbfceca8e6201d4a"


def test_shared_test_vector():
    item = build_knowledge_item(SupplierOffer(**VECTOR_OFFER), NOW)
    assert item.lineage_key == VECTOR_LINEAGE_KEY
    assert item.knowledge_id == VECTOR_KNOWLEDGE_ID
    assert item.content_hash == VECTOR_CONTENT_HASH


# ---------- Repository theo mục 9 ----------

def test_replace_rejects_other_lineage():
    repo = InMemoryKnowledgeRepository()
    a = build_knowledge_item(SupplierOffer(**offer()), NOW)
    b = build_knowledge_item(SupplierOffer(**offer(supplier_id="supplier-B")), NOW)
    assert repo.insert_knowledge_item(a)
    assert repo.replace_knowledge_item(a.knowledge_id, b) is False
    assert repo.get_knowledge_item(a.knowledge_id).status == "VALID"


def test_revoke_rejects_expired_reason():
    repo = InMemoryKnowledgeRepository()
    a = build_knowledge_item(SupplierOffer(**offer()), NOW)
    repo.insert_knowledge_item(a)
    with pytest.raises(ValueError):
        repo.revoke_knowledge_item(a.knowledge_id, "EXPIRED")


def test_find_respects_limit():
    repo = InMemoryKnowledgeRepository()
    for i in range(3):
        repo.insert_knowledge_item(build_knowledge_item(SupplierOffer(**offer(supplier_id=f"s-{i}")), NOW))
    assert len(repo.find_knowledge_items("supplier_offer", limit=2)) == 2
    with pytest.raises(ValueError):
        repo.find_knowledge_items("supplier_offer", limit=0)


@pytest.mark.parametrize("field,value", [
    ("status", "EXPIRED"),
    ("status_reason", "EXPIRED"),          # VALID không được có reason
    ("knowledge_id", "0" * 64),
    ("content_hash", "0" * 64),
    ("TTL", 3600),                          # expires_at không còn khớp
    ("confidence", 1.5),
])
def test_item_integrity_rules(field, value):
    data = build_knowledge_item(SupplierOffer(**offer()), NOW).model_dump()
    data[field] = value
    with pytest.raises(ValidationError):
        KnowledgeItem(**data)


# ---------- 1. Lưu Offer hợp lệ ----------

def test_store_valid_offer(service):
    r = service.receive_offer(offer(), NOW)
    assert (r.action, r.version) == ("STORED", 1)
    assert items(service, status="VALID")[0].knowledge_id == r.knowledge_id


# ---------- 2. Không lưu Offer sai / stale / tương lai ----------

@pytest.mark.parametrize("overrides,detail", [
    ({"price": -1}, "INVALID_OFFER"),
    ({"timestamp": (NOW - timedelta(days=2)).isoformat()}, "STALE_OFFER"),
    ({"timestamp": (NOW + timedelta(minutes=10)).isoformat()}, "FUTURE_TIMESTAMP"),
])
def test_reject_bad_offers(service, overrides, detail):
    r = service.receive_offer(offer(**overrides), NOW)
    assert (r.action, r.detail) == ("REJECTED", detail)
    assert items(service) == []


# ---------- 3. Duplicate ----------

def test_duplicate_is_idempotent(service):
    first = service.receive_offer(offer(), NOW)
    second = service.receive_offer(offer(), NOW + timedelta(seconds=5))
    assert second.action == "DUPLICATE" and second.knowledge_id == first.knowledge_id
    assert len(items(service)) == 1


# ---------- 4. Conflict ----------

def test_conflict_revokes_and_does_not_store_new(service):
    first = service.receive_offer(offer(price=65000), NOW)
    r = service.receive_offer(offer(price=60000), NOW)
    assert r.action == "CONFLICT"
    stored = service.repo.get_knowledge_item(first.knowledge_id)
    assert (stored.status, stored.status_reason) == ("REVOKED", "CONFLICT")
    assert items(service, status="VALID") == [] and len(items(service)) == 1


# ---------- 5. Offer mới hơn ----------

def test_newer_offer_supersedes(service):
    old = service.receive_offer(offer(timestamp=(NOW - timedelta(hours=2)).isoformat()), NOW)
    new = service.receive_offer(offer(price=70000), NOW)
    assert (new.action, new.version) == ("SUPERSEDED", 2)
    old_item = service.repo.get_knowledge_item(old.knowledge_id)
    assert (old_item.status, old_item.status_reason) == ("REVOKED", "SUPERSEDED")
    assert [i.content["price"] for i in items(service, status="VALID")] == [70000]


# ---------- 6. Offer cũ đến muộn ----------

def test_out_of_order_offer_ignored(service):
    service.receive_offer(offer(), NOW)
    late = service.receive_offer(offer(timestamp=(NOW - timedelta(hours=3)).isoformat(), price=1), NOW)
    assert late.action == "OUT_OF_ORDER"
    assert len(items(service)) == 1 and items(service)[0].content["price"] == 65000


# ---------- 7. Hết hạn, query và refresh ----------

def test_expiry_query_and_refresh(service):
    service.receive_offer(offer(TTL=7200), NOW)                   # hết hạn lúc NOW + 1h
    assert len(service.query_valid_offers("PHY-LAB-01", NOW)) == 1
    later = NOW + timedelta(hours=2)
    assert service.query_valid_offers("PHY-LAB-01", later) == []
    assert service.needs_refresh("PHY-LAB-01", later)
    stale = items(service)[0]
    assert (stale.status, stale.status_reason) == ("STALE", "EXPIRED")


def test_refresh_after_stale_creates_next_version(service):
    service.receive_offer(offer(TTL=7200), NOW)
    later = NOW + timedelta(hours=2)
    r = service.receive_offer(offer(timestamp=later.isoformat()), later)
    assert (r.action, r.version) == ("STORED", 2)


def test_query_is_correct_even_without_expire_call(service):
    service.receive_offer(offer(TTL=7200), NOW)
    later = NOW + timedelta(hours=2)
    assert service.repo.find_knowledge_items("supplier_offer", subject_id="PHY-LAB-01", valid_at=later) == []


# ---------- 8. Nhiều nguồn cho cùng Product ----------

def test_multiple_sources_coexist(service):
    service.receive_offer(offer(), NOW)
    service.receive_offer(offer(supplier_id="supplier-B", price=60000), NOW)
    service.receive_offer(offer(source_agent="supplier-agent-X"), NOW)
    assert len(service.query_valid_offers("PHY-LAB-01", NOW)) == 3
    assert service.query_valid_offers("PHY-LAB-02", NOW) == []


def test_query_returns_offer_dicts_with_contract_fields(service):
    service.receive_offer(offer(), NOW)
    (content,) = service.query_valid_offers("PHY-LAB-01", NOW)
    assert SupplierOffer(**content).price == 65000
    assert set(content) == {"supplier_id", "product_id", "price", "available_stock",
                            "lead_time", "timestamp", "TTL", "source_agent"}


# ---------- 10. Replace đồng thời ----------

def test_concurrent_replace_only_one_wins():
    repo = InMemoryKnowledgeRepository()
    old = build_knowledge_item(SupplierOffer(**offer(timestamp=(NOW - timedelta(hours=2)).isoformat())), NOW)
    repo.insert_knowledge_item(old)
    news = [build_knowledge_item(SupplierOffer(**offer(timestamp=(NOW - timedelta(minutes=m)).isoformat())),
                                 NOW, version=2) for m in (10, 20)]
    results = []
    threads = [threading.Thread(target=lambda n=n: results.append(repo.replace_knowledge_item(old.knowledge_id, n)))
               for n in news]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [False, True]
    assert len(repo.find_knowledge_items("supplier_offer", status="VALID")) == 1


# ---------- 11. Replace thất bại không làm mất item VALID ----------

def test_failed_replace_keeps_current_valid():
    repo = InMemoryKnowledgeRepository()
    current = build_knowledge_item(SupplierOffer(**offer()), NOW)
    repo.insert_knowledge_item(current)
    assert repo.replace_knowledge_item(current.knowledge_id, current) is False   # new id đã tồn tại
    assert repo.get_knowledge_item(current.knowledge_id).status == "VALID"


def test_knowledge_item_rejects_content_metadata_mismatch():
    data = build_knowledge_item(SupplierOffer(**offer()), NOW).model_dump()
    data["content"]["product_id"] = "OTHER-SKU"
    from src.knowledge.schemas import make_content_hash
    data["content_hash"] = make_content_hash(data["content"])
    with pytest.raises(ValidationError, match="content không nhất quán"):
        KnowledgeItem(**data)


def test_knowledge_item_rejects_extra_or_missing_offer_content_fields():
    data = build_knowledge_item(SupplierOffer(**offer()), NOW).model_dump()
    data["content"]["unexpected"] = "not-canonical"
    from src.knowledge.schemas import make_content_hash
    data["content_hash"] = make_content_hash(data["content"])
    with pytest.raises(ValidationError, match="đúng 8 field"):
        KnowledgeItem(**data)


def test_utc_iso_rejects_naive_datetime():
    with pytest.raises(ValueError, match="phải có timezone"):
        utc_iso(datetime(2026, 12, 9, 9, 0))


def test_inmemory_insert_enforces_lineage_and_version_uniqueness():
    repo = InMemoryKnowledgeRepository()
    first = build_knowledge_item(SupplierOffer(**offer()), NOW, version=1)
    same_version_other_id = build_knowledge_item(
        SupplierOffer(**offer(timestamp=(NOW - timedelta(minutes=30)).isoformat())), NOW, version=1
    )
    assert repo.insert_knowledge_item(first)
    assert not repo.insert_knowledge_item(same_version_other_id)
    second_valid = build_knowledge_item(
        SupplierOffer(**offer(timestamp=(NOW - timedelta(minutes=20)).isoformat())), NOW, version=2
    )
    assert not repo.insert_knowledge_item(second_valid)
