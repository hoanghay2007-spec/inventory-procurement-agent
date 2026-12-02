
# Reservation Contract

## 1. Mục đích

Tài liệu này định nghĩa contract chung cho chức năng Reservation trong Inventory & Procurement Planning Agent.

Các nội dung được chuẩn hóa:

- Điều kiện tạo Reservation.
- Reservation State Machine.
- Quy tắc chuyển trạng thái.
- Ảnh hưởng của Reservation đến Inventory.
- TTL và cơ chế xử lý Reservation hết hạn.
- Transaction và Idempotency liên quan đến Reservation.
- Phân định trách nhiệm giữa các thành viên.

TV4 là Owner duy nhất chịu trách nhiệm triển khai Reservation State Machine và bảo đảm tính đúng đắn của dữ liệu.

## 2. Điều kiện tạo Reservation

Reservation chỉ được tạo khi thỏa mãn tất cả điều kiện:

1. Người dùng yêu cầu Reservation thông qua `require_reservation = true`.
2. Product đã được xác định hợp lệ.
3. Availability được kiểm tra tại thời điểm thực hiện thao tác.
4. Số lượng khả dụng đủ đáp ứng toàn bộ `quantity` được yêu cầu.

Công thức:

```text
available = on_hand - reserved
```

Điều kiện tạo Reservation:

```text
available >= requested_quantity
```

Nếu đủ hàng:

- Tạo Reservation với trạng thái ban đầu `HELD`.
- Tăng `reserved` tương ứng với quantity được giữ.

Nếu không đủ hàng:

- Không tạo Reservation.
- Không thực hiện Partial Reservation.
- Trả thông tin `available` và `shortage`.
- Có thể trả `INSUFFICIENT_STOCK` nếu operation yêu cầu phải Reservation đủ số lượng.

## 3. Reservation State Machine

Core chỉ sử dụng bốn trạng thái:

- `HELD`
- `FULFILLED`
- `CANCELLED`
- `EXPIRED`

Các transition hợp lệ:

```text
                  fulfill
       HELD --------------------> FULFILLED
         |
         | cancel
         +----------------------> CANCELLED
         |
         | TTL expires
         +----------------------> EXPIRED
```

### 3.1. HELD

Ý nghĩa:

Reservation đã được tạo thành công và số lượng tương ứng được giữ trong Inventory.

Inventory effect:

```text
reserved += quantity
```

Đây là trạng thái ban đầu khi tạo Reservation thành công.

### 3.2. FULFILLED

Ý nghĩa:

Reservation được hoàn tất và hàng được xuất khỏi tồn kho.

Inventory effect:

```text
reserved -= quantity
on_hand -= quantity
```

Chỉ cho phép chuyển từ `HELD` sang `FULFILLED`.

### 3.3. CANCELLED

Ý nghĩa:

Reservation bị hủy và số lượng đã giữ được giải phóng.

Inventory effect:

```text
reserved -= quantity
```

`on_hand` không thay đổi.

Chỉ cho phép chuyển từ `HELD` sang `CANCELLED`.

### 3.4. EXPIRED

Ý nghĩa:

Reservation hết thời hạn giữ hàng và số lượng đã giữ được giải phóng.

Inventory effect:

```text
reserved -= quantity
```

`on_hand` không thay đổi.

Chỉ cho phép chuyển từ `HELD` sang `EXPIRED`.

## 4. Transition Rules

Các transition được phép:

| Trạng thái hiện tại | Thao tác | Trạng thái mới |
|---|---|---|
| `HELD` | Fulfill | `FULFILLED` |
| `HELD` | Cancel | `CANCELLED` |
| `HELD` | TTL expires | `EXPIRED` |

Các transition không được phép:

| Trạng thái hiện tại | Thao tác | Kết quả |
|---|---|---|
| `FULFILLED` | Cancel | Không cho phép |
| `FULFILLED` | Fulfill lần nữa | Không thực hiện side effect lần nữa |
| `CANCELLED` | Fulfill | Không cho phép |
| `CANCELLED` | Cancel lần nữa | Không thực hiện side effect lần nữa |
| `EXPIRED` | Fulfill | Không cho phép |
| `EXPIRED` | Cancel lần nữa | Không thực hiện side effect lần nữa |

Quy tắc bắt buộc:

