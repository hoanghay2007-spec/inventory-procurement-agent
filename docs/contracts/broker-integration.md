# BROKER INTEGRATION CONTRACT

## 1. Mục đích

Tài liệu quy định cách Inventory & Procurement Planning Agent tích hợp với Message Broker của lớp MI4034.

Broker được sử dụng cho asynchronous communication giữa các Agent, đặc biệt là luồng Base Agent / External Agent gửi task đến Inventory Agent.

TV3 chịu trách nhiệm toàn bộ Broker Integration.

## 2. Kiến trúc tích hợp

Inventory Agent hỗ trợ hai cơ chế tiếp nhận request:

### 2.1. Direct HTTP

Client hoặc Agent gọi trực tiếp:

```http
POST /agent
```

Request được chuyển vào Shared Request Dispatcher.

### 2.2. Broker Pull

Base Agent / External Agent gửi message qua Broker. Inventory Agent chủ động polling để lấy message.

```text
Base Agent / External Agent
          |
          | POST /send
          v
     Message Broker
          |
          | GET /receive
          v
  Inventory Agent Broker Worker
          |
          v
 Shared Request Dispatcher
          |
          v
    Business Processing
          |
          v
     Response Builder
          |
          | POST /send
          v
     Message Broker
          |
          v
 Base Agent / External Agent
```

Broker Worker sử dụng chung business processing flow với Direct HTTP.

Không triển khai business logic riêng cho Broker.

## 3. Broker API Contract

Broker cung cấp ba thao tác chính.

### 3.1. Send Message

**Endpoint:**

```http
POST /send
```

**Authentication:**

```http
Authorization: Bearer <access_token>
Content-Type: application/json
X-Trace-Id: <trace_id>
```

**Request body theo Broker Guide:**

```json
{
  "message_id": "msg-001",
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

Quy tắc:

- `message_id`: định danh message.
- `timestamp`: thời điểm tạo message theo ISO-8601.
- `from`: Agent ID của bên gửi.
- `to`: Agent ID của bên nhận.
- `type`: loại message.
- `payload`: nội dung message.

Broker xác minh `from` phải khớp với `sub` trong JWT và yêu cầu scope `broker:send`.

**Response:**

```http
202 Accepted
```

`202 Accepted` có nghĩa Broker đã tiếp nhận message, không có nghĩa Agent nhận đã xử lý thành công.

### 3.2. Receive Message

**Endpoint:**

```http
GET /receive?agent_id=<agent_id>&wait=20
```

**Authentication:**

```http
Authorization: Bearer <access_token>
```

Quy tắc:

- `agent_id` phải khớp với `sub` trong JWT.
- Yêu cầu scope `broker:receive`.
- `wait=20` cho phép Broker chờ tối đa 20 giây khi chưa có message.
- Message được trả về cho đúng Agent nhận.
- Danh tính người gửi trong message được Broker xác minh ở bước Send.

Broker Worker phải xử lý trường hợp:

- Có message.
- Chưa có message.
- Broker timeout.
- Broker unavailable.
- Authentication failure.

Không tự giả định mọi lần polling đều trả về message.

### 3.3. Acknowledge Message

**Endpoint:**

```http
POST /messages/{message_id}/ack
```

**Authentication:**

```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

**Request body:**

```json
{
  "agent_id": "team_x_inventory",
  "status": "success"
}
```

Giá trị `status` theo Broker Guide:

- `success`: xử lý thành công.
- `failed`: xử lý thất bại.

Broker xác minh:

- `agent_id` khớp với `sub` trong JWT.
- Agent thực hiện ACK đúng là người nhận của message.

Response thành công:

```http
200 OK
```

## 4. Identity và JWT Authentication

### 4.1. Lấy JWT

Inventory Agent sử dụng client credentials đã được cấp khi đăng ký Agent.

**Identity Token Endpoint:**

```http
POST https://identity.truongson.dev/oauth/token
```

**Authentication:** HTTP Basic

- Username: `agent_id`
- Password: `client_secret`

**Form body:**

```text
grant_type=client_credentials
resource=urn:mi4304:staging:broker
scope=broker:send broker:receive broker:ack
```

Response minh họa:

```json
{
  "access_token": "<access_token>",
  "token_type": "Bearer",
  "expires_in": 300,
  "scope": "broker:ack broker:receive broker:send"
}
```

