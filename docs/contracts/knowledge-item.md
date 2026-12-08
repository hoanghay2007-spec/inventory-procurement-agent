# KNOWLEDGE ITEM CONTRACT

## 1. Mục đích

Tài liệu xác định ranh giới tích hợp giữa Persistent Knowledge Logic của TV2 và Database Persistence của TV4 trong Inventory & Procurement Planning Agent.

Mục tiêu:
- Thống nhất thông tin tối thiểu của Knowledge Item.
- Phân biệt Knowledge Semantics và Database Persistence.
- Xác định trách nhiệm TV2/TV4.
- Làm cơ sở để hai Owner thống nhất schema trước khi implementation.

**Trạng thái: PENDING TV2 + TV4 CONFIRMATION**

Tài liệu này chưa phải JSON Schema hoàn chỉnh để implementation.

## 2. Ownership

### 2.1. TV2 – Knowledge Logic Owner

TV2 định nghĩa:
- Knowledge Item fields và Content semantics.
- Source Agent và Provenance.
- Version và Timestamp.
- TTL, Confidence và Status.
- Validation và Freshness semantics.
- Update, Query, Refresh và Expiration semantics.

Vòng đời do TV2 định nghĩa:

```text
receive → validate → update → query → refresh → expire
```

### 2.2. TV4 – Database Persistence Owner

TV4 chịu trách nhiệm:
- Database Table và Data Types.
- Index, Constraint và Migration.
- Persistence.
- Transaction khi cập nhật dữ liệu.

TV4 không tự thay đổi Knowledge Semantics do TV2 định nghĩa. TV2 không tự ý thay đổi Database Schema hoặc truy cập trực tiếp Database của module khác.

## 3. Knowledge Item Fields

Theo phân công nhóm, các field semantics tối thiểu do TV2 định nghĩa:

| Field | Owner | Ý nghĩa |
|---|---|---|
| `content` | TV2 | Nội dung Knowledge |
| `source_agent` | TV2 | Agent cung cấp Knowledge |
| `provenance` | TV2 | Nguồn gốc và thông tin truy xuất nguồn |
| `version` | TV2 | Phiên bản Knowledge |
| `timestamp` | TV2 | Thời điểm gắn với Knowledge |
| `TTL` | TV2 | Time To Live |
| `confidence` | TV2 | Mức độ tin cậy |
| `status` | TV2 | Trạng thái Knowledge |

Ví dụ dưới đây chỉ minh họa các field được phân công; chưa chốt kiểu dữ liệu, required/optional, nullable hoặc default:

```json
{
  "content": {},
  "source_agent": "supplier-agent-A",
  "provenance": {},
  "version": "v1",
  "timestamp": "2026-12-01T09:00:00Z",
  "TTL": 86400,
  "confidence": null,
  "status": "PENDING"
}
```

Không tự bổ sung `knowledge_id`, `subject_id`, `expires_at`, `created_at` hoặc `updated_at` thành field bắt buộc khi TV2/TV4 chưa thống nhất. Ví dụ status `PENDING` không phải enum đã chốt; danh sách status hợp lệ vẫn cần TV2 xác nhận.

## 4. Knowledge Lifecycle

### 4.1. Receive

Tiếp nhận Knowledge từ nguồn phù hợp, ví dụ Supplier Offer đã được kiểm tra ở integration boundary.

### 4.2. Validate

TV2 xác định:
- Field bắt buộc và kiểu dữ liệu.
- Provenance validation.
- Timestamp/TTL validation.
- Confidence validation.
- Version validation.

### 4.3. Update

TV2 xác định:
- Điều kiện tạo Knowledge mới.
- Điều kiện cập nhật Knowledge cũ.
- Version semantics.
- Cách xử lý dữ liệu trùng và xung đột.

Không mặc định Last-Write-Wins hoặc tự quy định conflict key nếu chưa có thống nhất.

### 4.4. Query

TV2 định nghĩa Query semantics, điều kiện Knowledge hợp lệ và cách xử lý Knowledge hết hạn/stale.

### 4.5. Refresh

TV2 định nghĩa khi nào cần refresh và nguồn nào được truy vấn lại. Refresh không mặc định luôn tạo Version mới.

### 4.6. Expire

