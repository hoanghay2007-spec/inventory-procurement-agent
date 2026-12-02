# AGENT COMMUNICATION ARCHITECTURE

## 1. Mục đích

Tài liệu mô tả mô hình giao tiếp giữa Inventory & Procurement Planning Agent với Client, Registry, Message Broker và External Agents.

Mục tiêu:

- Thống nhất Communication Model toàn hệ thống.
- Phân biệt Direct Communication và Indirect Communication.
- Xác định vai trò của HTTP, Message Broker và Registry.
- Thống nhất hai luồng tiếp nhận request.
- Xác định ranh giới giữa các Agent.
- Đảm bảo Timeout, Retry, Idempotency và Observability được xử lý nhất quán.

Tài liệu này định nghĩa kiến trúc và nguyên tắc tích hợp, không thay thế API Contract, Message Envelope hoặc hướng dẫn triển khai của từng module.

## 2. Communication Model

Hệ thống sử dụng kết hợp hai mô hình:

### 2.1. Direct Communication

Agent giao tiếp trực tiếp thông qua HTTP/JSON.

Đặc điểm:

- Sender gọi trực tiếp endpoint của Receiver.
- Receiver xử lý request và trả HTTP Response.
- Phù hợp với request-response cần kết quả ngay.
- Endpoint của Agent phải reachable từ máy gọi.

Các trường hợp sử dụng:

- Client gọi Inventory Agent.
- Inventory Agent gọi External Agent theo Supplier Offer flow.
- Các business request cần kết quả đồng bộ.

### 2.2. Indirect Communication

Agent giao tiếp gián tiếp thông qua Message Broker.

Đặc điểm:

- Sender gửi message tới Broker.
- Broker tiếp nhận và lưu message vào hàng đợi.
- Receiver lấy message thông qua receive API.
- Receiver gửi ACK sau khi xử lý.
- Sender và Receiver không cần hoạt động đồng thời tại thời điểm gửi.

Các trường hợp sử dụng:

- Agent gửi command/message bất đồng bộ.
- Agent nhận request từ Base/Agent thông qua Broker.
- Các workflow cần message queue và ACK.

### 2.3. Vai trò của từng thành phần

| Thành phần | Vai trò |
|---|---|
| Client | Gửi request tới Inventory Agent |
| Inventory Agent | Điều phối business workflow |
| Registry | Đăng ký và khám phá Agent |
| Message Broker | Vận chuyển message bất đồng bộ |
| External Agent | Cung cấp capability/dịch vụ riêng |
| Inventory Database | Lưu trạng thái Inventory và Reservation |

Registry không vận chuyển business message.

Message Broker không thực hiện Service Discovery.

External Agent không truy cập trực tiếp Inventory Database.

## 3. High-Level Architecture

```mermaid
flowchart TB
    C[Client]
    BASE[Base / External Agent]
    R[Agent Registry]
    B[Message Broker]

    subgraph IA[Inventory & Procurement Planning Agent]
        API[HTTP API: POST /agent]
        WORKER[Broker Receive Worker]
        CORE[Agent Core / Dispatcher]
        AI[AI / NLU]
        INV[Inventory / Reservation]
        PROC[Procurement Planner]
        DB[(Inventory Database)]

        API --> CORE
        WORKER --> CORE
        CORE --> AI
        CORE --> INV
        CORE --> PROC
        INV --> DB
    end

    SUP[Supplier / External Agent]

    C -->|HTTP / JSON| API
    BASE -->|HTTP / JSON| API
    BASE -->|Async Message| B
    B -->|Receive / Poll| WORKER

    API -->|Register / Discover| R
    CORE -->|Discover Agent| R
    PROC -->|HTTP / JSON| SUP
    CORE -->|Send / ACK| B
```

Hai ingress đi vào cùng Agent Core:

1. HTTP API nhận request trực tiếp.
2. Broker Receive Worker nhận message từ Broker.

Cả hai ingress phải sử dụng chung business dispatcher và contract xử lý request. Không tạo một bộ business logic riêng cho Broker.

## 4. Ingress Flow

### 4.1. Direct HTTP Ingress

Luồng xử lý:

```mermaid
sequenceDiagram
    participant C as Client / External Agent
    participant API as Inventory Agent API
    participant CORE as Agent Core
    participant M as Business Modules

    C->>API: POST /agent
    API->>API: Validate Message Envelope
    API->>CORE: Dispatch Request
    CORE->>M: Execute Capability
    M-->>CORE: Business Result
    CORE-->>API: Response
    API-->>C: HTTP Response
```

Quy định:

- Endpoint chính: `POST /agent`.
- Health endpoint: `GET /health`.
- Request body sử dụng Message Envelope.
- API thực hiện validation trước khi dispatch.
- Agent Core chịu trách nhiệm điều phối capability.
- Response tuân theo API Contract.

### 4.2. Broker Ingress

Broker ingress được sử dụng khi Inventory Agent nhận message bất đồng bộ từ Base/External Agent.

Luồng xử lý:

```mermaid
sequenceDiagram
    participant S as Sender Agent
    participant B as Message Broker
    participant W as Inventory Receive Worker
    participant CORE as Agent Core
    participant M as Business Modules

    S->>B: POST /send
    B-->>S: 202 Accepted

    W->>B: GET /receive?agent_id=...
    B-->>W: Message Envelope

    W->>W: Validate / Deduplicate
    W->>CORE: Dispatch Message
    CORE->>M: Execute Capability
    M-->>CORE: Business Result
    CORE-->>W: Processing Result

    W->>B: POST /messages/{message_id}/ack
    B-->>W: ACK Response
```

Quy định:

- Sender gửi message bằng `POST /send`.
- `202 Accepted` chỉ xác nhận Broker đã tiếp nhận message, không có nghĩa Receiver đã xử lý xong.
- Inventory Agent sử dụng `GET /receive?agent_id=...&wait=20` để lấy message.
- Worker dispatch message vào Agent Core.
- Sau khi xử lý, Worker gửi ACK bằng `POST /messages/{message_id}/ack`.
- Worker phải xử lý duplicate delivery.
- Message không được coi là xử lý thành công chỉ vì đã được lấy khỏi Broker.

ACK status:

```json
{
  "agent_id": "inventory-agent",
  "status": "success"
}
```

Nếu xử lý thất bại, sử dụng status `failed` theo Broker Contract.

Broker có thể giao message lại khi chưa nhận được ACK. Vì vậy, receiver cần có cơ chế deduplication phù hợp.

## 5. Communication Protocol

### 5.1. HTTP/JSON

HTTP/JSON là protocol chính cho Direct Business Communication.

Core endpoint:

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/agent` | Nhận và xử lý Agent Request |
| GET | `/health` | Health Check |

External Agent phải cung cấp endpoint phù hợp với capability được công bố trong Agent Card.

Không sử dụng direct function call giữa các Agent độc lập.

### 5.2. Message Broker

Các API Broker được sử dụng:

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/send` | Gửi message |
| GET | `/receive?agent_id=...&wait=20` | Nhận message |
| POST | `/messages/{message_id}/ack` | Xác nhận xử lý |

Message gửi qua Broker phải tuân theo Broker Infrastructure Contract.

Không tự tạo endpoint Broker mới.

### 5.3. Message Envelope

HTTP Agent Request sử dụng Message Envelope đã thống nhất trong:

`docs/contracts/message-envelope.md`

Các trường định danh quan trọng:

- `message_id`
- `conversation_id`
- `trace_id`
- `from`
- `to`
- `type`
- `payload`

Các field bổ sung như `reply_to` và `timestamp` tuân theo quyết định trong Message Envelope Contract.

Không định nghĩa Message Envelope thứ hai trong tài liệu này.

## 6. Service Discovery

Trước khi gọi External Agent, Inventory Agent cần xác định Agent phù hợp.

Discovery flow:

```text
Discover by Capability
          |
          v
      Registry
          |
          v
       Agent Card
          |
          v
    Resolve Endpoint
          |
          v
     Call External Agent
          |
          v
    Validate Response
```

Quy định:

- Sử dụng Registry Infrastructure của lớp.
- Không tự xây một Registry riêng.
- Discovery dựa trên capability.
- Endpoint lấy từ Agent Card.
- Endpoint phải reachable từ máy gọi.
- Không sử dụng `localhost` hoặc `127.0.0.1` làm endpoint cho Agent cần được gọi từ máy khác.

