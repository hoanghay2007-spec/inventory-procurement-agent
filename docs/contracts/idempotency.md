# IDEMPOTENCY CONTRACT

## 1. Mục đích

Tài liệu quy định cơ chế Idempotency cho các operation có side effect trong Inventory & Procurement Planning Agent.

Mục tiêu:

- Ngăn một business operation tạo side effect nhiều lần do retry.
- Xử lý duplicate request.
- Xử lý lost reply.
- Xử lý concurrent request sử dụng cùng key.
- Bảo đảm kết quả có thể replay sau khi service restart.

Idempotency không thay thế Communication Retry và không bảo đảm exactly-once delivery của Message Broker.

## 2. Scope

### 2.1. Side-effect Operations

Idempotency áp dụng cho:

| Operation | Side Effect |
|---|---|
| `reserve_stock` | Tạo Reservation và tăng `reserved` |
| `fulfill_reservation` | Chuyển Reservation sang FULFILLED và cập nhật Inventory |
| `cancel_reservation` | Chuyển Reservation sang CANCELLED và giải phóng `reserved` |

### 2.2. Read-only Operations

Không bắt buộc sử dụng Idempotency-Key cho:

- `search_product`
- `check_availability`

Các operation khác chỉ được bổ sung vào scope khi các Owner thống nhất.

## 3. Key Transmission

### 3.1. HTTP

Đối với Direct HTTP, sử dụng HTTP Header:

```http
Idempotency-Key: <unique-operation-key>
```

Ví dụ:

```http
POST /agent HTTP/1.1
Content-Type: application/json
Idempotency-Key: reserve-order-001
```

Một business operation phải sử dụng cùng key khi retry.

### 3.2. Broker Message

Đối với Broker communication, truyền `idempotency_key` bên trong `payload` nghiệp vụ:

```json
{
  "capability": "reserve_stock",
  "input": {"product_id": "P001", "quantity": 2},
  "idempotency_key": "reserve-order-001"
}
```

Lựa chọn này tuân theo Broker guide: Broker envelope có các trường transport cố định (`message_id`, `timestamp`, `from`, `to`, `type`, `payload`), còn nội dung `payload` do các Agent teams tự thống nhất. Không bổ sung trường mới vào Broker envelope hoặc HTTP transport header.

Không mặc định `message_id` là `Idempotency-Key`. Sender phải giữ nguyên `idempotency_key` khi retry cùng business operation; Receiver chuyển key từ `payload` xuống business handler.

### 3.3. Key Rules

- Key phải được tạo ở phía khởi tạo business operation.
- Key phải được giữ nguyên qua các lần retry của cùng operation.
- Operation mới phải sử dụng key mới.
- Không dùng chung một key cho hai operation độc lập.
- Không tạo key mới chỉ vì Client không nhận được response.

## 4. Idempotency Semantics

### 4.1. New Key

Khi nhận key chưa tồn tại:

1. Kiểm tra request.
2. Claim key.
3. Thực hiện business operation.
4. Lưu operation result.
5. Commit transaction.
6. Trả response.

### 4.2. Same Key + Same Payload

Nếu key đã tồn tại và request payload giống request ban đầu:

- Không thực hiện lại side effect.
- Replay response đã lưu.
- Giữ nguyên kết quả của operation ban đầu.

### 4.3. Same Key + Different Payload

Nếu key đã tồn tại nhưng payload khác:

```text
IDEMPOTENCY_CONFLICT
```

Không thực hiện business operation mới.

### 4.4. Concurrent Same Key

Nếu nhiều request đồng thời sử dụng cùng key:

- Chỉ một request được phép thực hiện business side effect.
- Các request còn lại phải nhận kết quả đã xử lý hoặc conflict phù hợp.
- Không được tạo nhiều Reservation cho cùng một operation.

Đây là yêu cầu về business correctness, không chỉ là kiểm tra key ở application memory.

## 5. Request Identity

Các identifier có vai trò khác nhau:

| Identifier | Chức năng |
|---|---|
| `message_id` | Định danh một message |
| `conversation_id` | Định danh workflow |
| `trace_id` | Định danh distributed trace |
| `Idempotency-Key` | Định danh một business operation cần chống side effect trùng |

Khi retry cùng business operation:

- `Idempotency-Key`: giữ nguyên.
- `conversation_id`: giữ nguyên.
- `trace_id`: giữ nguyên nếu cùng workflow.
- `message_id`: tạo mới khi gửi một message retry mới theo Message Envelope Contract.

Broker redelivery cùng một message không đồng nghĩa với sender tạo message retry mới.

## 6. Persistence

TV4 chịu trách nhiệm lưu Idempotency State trong Database.

### 6.1. ProcessedRequest

Các thông tin tối thiểu:

| Field | Ý nghĩa |
|---|---|
| `idempotency_key` | Operation key |
| `request_hash` | Hash của request payload |
| `stored_response` | Response ổn định của operation |

Database phải bảo đảm `idempotency_key` là UNIQUE.

### 6.2. Retention

Trong phạm vi prototype:

- Giữ ProcessedRequest trong Database.
- Không yêu cầu garbage collection.
- Không yêu cầu Idempotency TTL.

ProcessedRequest phải tồn tại sau khi service restart.

Không lưu Idempotency State chỉ trong application memory.

## 7. Request Hash

`request_hash` được dùng để phân biệt:

- Same key + same payload.
- Same key + different payload.

Quy tắc:

- Hash phải được tính từ nội dung request nghiệp vụ đã chuẩn hóa.
- Không đưa các transport metadata thay đổi theo retry vào hash.
- Không dùng `message_id` làm nội dung hash.
- Không dùng `trace_id` làm nội dung hash.
- Cùng một business payload phải tạo ra cùng request hash.

Cách canonicalize JSON và thuật toán hash cụ thể do TV4 lựa chọn trong implementation.

## 8. Transaction Boundary

Đối với `reserve_stock`, toàn bộ operation phải nằm trong một local Database Transaction.

```text
BEGIN TRANSACTION

1. Claim / Check idempotency_key

2. Compare request_hash

3. Conditional UPDATE Inventory

4. INSERT Reservation = HELD

5. Save ProcessedRequest + stored_response

6. COMMIT
```

Nếu bất kỳ bước nào thất bại:

```text
ROLLBACK
```

Không được xảy ra trường hợp:

- Inventory đã tăng `reserved` nhưng Reservation không tồn tại.
- Reservation đã tạo nhưng ProcessedRequest không được lưu.
- ProcessedRequest báo thành công trong khi business operation rollback.

Không giữ Database Transaction mở khi:

- Gọi LLM.
- Gọi Registry.
- Gọi Supplier Agent.
- Thực hiện network request.

### 8.1. Fulfill / Cancel

Các operation `fulfill_reservation` và `cancel_reservation` cũng phải bảo đảm:

- Check Idempotency-Key.
- Kiểm tra request hash.
- Kiểm tra Reservation state.
- Cập nhật Reservation.
- Cập nhật Inventory.
- Lưu operation result.

Các thay đổi liên quan phải nằm trong cùng transaction.

## 9. Lost Reply Handling

Lost reply xảy ra khi:

1. Client gửi request.
2. Server thực hiện business operation thành công.
3. Database commit.
4. Response bị mất hoặc Client timeout.
5. Client retry cùng business operation.

Ví dụ:

```text
Client
  |
  | reserve_stock
  | Idempotency-Key: key-001
  v
Inventory Agent
  |
  | Create Reservation
  | Commit Database Transaction
  v
Database
  |
  | Response lost
  v
Client timeout
  |
  | Retry same key-001
  v
Inventory Agent
  |
  | Find ProcessedRequest
  | Compare request_hash
  | Replay stored_response
  v
Client receives original result
```

Quy tắc:

- Không tạo Reservation mới khi retry.
- Không tăng `reserved` lần thứ hai.
- Trả lại stored response của operation ban đầu.
- Không yêu cầu Client tạo key mới chỉ vì timeout.

## 10. Reservation State Transition

Idempotency áp dụng cho:

- `FULFILL`
- `CANCEL`
- `EXPIRE`

Không được thực hiện lại Inventory effect khi operation bị retry.

Ví dụ:

Retry `FULFILL` không được trừ `on_hand` hai lần.

Retry `CANCEL` không được giảm `reserved` hai lần.

Retry `EXPIRE` không được giải phóng tồn kho hai lần.

Chỉ transition hợp lệ từ `HELD` mới được phép cập nhật Inventory theo Reservation State Machine.

## 11. Communication Retry Boundary

### 11.1. TV3 Responsibilities

TV3 chịu:

- Timeout.
- Network retry.
- Giữ nguyên Idempotency-Key.
- Message correlation.
- Propagate `conversation_id` và `trace_id`.
- Xử lý Agent Unavailable.
- Chuyển request retry tới Inventory Agent.

TV3 không chịu Database Deduplication hoặc Side-effect Protection.

### 11.2. TV4 Responsibilities

TV4 chịu:

- Unique Idempotency-Key.
- Request Hash.
- Stored Response.
- Deduplication.
- Replay.
- Conflict.
- Transaction Rollback.
- At-most-one Business Side Effect.
- Persistence sau restart.

TV4 là Owner duy nhất của Idempotency Persistence và Business Correctness.

## 12. Required Tests

Các test tối thiểu:

| Test Case | Expected Result |
|---|---|
| New key | Operation thực hiện một lần |
| Same key + same payload | Replay response cũ |
| Same key + different payload | `IDEMPOTENCY_CONFLICT` |
| Concurrent same key | Tối đa một side effect |
| Lost reply + retry | Không tạo side effect thứ hai |
| Restart + retry | Replay được stored response |
| Retry FULFILL | Không trừ `on_hand` hai lần |
| Retry CANCEL | Không release `reserved` hai lần |
| Transaction rollback | Không lưu operation thành công giả |

TV4 chịu implementation và correctness tests.

TV1 hỗ trợ Load Generator qua Agent API.

TV3 hỗ trợ communication retry và distributed test.

## 13. Ownership

| Thành phần | Owner |
|---|---|
| Idempotency Contract | Cả nhóm |
| Idempotency-Key transmission | TV1 + TV3 |
| Communication Retry | TV3 |
| Request Hash | TV4 |
| ProcessedRequest persistence | TV4 |
| Deduplication | TV4 |
| Replay | TV4 |
| Conflict handling | TV4 |
| Transaction correctness | TV4 |
| Load / Duplicate Request Test | TV1 + TV4 |

## 14. Pending Owner Confirmation

1. Cách truyền Idempotency-Key trong Broker Transport Message.
2. Quy tắc canonicalize JSON trước khi tính `request_hash`.
3. Response khi cùng key đang được một transaction khác xử lý.
4. Cách xử lý request retry khi operation trước đó rollback.
5. Các operation bổ sung ngoài ba operation side-effect hiện tại.

Các điểm Pending không được tự ý mở rộng scope hoặc thay đổi business correctness đã thống nhất.