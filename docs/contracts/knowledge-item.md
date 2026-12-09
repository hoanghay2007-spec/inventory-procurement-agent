# KNOWLEDGE ITEM CONTRACT

## 1. Mục đích

Tài liệu xác định Knowledge Item mà Inventory Agent học được từ Agent khác (core: Supplier Offer), ranh giới giữa Knowledge Logic của TV2 và Database Persistence của TV4, và interface persistence TV2 gọi.

"Học" là cập nhật persistent memory có provenance, version và freshness; không fine-tune model.

**Trạng thái:** DRAFT do TV2 đề xuất ngày 09/12/2026, chờ TV4 xác nhận phần persistence (mục 8, 9) trong PR. Quy tắc Supplier Offer (khóa nhận diện, duplicate, conflict, timestamp mới nhất) theo `supplier-offer.md` đã được TV2–TV3 xác nhận ngày 08/12/2026.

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
  "lineage_key": "supplier_offer|PHY-LAB-01|supplier-agent-A|supplier-A",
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
| `knowledge_id` | String (64 ký tự hex) | Có | `sha256` của `knowledge_type|subject_id|source_agent|supplier_id|timestamp(UTC ISO)`. Cùng Offer gửi lại → cùng `knowledge_id` (idempotent) |
| `knowledge_type` | Enum | Có | Core: `supplier_offer` |
| `subject_id` | String | Có | Với `supplier_offer`: `product_id` |
| `lineage_key` | String | Có | `knowledge_type|subject_id|source_agent|supplier_id`; nhóm các phiên bản của cùng một nguồn tri thức |
| `source_agent` | String | Có | Agent cung cấp tri thức (provenance) |
| `provenance` | Object | Có | `supplier_id` (String, bắt buộc), `capability` (String, bắt buộc), `trace_id` (String/null), `received_at` (Datetime UTC, bắt buộc) |
| `content` | Object | Có | Với `supplier_offer`: đúng 8 field Supplier Offer, đã validate |
| `content_hash` | String (64 hex) | Có | `sha256` của `content` dạng JSON chuẩn hóa (sort keys, không khoảng trắng); phân biệt duplicate và conflict |
| `version` | Integer ≥ 1 | Có | Tăng dần trong cùng `lineage_key` (mục 6). Không phải version của Supplier Offer |
| `timestamp` | Datetime UTC | Có | Thời điểm nguồn phát hành/cập nhật tri thức (= `content.timestamp`) |
| `TTL` | Integer > 0 | Có | Giây (= `content.TTL`) |
| `expires_at` | Datetime UTC | Có | `timestamp + TTL`; lưu sẵn để truy vấn/index |
| `confidence` | Number 0..1 / null | Không | `null` khi chưa có cơ sở đánh giá; core không dùng để xếp hạng |
| `status` | Enum | Có | `VALID`, `STALE`, `REVOKED` (mục 4) |
| `status_reason` | Enum / null | Không | `null` khi `VALID`; `EXPIRED`, `SUPERSEDED` hoặc `CONFLICT` |

`created_at`, `updated_at` là cột kỹ thuật do TV4 quản lý, không thuộc semantics.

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

## 8. Persistence (đề xuất cho TV4 xác nhận)

Gợi ý bảng `knowledge_items` (TV4 chọn kiểu cột theo DBMS):

| Cột | Gợi ý |
|---|---|
| `knowledge_id` | VARCHAR(64), Primary Key |
| `knowledge_type`, `subject_id`, `source_agent` | VARCHAR, NOT NULL |
| `lineage_key` | VARCHAR(255), NOT NULL |
| `provenance`, `content` | JSON/TEXT, NOT NULL |
| `content_hash` | CHAR(64), NOT NULL |
| `version` | INTEGER, NOT NULL |
| `timestamp`, `expires_at` | DATETIME UTC, NOT NULL |
| `ttl` (map field `TTL`) | INTEGER, NOT NULL |
| `confidence` | REAL, NULL |
| `status` | VARCHAR, NOT NULL, CHECK IN (`VALID`, `STALE`, `REVOKED`) |
| `status_reason` | VARCHAR, NULL |
| `created_at`, `updated_at` | DATETIME, do TV4 quản lý |

Index gợi ý: `(knowledge_type, subject_id, status)`, `(lineage_key, status)`, `(status, expires_at)`.

Bảo đảm "tối đa một `VALID` mỗi `lineage_key`": TV4 chọn cách phù hợp DBMS (partial unique index nếu DBMS hỗ trợ, hoặc khóa/điều kiện trong transaction).

## 9. Persistence Interface (TV4 cung cấp, TV2 gọi)

Tham số/kết quả là `KnowledgeItem` (Pydantic model trong `src/knowledge/schemas.py` của TV2) hoặc dict cùng field.

| Hàm | Hành vi | Atomic |
|---|---|---|
| `insert_knowledge_item(item) -> bool` | Thêm item; `False` nếu `knowledge_id` đã tồn tại (không ghi đè) | Có |
| `replace_knowledge_item(old_knowledge_id, new_item) -> bool` | Trong một transaction: chuyển old `VALID → REVOKED (SUPERSEDED)` **chỉ khi old còn `VALID`**, rồi thêm `new_item`. `False` và không thay đổi gì nếu old không còn `VALID` | Có |
| `revoke_knowledge_item(knowledge_id, reason) -> bool` | `VALID → REVOKED` với `reason`; `False` nếu không còn `VALID` | Có |
| `expire_overdue_knowledge_items(now) -> int` | `VALID → STALE (EXPIRED)` cho mọi item `expires_at <= now`; trả số item đã chuyển | Có |
| `get_knowledge_item(knowledge_id) -> item \| None` | Đọc theo khóa chính | — |
| `get_valid_item(lineage_key, now) -> item \| None` | Item `VALID` của lineage, `expires_at > now` | — |
| `find_knowledge_items(knowledge_type, subject_id=None, status=None, source_agent=None, valid_at=None) -> list[item]` | Lọc theo tham số; `valid_at` = chỉ `VALID` và `expires_at > valid_at`; sắp xếp `timestamp` giảm dần | — |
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