Khi Registry tạm thời unavailable, có thể sử dụng Agent Card cache theo chiến lược của ứng dụng nếu đã có dữ liệu hợp lệ.

Cached Agent Card không chứng minh endpoint vẫn hoạt động. Request vẫn cần timeout và xử lý lỗi mạng.

Chi tiết nằm trong:

`docs/contracts/registry-integration.md`

## 7. Synchronous và Asynchronous Communication

| Tiêu chí | Direct HTTP | Message Broker |
|---|---|---|
| Communication | Direct | Indirect |
| Processing | Thường đồng bộ | Bất đồng bộ |
| Sender nhận kết quả | HTTP Response | Broker Accepted / response message riêng nếu workflow cần |
| Receiver offline | Request có thể thất bại | Message có thể chờ trong queue |
| Acknowledgement | HTTP Response | ACK API |
| Duplicate handling | Theo operation và Idempotency | Receiver phải xử lý duplicate delivery |

Quy tắc lựa chọn:

- Dùng HTTP khi cần request-response trực tiếp.
- Dùng Broker khi cần gửi message bất đồng bộ.
- Không dùng Broker chỉ để thay thế một HTTP call đơn giản mà không có nhu cầu bất đồng bộ.
- Không giả định `202 Accepted` tương đương business operation thành công.

## 8. Reliability và Failure Handling

### 8.1. Timeout

Mọi network call cần có timeout phù hợp.

Timeout chỉ cho biết chưa nhận được response trong khoảng thời gian quy định, không chứng minh Receiver đã crash hoặc chưa thực hiện side effect.

### 8.2. Retry

Chỉ retry các lỗi transient đã được xác định, ví dụ:

- `TIMEOUT`
- `AGENT_UNAVAILABLE`

Không retry business validation error hoặc business infeasibility.

Retry policy chung của prototype:

- Tối đa 3 lần retry.
- Sử dụng Exponential Backoff.
- Không retry vô hạn.
- Retry cùng business operation phải giữ nguyên Idempotency-Key nếu operation có side effect.

### 8.3. Duplicate Message

Broker có thể giao lại message nếu chưa nhận ACK.

Receiver phải phân biệt:

- `message_id`: định danh message.
- `Idempotency-Key`: định danh business operation cần bảo vệ khỏi side effect lặp.

Không dùng hai giá trị này thay thế cho nhau.

### 8.4. Partial Failure

Một External Agent unavailable không nhất thiết làm toàn bộ workflow thất bại.

Nếu Inventory Agent vẫn có kết quả hữu ích, có thể trả `PARTIAL` theo API Contract.

Không che giấu lỗi dependency; phải ghi nhận dependency và nguyên nhân thất bại.

### 8.5. Out-of-Scope Reliability Mechanisms

Prototype không yêu cầu triển khai:

- Circuit Breaker.
- Distributed Lock.
- Message Replication.
- Custom Message Broker.
- Custom Service Registry.

Không mô tả các cơ chế trên như tính năng đã triển khai nếu hệ thống không thực sự có chúng.

## 9. Idempotency và Transaction Boundary

Communication Layer và Business Correctness Layer có trách nhiệm khác nhau.

| Layer | Responsibility | Owner |
|---|---|---|
| Communication | Timeout, Retry, Message Delivery | TV3 |
| Business Correctness | Deduplication, Replay, Conflict, Rollback | TV4 |

Quy tắc:

- TV3 giữ nguyên Idempotency-Key khi retry cùng business operation.
- TV4 chịu trách nhiệm lưu trữ key, request hash và response.
- Same key + same payload: replay kết quả đã lưu.
- Same key + different payload: `IDEMPOTENCY_CONFLICT`.
- Concurrent same key: tối đa một business side effect.

Không giữ Database Transaction mở trong lúc gọi Registry, LLM, Broker hoặc External Agent.

Chi tiết nằm trong:

`docs/contracts/idempotency.md`

## 10. Observability và Trace Propagation

Một workflow có thể đi qua nhiều Agent và nhiều communication channel.

Do đó phải duy trì khả năng reconstruct workflow end-to-end.

Các định danh:

| Field | Ý nghĩa |
|---|---|
| `trace_id` | Theo dõi toàn bộ workflow |
| `conversation_id` | Nhóm các message trong cùng conversation |
| `message_id` | Định danh từng message |
| `reply_to` | Liên kết response với request |

Quy tắc:

- HTTP communication truyền trace theo cơ chế đã thống nhất.
- Broker message mang `trace_id`.
- Retry tạo `message_id` mới nhưng giữ `trace_id` và `conversation_id` của workflow.
- Ghi nhận Agent path, operation, latency, retry_count và error.
- Không ghi JWT, Authorization header, client_secret, ownership credential hoặc Join Token vào log.

Chi tiết nằm trong:

`docs/contracts/observability.md`

## 11. Security Boundary

Các Agent giao tiếp qua network nhưng không chia sẻ trực tiếp Database.

Quy định:

- Inventory Database chỉ thuộc quyền quản lý của Inventory Agent.
- External Agent không truy cập trực tiếp Inventory Database.
- Broker authentication tuân theo Identity Infrastructure.
- Broker request phải sử dụng Bearer Token và scope tương ứng.
- Registry ownership credential và Join Token không được đưa vào source code hoặc log.
- Không tự xây Authentication Protocol thay thế Identity Infrastructure.

Broker authentication scopes theo tài liệu hạ tầng:

- `broker:send`
- `broker:receive`
- `broker:ack`

Broker audience:

`urn:mi4304:staging:broker`

Identity integration cho các business endpoint khác chỉ thực hiện theo yêu cầu chính thức của hạ tầng lớp.

## 12. Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Client gọi Inventory Agent qua API; hiển thị kết quả |
| TV2 | AI/NLU, Product Substitution, Procurement, Knowledge Logic |
| TV3 | Agent Core, HTTP API, Broker, Registry, Discovery, Communication, Retry, Tracing |
| TV4 | Inventory, Reservation, Database, Transaction, Idempotency Persistence |

Nguyên tắc:

- TV3 không viết thay business logic của TV2.
- TV3 không tự thay đổi Inventory/Reservation correctness của TV4.
- TV1 không gọi Database trực tiếp.
- Các module giao tiếp thông qua contract đã thống nhất.
- Thay đổi shared contract phải được Owner liên quan xác nhận.

## 13. Test và Acceptance Criteria

### Direct HTTP

- Client gọi `POST /agent` thành công.
- Agent trả response đúng Message Envelope.
- External Agent được gọi qua endpoint reachable.
- Invalid response được phát hiện.
- Timeout được xử lý đúng.

### Broker

- Sender gửi message và nhận `202 Accepted`.
- Receiver lấy được message qua `/receive`.
- Receiver dispatch message vào Agent Core.
- Receiver ACK sau khi xử lý.
- Duplicate delivery không tạo side effect lặp.
- Receiver xử lý được tình huống Broker unavailable.

### Registry

- Agent đăng ký thành công.
- Discovery tìm được Agent theo capability.
- Endpoint resolve đúng.
- Agent offline được xử lý phù hợp.
- Cached Agent Card không được coi là bằng chứng Agent đang online.

### Reliability và Observability

- Timeout được ghi nhận.
- Retry không thay đổi Idempotency-Key của cùng business operation.
- Trace có thể reconstruct qua nhiều Agent.
- Partial failure không làm mất kết quả hữu ích.
- Không có secret hoặc token trong log.

## 14. Pending Owner Confirmation

Các điểm sau cần xác nhận trong quá trình tích hợp:

1. Cách biểu diễn response bất đồng bộ từ Receiver về Sender khi một Broker workflow cần kết quả trả về.
2. Cơ chế lưu trạng thái xử lý message và deduplication giữa các lần restart.
3. Quy tắc ACK `failed` và chính sách redelivery cụ thể của Broker.
4. Timeout cụ thể cho từng External Agent.
5. Quy tắc xử lý Broker message có Message Envelope không hợp lệ.
6. Chính sách xác thực cho các business endpoint ngoài Broker nếu Identity Infrastructure yêu cầu.

Không tự giả định Broker có exactly-once delivery. Receiver phải thiết kế theo khả năng duplicate delivery và bảo vệ business side effect bằng Idempotency.