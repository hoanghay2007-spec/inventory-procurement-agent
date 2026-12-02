# RESERVATION CONTRACT

## 1. Mục đích

Tài liệu quy định nghiệp vụ và trạng thái của Reservation trong Inventory & Procurement Planning Agent.

Contract xác định:

- Điều kiện tạo Reservation.
- Reservation State Machine.
- Inventory Effects.
- TTL và Expiration.
- Transition Rules.
- Transaction và Concurrency Requirements.
- Idempotency và Retry.
- Ownership giữa các thành viên.

TV4 là Owner duy nhất của Reservation State Machine implementation sau khi cả nhóm thống nhất contract.

## 2. Reservation Rules

### 2.1. Điều kiện tạo Reservation

Reservation chỉ được tạo khi:

- Request có `require_reservation = true`.
- Product đã được resolve hợp lệ.
- Availability được kiểm tra.
- Có đủ toàn bộ số lượng yêu cầu.

Nếu không đủ hàng:

- Không tạo Reservation.
- Không hỗ trợ Partial Reservation.
- Không tự giữ một phần số lượng khả dụng.

Ví dụ:

```text
requested_quantity = 30
available = 18
shortage = 12
```

Kết quả:

```json
{
  "available": 18,
  "shortage": 12,
  "reservation": null
}
```

### 2.2. Availability

Các giá trị:

```text
available = on_hand - reserved
```

Invariant:

```text
0 <= reserved <= on_hand
available >= 0
```

Check Availability chỉ đọc dữ liệu, không tạo Reservation và không làm thay đổi Inventory.

### 2.3. Substitution và Procurement

- Product Substitution chỉ đề xuất sản phẩm thay thế.
- Người dùng phải xác nhận sản phẩm thay thế.
- Procurement Plan không có nghĩa hàng đã được nhập kho.
- Không tự động tạo Reservation sau Substitution hoặc Procurement.
- Nếu người dùng muốn Reservation sau đó, phải gửi request riêng.
- TV4 phải kiểm tra lại Availability trước khi tạo Reservation.

## 3. Reservation State Machine

### 3.1. Các State

Chỉ sử dụng bốn trạng thái:

| State | Ý nghĩa |
|---|---|
| `HELD` | Reservation đã được tạo, hàng được giữ |
| `FULFILLED` | Reservation hoàn tất, hàng đã rời Inventory |
| `CANCELLED` | Reservation bị hủy, hàng được giải phóng |
| `EXPIRED` | Reservation hết TTL, hàng được giải phóng |

### 3.2. State Transitions

```text
                 fulfill
          ┌──────────────────┐
          │                  ▼
        HELD ───────────> FULFILLED
          │
          ├── cancel ───> CANCELLED
          │
          └── TTL ──────> EXPIRED
```

Chỉ cho phép:

```text
HELD -> FULFILLED
HELD -> CANCELLED
HELD -> EXPIRED
```

Không cho phép:

```text
FULFILLED -> CANCELLED
EXPIRED -> FULFILLED
CANCELLED -> FULFILLED
```

Không tự thêm state mới.

## 4. Inventory Effects

### 4.1. HELD

Khi tạo Reservation thành công:

```text
reserved += quantity
```

`on_hand` không thay đổi.

### 4.2. FULFILLED

Khi Reservation được fulfill:

```text
reserved -= quantity
on_hand -= quantity
```

Hàng được giữ trước đó chính thức rời khỏi Inventory.

### 4.3. CANCELLED

Khi Reservation được cancel:

```text
reserved -= quantity
```

`on_hand` không thay đổi.

### 4.4. EXPIRED

Khi Reservation hết TTL:

```text
reserved -= quantity
```

`on_hand` không thay đổi.

### 4.5. Invariant

Sau mọi operation:

```text
0 <= reserved <= on_hand
available = on_hand - reserved
```

Không được:

- Release cùng Reservation hai lần.
- Fulfill cùng Reservation hai lần.
- Trừ `on_hand` hai lần.
- Giải phóng hàng của Reservation đã ở trạng thái terminal.

## 5. Reservation Data

Reservation Response mẫu:

```json
{
  "reservation_id": "res-001",
  "product": {
    "product_id": "PEN-BLUE-01",
    "product_name": "Bút bi xanh loại A"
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
```

Các field:

| Field | Ý nghĩa |
|---|---|
| `reservation_id` | Định danh Reservation |
| `product` | Thông tin Product |
| `quantity` | Số lượng được giữ |
| `status` | Reservation State |
| `created_at` | Thời điểm tạo |
| `expires_at` | Thời điểm hết hạn |
| `updated_at` | Thời điểm cập nhật gần nhất |
| `status_changed_at` | Thời điểm State thay đổi gần nhất |
| `inventory_snapshot` | Snapshot Inventory tại thời điểm trả response |

`inventory_snapshot` chỉ là snapshot tại thời điểm trả response, không phải cam kết Inventory sẽ giữ nguyên sau đó.

## 6. TTL

### 6.1. TTL Configuration

Prototype đề xuất:

```text
reservation_ttl = 15 minutes
```

TTL có thể cấu hình.

Khi tạo Reservation:

```text
expires_at = created_at + reservation_ttl
```

### 6.2. Timestamp

- Sử dụng ISO-8601.
- Ưu tiên lưu thời gian UTC trong Database.
- Khi so sánh thời gian, sử dụng cùng chuẩn timezone.
- `expires_at` được xác định khi tạo Reservation.

Không tự gia hạn TTL nếu chưa có operation được thống nhất.

## 7. Expiration Strategy

Core sử dụng hai cơ chế.

### 7.1. Lazy Expiration

Khi đọc hoặc fulfill Reservation:

```text
expires_at <= now
```

Nếu Reservation vẫn là `HELD`:

1. Chuyển state sang `EXPIRED`.
2. Giảm `reserved` tương ứng.
3. Cập nhật timestamp.
4. Commit cùng một transaction.
5. Trả kết quả theo Reservation state hiện tại.

Không được fulfill Reservation đã hết hạn.

### 7.2. Startup Sweep

Khi service restart:

1. Tìm Reservation đang `HELD`.
2. Kiểm tra `expires_at <= now`.
3. Chuyển Reservation hết hạn sang `EXPIRED`.
4. Giải phóng `reserved`.
5. Lưu thay đổi trong Database.

Reservation và Inventory phải được cập nhật atomic.

Background scheduler là optional, không bắt buộc cho prototype.

## 8. Transaction và Concurrency

### 8.1. Create Reservation

Việc tạo Reservation phải nằm trong một local Database Transaction:

```text
BEGIN TRANSACTION

1. Claim/check Idempotency-Key
2. Check request_hash
3. Conditional UPDATE Inventory
4. INSERT Reservation = HELD
5. Save ProcessedRequest + stored_response

COMMIT
```

Nếu có lỗi:

```text
ROLLBACK
```

### 8.2. Conditional Atomic Update

Ví dụ:

```sql
UPDATE Inventory
SET reserved = reserved + :quantity
WHERE product_id = :product_id
  AND on_hand - reserved >= :quantity;
```

Kiểm tra số dòng bị ảnh hưởng:

- `1`: cập nhật thành công.
- `0`: không thỏa điều kiện; cần phân biệt Product không tồn tại và không đủ hàng.

### 8.3. State Transition Atomicity

FULFILL, CANCEL và EXPIRE phải thực hiện trong transaction.

Điều kiện transition:

```text
current_status = HELD
```

Cập nhật Reservation và Inventory phải atomic.

Nếu nhiều operation cùng tranh một Reservation:

- Chỉ một transition được phép thắng.
- Các transition còn lại không được thực hiện Inventory Effects lần nữa.

Không sử dụng Distributed Lock vì ngoài phạm vi core.

