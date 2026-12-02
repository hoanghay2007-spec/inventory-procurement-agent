
# Broker Integration Contract

## 1. Mục đích

Tài liệu quy định cách Inventory Agent tích hợp Message Broker trong Distributed Agent Network.

Broker hỗ trợ:

- Gửi Message giữa các Agent.
- Nhận Message thông qua cơ chế Polling.
- ACK sau khi xử lý Message.
- Giữ Message khi Agent nhận tạm thời offline.
- Retry khi xử lý Message thất bại.
- Hỗ trợ Trace thông qua `trace_id` và `message_id`.

TV3 là Owner của Broker Integration và Agent-to-Agent Communication.

## 2. Phạm vi sử dụng

Broker được sử dụng cho giao tiếp bất đồng bộ giữa các Agent khi phù hợp.

Phân biệt hai cơ chế:

| Cơ chế | Mục đích |
|---|---|
| HTTP Request/Response | Giao tiếp trực tiếp, cần kết quả ngay |
| Broker Messaging | Gửi Message bất đồng bộ, Agent nhận có thể xử lý sau |

Trong phạm vi hiện tại:

- HTTP/JSON vẫn là giao tiếp trực tiếp chính của Inventory Agent API.
- Broker được tích hợp để gửi và nhận Message giữa các Agent.
- Supplier Offer hiện sử dụng HTTP Request/Response theo quyết định tích hợp của nhóm.

Không chuyển toàn bộ API nghiệp vụ sang Broker nếu chưa có thống nhất.

## 3. Broker API

Theo tài liệu Broker, Agent cần sử dụng ba API chính:

| HTTP Method | Endpoint | Chức năng |
|---|---|---|
| POST | `/send` | Gửi Message |
| GET | `/receive` | Nhận Message |
| POST | `/messages/{message_id}/ack` | ACK Message |

### 3.1. Send Message

Endpoint:

```http
POST /send
```

Request sử dụng JSON, bao gồm các trường:

- `message_id`
- `timestamp`
- `from`
- `to`
- `type`
- `payload`

Ví dụ:

```json
{
  "message_id": "msg-001",
  "timestamp": "2026-12-02T09:00:00Z",
  "from": "inventory-procurement-agent",
  "to": "team-05-summary",
  "type": "request",
  "payload": {
    "text": "Sample asynchronous task"
  }
}
```

Response thành công:

```text
HTTP 202 Accepted
```

Ý nghĩa:

Broker đã tiếp nhận Message.

`202 Accepted` không có nghĩa Agent nhận đã xử lý xong Message.

Payload bên trong do các Agent gửi và nhận tự thống nhất. Broker chỉ chịu trách nhiệm chuyển Message, không xử lý business logic trong Payload.

### 3.2. Receive Message

Endpoint:

```http
GET /receive?agent_id=<agent_id>&wait=20
```

Chức năng:

- Polling Message dành cho Agent nhận.
- Có thể chờ tối đa 20 giây nếu chưa có Message.
- Trả về danh sách Message phù hợp.

Message được gửi tới Agent vẫn có thể được Broker giữ lại khi Agent đang offline và được nhận khi Agent hoạt động trở lại.

### 3.3. ACK Message

Endpoint:

```http
POST /messages/{message_id}/ack
```

Request Body:

```json
{
  "agent_id": "team-08-news",
  "status": "success"
}
```

Hoặc:

```json
{
  "agent_id": "team-08-news",
  "status": "failed"
}
```

Quy tắc:

- ACK `success` sau khi xử lý Message thành công.
- ACK `failed` khi xử lý thất bại theo quy trình của Broker.
- Không ACK `success` trước khi xử lý xong.
- Không tự tạo endpoint ACK khác với Broker Contract.

## 4. Message Envelope

Message gửi qua Broker phải tuân thủ Message Envelope chung của nhóm và các field Broker yêu cầu.

Các field chung của nhóm:

- `message_id`
- `conversation_id`
- `trace_id`
- `from`
- `to`
- `type`
- `payload`

Broker Guide yêu cầu thêm `timestamp` trong Request gửi qua `/send`.