JWT có thời hạn 300 giây.

### 4.2. Token Management

TV3 chịu trách nhiệm:

- Lấy JWT khi Agent khởi động hoặc khi cần.
- Cache token trong runtime.
- Theo dõi thời hạn token.
- Xin token mới trước khi token hết hạn.
- Không yêu cầu token mới cho mọi message nếu token hiện tại còn hợp lệ.
- Xử lý trường hợp Identity tạm thời không khả dụng.

Nếu sử dụng TokenClient theo hướng dẫn Agent Team Guide, cơ chế mẫu tự cache và xin lại token trước khi hết hạn 30 giây.

Không bắt buộc tự triển khai TokenClient nếu nhóm sử dụng một implementation tương thích.

### 4.3. Broker Authentication Requirements

| Thông số | Giá trị |
|---|---|
| Issuer | `https://identity.truongson.dev` |
| Audience / Resource | `urn:mi4304:staging:broker` |
| Scope Send | `broker:send` |
| Scope Receive | `broker:receive` |
| Scope ACK | `broker:ack` |
| JWT lifetime | 300 seconds |

Không tự triển khai JWT signature verification trong Inventory Agent để thay thế Broker. Broker chịu trách nhiệm xác minh token theo hạ tầng chung.

## 5. Message Envelope và Correlation

Broker Transport Message và Shared Message Envelope cần được phân biệt.

### 5.1. Shared Message Envelope

Message nghiệp vụ của nhóm sử dụng các trường chung:

- `message_id`
- `conversation_id`
- `trace_id`
- `from`
- `to`
- `type`
- `payload`

Các trường bổ sung theo workflow:

- `reply_to`
- `timestamp`

### 5.2. Broker Transport Fields

Broker Guide yêu cầu các trường:

- `message_id`
- `timestamp`
- `from`
- `to`
- `type`
- `payload`

`X-Trace-Id` được sử dụng trong HTTP request tới Broker để hỗ trợ tracing.

Khi tích hợp, TV3 phải giữ được correlation context giữa Broker Transport Message và Shared Message Envelope.

Không tự ý loại bỏ `conversation_id`, `trace_id` hoặc `reply_to` nếu các trường này đang được sử dụng trong workflow.

Cách biểu diễn các trường mở rộng phải được TV3 đối chiếu với Broker API thực tế trước khi triển khai.

### 5.3. Response Message

Response gửi về Agent ban đầu là một message mới.

Ví dụ:

```json
{
  "message_id": "msg-002",
  "conversation_id": "conv-001",
  "trace_id": "trace-001",
  "reply_to": "msg-001",
  "timestamp": "2026-12-01T14:31:00+00:00",
  "from": "team_x_inventory",
  "to": "team_base_agent",
  "type": "response",
  "payload": {
    "status": "SUCCESS",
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
- `reply_to` trỏ đến `message_id` của request gốc.
- Giữ nguyên `conversation_id`.
- Giữ nguyên `trace_id`.
- `from` là Inventory Agent.
- `to` là Agent gửi request ban đầu.

## 6. Broker Worker

### 6.1. Responsibilities

Broker Worker thuộc TV3, chịu trách nhiệm:

1. Lấy JWT hợp lệ.
2. Polling Broker.
3. Nhận và parse message.
4. Validate Message Envelope.
5. Kiểm tra correlation fields.
6. Chuyển request vào Shared Request Dispatcher.
7. Nhận kết quả xử lý.
8. Tạo response message.
9. Gửi response qua Broker.
10. ACK message gốc theo chính sách đã thống nhất.
11. Ghi log và propagate Trace ID.

### 6.2. Shared Dispatcher

Broker Worker không được gọi trực tiếp business function riêng của TV2 hoặc TV4.

Luồng:

```text
Broker Worker
      |
      v
Message Validation
      |
      v
Shared Request Dispatcher
      |
      v
Business Processing
      |
      v
Response Builder
      |
      v
