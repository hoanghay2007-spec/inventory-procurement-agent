
# Idempotency Contract

## 1. Mục đích

Tài liệu quy định cơ chế Idempotency cho các thao tác có side effect trong Inventory & Procurement Planning Agent.

Mục tiêu:

- Ngăn một business operation bị thực hiện nhiều lần do retry.
- Xử lý tình huống Request đã được xử lý nhưng Response bị mất.
- Bảo đảm các Request trùng lặp không tạo thêm side effect.
- Bảo đảm tính nhất quán giữa Inventory, Reservation và kết quả trả về.

TV4 chịu trách nhiệm Idempotency Persistence và bảo vệ side effect ở tầng Database.

TV3 chịu trách nhiệm giữ nguyên Idempotency Key khi thực hiện retry qua Agent Protocol.

## 2. Scope

### 2.1. Các operation bắt buộc Idempotency

| Operation | Ý nghĩa |
|---|---|
| `reserve_stock` | Tạo Reservation và giữ hàng |
| `fulfill_reservation` | Hoàn tất Reservation |
| `cancel_reservation` | Hủy Reservation và giải phóng hàng |

### 2.2. Read-only operation

Các operation chỉ đọc không bắt buộc sử dụng Idempotency Key:

- `search_product`
- `check_availability`

Read-only operation không được tự tạo hoặc thay đổi Reservation.

## 3. Idempotency Key

### 3.1. Tên Header

Sử dụng HTTP Header:

```http
Idempotency-Key: <unique-operation-key>
```

Tên Header được thống nhất để Client và Inventory Agent sử dụng cùng một cách truyền.

### 3.2. Quy tắc tạo Key

- Mỗi business operation mới phải có một Idempotency Key mới.
- Khi retry cùng một business operation, phải giữ nguyên Key.
- Không sử dụng một Key cho hai operation độc lập.
- Không thay đổi Key chỉ vì Request bị timeout hoặc mất Response.

Ví dụ:

```text
Operation 1:
Idempotency-Key = idem-001

Retry Operation 1:
Idempotency-Key = idem-001

Operation 2:
Idempotency-Key = idem-002
```

## 4. Idempotency Semantics

### 4.1. Key mới

Khi nhận một Key chưa tồn tại:

- Kiểm tra Request.
- Thực hiện operation.
- Lưu kết quả xử lý.
- Trả Response.

### 4.2. Same Key + Same Payload

Nếu Key đã tồn tại và Payload tương ứng giống Request ban đầu:

- Không thực hiện lại business side effect.
- Trả lại Stored Response của operation trước đó.

```text
Same Key + Same Payload
          |
          v
    Find ProcessedRequest
          |
          v
    Replay Stored Response
```

### 4.3. Same Key + Different Payload

Nếu Key đã tồn tại nhưng Payload khác Request ban đầu:

```text
Same Key + Different Payload
             |
             v
      IDEMPOTENCY_CONFLICT
```

Không thực hiện operation mới.

### 4.4. Concurrent Same Key

Nếu nhiều Request đồng thời sử dụng cùng một Key:

- Tối đa một Request được phép thực hiện business side effect.
- Các Request còn lại không được thực hiện side effect lần nữa.
- Kết quả cuối cùng phải tuân theo quy tắc Same Key + Same Payload hoặc Same Key + Different Payload.

Cơ chế lưu trữ phải bảo đảm tính duy nhất của Idempotency Key.

## 5. Request Hash

Để xác định Payload có giống Request ban đầu hay không, hệ thống sử dụng `request_hash`.

Quy tắc:

- Tạo Hash từ nội dung Request của operation.
- Lưu Hash cùng Idempotency Key.
- Khi nhận Request trùng Key, tính Hash của Request mới.
- So sánh với Hash đã lưu.

Kết quả:

```text
Same Key + Same Request Hash
    -> Replay Stored Response

Same Key + Different Request Hash
    -> IDEMPOTENCY_CONFLICT
```

Request Hash dùng để kiểm tra tính nhất quán của Request, không thay thế Idempotency Key.

**PENDING OWNER CONFIRMATION:** Thuật toán Hash và quy tắc canonicalization của JSON cần TV4 xác nhận trước khi implementation. Các thành viên không tự định nghĩa thuật toán khác nhau.

## 6. Persistence Contract

TV4 chịu trách nhiệm lưu trữ Idempotency Information trong Database.

Các thông tin tối thiểu:

| Field | Ý nghĩa |
|---|---|
| `idempotency_key` | Định danh duy nhất của operation |
| `request_hash` | Hash của Request ban đầu |
| `stored_response` | Response đã được lưu để replay |

Các yêu cầu:

- `idempotency_key` phải có Unique Constraint.
- `request_hash` phải được lưu để kiểm tra Payload.
- `stored_response` phải được lưu để trả lại kết quả cũ.
- Dữ liệu phải tồn tại sau khi Inventory Agent restart.

Trong phạm vi prototype:

- Lưu ProcessedRequest trong Database.
- Không yêu cầu Garbage Collection.
- Không yêu cầu Idempotency TTL.

Cấu trúc bảng thực tế do TV4 quyết định.

## 7. Transaction Boundary

Đối với `reserve_stock`, các bước sau phải thuộc cùng một local Database transaction:

```text
BEGIN TRANSACTION
       |
       v
1. Claim / Check Idempotency Key
       |
       v
2. Check Request Hash
       |
       v
3. Conditional UPDATE Inventory
       |
       v
4. INSERT Reservation = HELD
       |
       v
5. Save ProcessedRequest + Response
       |
       v
COMMIT
```

