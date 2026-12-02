
# MESSAGE ENVELOPE CONTRACT

## 1. Mục đích

Message Envelope là cấu trúc dữ liệu chung để các Agent trao đổi message trong hệ thống Inventory & Procurement Planning Agent.

Các module phải sử dụng thống nhất field name và semantics để có thể phát triển độc lập bằng mock request/mock response.

## 2. Schema chung

Các field tối thiểu theo tài liệu phân công:

| Field | Ý nghĩa |
|---|---|
| `message_id` | Định danh duy nhất của message |
| `conversation_id` | Định danh workflow/conversation |
| `trace_id` | Định danh dùng để theo dõi luồng xử lý xuyên các Agent |
| `from` | Agent gửi message |
| `to` | Agent nhận message |
| `type` | Loại message |
| `payload` | Nội dung nghiệp vụ của message |

Các field bổ sung xuất hiện trong schema tại tài liệu phạm vi:

| Field | Ý nghĩa |
|---|---|
| `reply_to` | `message_id` của message được phản hồi |
| `timestamp` | Thời điểm tạo message |

Lưu ý: `timestamp` xuất hiện trong ví dụ Message Envelope của tài liệu phạm vi nhưng không xuất hiện trong ví dụ API request/response. Tính bắt buộc của field này cần được nhóm xác nhận trước khi triển khai validation cứng.

## 3. Request Message

Request gửi tới Inventory Agent sử dụng Message Envelope trực tiếp trong HTTP body của endpoint `POST /agent`.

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
      "product": "PHY-LAB-01",
      "quantity": 30
    }
  }
}
```

Quy ước:

- `type` có giá trị `request`.
- `message_id` định danh message request.
- `conversation_id` định danh workflow.
- `trace_id` dùng để theo dõi workflow xuyên các Agent.
- `payload.capability` xác định capability cần gọi.
- `payload.input` chứa dữ liệu đầu vào theo contract của capability tương ứng.

## 4. Response Message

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

Quy ước:

- `type` có giá trị `response`.
- `message_id` của response là một ID mới.
- `reply_to` tham chiếu `message_id` của request tương ứng.
- `conversation_id` được giữ nguyên.
- `trace_id` được giữ nguyên trong cùng workflow.
- `from` và `to` phản ánh chiều giao tiếp của response.
- `status` chỉ sử dụng các giá trị đã thống nhất: `SUCCESS`, `PARTIAL`, `ERROR`.

## 5. Response Status

| Status | Ý nghĩa |
|---|---|
| `SUCCESS` | Request được xử lý thành công |
| `PARTIAL` | Có kết quả hữu ích nhưng một phần workflow không hoàn tất |
| `ERROR` | Request không thể hoàn tất theo quy tắc nghiệp vụ hoặc hệ thống |

Ví dụ PARTIAL:

Supplier Agent không khả dụng nhưng Inventory Agent vẫn có thể trả Availability, shortage và warning.

Không tự bổ sung status mới nếu chưa được cả nhóm thống nhất.

## 6. Retry Semantics

Khi retry cùng một business operation:

| Field | Quy tắc |
|---|---|
| `message_id` | Tạo ID mới cho mỗi lần gửi lại |
| `conversation_id` | Giữ nguyên trong cùng workflow |
| `trace_id` | Giữ nguyên trong cùng workflow |
| `Idempotency-Key` | Giữ nguyên đối với side-effect operation |

Retry không đồng nghĩa với Idempotency.

TV3 phụ trách communication reliability và retry. TV4 phụ trách deduplication, replay, conflict và bảo đảm at-most-one side effect.

`Idempotency-Key` được truyền qua HTTP Header theo contract Idempotency, không tự thêm thành field trong Message Envelope.

## 7. Quy tắc sử dụng

1. Không tự ý đổi tên các field đã thống nhất.
2. Không dùng `message_id` thay cho `conversation_id` hoặc `trace_id`.
3. Response phải tham chiếu request tương ứng qua `reply_to`.
4. Retry phải tạo `message_id` mới.
5. Không thay đổi `conversation_id` và `trace_id` trong cùng workflow.
6. Payload phải tuân thủ schema của capability tương ứng.
7. Không đưa business logic riêng của module vào định nghĩa Message Envelope.

## 8. Ownership

| Thành viên | Trách nhiệm liên quan |
|---|---|
| TV1 | Tạo request và xử lý response từ Client |
| TV2 | Xây dựng payload nghiệp vụ AI, Substitution và Procurement |
| TV3 | Agent protocol, Message Envelope, communication và tracing |
| TV4 | Xử lý nghiệp vụ Inventory/Reservation nhận từ Agent Core |

Các thay đổi ảnh hưởng đến Message Envelope phải được các Owner liên quan thống nhất trước khi merge.

## 9. Nội dung cần xác nhận trước khi đóng băng contract

- [ ] `timestamp` có bắt buộc trong mọi Message Envelope hay không?
- [ ] Request phải truyền `reply_to: null` hay được phép bỏ qua field này?

Không tự quyết định hai nội dung trên trong implementation.
