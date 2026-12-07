# API CONTRACT

## 1. Mục đích

Tài liệu quy định giao tiếp HTTP giữa Client và Inventory & Procurement Planning Agent.

API Contract là giao diện tích hợp chính giữa:

- TV1 – Frontend, Client & Test Support.
- TV3 – Agent Core & Distributed Integration.

Contract quy định:

- Endpoint và HTTP method.
- Request Envelope.
- Response Envelope.
- Response status.
- Error handling.
- Timeout và retry boundary.
- Trace propagation.
- Idempotency-Key.

Business logic thuộc TV2 và TV4 không được định nghĩa lại trong API Contract.

## 2. Core Endpoints

| Endpoint | Method | Chức năng |
|---|---|---|
| `/agent` | POST | Tiếp nhận request nghiệp vụ |
| `/health` | GET | Kiểm tra trạng thái Inventory Agent |

Các capability nghiệp vụ được gọi thông qua `POST /agent`.

Broker Pull là một cơ chế tiếp nhận riêng, được mô tả trong `broker-integration.md`. Broker Worker phải chuyển request vào cùng Shared Request Dispatcher với HTTP API.

## 3. HTTP Request

### 3.1. Request Headers

```http
POST /agent HTTP/1.1
Content-Type: application/json
X-Trace-Id: trace-001
Idempotency-Key: <key-for-side-effect-operation>
```

Quy tắc:

- `Content-Type` là `application/json`.
- `X-Trace-Id` dùng để propagate distributed trace.
- `Idempotency-Key` sử dụng cho các operation có side effect theo Idempotency Contract.
- Không yêu cầu Idempotency-Key cho các operation chỉ đọc.
- Không truyền JWT hoặc credential trong business payload.

### 3.2. Request Body

HTTP body sử dụng trực tiếp Shared Message Envelope.

Ví dụ:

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
      "quantity": 30,
      "allow_substitute": false,
      "require_reservation": true
    }
  }
}
```

Quy tắc:

- `message_id`: định danh request message.
- `conversation_id`: định danh workflow.
- `trace_id`: định danh distributed trace.
- `from`: bên gửi request.
- `to`: Inventory Agent ID.
- `type`: `request`.
- `payload.capability`: capability được yêu cầu.
- `payload.input`: dữ liệu đầu vào theo Structured Request Contract.

Request phải tuân thủ `message-envelope.md` và `structured-request.md`.

## 4. HTTP Response

### 4.1. Response Body

Response sử dụng Shared Message Envelope.

Ví dụ:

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
      "on_hand": 50,
      "reserved": 10,
      "available": 40,
      "shortage": 0,
      "procurement_required": false
    },
    "substitution": null,
    "procurement_plan": null,
    "reservation": {
      "reservation_id": "res-001",
      "status": "HELD"
    }
  }
}
```

Quy tắc:

- Response có `message_id` mới.
- `reply_to` trỏ đến request message tương ứng.
- `conversation_id` được giữ nguyên trong workflow.
- `trace_id` được giữ nguyên trong distributed trace.
- `from` là Inventory Agent.
- `to` là bên gửi request.
- `type` là `response`.

Các object trong `payload` phải tuân thủ business contracts tương ứng.

### 4.2. Response Status

| Status | Ý nghĩa |
|---|---|
| `SUCCESS` | Request được xử lý thành công |
| `PARTIAL` | Có kết quả hữu ích nhưng một phần workflow không hoàn tất |
| `ERROR` | Request không thể được xử lý theo Error Model |

Ví dụ `PARTIAL`:

Supplier Agent unavailable nhưng Inventory Agent vẫn trả được:

- Availability.
- Shortage.
- Warning về Procurement chưa hoàn tất.

Không tự tạo thêm response status.

### 4.3. HTTP Status Mapping

HTTP status phản ánh kết quả xử lý ở tầng HTTP; `status` trong Envelope phản ánh kết quả nghiệp vụ.