- Chỉ Reservation ở trạng thái `HELD` mới được chuyển sang trạng thái kết thúc.
- Không được release hoặc fulfill cùng một Reservation nhiều lần.
- Không được thay đổi Inventory nhiều lần do Request trùng hoặc retry.
- Không tự thêm trạng thái mới nếu chưa có sự thống nhất của cả nhóm.

## 5. Reservation TTL

### 5.1. Giá trị TTL

Thời hạn giữ hàng mặc định cho prototype:

```text
reservation_ttl = 15 minutes
```

TTL có thể được cấu hình.

### 5.2. Thời điểm hết hạn

Khi tạo Reservation:

```text
expires_at = created_at + reservation_ttl
```

Các trường thời gian sử dụng định dạng ISO-8601.

Ưu tiên lưu thời gian theo UTC trong Database.

### 5.3. Quy tắc hết hạn

Reservation được xem là hết hạn khi:

```text
expires_at <= now
```

Khi Reservation hết hạn, hệ thống phải chuyển:

```text
HELD -> EXPIRED
```

Đồng thời giải phóng số lượng đã giữ:

```text
reserved -= quantity
```

Việc chuyển trạng thái và cập nhật Inventory phải bảo đảm tính nhất quán.

## 6. Expiration Strategy

Core sử dụng hai cơ chế:

### 6.1. Lazy Expiration

Khi đọc hoặc thực hiện Fulfill Reservation:

1. Kiểm tra trạng thái hiện tại.
2. Kiểm tra `expires_at`.
3. Nếu `expires_at <= now` và Reservation vẫn là `HELD`, chuyển sang `EXPIRED`.
4. Giải phóng số lượng đã giữ.
5. Trả trạng thái mới nhất.

Không được Fulfill một Reservation đã hết hạn chỉ vì trạng thái trong Database chưa được cập nhật kịp thời.

### 6.2. Startup Sweep

Khi Inventory Agent khởi động lại:

1. Tìm các Reservation có trạng thái `HELD`.
2. Kiểm tra các Reservation đã hết hạn.
3. Chuyển các Reservation hết hạn sang `EXPIRED`.
4. Giải phóng số lượng tương ứng trong Inventory.

Mục tiêu là bảo đảm Reservation hết hạn vẫn được xử lý sau khi service restart.

### 6.3. Background Scheduler

Background scheduler có thể được sử dụng nhưng không phải yêu cầu bắt buộc của Core.

Không phụ thuộc hoàn toàn vào scheduler để bảo đảm Reservation hết hạn được xử lý chính xác.

## 7. Reservation Data Contract

Các thông tin nghiệp vụ tối thiểu cần được quản lý:

| Field | Ý nghĩa |
|---|---|
| `reservation_id` | Định danh Reservation |
| `product_id` | Sản phẩm được giữ |
| `quantity` | Số lượng được giữ |
| `status` | Trạng thái hiện tại |
| `created_at` | Thời điểm tạo |
| `expires_at` | Thời điểm hết hạn |
| `updated_at` | Thời điểm cập nhật gần nhất |

Các field trên mô tả dữ liệu nghiệp vụ ở mức contract, không bắt buộc TV4 phải sử dụng đúng tên cột hoặc cấu trúc bảng tương ứng.

TV4 chịu trách nhiệm thiết kế Database schema, kiểu dữ liệu, index, constraint và migration.

## 8. Transaction và Concurrency Requirements

### 8.1. Inventory Invariant

Hệ thống phải duy trì invariant:

```text
0 <= reserved <= on_hand
```

Không được xảy ra Overbooking.

### 8.2. Atomic Reservation

Thao tác tạo Reservation phải bảo đảm các bước sau nằm trong cùng một local Database transaction:

```text
Claim / Check Idempotency Key
            |
            v
Compare Request Hash
            |
            v
Conditional Inventory Update
            |
            v
Insert Reservation (HELD)
            |
            v
Save ProcessedRequest
and Stable Response
            |
            v
          COMMIT
```

Nếu một bước thất bại:

```text
ROLLBACK
```

Không được để xảy ra tình trạng Inventory đã tăng `reserved` nhưng Reservation không được tạo thành công.

### 8.3. Conditional Atomic Update

Có thể sử dụng conditional atomic update để tránh hai Request đồng thời cùng giữ vượt quá lượng hàng khả dụng.

Ví dụ logic:

```sql
UPDATE Inventory
SET reserved = reserved + :quantity
WHERE product_id = :product_id
  AND on_hand - reserved >= :quantity;
```

- Nếu một row được cập nhật: điều kiện giữ hàng đã được đáp ứng.
- Nếu không có row được cập nhật: cần xác định nguyên nhân là Product không tồn tại hay không đủ Availability.

Đây là ví dụ về yêu cầu correctness, không bắt buộc TV4 sử dụng nguyên văn câu SQL này.

### 8.4. Transaction Boundary

Không giữ Database transaction mở trong khi:

- Gọi LLM.
- Gọi Supplier Agent.
- Gọi External Agent.
- Chờ network response.

Các thao tác giao tiếp bên ngoài phải nằm ngoài transaction cập nhật Inventory/Reservation.

## 9. Idempotency

Các thao tác có side effect liên quan đến Reservation:

- `reserve_stock`
- `fulfill_reservation`
- `cancel_reservation`

Quy tắc:

| Trường hợp | Kết quả |
|---|---|
| Same Key + Same Payload | Replay kết quả đã lưu |
| Same Key + Different Payload | `IDEMPOTENCY_CONFLICT` |
| Concurrent Request với cùng Key | Tối đa một business side effect |
| Retry sau khi mất Response | Không thực hiện side effect lần thứ hai |

TV3 chịu trách nhiệm giữ nguyên Idempotency Key khi retry.

TV4 chịu trách nhiệm lưu trữ và kiểm tra Idempotency Key, Request Hash và Stored Response.

Chi tiết xem `idempotency.md`.

## 10. Restart và Persistence

Sau khi Inventory Agent restart:

- Reservation đã tạo phải còn tồn tại.
- ProcessedRequest phải còn tồn tại.
- Reservation `HELD` đã hết hạn phải được xử lý.
- Inventory invariant phải tiếp tục được bảo đảm.

Không được chỉ lưu Reservation hoặc Idempotency state trong RAM nếu cần bảo đảm các yêu cầu persistence trên.

## 11. Reservation Response Example

Ví dụ Response khi tạo Reservation thành công:

```json
{
  "reservation": {
    "reservation_id": "res-001",
    "product": {
      "product_id": "PHY-LAB-01",
      "product_name": "Tài liệu Vật lý nâng cao"
    },
    "quantity": 30,
    "status": "HELD",
    "timestamps": {
      "created_at": "2026-12-02T09:00:00Z",
      "expires_at": "2026-12-02T09:15:00Z",
      "updated_at": "2026-12-02T09:00:00Z",
      "status_changed_at": "2026-12-02T09:00:00Z"
    },
    "inventory_snapshot": {
      "on_hand": 50,
      "reserved": 30,
      "available": 20
    }
  }
}
```

Quy tắc:

- `status` phải phản ánh trạng thái hiện tại của Reservation.
- `expires_at` được tính từ `created_at` và TTL.
- `inventory_snapshot` là thông tin Inventory tại thời điểm tạo Response, không phải cam kết rằng Availability sẽ không thay đổi sau đó.
- Các timestamp phải sử dụng ISO-8601.

Đây là Response schema đề xuất ở mức contract để các module cùng tích hợp; TV4 cần xác nhận trước khi implementation.

## 12. Module Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Hiển thị Reservation status đúng contract |
| TV2 | Sử dụng Reservation information nếu business logic cần |
| TV3 | Truyền Reservation command qua Agent protocol và xử lý retry |
| TV4 | Triển khai State Machine, Database transaction, Inventory update, Idempotency persistence và correctness test |

TV4 là Owner duy nhất của Reservation State Machine implementation.

Không thành viên nào khác tự ý thay đổi state hoặc Inventory effects.

## 13. Pending Owner Confirmation

Các nội dung sau cần TV4 và các Owner liên quan xác nhận:

1. Response schema chi tiết tại mục 11.
2. Tên capability thống nhất giữa `release_reservation` trong Agent Card và `cancel_reservation` trong Idempotency Contract.
3. Chính sách xử lý Request Fulfill đến đúng thời điểm `expires_at`.
4. Cấu trúc Database thực tế và cách lưu các timestamp.
5. Quy tắc trả Error Response khi Reservation đã ở trạng thái kết thúc.

Không tự ý thay đổi Reservation State Machine hoặc Inventory effects trước khi có xác nhận của TV4 và các Owner liên quan.
