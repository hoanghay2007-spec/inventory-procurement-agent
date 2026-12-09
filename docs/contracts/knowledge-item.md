# KNOWLEDGE ITEM CONTRACT

## 1. Mục đích

Tài liệu xác định Knowledge Item mà Inventory Agent học được từ Agent khác (core: Supplier Offer), ranh giới giữa Knowledge Logic của TV2 và Database Persistence của TV4, và interface persistence TV2 gọi.

"Học" là cập nhật persistent memory có provenance, version và freshness; không fine-tune model.

**Trạng thái:** Contract đã được TV2 và TV4 thống nhất ngày 09/12/2026. Quy tắc Supplier Offer theo `supplier-offer.md` đã được TV2–TV3 xác nhận ngày 08/12/2026. Mọi thay đổi tiếp theo ảnh hưởng semantics hoặc persistence phải được hai Owner review.

## 2. Ownership

| Nội dung | Owner |
|---|---|
| Field, kiểu dữ liệu nghiệp vụ, Content/Provenance semantics | TV2 |
| Version, Timestamp, TTL, Confidence, Status semantics | TV2 |
| Receive, Validate, Update, Query, Refresh, Expire rules | TV2 |
| Duplicate và Conflict handling | TV2 |
| Database table, column type, index, constraint, migration | TV4 |
| Transaction, atomicity, concurrency của thao tác persistence | TV4 |

TV2 không truy cập Database trực tiếp; chỉ gọi các hàm persistence ở mục 9. TV4 không tự đổi semantics ở mục 3–7.

## 3. Knowledge Item Schema

```json
{
  "knowledge_id": "3f1c9e0a7b2d...",
  "knowledge_type": "supplier_offer",
  "subject_id": "PHY-LAB-01",
  "lineage_key": "<sha256-canonical-json-array>",
  "source_agent": "supplier-agent-A",
  "provenance": {
    "supplier_id": "supplier-A",
    "capability": "get_supplier_offer",
    "trace_id": "trace-001",
    "received_at": "2026-12-09T09:00:05Z"
  },
  "content": {
    "supplier_id": "supplier-A",
    "product_id": "PHY-LAB-01",
    "price": 65000,
    "available_stock": 50,
    "lead_time": 2,
    "timestamp": "2026-12-09T09:00:00Z",
    "TTL": 86400,
    "source_agent": "supplier-agent-A"
  },
  "content_hash": "9b74c9897bac770ffc029102a200c5de...",
  "version": 1,
  "timestamp": "2026-12-09T09:00:00Z",
  "TTL": 86400,
  "expires_at": "2026-12-10T09:00:00Z",
  "confidence": null,
  "status": "VALID",
  "status_reason": null
}
```

| Field | Kiểu | Bắt buộc | Quy tắc |
|---|---|---|---|
| `knowledge_id` | String (64 ký tự hex) | Có | SHA-256 của canonical JSON array `[knowledge_type, subject_id, source_agent, supplier_id, timestamp_utc]`. Cùng Offer gửi lại → cùng `knowledge_id` (idempotent) |
| `knowledge_type` | Enum | Có | Core: `supplier_offer` |
| `subject_id` | String | Có | Với `supplier_offer`: `product_id` |
| `lineage_key` | String | Có | SHA-256 của canonical JSON array `[knowledge_type, subject_id, source_agent, supplier_id]`; nhóm các phiên bản của cùng một nguồn tri thức |
| `source_agent` | String | Có | Agent cung cấp tri thức (provenance) |
| `provenance` | Object | Có | `supplier_id` (String, bắt buộc), `capability` (String, bắt buộc), `trace_id` (String/null), `received_at` (Datetime UTC, bắt buộc) |
| `content` | Object | Có | Với `supplier_offer`: đúng 8 field Supplier Offer, đã validate |
| `content_hash` | String (64 hex) | Có | SHA-256 của canonical JSON object `content`; phân biệt duplicate và conflict |
| `version` | Integer ≥ 1 | Có | Tăng dần trong cùng `lineage_key` (mục 6). Không phải version của Supplier Offer |
| `timestamp` | Datetime UTC | Có | Thời điểm nguồn phát hành/cập nhật tri thức (= `content.timestamp`) |
| `TTL` | Integer > 0 | Có | Giây (= `content.TTL`) |
| `expires_at` | Datetime UTC | Có | `timestamp + TTL`; lưu sẵn để truy vấn/index |
| `confidence` | Number 0..1 / null | Không | `null` khi chưa có cơ sở đánh giá; core không dùng để xếp hạng |
| `status` | Enum | Có | `VALID`, `STALE`, `REVOKED` (mục 4) |
| `status_reason` | Enum / null | Không | `null` khi `VALID`; `EXPIRED`, `SUPERSEDED` hoặc `CONFLICT` |