Ví dụ Message:

```json
{
  "message_id": "msg-001",
  "conversation_id": "conv-001",
  "trace_id": "trace-001",
  "timestamp": "2026-12-02T09:00:00Z",
  "from": "inventory-procurement-agent",
  "to": "team-05-summary",
  "type": "request",
  "payload": {
    "text": "Sample asynchronous task"
  }
}
```

Lưu ý:

- `message_id` phải định danh duy nhất một Message.
- `conversation_id` liên kết các Message trong cùng Workflow.
- `trace_id` phục vụ Distributed Tracing.
- `from` là Agent gửi.
- `to` là Agent nhận.
- `type` xác định loại Message.
- `payload` chứa dữ liệu nghiệp vụ.
- `timestamp` tuân theo yêu cầu Broker.

**PENDING OWNER CONFIRMATION:** Cần xác nhận với Broker Team và các Owner về việc `timestamp` có bắt buộc trong Message Envelope chung hay chỉ bắt buộc với Request gửi Broker.

## 5. Message Flow

Luồng giao tiếp cơ bản:

```text
Sender Agent
     |
     | POST /send
     v
Message Broker
     |
     | Store Message
     v
Message Queue
     |
     | GET /receive
     v
Receiver Agent
     |
     | Process Message
     v
Business Handler
     |
     | POST /messages/{message_id}/ack
     v
Message Broker
```

Quy trình:

1. Sender tạo Message với định danh và Payload.
2. Sender gửi Message tới Broker.
3. Broker tiếp nhận và trả `202 Accepted`.
4. Receiver Polling Message.
5. Receiver xử lý Payload.
6. Receiver gửi ACK.
7. Broker ghi nhận kết quả ACK.

## 6. ACK và Duplicate Message

Theo Broker Guide, cùng một Message có thể được gửi lại nếu Broker chưa nhận được ACK.

Vì vậy, Receiver phải có cơ chế xử lý Message trùng.

Quy tắc:

- Một Message có thể được giao nhiều lần.
- Receiver không được giả định Message chỉ đến một lần.
- Receiver cần kiểm tra Message đã được xử lý hay chưa.
- Chỉ xử lý business side effect một lần theo định danh operation phù hợp.
- Gửi ACK theo quy định sau khi xử lý.

Phân biệt:

- `message_id`: định danh Message.
- `Idempotency-Key`: định danh business operation cần chống side effect trùng.

Hai trường này không thay thế nhau.

Cùng một business operation có thể xuất hiện trong các Message khác nhau khi retry, vì vậy chỉ deduplicate bằng `message_id` là chưa đủ cho các operation có side effect.

## 7. Retry và Failure Handling

### 7.1. Sender

Nếu gửi thất bại do mạng hoặc Broker tạm thời không khả dụng:

- Thực hiện retry theo hướng dẫn Broker.
- Không tạo business operation mới chỉ vì lần gửi trước bị lỗi.
- Giữ nguyên định danh business operation và Idempotency Key nếu đang retry cùng operation.

Tài liệu Broker mẫu mô tả cơ chế tự kết nối lại sau khoảng 3 giây.

Không tự áp đặt một Retry Policy khác thay thế cơ chế của Broker khi chưa xác nhận.

### 7.2. Receiver

Nếu xử lý Message thất bại:

- Không ACK `success`.
- Để lỗi được xử lý theo cơ chế Broker.
- Broker mẫu có thể gửi lại Message sau khoảng 5 giây khi Handler phát sinh lỗi.

Không tự giả định mọi Broker implementation đều có cùng thời gian retry.

### 7.3. Agent Offline

Nếu Receiver offline:

- Broker có thể giữ Message.
- Khi Receiver hoạt động lại, Agent tiếp tục Polling.
- Receiver xử lý Message và ACK theo quy định.

Đây là một trường hợp kiểm thử bắt buộc của tích hợp Broker.

## 8. Broker Authentication

Theo `infra-guide.pdf`, Broker sử dụng Identity Token để xác thực và phân quyền.

Thông tin staging:

- Issuer: `https://identity.truongson.dev`
- Audience: `urn:mi4304:staging:broker`
- Scopes:
  - `broker:send`
  - `broker:receive`
  - `broker:ack`

Request được xác thực bằng:

```http
Authorization: Bearer <access_token>
```

Quy tắc:

- Gửi Message cần scope `broker:send`.
- Nhận Message cần scope `broker:receive`.
- ACK cần scope `broker:ack`.
- Token phải có đúng Audience của Broker.
- Không chia sẻ Token giữa các Agent.

Broker kiểm tra danh tính người gửi và người nhận:

- Khi `/send`, `from` phải khớp với `sub` đã xác minh.
- Khi `/receive`, `agent_id` phải khớp với `sub`.
- Khi ACK, `agent_id` phải khớp với `sub` và người nhận đã lưu của Message.

Không tự thay đổi các quy tắc Authentication/Authorization do Infra Team quy định.

## 9. Broker Authentication Errors

Các HTTP status được quy định:

| HTTP Status | Ý nghĩa |
|---|---|
| `401 Unauthorized` | Thiếu Token, chữ ký sai, Token hết hạn, sai Issuer hoặc Audience |
| `403 Forbidden` | Token hợp lệ nhưng thiếu scope hoặc danh tính không khớp |
| `503 Service Unavailable` | Broker không thể tải lại JWKS khi cache đã hết hạn và Identity không khả dụng |

Không retry liên tục lỗi `401` hoặc `403`.

Nếu nhận `503`, có thể xử lý như lỗi tạm thời theo Retry Policy chung.

## 10. Logging và Distributed Tracing

Các thông tin cần được ghi nhận:

- `trace_id`
- `message_id`
- Agent gửi và nhận
- Operation
- HTTP status
- ACK status
- Latency
- Retry count
- Error

Sử dụng `X-Trace-Id`, `trace_id` và `message_id` để nối log giữa các dịch vụ theo hướng dẫn Infra.

Không ghi các thông tin bí mật vào log:

- Authorization Header
- JWT thô
- `client_secret`
- Ownership credential
- Join Token

## 11. Module Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Gửi Request qua API và hiển thị kết quả phù hợp |
| TV2 | Cung cấp Payload nghiệp vụ cho Agent xử lý |
| TV3 | Broker Client, Send/Receive/ACK, Authentication integration, Retry và Trace propagation |
| TV4 | Deduplication và side-effect correctness ở tầng Database khi Message kích hoạt Reservation |

TV3 chịu trách nhiệm giao tiếp mạng và tích hợp Broker.

TV4 chịu trách nhiệm bảo đảm side effect trong Database không bị thực hiện trùng.

## 12. Required Integration Tests

Các trường hợp cần kiểm thử:

1. Send Message thành công, nhận HTTP 202.
2. Receiver Polling và nhận Message.
3. Receiver ACK `success`.
4. Receiver ACK `failed`.
5. Receiver offline rồi online lại và nhận được Message.
6. Message được gửi lại khi Broker chưa nhận ACK.
7. Receiver xử lý Message trùng.
8. Broker tạm thời không khả dụng.
9. Token hết hạn.
10. Token thiếu scope.
11. `from` không khớp `sub`.
12. `agent_id` không khớp `sub` khi Receive hoặc ACK.
13. Trace ID và Message ID được nối xuyên dịch vụ.

## 13. Pending Owner Confirmation

Các nội dung cần TV3 xác nhận trước khi implementation:

1. Broker có được sử dụng cho luồng nghiệp vụ cụ thể nào ngoài tích hợp minh chứng hay không.
2. `timestamp` có bắt buộc trong Message Envelope chung hay chỉ bắt buộc ở `/send`.
3. Cách tích hợp Message Envelope của nhóm với Broker Envelope.
4. Retry Policy chính thức của Broker Client.
5. Cách lưu trạng thái Message đã xử lý ở Receiver.
6. Cách lấy và refresh Identity Token.
7. Cách cấu hình Broker URL theo môi trường.

Không tự ý thay đổi Broker Endpoint, Payload yêu cầu, ACK protocol hoặc Authentication Contract.
