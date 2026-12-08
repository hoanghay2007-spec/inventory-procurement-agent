# MESSAGE ENVELOPE CONTRACT

## 1. Mục đích

Message Envelope quy định cấu trúc message chung giữa Inventory Agent, Client, Base Agent và External Agent.

Contract này được sử dụng để:

- Chuẩn hóa request và response.
- Xác định Agent gửi và nhận.
- Correlate các message thuộc cùng workflow.
- Theo dõi request xuyên nhiều Agent.
- Hỗ trợ asynchronous communication qua Message Broker.
- Phân biệt message identity và business operation identity.

Message Envelope không chứa business logic cụ thể của Inventory, Reservation hoặc Procurement.

## 2. Shared Message Envelope

### 2.1. Các trường tối thiểu

Theo phân công chung, Shared Message Envelope có các trường:

| Field | Type | Ý nghĩa |
|---|---|---|
| `message_id` | String | Định danh duy nhất của message |
| `conversation_id` | String | Định danh workflow/conversation |
| `trace_id` | String | Định danh distributed trace |
| `from` | String | Agent hoặc Client gửi message |
| `to` | String | Agent hoặc Client nhận message |
| `type` | String | Loại message |
| `payload` | Object | Nội dung nghiệp vụ |

Các trường bổ sung theo workflow:

| Field | Type | Ý nghĩa |
|---|---|---|
| `reply_to` | String | Liên kết response với request gốc |
| `timestamp` | String | Thời điểm tạo message |

`reply_to` được sử dụng khi cần liên kết response với request tương ứng.

`timestamp` xuất hiện trong một số ví dụ Message Envelope và là trường bắt buộc của Broker Transport Message theo Broker Guide. Tuy nhiên, requiredness của `timestamp` trong Shared Message Envelope chưa được quy định thống nhất.

## 3. Message Types

Các loại message được sử dụng trong workflow:

| Type | Ý nghĩa |
|---|---|
| `request` | Yêu cầu thực hiện một capability |
| `response` | Kết quả phản hồi cho request |
| `final` | Kết quả cuối cùng của workflow nếu có sử dụng |

`request` và `response` được sử dụng trong các ví dụ API Contract hiện tại.

`final` xuất hiện trong tài liệu kiến trúc chung của lớp; việc sử dụng trong workflow cụ thể cần được các Agent liên quan thống nhất.

Không tự tạo thêm message type nếu chưa có contract tương ứng.

## 4. Request Envelope

### 4.1. HTTP Request

Client gửi request trực tiếp tới:

```http
POST /agent
Content-Type: application/json
```

HTTP body sử dụng trực tiếp Shared Message Envelope.

Ví dụ theo API Contract:

```json
{
  "message_id": "msg-001",
  "conversation_id": "conv-001",
  "trace_id": "trace-001",
  "from": "client",
  "to": "inventory-agent",
  "type": "request",
  "payload": {
    "capability": "process_inventory_request",
    "input": {
      "product": "PEN-BLUE-01",
      "quantity": 30
    }
  }
}
```

### 4.2. Broker Request

Agent gửi request qua Broker sử dụng Broker Transport Message.

Ví dụ theo Broker Guide:

```json
{
  "message_id": "msg-101",
  "timestamp": "2026-12-01T14:30:00+00:00",
  "from": "team_base_agent",
  "to": "team_x_inventory",
  "type": "request",
  "payload": {
    "capability": "process_inventory_request",
    "input": {
      "product": "PEN-BLUE-01",
      "quantity": 30
    }
  }
}
```

Broker Guide quy định payload có các field:

- `message_id`
- `timestamp`
- `from`
- `to`
- `type`
- `payload`

Các field `conversation_id` và `trace_id` phải được giữ trong workflow chung nếu được tích hợp theo Shared Message Envelope.

Cách truyền các field mở rộng qua Broker cần đối chiếu với Broker API thực tế trước khi triển khai.

## 5. Response Envelope

Response là message mới được tạo bởi Agent xử lý request.

Ví dụ theo API Contract:

```json
{
  "message_id": "msg-002",
  "conversation_id": "conv-001",
  "trace_id": "trace-001",
  "reply_to": "msg-001",
  "from": "inventory-agent",
  "to": "client",
  "type": "response",
  "status": "SUCCESS",
  "payload": {
    "availability": {
      "product_id": "PEN-BLUE-01",
      "requested_quantity": 30,
      "available": 40,
      "shortage": 0
    }
  }
}
```

Quy tắc:

- Response có `message_id` mới.
- `reply_to` trỏ tới `message_id` của request gốc.
- `conversation_id` được giữ nguyên trong cùng workflow.
- `trace_id` được giữ nguyên trong cùng distributed trace.
- `from` là Agent tạo response.
- `to` là bên gửi request ban đầu.
- `type` là `response`.

`status` có các giá trị theo API Contract:

- `SUCCESS`
- `PARTIAL`
- `ERROR`

`status` mô tả kết quả xử lý request, không phải trạng thái Reservation hoặc Agent.

## 6. Correlation và Distributed Tracing

Các identifier có vai trò khác nhau:

| Identifier | Phạm vi | Chức năng |
|---|---|---|
| `message_id` | Một message | Nhận diện message |
| `conversation_id` | Một workflow | Liên kết các message cùng workflow |
| `trace_id` | Một distributed trace | Theo dõi xử lý xuyên Agent |
| `reply_to` | Quan hệ request-response | Liên kết response với request |
| `Idempotency-Key` | Một business operation | Chống thực hiện side effect trùng |

Quy tắc:

1. Mỗi message mới phải có `message_id` riêng.
2. Các message thuộc cùng workflow giữ cùng `conversation_id`.
3. Các message thuộc cùng distributed trace giữ cùng `trace_id`.
4. Response phải liên kết với request gốc bằng `reply_to` khi field này được sử dụng.
5. Không dùng `message_id` thay thế `conversation_id`.
6. Không dùng `trace_id` thay thế `Idempotency-Key`.
7. Không dùng `reply_to` thay thế `Idempotency-Key`.

## 7. Retry và Message Identity

Retry communication và Idempotency là hai cơ chế khác nhau.

Khi retry cùng một business operation:

- Giữ nguyên `Idempotency-Key`.
- Giữ nguyên `conversation_id`.
- Giữ nguyên `trace_id`.
- `message_id` của message gửi lại phải tuân thủ cơ chế retry của transport.

Đối với HTTP request retry, message mới có thể mang `message_id` mới trong khi vẫn giữ business operation identity.

Đối với Broker redelivery, cần phân biệt:

- Redelivery của cùng message: message được Broker giao lại.
- Retry gửi message mới: sender tạo một message mới cho cùng workflow.

Không tự coi hai tình huống này là giống nhau.

TV3 chịu communication retry và message correlation.

TV4 chịu business deduplication, replay, conflict và at-most-one side effect.

## 8. Payload Contract

`payload` là JSON Object chứa nội dung nghiệp vụ.

Ví dụ:

```json
{
  "capability": "process_inventory_request",
  "input": {
    "product": "PEN-BLUE-01",
    "quantity": 30
  }
}
```

Quy tắc:

- Payload phụ thuộc capability.
- Các Agent phải thống nhất payload schema trước khi tích hợp.
- Không đưa thông tin Authentication Secret vào payload.
- Không tự thay đổi field name hoặc data type.
- Payload nghiệp vụ phải tuân thủ Structured Request và API Contract tương ứng.

Broker chỉ chuyển message, không xử lý hoặc diễn giải nội dung business payload.

## 9. Broker Transport Mapping

Shared Message Envelope và Broker Transport Message có quan hệ nhưng không được mặc định là cùng một schema.

| Field | Shared Envelope | Broker Guide |
|---|---|---|
| `message_id` | Có | Có |
| `conversation_id` | Có | Không thể hiện trong transport schema tối thiểu |
| `trace_id` | Có | Có thể truyền qua tracing context |
| `from` | Có | Có |
| `to` | Có | Có |
| `type` | Có | Có |
| `payload` | Có | Có |
| `reply_to` | Khi cần | Không thể hiện trong transport schema tối thiểu |
| `timestamp` | Requiredness chưa chốt | Có |

TV3 chịu trách nhiệm mapping giữa Shared Message Envelope và Broker Transport Message.

Mapping phải bảo toàn correlation context cần thiết cho workflow.

Không tự ý loại bỏ các field cần thiết hoặc gửi field mở rộng khi chưa xác nhận Broker hỗ trợ.

## 10. Validation Rules

Các quy tắc validation tối thiểu:

- `message_id` không được rỗng.
- `from` không được rỗng.
- `to` không được rỗng.
- `type` phải thuộc loại message đã thống nhất.
- `payload` phải là JSON Object.
- `conversation_id` và `trace_id` phải được giữ trong workflow khi được sử dụng.
- `reply_to` phải tham chiếu đúng request gốc khi response sử dụng field này.

Các quy tắc về requiredness của `timestamp`, định dạng ID và validation schema chi tiết cần được thống nhất trước khi triển khai validator dùng chung.

Message không hợp lệ phải được xử lý theo Error Model và chính sách Broker ACK tương ứng.

## 11. Ownership

| Nội dung | Owner |
|---|---|
| Shared Message Envelope | TV3 phối hợp nhóm |
| HTTP Envelope validation | TV3 |
| Broker Transport Mapping | TV3 |
| Message ID management | TV3 |
| Conversation correlation | TV3 |
| Trace propagation | TV3 |
| Response correlation | TV3 |
| Communication retry | TV3 |
| Business Idempotency | TV4 |
| Payload business schema | TV2 / TV4 theo module |

## 12. Pending Owner Confirmation

1. `timestamp` có bắt buộc trong Shared Message Envelope hay không.
2. Request HTTP có cần `reply_to: null` hay được phép bỏ field.
3. Broker Transport API có chấp nhận `conversation_id`, `trace_id` và `reply_to` trong payload hay không.
4. Quy tắc tạo `message_id` khi sender retry gửi message mới.
5. Quy tắc định dạng `message_id`, `conversation_id` và `trace_id`.
6. Có sử dụng `type = final` trong workflow của nhóm hay không.
7. Cách mapping correlation context khi Broker trả message.

Các điểm Pending phải được Owner xác nhận trước khi biến thành validation rule bắt buộc.