`created_at`, `updated_at` là cột kỹ thuật do TV4 quản lý, không thuộc semantics.


### 3.1. Canonical JSON và deterministic identity

Mọi implementation TV2/TV4 phải dùng cùng quy tắc serialization trước khi hash:

- Encoding UTF-8.
- JSON object sort keys theo thứ tự từ điển.
- Separators là `,` và `:` (không có whitespace thừa).
- Identity input là JSON array với đúng thứ tự field được quy định trong bảng; không sort lại phần tử array.
- Timestamp chuyển về UTC và serialize ISO-8601 với precision microsecond cố định, hậu tố `Z`.
- Không cho phép NaN hoặc Infinity.
- Hash SHA-256 trên byte UTF-8 đã serialize; biểu diễn bằng 64 ký tự hex lowercase.

Quy tắc áp dụng cho `knowledge_id`, `lineage_key`, `content_hash`. Hai implementation phải có test vector chung. Không ghép field bằng delimiter như `|`.

## 4. Status

| Status | Ý nghĩa | `status_reason` |
|---|---|---|
| `VALID` | Còn hiệu lực, được dùng cho Procurement | `null` |
| `STALE` | Đã quá `expires_at` | `EXPIRED` |
| `REVOKED` | Bị thay thế bởi bản mới hơn, hoặc bị loại do xung đột | `SUPERSEDED` / `CONFLICT` |

Chuyển trạng thái hợp lệ: `VALID → STALE`, `VALID → REVOKED`. `STALE` và `REVOKED` là trạng thái cuối, không quay lại `VALID`.

Mỗi `lineage_key` có **tối đa một** item `VALID` tại một thời điểm.

## 5. Lifecycle

```text
receive → validate → update → query → refresh → expire
```

1. **Receive:** nhận Supplier Offer từ `get_supplier_offer` (qua Agent Core của TV3).
2. **Validate (TV2):** Offer hợp lệ theo `supplier-offer.md`; `timestamp` không ở tương lai quá 5 phút; Offer chưa stale tại `received_at`. Không hợp lệ hoặc đã stale → không lưu, ghi log.
3. **Update (TV2 quyết định, TV4 thực thi nguyên tử):** theo mục 6.
4. **Query:** chỉ trả item `VALID` và `expires_at > now`.
5. **Refresh:** không còn item `VALID` cho Product → yêu cầu Offer mới qua Agent Core. Refresh không làm mới `timestamp` của item cũ; Offer mới tạo item mới.
6. **Expire:** `expire_overdue_knowledge_items(now)` chuyển `VALID → STALE` khi `expires_at <= now`; gọi khi khởi động và trước khi query. Query vẫn lọc `expires_at > now` nên kết quả đúng kể cả khi expire chưa chạy.

## 6. Update, Duplicate, Conflict, Versioning

Gọi Offer mới là N, item `VALID` hiện tại cùng `lineage_key` là C.

| # | Trường hợp | Hành động |
|---|---|---|
| 1 | Đã có item cùng `knowledge_id`, cùng `content_hash` | Duplicate: không ghi gì (idempotent) |
| 2 | Đã có item cùng `knowledge_id`, khác `content_hash` | Conflict: item đó `VALID → REVOKED (CONFLICT)` nếu đang `VALID`; không lưu N; ghi log. Không âm thầm giữ một bản bất kỳ |
| 3 | Chưa có C | Lưu N `VALID`, `version = max(version trong lineage) + 1` (lineage mới: 1) |
| 4 | Có C, `N.timestamp > C.timestamp` | **Atomic:** C → `REVOKED (SUPERSEDED)` và lưu N `VALID`, `version = C.version + 1` |
| 5 | Có C, `N.timestamp < C.timestamp` | Tin cũ đến muộn: không lưu, ghi log |