## 9. Idempotency

Các operation:

- `reserve_stock`
- `fulfill_reservation`
- `cancel_reservation`

Phải tuân thủ Idempotency Contract.

| Trường hợp | Kết quả |
|---|---|
| New key | Thực hiện operation |
| Same key + same payload | Replay stored response |
| Same key + different payload | `IDEMPOTENCY_CONFLICT` |
| Concurrent same key | Tối đa một side effect |

Đối với retry:

- Giữ nguyên `Idempotency-Key`.
- Không thực hiện lại Inventory Effects.
- Không tạo Reservation thứ hai.
- Không fulfill hoặc release hai lần.

TV4 chịu persistence và business deduplication.

TV3 chịu communication retry và truyền key.

## 10. Error Handling

| Tình huống | Kết quả |
|---|---|
| Product không tồn tại | `PRODUCT_NOT_FOUND` |
| Không đủ hàng khi cần Reservation toàn bộ | `INSUFFICIENT_STOCK` |
| Reservation không tồn tại | `RESERVATION_NOT_FOUND` |
| State không cho phép operation | `INVALID_RESERVATION_STATE` |
| Reservation đã hết hạn | `RESERVATION_EXPIRED` |
| Same key, different payload | `IDEMPOTENCY_CONFLICT` |

Không Partial Reservation.

Không tự chuyển Reservation đã `EXPIRED` trở lại `HELD`.

## 11. Ownership

| Thành phần | Owner |
|---|---|
| Reservation State Machine | TV4 |
| Reservation Database | TV4 |
| Inventory Effects | TV4 |
| TTL và Expiration | TV4 |
| Startup Sweep | TV4 |
| Transaction | TV4 |
| Concurrency Correctness | TV4 |
| Idempotency Persistence | TV4 |
| Reservation API/Protocol | TV3 |
| Communication Retry | TV3 |
| Reservation UI | TV1 |
| Business Request Semantics | TV2 phối hợp TV4 |

TV3 không tự cập nhật Inventory Database.

TV1 không tự quyết định Reservation State Transition.

TV2 không tự tạo Reservation ngoài contract.

## 12. Required Tests

| Test Case | Expected Result |
|---|---|
| Create Reservation đủ hàng | HELD, reserved tăng đúng |
| Create Reservation thiếu hàng | Không tạo Reservation |
| Partial Reservation request | Không hỗ trợ |
| Fulfill HELD | FULFILLED, reserved giảm, on_hand giảm |
| Cancel HELD | CANCELLED, reserved giảm |
| Expire HELD | EXPIRED, reserved giảm |
| Fulfill CANCELLED | Không cho phép |
| Fulfill EXPIRED | Không cho phép |
| Cancel FULFILLED | Không cho phép |
| Lazy expiration | Hết TTL thì chuyển EXPIRED |
| Startup sweep | Xử lý HELD đã hết hạn |
| Concurrent reservation | Không overbooking |
| Concurrent FULFILL/CANCEL/EXPIRE | Chỉ một transition thắng |
| Retry FULFILL | Không trừ on_hand hai lần |
| Retry CANCEL | Không release reserved hai lần |
| Restart persistence | Reservation vẫn tồn tại |

TV4 chịu trách nhiệm chính cho các test này.

TV1 hỗ trợ tạo tải qua Agent API.

## 13. Pending Owner Confirmation

1. TTL 15 phút có được cả nhóm xác nhận là giá trị mặc định cuối cùng không.
2. Tên và kiểu dữ liệu chính xác của các timestamp trong Database.
3. Response khi Reservation vừa được phát hiện hết hạn trong Lazy Expiration.
4. Cách xử lý hai transaction đồng thời thực hiện FULFILL và CANCEL.
5. Cách xử lý Reservation hết hạn trong khoảng thời gian service đang shutdown.

Không tự thêm Reservation State hoặc thay đổi Inventory Effects khi chưa có sự đồng ý của các Owner.