
# Observability Contract

## 1. Mục đích

Quy định các thông tin Logging và Distributed Tracing tối thiểu để theo dõi hoạt động của Inventory & Procurement Planning Agent trong Distributed Agent Network.

Mục tiêu:

- Theo dõi một Request xuyên suốt nhiều Agent.
- Xác định Agent hoặc bước xử lý gây lỗi.
- Theo dõi Latency và Retry.
- Hỗ trợ kiểm thử Failure Handling và Recovery.
- Không làm lộ thông tin xác thực trong Log.

TV3 là Owner của Observability Integration.

## 2. Phạm vi

Observability trong phạm vi đồ án gồm:

- Structured Logging.
- Trace Propagation.
- Theo dõi Message và Agent path.
- Ghi nhận Latency, Retry và Error.
- Health Check phục vụ kiểm tra trạng thái Service.

Không mặc định triển khai:
- Full Monitoring Dashboard.
- Alerting Platform.
- Distributed Metrics Storage.
- Trace Visualization Platform.

Đây không phải yêu cầu bắt buộc của phạm vi hiện tại.

## 3. Trace Context

Các định danh được sử dụng:

| Field | Ý nghĩa |
|---|---|
| `trace_id` | Định danh toàn bộ Distributed Workflow |
| `message_id` | Định danh một Message |
| `conversation_id` | Liên kết các Message trong cùng Conversation |
| `X-Trace-Id` | HTTP Header truyền Trace ID giữa các Service |

Quy tắc:

- Một Workflow giữ nguyên `trace_id` khi đi qua nhiều Agent.
- Mỗi Message có `message_id` riêng.
- Khi gọi Agent khác qua HTTP, truyền `X-Trace-Id`.
- Khi gửi Message qua Broker, truyền `trace_id` trong Message Envelope.
- Khi retry cùng Workflow, giữ nguyên `trace_id`.
- Không dùng `message_id` thay thế `trace_id`.

## 4. Structured Logging

Log cần có tối thiểu các thông tin sau:

| Field | Ý nghĩa |
|---|---|
| `timestamp` | Thời điểm ghi Log |
| `trace_id` | Trace của Workflow |
| `message_id` | Message liên quan nếu có |
| `operation` | Tên thao tác |
| `agent_id` | Agent thực hiện |
| `agent_path` | Đường đi qua các Agent |
| `latency` | Thời gian xử lý |
| `retry_count` | Số lần Retry |
| `status` | Kết quả xử lý |
| `error` | Thông tin lỗi nếu có |
| `http_status` | HTTP Status Code nếu có |

Các trường trên là đề xuất cấu trúc Log chung của nhóm. Không phải tất cả trường đều bắt buộc xuất hiện trong mọi Log Record.

Ví dụ:

```json
{
  "timestamp": "2026-12-02T09:00:00Z",
  "trace_id": "trace-001",
  "message_id": "msg-001",
  "operation": "check_availability",
  "agent_id": "inventory-procurement-agent",
  "agent_path": [
    "client",
    "inventory-procurement-agent"
  ],
  "latency": 125,
  "retry_count": 0,
  "status": "SUCCESS",
  "http_status": 200,
  "error": null
}
```

Đơn vị của `latency` cần được thống nhất trong implementation. Đề xuất sử dụng milliseconds.

## 5. Operation Logging

Các thao tác cần được ghi nhận khi có thực hiện:

### 5.1. Inventory Agent

- `process_inventory_request`
- `search_product`
- `check_availability`
- `reserve_stock`
- `fulfill_reservation`
- `cancel_reservation`

### 5.2. Distributed Integration

- `register`
- `discovery`
- `send`
- `receive`
- `ack`
- `retry`
- `agent_call`

### 5.3. Authentication và Identity

Khi tích hợp các thao tác xác thực, chỉ ghi nhận kết quả và danh tính đã xác minh theo hướng dẫn Infra.

Không ghi Token hoặc credential vào Log.

## 6. Trace Propagation

### 6.1. HTTP Communication

Request giữa các Agent truyền Trace ID bằng Header:

```http
X-Trace-Id: trace-001
```

Agent nhận cần:

1. Đọc `X-Trace-Id`.
2. Tiếp tục sử dụng Trace ID của Workflow.
3. Ghi Trace ID vào Log.
4. Truyền tiếp khi gọi Agent khác.
5. Không tự tạo Trace ID mới giữa một Workflow đang tiếp diễn.

Nếu Request đầu vào không có Trace ID, cách sinh mới và định dạng Trace ID cần được TV3 thống nhất trong implementation.

### 6.2. Broker Communication

Message gửi qua Broker phải giữ `trace_id` trong Message Envelope.

Receiver sử dụng cùng Trace ID khi:

- Ghi Log nhận Message.
- Xử lý Payload.
- Gửi ACK.
- Gửi Response hoặc Message tiếp theo trong cùng Workflow.

`message_id` được dùng để đối chiếu Message cụ thể.

### 6.3. Agent Path

Ví dụ:

```text
Client
  |
  v
Inventory Agent
  |
  v
AI/NLU Agent
  |
  v
Inventory Agent
  |
  v
Supplier Agent
```

Các Agent tham gia cần ghi nhận cùng `trace_id` để có thể tái dựng đường đi của Workflow.

## 7. Latency và Retry

Các thông tin cần theo dõi:

- Latency của từng operation.
- Latency khi gọi External Agent.
- Retry count.
- Agent gây Timeout hoặc Unavailable.
- Kết quả cuối cùng sau Retry.

Không cộng dồn Latency của nhiều lần Retry thành Latency của một lần gọi nếu cần phân tích từng attempt.

Đề xuất ghi nhận từng attempt riêng biệt để phân biệt:
- Thời gian xử lý thực tế.
- Thời gian chờ mạng.
- Thời gian chờ Retry.

## 8. Error Logging

Khi xảy ra lỗi, Log cần hỗ trợ xác định:

- `trace_id`
- `message_id` nếu có
- `operation`
- `agent_id`
- `error_code`
- `error`
- `http_status` nếu có
- `retry_count`

Error Code phải tuân thủ Error Model Contract.

Không tự tạo Error Code mới chỉ để phục vụ Logging.

Không ghi toàn bộ Request Payload nếu Payload có thể chứa dữ liệu nhạy cảm hoặc thông tin xác thực.

## 9. Security Requirements

Tuyệt đối không ghi các thông tin sau vào Log, Trace hoặc Error Payload:

- `Authorization` Header.
- JWT thô.
- `client_secret`.
- Ownership credential.
- `join_token`.

Theo Infra Guide, Broker Log cần ghi nhận `sub` đã xác minh, tên thao tác (`provision`, `send`, `receive`, `ack`) và HTTP Status Code.

Chỉ ghi danh tính đã xác minh, không ghi thông tin bí mật dùng để chứng minh danh tính.

## 10. Health Check

Inventory Agent cung cấp:

```http
GET /health
```

Health Check dùng để kiểm tra Service có phản hồi hay không.

Phân biệt:

- Health Check: kiểm tra trạng thái Service.
- Registry Status: trạng thái Agent được Registry quản lý.
- Broker Health: trạng thái Message Broker.

Một Health Check thành công không chứng minh mọi External Agent hoặc Dependency đều đang hoạt động.

Không tự thay đổi endpoint `/health` của Inventory Agent.

## 11. Module Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Hiển thị lỗi và trạng thái xử lý cần thiết cho Client |
| TV2 | Cung cấp thông tin lỗi nghiệp vụ từ AI, Substitution và Procurement |
| TV3 | Logging, Trace Propagation, Agent Path, Latency, Retry và Distributed Integration |
| TV4 | Cung cấp kết quả và lỗi từ Inventory, Reservation, Transaction |

TV3 chịu trách nhiệm tích hợp Observability ở tầng Agent và Network.

TV4 không phải triển khai Distributed Tracing thay TV3; TV4 cần cung cấp thông tin operation và kết quả xử lý để TV3 có thể ghi nhận.

## 12. Required Integration Tests

Các trường hợp cần kiểm thử:

1. Request có Trace ID được ghi nhận tại Inventory Agent.
2. Trace ID được truyền qua HTTP giữa các Agent.
3. Trace ID được giữ trong Message gửi qua Broker.
4. Có thể đối chiếu Message bằng `message_id`.
5. Agent Path được ghi nhận khi Workflow đi qua nhiều Agent.
6. Latency được ghi nhận.
7. Retry Count được ghi nhận khi xảy ra Retry.
8. Error được liên kết với Trace ID.
9. Có thể tái dựng một Request end-to-end từ Log.
10. Log không chứa JWT hoặc credential.
11. Health Check phản hồi đúng endpoint.
12. Có thể phân biệt lỗi của Inventory Agent và lỗi từ External Agent.

## 13. Pending Owner Confirmation

Các nội dung cần TV3 và Infra Team xác nhận:

1. Schema Structured Log chính thức.
2. Định dạng và cách sinh `trace_id`.
3. Đơn vị và cách đo `latency`.
4. Cấu hình Log Collector và Observability Endpoint.
5. Có yêu cầu Metrics cụ thể hay chỉ cần Log và Trace.
6. Có sử dụng Distributed Tracing SDK hay không.
7. Cách lưu và truy vấn Trace phục vụ Demo.
8. Quy tắc Masking dữ liệu nghiệp vụ nhạy cảm.

Không tự đặt endpoint, port, Metrics Name hoặc cấu hình Observability khi tài liệu Infra chưa quy định.