Không dùng Last-Write-Wins theo thứ tự nhận message; luôn so `timestamp` của nguồn.

## 7. Freshness và Timezone

- `timestamp`, `expires_at`, `received_at`: lưu và so sánh ở UTC.
- `expires_at = timestamp + TTL` (giây). Item còn hiệu lực khi `now < expires_at`.
- `now` lấy từ đồng hồ Inventory Agent; các máy cần đồng bộ thời gian hệ thống. Ngưỡng 5 phút chỉ để phát hiện clock skew.

## 8. Persistence – MySQL 8.0+ / InnoDB

TV2 và TV4 thống nhất sử dụng **MySQL 8.0+ với InnoDB**. TV4 triển khai bảng trong `scripts/init_db.sql` bằng `CREATE TABLE IF NOT EXISTS ... ENGINE=InnoDB DEFAULT CHARSET=utf8mb4`.

### 8.1. Column mapping

| Cột | Kiểu dữ liệu / ràng buộc |
|---|---|
| `knowledge_id` | `CHAR(64) PRIMARY KEY` |
| `knowledge_type` | `VARCHAR(64) NOT NULL` |
| `subject_id` | `VARCHAR(64) NOT NULL` |
| `source_agent` | `VARCHAR(128) NOT NULL` |
| `lineage_key` | `CHAR(64) NOT NULL` |
| `content_hash` | `CHAR(64) NOT NULL` |
| `provenance`, `content` | `JSON NOT NULL` |
| `version` | `INT NOT NULL CHECK (version >= 1)` |
| `ttl` | `INT NOT NULL CHECK (ttl > 0)`, map từ field `TTL` |
| `timestamp`, `expires_at` | `DATETIME(6) NOT NULL`, UTC |
| `created_at`, `updated_at` | `DATETIME(6) NOT NULL`, UTC, TV4 quản lý |
| `confidence` | `DOUBLE NULL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1))` |
| `status` | `ENUM('VALID', 'STALE', 'REVOKED') NOT NULL` |
| `status_reason` | `ENUM('EXPIRED', 'SUPERSEDED', 'CONFLICT') NULL` |

DB phải có CHECK constraint cho các cặp hợp lệ: `VALID/NULL`, `STALE/EXPIRED`, `REVOKED/SUPERSEDED`, `REVOKED/CONFLICT`.

### 8.2. Unique constraints và indexes

MySQL 8.0 không hỗ trợ partial unique index. Để ép bất biến tối đa một item `VALID` trên mỗi lineage ngay tại DB, dùng generated column:

```sql
active_lineage_key CHAR(64)
GENERATED ALWAYS AS (
    CASE WHEN status = 'VALID' THEN lineage_key ELSE NULL END
) STORED,
UNIQUE KEY uq_knowledge_one_valid_per_lineage (active_lineage_key),
UNIQUE KEY uq_knowledge_lineage_version (lineage_key, version),
KEY idx_knowledge_query (knowledge_type, subject_id, status, expires_at),
KEY idx_knowledge_expire (status, expires_at)
```

Unique key trên `active_lineage_key` cho phép nhiều NULL đối với item không VALID nhưng chặn hai item VALID cùng lineage. Unique key `(lineage_key, version)` chặn trùng version khi concurrent insert.

### 8.3. Transaction và concurrency

- Các thao tác ghi chạy trong transaction InnoDB.
- Deadlock/lock-timeout chỉ retry bounded với MySQL error code `1213` và `1205`; rollback transaction trước mỗi lần retry. Không retry vô hạn hoặc retry mọi loại DB error.
- `replace_knowledge_item(old_knowledge_id, new_item)` phải kiểm tra đồng thời old ID, `lineage_key = new_item.lineage_key` và `status = 'VALID'`.
- Replace gồm conditional UPDATE old sang `REVOKED/SUPERSEDED`, sau đó INSERT new trong cùng transaction. Nếu UPDATE có rowcount khác 1 hoặc INSERT gặp duplicate key/lỗi thì rollback toàn bộ và trả `False`; bản cũ không được mất trạng thái VALID.
- `insert_knowledge_item` gặp duplicate key thì rollback và trả `False`; TV4 không tự sửa content hoặc tự đổi status. TV2 quyết định duplicate/conflict theo mục 6.
- Khi replace trả `False`, TV2 đọc lại item theo ID và item VALID theo lineage, rồi áp dụng optimistic retry tối đa một lần.

