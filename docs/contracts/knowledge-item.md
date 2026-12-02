
# Knowledge Item Contract

## 1. Mục đích

Tài liệu xác định ranh giới tích hợp giữa Persistent Knowledge Logic và Database Persistence trong Inventory & Procurement Planning Agent.

Mục tiêu:

- Thống nhất danh sách thông tin tối thiểu của Knowledge Item.
- Phân biệt Knowledge Semantics và Database Persistence.
- Xác định trách nhiệm giữa TV2 và TV4.
- Làm cơ sở để TV2 và TV4 thống nhất Schema trước khi triển khai.

**Trạng thái: PENDING TV2 + TV4 CONFIRMATION**

Tài liệu này chưa phải JSON Schema hoàn chỉnh để implementation.

## 2. Ownership

### 2.1. TV2 – Knowledge Logic Owner

TV2 chịu trách nhiệm định nghĩa:

- Knowledge Item fields.
- Content semantics.
- Source Agent.
- Provenance.
- Version.
- Timestamp.
- TTL.
- Confidence.
- Status.
- Validation rules.
- Freshness semantics.
- Update và Query semantics.
- Refresh và Expiration semantics.

Luồng xử lý do TV2 định nghĩa:

`receive → validate → update → query → refresh → expire`

### 2.2. TV4 – Database Persistence Owner

TV4 chịu trách nhiệm:

- Database Table.
- Database Data Type.
- Index.
- Constraint.
- Migration.
- Persistence.
- Transaction khi cập nhật dữ liệu.

TV4 không tự thay đổi Knowledge Semantics do TV2 định nghĩa.

### 2.3. Ranh giới tích hợp

```text
External Knowledge Input
          |
          v
       TV2 Logic
          |
          | Validate
          | Update
          | Query
          | Refresh
          | Expire
          |
          v
    Knowledge Contract
          |
          v
       TV4 Storage
          |
          v
    Persistent Database
```

TV2 quyết định ý nghĩa và cách sử dụng Knowledge.

TV4 quyết định cách lưu trữ và bảo đảm tính nhất quán của dữ liệu.

## 3. Knowledge Item Fields

Theo phân công, Knowledge Item có các field sau:

| Field | Trách nhiệm định nghĩa | Ý nghĩa |
|---|---|---|
| `content` | TV2 | Nội dung Knowledge |
| `source_agent` | TV2 | Agent cung cấp Knowledge |
| `provenance` | TV2 | Nguồn gốc và thông tin truy xuất nguồn |
| `version` | TV2 | Phiên bản Knowledge |
| `timestamp` | TV2 | Thời điểm gắn với Knowledge |
| `TTL` | TV2 | Time To Live |
| `confidence` | TV2 | Mức độ tin cậy |
| `status` | TV2 | Trạng thái Knowledge |

Lưu ý:

- Danh sách trên là field được nêu trong tài liệu phân công.
- Chưa tự bổ sung `knowledge_id`, `created_at`, `updated_at` hoặc field khác.
- Chưa chốt kiểu dữ liệu, required/optional, nullable và default value.
- TV2 phải xác nhận semantics của từng field trước khi TV4 thiết kế Database Schema.

## 4. Knowledge Lifecycle

TV2 định nghĩa các bước xử lý Knowledge:

### 4.1. Receive

Tiếp nhận Knowledge từ nguồn phù hợp.

### 4.2. Validate

Kiểm tra Knowledge theo các quy tắc do TV2 xác định.

Các quy tắc cần TV2 chốt:
- Field bắt buộc.
- Kiểu dữ liệu.
- Provenance validation.
- Timestamp validation.
- Confidence validation.
- Version validation.

### 4.3. Update

Cập nhật Knowledge đã tồn tại hoặc tiếp nhận Knowledge mới.

TV2 cần xác định:
- Điều kiện tạo Knowledge mới.
- Điều kiện cập nhật Knowledge cũ.
- Cách xử lý Version.
- Cách xử lý dữ liệu xung đột.

### 4.4. Query

Truy vấn Knowledge phục vụ các chức năng nghiệp vụ trong phạm vi đồ án.

TV2 xác định:
- Query semantics.
- Điều kiện Knowledge hợp lệ.
- Cách xử lý Knowledge hết hạn hoặc không còn Fresh.

### 4.5. Refresh

Cập nhật hoặc làm mới Knowledge theo quy tắc TV2 xác định.

Không tự giả định Refresh luôn tạo Version mới.

### 4.6. Expire