TV2 định nghĩa thời điểm Knowledge hết hiệu lực theo TTL/Freshness semantics. TV4 thực hiện persistence tương ứng theo contract đã thống nhất.

## 5. Timestamp, TTL và Freshness

Các nội dung sau cần TV2 xác nhận trước khi tích hợp:

| Nội dung | Owner | Trạng thái |
|---|---|---|
| Timestamp biểu diễn thời điểm nào | TV2 | PENDING |
| Timestamp format/timezone | TV2 | PENDING |
| TTL unit | TV2 | PENDING |
| TTL bắt đầu tính từ thời điểm nào | TV2 | PENDING |
| Điều kiện Knowledge expired | TV2 | PENDING |
| Cách lưu Timestamp/TTL trong Database | TV4 | PENDING |
| Index phục vụ truy vấn Freshness | TV4 | PENDING |

Không tự mặc định TTL là seconds hoặc Timestamp luôn là thời điểm nhận dữ liệu khi TV2 chưa xác nhận.

## 6. Version và Conflict Handling

TV2 định nghĩa semantics của Version và cách xử lý Knowledge cập nhật từ một hoặc nhiều nguồn. Các trường hợp cần xác định:
- Knowledge mới hơn so với dữ liệu đang lưu.
- Knowledge có cùng Version.
- Knowledge có Version cũ hơn.
- Hai nguồn cung cấp Knowledge không thống nhất.
- Knowledge hết hạn được cập nhật lại.
- Duplicate delivery hoặc retry của cùng một input.

TV4 bảo đảm thao tác persistence tuân theo quy tắc đã chốt, bao gồm transaction và concurrency ở tầng database. Không coi transport retry của TV3 là thay thế cho deduplication/persistence correctness của TV4.

## 7. Persistence Boundary

TV4 sở hữu Database Persistence của Knowledge.

TV2 không tự ý:
- Thay đổi Database Schema.
- Thêm/xóa Database Constraint.
- Tạo Migration ngoài quy trình thống nhất.
- Truy cập trực tiếp Database của module khác.

TV4 không tự ý:
- Thay đổi ý nghĩa Knowledge fields.
- Thay đổi Confidence semantics.
- Thay đổi TTL/Freshness rules.
- Thay đổi Version semantics.
- Tự quyết định Knowledge nào được coi là hợp lệ.

Thay đổi ảnh hưởng cả hai module cần được TV2 và TV4 thống nhất trước khi merge.

## 8. Required Integration Tests

Các trường hợp cần TV2 và TV4 thống nhất expected result:
1. Receive Knowledge hợp lệ.
2. Reject Knowledge không hợp lệ.
3. Update Knowledge.
4. Query Knowledge đã lưu.
5. Refresh Knowledge.
6. Knowledge hết TTL.
7. Query Knowledge đã expired.
8. Knowledge có Version mới/cũ.
9. Knowledge từ nhiều Source Agent.
10. Database Persistence sau khi Service restart.
11. Update thất bại không làm mất Knowledge hợp lệ đang có.
12. Duplicate input không gây cập nhật ngoài ý muốn.

TV2 xác định expected semantics; TV4 xác định persistence/concurrency tests.

## 9. Pending Owner Confirmation

### TV2 cần xác nhận
1. JSON Schema hoàn chỉnh.
2. Kiểu dữ liệu và required/optional của từng field.
3. Content và Provenance structure.
4. Version semantics.
5. Timestamp meaning/format/timezone.
6. TTL unit và expiration semantics.
7. Confidence range/meaning.
8. Danh sách Status hợp lệ.
9. Receive, Validate, Update, Query, Refresh và Expire rules.
10. Duplicate và conflict handling.

### TV4 cần xác nhận
1. Database Schema và mapping fields.
2. Data Types, Primary Key và Index.
3. Unique Constraint nếu cần.
4. Transaction boundary và concurrency behavior.
5. Migration strategy.
6. Persistence behavior khi Update thất bại.

### Hai Owner cần thống nhất
- Contract giữa Knowledge Logic và Persistence.
- Quy tắc xử lý dữ liệu trùng.
- Quy tắc Update đồng thời.
- Expected result của Integration Tests.

Không tự điền các nội dung Pending bằng giả định của TV3 hoặc biến ví dụ minh họa thành schema implementation bắt buộc.