Broker Worker
```

Direct HTTP Handler cũng phải sử dụng Shared Request Dispatcher này.

### 6.3. Polling

Broker Guide cho phép polling bằng:

```http
GET /receive?agent_id=<agent_id>&wait=20
```

Quy tắc:

- `wait=20` là thời gian chờ tối đa được thể hiện trong hướng dẫn.
- Không hard-code polling frequency khi chưa đánh giá tải và khả năng vận hành.
- Không tạo nhiều polling worker không kiểm soát cho cùng Agent ID.
- Khi Broker unavailable, worker phải xử lý lỗi và retry có giới hạn.
- Không polling vòng lặp tốc độ cao khi không có message.

Chu kỳ polling và số worker cụ thể do TV3 lựa chọn trong implementation, không phải Shared Contract cố định.

## 7. ACK Policy và Duplicate Delivery

### 7.1. ACK Policy

Message gốc chỉ được ACK sau khi Broker Worker hoàn thành xử lý theo chính sách đã thống nhất.

Đối với request nghiệp vụ cần trả response:

1. Nhận message.
2. Validate message.
3. Chuyển request vào Shared Request Dispatcher.
4. Nhận business result.
5. Gửi response message qua Broker.
6. Xác nhận gửi response thành công.
7. ACK message gốc.

Nếu bước gửi response thất bại, không được ACK message gốc như thể workflow đã hoàn tất.

### 7.2. Duplicate Delivery

Nếu ACK thất bại sau khi response đã được gửi thành công, Broker có thể giao lại message gốc.

Consumer phải xử lý duplicate delivery an toàn.

Quy tắc:

- Không giả định Broker bảo đảm exactly-once processing.
- Không thực hiện side effect lần thứ hai chỉ vì message được giao lại.
- Side-effect operation phải tuân thủ Idempotency Contract.
- TV3 chịu trách nhiệm nhận diện và điều phối message delivery.
- TV4 chịu trách nhiệm business deduplication và bảo đảm at-most-one side effect.

`message_id` và `Idempotency-Key` không thay thế cho nhau.

### 7.3. ACK Failure

Nếu ACK thất bại:

- Ghi nhận lỗi.
- Không giả định message đã được xác nhận.
- Chấp nhận khả năng Broker giao lại message.
- Dựa vào Idempotency để tránh side effect trùng.
- Khi nhận lại message đã xử lý, cần khôi phục/replay response theo chính sách đã thống nhất.

### 7.4. Terminal Application Errors

Các lỗi request/business đã được phân loại là terminal phải được biểu diễn thành Shared Response Envelope với `status = ERROR` và `payload.error.error_code` theo `error-model.md`.

Sau khi gửi Error Response thành công, Worker ACK message gốc với `status = success`. ACK success ở đây chỉ xác nhận message transport đã được xử lý và Error Response đã được gửi; nó **không** có nghĩa business operation thành công.

Nếu gửi Error Response thất bại, không ACK message gốc để Broker có thể redeliver.

Với terminal malformed envelope:
- Nếu `from` và `to` xác định được một reply route hợp lệ, gửi Error Response `INVALID_REQUEST`, sau đó ACK `success`.
- Nếu không có reply route an toàn, ghi log và ACK `success` để loại bỏ poison message; không dùng ACK `failed` cho lỗi input vĩnh viễn vì Broker có thể redeliver.
- Không ACK khi việc gửi Error Response thất bại hoặc gặp lỗi hạ tầng/transient.

Các lỗi hạ tầng/transient không thể tạo một response đáng tin cậy (ví dụ Broker send failure hoặc lỗi network trong lúc xử lý) không được ACK. ACK `success` ở đây xác nhận message đã được xử lý hoặc loại bỏ có chủ đích ở tầng transport, không xác nhận business operation thành công.

Cơ chế lưu trạng thái đã xử lý và replay business result khi ACK thất bại phải dựa trên TV4 ProcessedRequest/Idempotency Contract; TV3 không tự tạo persistence riêng.

## 8. Retry và Failure Handling

### 8.1. Retry

Chỉ retry lỗi transient phù hợp và phải có giới hạn. Với Direct HTTP Agent-to-Agent invocation, cấu hình theo phạm vi hiện tại:

- `EXTERNAL_AGENT_TIMEOUT=3` giây (có thể điều chỉnh theo môi trường).
- `MAX_RETRIES=2` lần retry sau lần gọi đầu tiên.
- Backoff: `0.5s`, sau đó `1.0s`.
- Retry network timeout / request transport errors và HTTP `502`, `503`, `504`.
- Không retry HTTP `4xx` terminal, invalid response hoặc lỗi validation.
- Chỉ retry POST khi có `Idempotency-Key`; giữ nguyên key, `conversation_id` và `trace_id` qua các lần thử. Mỗi lần gửi có `message_id` mới để phân biệt từng transport attempt.

Đối với Broker `POST /send` và ACK, không tự retry mù khi timeout/network error vì request có thể đã được Broker chấp nhận; giữ nguyên message chưa ACK để Broker redeliver và dựa vào TV4 durable idempotency cho side effect. HTTP `401` được refresh token và retry đúng một lần theo Broker contract; `403` không retry.

Khi retry:

- Giữ nguyên business `Idempotency-Key` đối với cùng side-effect operation.
- Message gửi mới phải tuân thủ quy tắc Message ID của workflow.
- Giữ nguyên `conversation_id` và `trace_id` trong cùng workflow.

### 8.2. Authentication Errors

| HTTP Status | Ý nghĩa |
|---|---|
| `401` | Thiếu Bearer Token, token không hợp lệ, hết hạn hoặc sai audience/issuer |
| `403` | Token thiếu scope hoặc danh tính `sub` không khớp `from` / `agent_id` |
| `503` | Broker không thể tải JWKS khi cache đã hết hạn và Identity không khả dụng |

Xử lý:

- `401`: kiểm tra token và lấy token mới nếu phù hợp.
- `403`: không retry mù; kiểm tra scope và Agent ID.
- `503`: xử lý như lỗi hạ tầng tạm thời, retry có giới hạn.

### 8.3. Other Broker Errors

| Tình huống | Hướng xử lý |
|---|---|
| `404` khi Send | Kiểm tra Agent ID đích và trạng thái đăng ký |
| `202` khi Send | Broker đã nhận message, chưa chứng minh xử lý xong |
| Receive không có message | Tiếp tục polling theo chính sách |
| Network timeout | Retry có giới hạn |
| ACK thất bại | Có khả năng duplicate delivery |
| Invalid Envelope | Từ chối xử lý theo Error Model và chính sách ACK đã thống nhất |

## 9. Observability và Security

### 9.1. Logging

Tối thiểu ghi nhận:

- `trace_id`
- `message_id`
- `conversation_id`
- `operation`
- `agent_id`
- `from_agent_id` / `to_agent_id` khi có trong transport envelope
- `agent_path` ở log xử lý workflow
- `latency_ms`
- `retry_count`
- `http_status`
- `outcome` / `error`
- `message_count` cho receive batch

Theo dõi các thao tác:

- `send`
- `receive`
- `ack`
- `token_acquisition`

Ghi nhận danh tính sender đã được Broker xác minh nếu thông tin này được trả về qua contract của hạ tầng. Không suy diễn `sub` từ dữ liệu chưa được xác minh.

### 9.2. Sensitive Information

Tuyệt đối không ghi vào log, trace hoặc error payload:

- Authorization header.
- JWT thô.
- `client_secret`.
- Ownership credential.
- Join Token.

Không commit credential hoặc file cấu hình bí mật vào Git repository.

## 10. Ownership

| Thành phần | Owner |
|---|---|
| Broker Worker | TV3 |
| Broker Send / Receive / ACK | TV3 |
| JWT acquisition / lifecycle | TV3 |
| Polling | TV3 |
| Message validation / dispatch | TV3 |
| Response correlation | TV3 |
| Communication retry | TV3 |
| Trace propagation | TV3 |
| Business processing | TV2 / TV4 theo module |
| Idempotency persistence | TV4 |
| At-most-one side effect | TV4 |

TV3 không thay thế business logic của TV2 hoặc transaction correctness của TV4.

## 11. Pending Owner Confirmation

Các điểm sau cần xác nhận trước khi hoàn tất implementation:

1. Broker có chấp nhận đầy đủ các trường mở rộng `conversation_id`, `trace_id`, `reply_to` trong transport payload hay không.
2. Quy tắc lưu trạng thái đã xử lý và replay response khi ACK thất bại.
3. Chính sách ACK đối với message có invalid envelope hoặc business processing thất bại.
4. Retry policy cụ thể cho Broker Worker.
5. Polling worker concurrency và shutdown behavior.
6. Broker URL và cấu hình môi trường thực tế.
7. Cách phối hợp Message ID với Idempotency-Key khi retry.

Các điểm chưa xác nhận không được tự ý biến thành yêu cầu bắt buộc của Broker API.