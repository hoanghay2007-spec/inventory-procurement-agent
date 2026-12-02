
# API Contract

## 1. Mục đích

Tài liệu này định nghĩa giao diện HTTP giữa Client và Inventory Agent, bao gồm:

- Endpoint và HTTP method.
- Cấu trúc Request và Response.
- Cách sử dụng Message Envelope.
- Response status.
- Trace information.
- Cách truyền Idempotency Key.
- Health Check.

TV3 chịu trách nhiệm triển khai Agent API và xử lý giao tiếp ở tầng network. TV1 sử dụng API để gửi yêu cầu và hiển thị kết quả.

Tài liệu này chỉ quy định giao diện chung, không triển khai business logic của các module.

## 2. Core Endpoints

| Method | Endpoint | Mục đích |
|---|---|---|
| `POST` | `/agent` | Tiếp nhận Request và thực hiện capability tương ứng |
| `GET` | `/health` | Kiểm tra trạng thái hoạt động của Inventory Agent |

Các capability nghiệp vụ được gọi thông qua `POST /agent`, không tạo endpoint HTTP riêng cho từng capability trong contract hiện tại.

## 3. Request Contract

### 3.1. HTTP Request

- Method: `POST`
- Endpoint: `/agent`
- Body: JSON.
- HTTP body sử dụng trực tiếp cấu trúc `Message Envelope`.

Ví dụ:

```http
POST /agent
Content-Type: application/json
```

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
      "product": "PHY-LAB-01",
      "quantity": 30,
      "deadline": "2026-12-05T17:00:00+07:00",
      "budget": 2000000,
      "currency": "VND",
      "allow_substitute": false,
      "require_reservation": true,
      "constraints": {}
    }
  }
}
```

### 3.2. Request Fields

| Field | Ý nghĩa |
|---|---|
| `message_id` | Định danh duy nhất của message |
| `conversation_id` | Định danh cuộc hội thoại hoặc workflow |
| `trace_id` | Định danh dùng để theo dõi luồng xử lý |
| `from` | Agent hoặc Client gửi Request |
| `to` | Agent nhận Request |
| `type` | Loại message, ở đây là `request` |
| `payload.capability` | Capability cần gọi |
| `payload.input` | Dữ liệu nghiệp vụ theo Structured Request Contract |

Các trường trong Message Envelope phải tuân theo `message-envelope.md`.

Dữ liệu bên trong `payload.input` phải tuân theo `structured-request.md`.

## 4. Response Contract

### 4.1. Response Structure

Response sử dụng Message Envelope và bổ sung:

- `reply_to`: tham chiếu đến `message_id` của Request.
- `status`: trạng thái xử lý.
- `payload`: kết quả nghiệp vụ hoặc thông tin lỗi.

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
  "payload": {}
}
```

### 4.2. Response Status

| Status | Ý nghĩa |
|---|---|
| `SUCCESS` | Request được xử lý thành công |
| `PARTIAL` | Hệ thống trả được kết quả hữu ích nhưng một phần workflow chưa hoàn tất |
| `ERROR` | Request không thể được xử lý theo yêu cầu |

Không tự thêm status mới ngoài ba giá trị trên.

### 4.3. PARTIAL Response

Sử dụng `PARTIAL` khi một phần workflow thất bại nhưng hệ thống vẫn có thể trả kết quả hữu ích.

Ví dụ:

Supplier Agent không phản hồi, nhưng Inventory Agent vẫn có thể trả:

- Thông tin tồn kho.
- Số lượng còn thiếu.
- Warning về việc không thể hoàn tất Procurement.

Trong trường hợp này, không được loại bỏ các kết quả Inventory đã thu thập được chỉ vì một Agent bên ngoài không khả dụng.

## 5. Idempotency

### 5.1. Header

Đối với các thao tác có side effect, Client truyền Idempotency Key qua HTTP header:

```http
Idempotency-Key: <unique-operation-key>
```

### 5.2. Phạm vi áp dụng

Áp dụng cho các thao tác:

- `reserve_stock`
- `fulfill_reservation`
- `cancel_reservation`

Không bắt buộc đối với các thao tác chỉ đọc:

- `search_product`
- `check_availability`

