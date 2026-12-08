# Message Broker Onboarding

## 1. Purpose

Hướng dẫn kết nối Inventory Agent với Message Broker chung của lớp.

Broker được sử dụng cho asynchronous communication giữa các Agent.

## 2. Prerequisites

- Agent ID đã được đăng ký.
- Có Broker URL.
- Có Identity credential hợp lệ.
- Đã cấu hình TokenClient theo Identity Infrastructure.
- Có Agent ID của peer.
- Broker endpoint sử dụng HTTPS trong môi trường tích hợp có Auth.

## 3. Environment Configuration

Các biến cần cấu hình:

```env
AGENT_ID=
PEER_AGENT_ID=
BROKER_URL=
AGENT_SECRET_FILE=
IDENTITY_URL=https://identity.truongson.dev
```

`AGENT_SECRET_FILE` trỏ tới file credential riêng tư, không nằm trong Git repository.

## 4. Authentication

Broker sử dụng:

- Issuer: `https://identity.truongson.dev`
- Audience: `urn:mi4304:staging:broker`
- JWKS URL: `https://identity.truongson.dev/.well-known/jwks.json`

Scopes:

| Operation | Required Scope |
|---|---|
| POST /send | `broker:send` |
| GET /receive | `broker:receive` |
| POST /messages/{message_id}/ack | `broker:ack` |

Sử dụng Bearer Token do Identity Infrastructure cấp.

Không tự tạo JWT hoặc hard-code access token.

## 5. Send Message

Endpoint:

```http
POST /send
```

Envelope gửi tối thiểu theo Broker Guide:

```json
{
  "message_id": "message-001",
  "timestamp": "2026-12-02T10:00:00Z",
  "from": "inventory-agent",
  "to": "peer-agent",
  "type": "request",
  "payload": {
    "text": "example"
  }
}
```

Quy tắc:

- `from` phải trùng Agent ID được xác thực trong Token.
- Message phải có `message_id`.
- Gửi đúng endpoint và scope.
- Broker trả `202 Accepted` nghĩa là đã tiếp nhận message.

Không coi 202 là business operation success.

## 6. Receive Message

Endpoint:

```http
GET /receive?agent_id=<AGENT_ID>&wait=20
```

Quy tắc:

- `agent_id` phải trùng danh tính `sub` trong Token.
- Sử dụng scope `broker:receive`.
- Broker có thể chờ tối đa 20 giây khi chưa có message.
- Receiver phải validate message trước khi dispatch.
- Receiver phải xử lý duplicate delivery.

## 7. ACK Message

Endpoint:

```http
POST /messages/{message_id}/ack
```

Body:

```json
{
  "agent_id": "inventory-agent",
  "status": "success"
}
```

`status` sử dụng `success` hoặc `failed` theo Broker Contract.

Quy tắc:

- ACK theo đúng `message_id` đã nhận.
- `agent_id` phải trùng danh tính Token và người nhận của message.
- Chỉ ACK sau khi đã xử lý theo quy tắc của workflow.
- Không ACK success ngay khi vừa nhận message.

## 8. Message Delivery Semantics

Receiver phải chấp nhận khả năng nhận message trùng.

Không giả định exactly-once delivery.

Phân biệt:

- `message_id`: định danh message.
- `Idempotency-Key`: định danh business operation.

Duplicate message không được gây side effect lặp.

Nếu xử lý thất bại, sử dụng ACK status phù hợp theo Broker Contract. Không tự giả định chính sách redelivery ngoài tài liệu Broker.

## 9. Trace Propagation

Broker integration sử dụng:

- `X-Trace-Id`
- `trace_id`
- `message_id`

Không log:

- Authorization header.
- Raw JWT.
- `client_secret`.
- Ownership credential.
- Join Token.

Ghi nhận operation và HTTP status để hỗ trợ debugging.

## 10. Expected HTTP Errors

| HTTP Status | Meaning |
|---|---|
| 401 | Thiếu Token, Token không hợp lệ, hết hạn hoặc sai audience |
| 403 | Thiếu scope hoặc danh tính không khớp |
| 503 | Broker không thể xác minh Token do JWKS unavailable theo điều kiện hạ tầng |

## 11. Integration Test

Kiểm tra luồng:

1. Sender lấy Token hợp lệ.
2. Sender gọi `POST /send`.
3. Broker trả `202`.
4. Receiver lấy Token hợp lệ.
5. Receiver gọi `GET /receive`.
6. Receiver nhận được message.
7. Receiver xử lý message.
8. Receiver gọi ACK.
9. Broker trả kết quả thành công.

Kiểm tra thêm:

- Thiếu Token.
- Sai audience.
- Thiếu scope.
- `from` không khớp `sub`.
- `agent_id` không khớp `sub`.
- Duplicate message.
- Broker unavailable.

## 12. References

- `huong-dan-su-dung-broker.pdf`
- `agent-team-guide.pdf`
- `infra-guide.pdf`
- `docs/contracts/broker-integration.md`
- `docs/contracts/message-envelope.md`
- `docs/contracts/idempotency.md`