Xác định Knowledge không còn hợp lệ theo TTL/Freshness semantics.

TV2 quyết định Knowledge được xem là expired khi nào và cách xử lý sau expiration.

TV4 thực hiện persistence tương ứng theo contract đã thống nhất.

## 5. Timestamp, TTL và Freshness

Đây là phần cần TV2 định nghĩa rõ trước khi tích hợp.

| Nội dung | Owner | Trạng thái |
|---|---|---|
| Timestamp biểu diễn thời điểm nào | TV2 | PENDING |
| Timestamp format | TV2 | PENDING |
| Timezone | TV2 | PENDING |
| TTL unit | TV2 | PENDING |
| TTL bắt đầu tính từ thời điểm nào | TV2 | PENDING |
| Điều kiện Knowledge expired | TV2 | PENDING |
| Cách lưu Timestamp trong Database | TV4 | PENDING |
| Index phục vụ truy vấn Freshness | TV4 | PENDING |

Không tự mặc định TTL là seconds hoặc Timestamp luôn là thời điểm nhận dữ liệu nếu TV2 chưa xác nhận.

## 6. Version và Conflict Handling

TV2 định nghĩa semantics của Version và cách xử lý Knowledge được cập nhật từ nhiều nguồn.

Các trường hợp cần xác định:

- Knowledge mới hơn thay thế Knowledge cũ.
- Knowledge có cùng Version.
- Knowledge có Version thấp hơn dữ liệu đã lưu.
- Hai nguồn cung cấp Knowledge không thống nhất.
- Knowledge đã hết hạn được cập nhật lại.

TV4 chịu trách nhiệm bảo đảm thao tác lưu trữ tuân theo quy tắc đã chốt.

Không tự áp dụng Last-Write-Wins hoặc Distributed Conflict Resolution nếu chưa được thống nhất.

## 7. Persistence Boundary

TV4 sở hữu toàn bộ Database Persistence của Knowledge.

TV2 không được tự ý:

- Thay đổi Database Schema.
- Thêm hoặc xóa Database Constraint.
- Tạo Migration ngoài quy trình thống nhất.
- Truy cập trực tiếp Database của module khác.

TV4 không được tự ý:

- Thay đổi ý nghĩa của Knowledge fields.
- Thay đổi Confidence semantics.
- Thay đổi TTL/Freshness rules.
- Thay đổi Version semantics.
- Tự quyết định Knowledge nào được coi là hợp lệ.

Thay đổi ảnh hưởng cả hai module cần được TV2 và TV4 thống nhất trước khi merge.

## 8. Required Integration Tests

Các trường hợp cần TV2 và TV4 thống nhất để kiểm thử:

1. Receive Knowledge hợp lệ.
2. Reject Knowledge không hợp lệ.
3. Update Knowledge.
4. Query Knowledge đã lưu.
5. Refresh Knowledge.
6. Knowledge hết TTL.
7. Query Knowledge đã expired.
8. Knowledge có Version mới.
9. Knowledge có Version cũ.
10. Knowledge từ nhiều Source Agent.
11. Database Persistence sau khi Service restart.
12. Không làm mất Knowledge khi Update thất bại.

Test cụ thể và expected result phải được TV2 xác định về mặt semantics, TV4 xác định về mặt persistence.

## 9. Pending Owner Confirmation

### TV2 cần xác nhận

1. JSON Schema hoàn chỉnh của Knowledge Item.
2. Kiểu dữ liệu và required/optional của từng field.
3. `content` hỗ trợ loại dữ liệu nào.
4. Cấu trúc `provenance`.
5. Quy tắc `version`.
6. Ý nghĩa chính xác của `timestamp`.
7. TTL unit và expiration semantics.
8. Confidence range và cách diễn giải.
9. Danh sách `status` hợp lệ.
10. Quy tắc Receive, Validate, Update, Query, Refresh và Expire.
11. Cách xử lý Knowledge conflict.

### TV4 cần xác nhận

1. Database Schema.
2. Mapping Knowledge fields sang Database columns.
3. Data Types.
4. Primary Key.
5. Index.
6. Unique Constraint nếu cần.
7. Transaction boundary.
8. Migration strategy.
9. Persistence behavior khi Update thất bại.

### Cả hai Owner cần thống nhất

- Contract giữa Knowledge Logic và Persistence.
- Quy tắc xử lý dữ liệu trùng.
- Quy tắc Update đồng thời.
- Expected result của các Integration Tests.

Không tự điền các nội dung đang Pending bằng giả định của TV3.