### 5.3. Retry Rules

Khi retry cùng một business operation:

- Giữ nguyên `Idempotency-Key`.
- Tạo `message_id` mới cho lần gửi message mới.
- Giữ nguyên `conversation_id` và `trace_id` trong cùng workflow.

TV3 chịu trách nhiệm truyền lại Idempotency Key khi retry.

TV4 chịu trách nhiệm deduplication, replay kết quả và bảo đảm không phát sinh side effect trùng lặp.

Chi tiết xem `idempotency.md`.

## 6. Trace Information

Các trường phục vụ theo dõi Request:

| Field | Mục đích |
|---|---|
| `message_id` | Theo dõi từng message |
| `conversation_id` | Liên kết các message trong cùng workflow |
| `trace_id` | Theo dõi luồng xử lý xuyên các module và Agent |
| `reply_to` | Liên kết Response với Request tương ứng |

Các trường trace phải được bảo toàn khi Request đi qua các module và Agent.

TV3 chịu trách nhiệm truyền trace information trong quá trình giao tiếp.

## 7. Health Check

### 7.1. Request

```http
GET /health
```

### 7.2. Purpose

Health endpoint được sử dụng để kiểm tra Inventory Agent có đang hoạt động và có thể phản hồi HTTP Request hay không.

### 7.3. Response

Cấu trúc JSON response và các trạng thái health cụ thể chưa được quy định trong tài liệu phạm vi.

**PENDING OWNER CONFIRMATION:** TV3 cần thống nhất response schema và ý nghĩa trạng thái health trước khi triển khai.

## 8. Error Handling

Khi xử lý Request thất bại, Response phải sử dụng:

```json
{
  "status": "ERROR",
  "payload": {
    "error": {
      "error_code": "INVALID_REQUEST",
      "message": "Request validation failed",
      "details": {}
    }
  }
}
```

`error_code` phải thuộc danh sách được định nghĩa trong `error-model.md`.

Không tự định nghĩa error code riêng trong API Contract.

Trường hợp có kết quả nghiệp vụ hữu ích dù một phần workflow thất bại, cần xem xét `PARTIAL` thay vì loại bỏ toàn bộ kết quả.

## 9. Timeout và Retry

TV3 chịu trách nhiệm xử lý communication reliability ở tầng Agent API:

- Timeout khi Agent không phản hồi đúng hạn.
- Retry khi gặp lỗi giao tiếp có thể phục hồi.
- Xử lý Agent không khả dụng.
- Xử lý Response không hợp lệ.
- Bảo toàn trace information.
- Giữ nguyên Idempotency Key khi retry side-effect operation.

Quy tắc retry hiện tại:

- Chỉ retry lỗi tạm thời như `TIMEOUT` và `AGENT_UNAVAILABLE`.
- Tối đa 3 lần retry.
- Sử dụng Exponential Backoff.
- Không retry lỗi nghiệp vụ hoặc Request không hợp lệ.

Thời gian timeout cụ thể cần được TV1 và TV3 thống nhất trước khi triển khai.

## 10. Responsibility

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Gửi HTTP Request, xử lý Response, hiển thị lỗi và timeout |
| TV3 | Triển khai `/agent`, `/health`, request/response handling, timeout, retry và trace propagation |
| TV2 | Định nghĩa và xử lý dữ liệu nghiệp vụ thuộc AI/NLU và Procurement |
| TV4 | Xử lý Inventory, Reservation, transaction và idempotency persistence |

Các module chỉ giao tiếp thông qua interface đã thống nhất. Không truy cập trực tiếp database nội bộ của Agent khác.

## 11. Pending Owner Confirmation

Các nội dung sau chưa được tài liệu nguồn quy định đủ chi tiết:

1. HTTP status code mapping cho từng loại Response (`SUCCESS`, `PARTIAL`, `ERROR`).
2. Timeout duration cụ thể giữa Client và Inventory Agent.
3. JSON response schema của `GET /health`.
4. Quy tắc validation cho `Content-Type` và malformed JSON.
5. Cơ chế authentication của business endpoint theo Identity Infra.

Không tự đặt giá trị hoặc cơ chế triển khai trước khi Owner và nhóm hạ tầng liên quan xác nhận.