Nếu bất kỳ bước nào thất bại:

```text
ROLLBACK
```

Không được xảy ra tình trạng:

- Inventory đã tăng `reserved` nhưng Reservation không tồn tại.
- Reservation đã được tạo nhưng Stored Response không được lưu.
- Request được đánh dấu đã xử lý trong khi business operation chưa commit thành công.

### 7.1. Reservation State Transitions

Các thao tác `FULFILL`, `CANCEL`, `EXPIRE` cũng phải bảo đảm atomicity giữa:

- Kiểm tra Reservation đang ở trạng thái `HELD`.
- Cập nhật Reservation State.
- Cập nhật Inventory.
- Lưu kết quả operation và Idempotency Information tương ứng.

Chỉ một transition được phép thắng khi nhiều operation đồng thời tranh cùng Reservation.

Chi tiết State Machine xem `reservation.md`.

### 7.2. External Calls

Không giữ Database transaction mở trong khi:

- Gọi LLM.
- Gọi Registry.
- Gọi Supplier Agent.
- Thực hiện network request.

Các thao tác network phải nằm ngoài transaction cập nhật Inventory và Reservation.

## 8. Retry và Message Identity

Khi một Request bị timeout hoặc mất Response:

- TV3 được phép retry nếu lỗi thuộc nhóm transient theo Error Model.
- Idempotency Key phải được giữ nguyên.
- `message_id` phải là định danh mới cho mỗi lần gửi.
- `conversation_id` được giữ nguyên trong cùng workflow.
- `trace_id` được giữ nguyên trong cùng workflow.

Ví dụ:

| Field | Request đầu | Retry |
|---|---|---|
| `message_id` | `msg-001` | `msg-002` |
| `conversation_id` | `conv-001` | `conv-001` |
| `trace_id` | `trace-001` | `trace-001` |
| `Idempotency-Key` | `idem-001` | `idem-001` |

Không nhầm lẫn:

- `message_id`: định danh một Message.
- `conversation_id`: định danh Workflow/Conversation.
- `trace_id`: định danh luồng theo dõi xuyên suốt.
- `Idempotency-Key`: định danh một business operation cần chống thực hiện trùng.

## 9. Lost Response Scenario

Ví dụ:

1. Client gửi `reserve_stock` với Key `idem-001`.
2. Inventory Agent xử lý thành công.
3. Reservation được tạo và Inventory được cập nhật.
4. Response bị mất trên đường truyền.
5. Client retry với cùng Key `idem-001`.
6. Inventory Agent tìm thấy ProcessedRequest.
7. Inventory Agent trả lại Stored Response.

Kết quả:

- Chỉ có một Reservation được tạo.
- `reserved` chỉ tăng một lần.
- Client nhận được kết quả của operation ban đầu.

Không được tạo Reservation mới khi xử lý Retry.

## 10. Error Handling

Error Code liên quan:

| Error Code | Ý nghĩa |
|---|---|
| `IDEMPOTENCY_CONFLICT` | Cùng Key nhưng Payload khác |
| `TIMEOUT` | Operation không nhận được Response trong thời gian quy định |
| `AGENT_UNAVAILABLE` | Agent đích không khả dụng |
| `INTERNAL_ERROR` | Lỗi nội bộ khi xử lý operation |

Không retry `IDEMPOTENCY_CONFLICT`.

Khi timeout, không được mặc định rằng operation chưa được thực hiện. Client hoặc Agent phải retry với cùng Idempotency Key để nhận lại kết quả đã lưu nếu operation trước đó đã commit.

## 11. Module Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Truyền Idempotency Key khi gửi operation và xử lý Response |
| TV2 | Không tự triển khai Database Deduplication |
| TV3 | Giữ nguyên Key khi retry qua Agent Protocol |
| TV4 | Unique Constraint, Request Hash, Stored Response, Persistence và side-effect correctness |

TV4 là Owner của Idempotency Persistence.

TV3 không chịu trách nhiệm Database Deduplication hoặc bảo vệ side effect ở tầng Database.

## 12. Required Test Cases

Các trường hợp cần kiểm thử:

1. Request mới với Key mới.
2. Same Key + Same Payload.
3. Same Key + Different Payload.
4. Concurrent Request sử dụng cùng Key.
5. Lost Response sau khi operation đã commit.
6. Retry sau timeout.
7. Retry sau khi Inventory Agent restart.
8. Fulfill Reservation bị retry.
9. Cancel Reservation bị retry.
10. Concurrent transition trên cùng Reservation.

Kết quả mong đợi:

- Không tạo side effect trùng.
- Không cập nhật Inventory nhiều lần.
- Không tạo nhiều Reservation cho cùng operation.
- Stored Response được replay chính xác.
- Dữ liệu Idempotency tồn tại sau restart.

## 13. Pending Owner Confirmation

Các nội dung cần thống nhất trước khi implementation:

1. Thuật toán Hash và JSON canonicalization.
2. Quy tắc chuẩn hóa Payload trước khi tính Hash.
3. Cách Client sinh Idempotency Key.
4. Quy tắc xử lý Request đồng thời trong lúc operation đầu tiên chưa commit.
5. Response khi Request trùng Key đang được xử lý.
6. Phạm vi Payload được dùng để tính Request Hash.

Không tự ý thêm trạng thái xử lý hoặc Error Code mới nếu chưa có sự thống nhất của các Owner.