## 9. Persistence Interface (TV4 cung cấp, TV2 gọi)

Tham số/kết quả dùng trực tiếp Pydantic model `KnowledgeItem` trong `src/knowledge/schemas.py` của TV2. DB lưu `DATETIME(6)` theo UTC; khi đọc phải gắn lại `timezone.utc`. Cột DB `ttl` map ngược chính xác về field `TTL`. TV2 cung cấp `KnowledgeItem`, `KnowledgeRepository` Protocol và semantics tests; TV4 cung cấp `MySQLKnowledgeRepository` tại `src/inventory/knowledge_repository.py` cùng bảng trong `scripts/init_db.sql`.

| Hàm | Hành vi | Atomic |
|---|---|---|
| `insert_knowledge_item(item) -> bool` | Thêm item; `False` nếu `knowledge_id` đã tồn tại (không ghi đè) | Có |
| `replace_knowledge_item(old_knowledge_id, new_item) -> bool` | Trong một transaction: chỉ chuyển old khi ID khớp, `lineage_key == new_item.lineage_key` và status là `VALID`; sau đó insert new. Nếu rowcount != 1 hoặc insert lỗi/duplicate key thì rollback toàn bộ và trả `False` | Có |
| `revoke_knowledge_item(knowledge_id, reason) -> bool` | `VALID → REVOKED`; reason chỉ nhận `SUPERSEDED` hoặc `CONFLICT`; `False` nếu không còn `VALID` | Có |
| `expire_overdue_knowledge_items(now: datetime | None = None) -> int` | `VALID → STALE (EXPIRED)` cho mọi item `expires_at <= now`; nếu không truyền now thì dùng UTC hiện tại; trả số item đã chuyển | Có |
| `get_knowledge_item(knowledge_id) -> item \| None` | Đọc theo khóa chính | — |
| `get_valid_item(lineage_key, now) -> item \| None` | Item `VALID` của lineage, `expires_at > now` | — |
| `find_knowledge_items(knowledge_type, subject_id=None, status=None, source_agent=None, valid_at=None, limit: int = 100) -> list[item]` | Lọc theo tham số; `valid_at` = chỉ `VALID` và `expires_at > valid_at`; sắp xếp `timestamp` giảm dần; giới hạn kết quả theo limit | — |
| `max_version(lineage_key) -> int` | Version lớn nhất trong lineage, 0 nếu chưa có | — |

Khi `replace_knowledge_item` trả `False` (có cập nhật đồng thời), TV2 đọc lại C và áp dụng lại mục 6 một lần (optimistic concurrency); không retry vô hạn.

## 10. Integration Tests

TV2 xác định expected semantics; TV4 kiểm thử persistence/concurrency:

1. Lưu Offer hợp lệ → item `VALID`, version 1.
2. Offer không hợp lệ, stale hoặc timestamp tương lai → không lưu.
3. Gửi lại đúng Offer (duplicate) → không có bản ghi mới.
4. Cùng khóa, khác nội dung → `REVOKED (CONFLICT)`, không có item `VALID`.
5. Offer mới hơn → bản cũ `REVOKED (SUPERSEDED)`, bản mới `VALID`, version + 1.
6. Offer cũ đến muộn → không thay đổi.
7. Quá `expires_at` → `STALE (EXPIRED)`; query không trả về.
8. Nhiều `source_agent`/Supplier cho cùng Product → cùng tồn tại, mỗi lineage một `VALID`.
9. Restart service → item còn nguyên.
10. Hai `replace_knowledge_item` đồng thời trên cùng old → chỉ một thành công.
11. Lỗi giữa chừng khi replace → không mất item `VALID` đang có.

## 11. Ownership và thay đổi

Thay đổi field, status hoặc rule ảnh hưởng cả TV2 và TV4 phải được hai Owner thống nhất trước khi merge.