Mapping đề xuất:

| HTTP Status | Envelope Status | Ý nghĩa |
|---|---|---|
| `200 OK` | `SUCCESS` | Xử lý thành công |
| `200 OK` | `PARTIAL` | Trả kết quả một phần |
| `400 Bad Request` | `ERROR` | Request không hợp lệ |
| `404 Not Found` | `ERROR` | Resource không tồn tại nếu API xác định được |
| `409 Conflict` | `ERROR` | Xung đột state hoặc Idempotency |
| `500 Internal Server Error` | `ERROR` | Lỗi nội bộ |
| `503 Service Unavailable` | `ERROR` | Service tạm thời không khả dụng |
| `504 Gateway Timeout` | `ERROR` | Timeout khi gọi dependency |

Đây là mapping đề xuất ở tầng API; TV3 cần thống nhất với TV1 trước khi triển khai HTTP Client.

Không dùng HTTP `200` để che giấu lỗi transport hoặc lỗi xử lý nội bộ.

## 5. Payload Structure

Payload phản hồi có thể chứa các nhóm dữ liệu:

```json
{
  "availability": {},
  "substitution": null,
  "procurement_plan": null,
  "reservation": null
}
```

Ý nghĩa:

| Field | Ý nghĩa |
|---|---|
| `availability` | Kết quả kiểm tra tồn kho |
| `substitution` | Kết quả đề xuất sản phẩm thay thế |
| `procurement_plan` | Kết quả lập kế hoạch thu mua |
| `reservation` | Kết quả Reservation |

Quy tắc:

- Field không áp dụng có thể mang giá trị `null` theo Response Contract.
- Không tự ý đổi tên field.
- Không tạo Reservation chỉ vì có Substitution hoặc Procurement Plan.
- Procurement Plan không đồng nghĩa với hàng đã nhập kho.
- Không Partial Reservation.

## 6. Error Response

### 6.1. Error Envelope

Ví dụ Procurement không khả thi theo Error Model đã chốt:

```json
{
  "message_id": "msg-002",
  "conversation_id": "conv-001",
  "trace_id": "trace-001",
  "reply_to": "msg-001",
  "from": "inventory-agent",
  "to": "client",
  "type": "response",
  "status": "ERROR",
  "payload": {
    "error": {
      "error_code": "NO_FEASIBLE_PROCUREMENT",
      "message": "No supplier satisfies the procurement constraints",
      "details": {
        "product_id": "PEN-BLUE-01",
        "shortage": 12
      }
    },
    "availability": {
      "product_id": "PEN-BLUE-01",
      "requested_quantity": 30,
      "available": 18,
      "shortage": 12
    },
    "substitution": null,
    "procurement_plan": {
      "feasible": false,
      "selected_supplier": null,
      "total_cost": null,
      "reason": "NO_SUPPLIER_MEETS_DEADLINE"
    },
    "reservation": null
  }
}
```

Quy tắc:

- `error.error_code` phải thuộc Error Model.
- `error.message` mô tả lỗi.
- `error.details` chứa thông tin bổ sung nếu có.
- Giữ lại kết quả nghiệp vụ hữu ích khi có thể.
- Không làm mất Availability và Shortage chỉ vì Procurement thất bại.

### 6.2. Core Error Codes

- `INVALID_REQUEST`
- `PRODUCT_NOT_FOUND`
- `RESERVATION_NOT_FOUND`
- `INVALID_RESERVATION_STATE`
- `RESERVATION_EXPIRED`
- `IDEMPOTENCY_CONFLICT`
- `TIMEOUT`
- `AGENT_UNAVAILABLE`
- `STALE_DATA`
- `NO_FEASIBLE_PROCUREMENT`
- `INTERNAL_ERROR`

Không tự ý thêm hoặc đổi Error Code.

`INSUFFICIENT_STOCK` không mặc định là system error. Việc xử lý phụ thuộc operation cụ thể theo Error Model và Business Flow.

## 7. Timeout và Retry

### 7.1. Timeout

Client phải đặt timeout cho HTTP request.

TV3 phải đặt timeout khi gọi External Agent hoặc dependency qua network.

Không giữ request vô thời hạn khi dependency không phản hồi.

Giá trị timeout cụ thể do TV1 và TV3 thống nhất theo môi trường demo và integration.

### 7.2. Retry

Retry chỉ áp dụng cho lỗi transient phù hợp.

Không retry mù các lỗi:

- `INVALID_REQUEST`
- `PRODUCT_NOT_FOUND`
- `INVALID_RESERVATION_STATE`
- `IDEMPOTENCY_CONFLICT`

Khi retry cùng side-effect operation:

- Giữ nguyên `Idempotency-Key`.
- Giữ nguyên `conversation_id`.
- Giữ nguyên `trace_id`.
- `message_id` tuân thủ Message Envelope Contract.

TV3 chịu communication retry.

TV4 chịu business deduplication và at-most-one side effect.

## 8. Idempotency

Các operation có side effect phải truyền:

```http
Idempotency-Key: <unique-operation-key>
```

Các operation chỉ đọc không bắt buộc sử dụng Idempotency-Key.

Quy tắc:

- Cùng key, cùng payload: replay kết quả đã lưu.
- Cùng key, khác payload: trả `IDEMPOTENCY_CONFLICT`.
- Request retry phải giữ nguyên key.
- Concurrent request cùng key không được tạo side effect trùng.

Chi tiết thực hiện theo `idempotency.md`.

## 9. Health Check

**Endpoint:**

```http
GET /health
```

Health endpoint phục vụ kiểm tra trạng thái Inventory Agent.

Health check:

- Không tạo side effect.
- Không thực hiện business operation.
- Không trả thông tin bí mật.
- Không thay thế Registry Heartbeat.
- Không khẳng định mọi External Agent hoặc Broker đều đang hoạt động.

Health response tối thiểu cần cho biết Inventory Agent có sẵn sàng tiếp nhận request hay không.

Schema chi tiết của Health Response do TV3 xác nhận.

## 10. Broker Ingress Compatibility

Broker Pull không gọi trực tiếp `POST /agent`.

Luồng:

1. Broker Worker nhận message qua `GET /receive`.
2. Validate Broker Transport Message.
3. Mapping message sang Shared Request Envelope.
4. Chuyển vào Shared Request Dispatcher.
5. Nhận business result.
6. Tạo response message.
7. Gửi response qua Broker.
8. ACK message gốc theo Broker Integration Contract.

Direct HTTP và Broker Pull phải sử dụng chung business processing.

Không tạo endpoint `/broker-agent` hoặc business API riêng nếu chưa có yêu cầu được thống nhất.

## 11. Ownership

| Nội dung | Owner |
|---|---|
| HTTP API | TV3 |
| API Request/Response Contract | TV1 + TV3 |
| Client HTTP integration | TV1 |
| Message Envelope validation | TV3 |
| HTTP Status Mapping | TV1 + TV3 |
| Error Model | TV3 phối hợp nhóm |
| Business Payload | TV2 / TV4 theo module |
| Timeout / Network Retry | TV3 |
| Idempotency persistence | TV4 |
| Reservation correctness | TV4 |
| API Load Generator | TV1 |

## 12. Pending Owner Confirmation

1. HTTP status mapping cuối cùng giữa TV1 và TV3.
2. Client timeout và dependency timeout cụ thể.
3. Schema chi tiết của Health Response.
4. Requiredness của `Idempotency-Key` cho từng side-effect endpoint/capability.
5. Cách biểu diễn `timestamp` và `reply_to` theo Message Envelope Contract.
6. Quy tắc xử lý khi Client timeout nhưng server đã hoàn thành side effect.

Các điểm Pending không được tự ý biến thành implementation requirement khi Owner chưa xác nhận.