# DISTRIBUTED SYSTEM FLOW

## 1. Mục đích

Tài liệu mô tả luồng giao tiếp phân tán của Inventory & Procurement Planning Agent, bao gồm:

- Direct HTTP communication.
- Asynchronous communication qua Message Broker.
- Agent Discovery qua Registry.
- Shared Request Dispatcher.
- Agent-to-Agent communication.
- Response correlation, ACK và xử lý duplicate message.
- Timeout, retry và partial failure.

Inventory Agent là một network service độc lập. Các Agent khác giao tiếp với Inventory Agent qua network, không gọi trực tiếp function nội bộ và không truy cập trực tiếp Inventory Database.

## 2. Tổng quan kiến trúc giao tiếp

Inventory Agent hỗ trợ hai đường tiếp nhận request:

1. Direct HTTP: Client hoặc Agent gọi trực tiếp `POST /agent`.
2. Broker Pull: Base Agent hoặc External Agent gửi message qua Broker; Inventory Agent chủ động polling message bằng `GET /receive`.

Hai đường tiếp nhận cùng chuyển request vào Shared Request Dispatcher để sử dụng chung business processing flow.

```mermaid
flowchart TB
    CLIENT[Frontend / Client]
    BASE[Base Agent / External Agent]

    subgraph INFRA["Shared Infrastructure"]
        REGISTRY[Agent Registry]
        IDENTITY[Identity Service]
        BROKER[Message Broker]
    end

    subgraph INVENTORY["Inventory & Procurement Planning Agent"]
        API[HTTP API: POST /agent]
        WORKER[TV3 Broker Worker]
        DISPATCH[Shared Request Dispatcher]
        AI[TV2: AI / Procurement / Knowledge]
        INV[TV4: Inventory / Reservation]
        DB[(Inventory Database)]
    end

    CLIENT -->|Direct HTTP| API
    BASE -->|Discover Agent| REGISTRY
    BASE -->|POST /send| BROKER

    API --> DISPATCH
    BROKER -->|GET /receive| WORKER
    WORKER --> DISPATCH

    DISPATCH --> AI
    DISPATCH --> INV
    AI --> DISPATCH
    INV --> DB
    INV --> DISPATCH

    DISPATCH -->|HTTP Response| CLIENT
    DISPATCH -->|Response via Broker| WORKER
    WORKER -->|POST /send| BROKER
    BROKER --> BASE

    WORKER -->|ACK original message| BROKER

    INVENTORY -.->|Registration / Discovery| REGISTRY
    INVENTORY -.->|Token acquisition| IDENTITY
```

## 3. Flow A – Direct HTTP Communication

### 3.1. Request flow

Client gửi request trực tiếp đến Inventory Agent:

```text
Client
  |
  | POST /agent
  v
Inventory Agent API
  |
  v
Shared Request Dispatcher
  |
  v
AI / NLU
  |
  v
Structured Request
  |
  v
Inventory Check
  |
  +---- Sufficient Stock
  |       |
  |       +---- Reservation nếu được yêu cầu
  |
  +---- Insufficient Stock
          |
          +---- Substitution nếu được cho phép
          |
          +---- Procurement nếu phù hợp
  |
  v
Final Response
  |
  v
HTTP Response
  |
  v
Client
```

### 3.2. Quy tắc

- API tiếp nhận HTTP request và validate Message Envelope.
- Request được chuyển vào Shared Request Dispatcher.
- Business processing được thực hiện bởi các module tương ứng.
- Inventory Agent trả response cho Client qua HTTP.
- Client không truy cập trực tiếp Database.
- Không gọi function trực tiếp giữa các Agent độc lập.

## 4. Flow B – Broker Pull Communication

### 4.1. Mục đích

Broker Pull cho phép Base Agent hoặc External Agent giao nhiệm vụ cho Inventory Agent theo cơ chế asynchronous messaging.

Inventory Agent không cần cung cấp webhook nhận message từ Broker trong flow này. TV3 triển khai polling worker để chủ động lấy message.

### 4.2. Request flow

```text
Base Agent / External Agent
          |
          | POST /send
          v
     Message Broker
          |
          | GET /receive
          v
  TV3 Broker Worker
          |
          | Validate Message
          v
 Shared Request Dispatcher
          |
          v
   Business Processing
          |
          v
     Final Response
          |
          | POST /send
          v
     Message Broker
          |
          v
 Base Agent / External Agent
```

Sau khi hoàn thành việc xử lý và gửi response theo chính sách đã thống nhất, Broker Worker gửi ACK cho message gốc.

### 4.3. Broker Worker responsibilities

TV3 chịu trách nhiệm:

- Polling message từ Broker.
- Quản lý JWT dùng cho Broker API.
- Gọi `POST /send`.
- Gọi `GET /receive`.
- Gọi `POST /messages/{message_id}/ack`.
- Validate message envelope.
- Chuyển message vào Shared Request Dispatcher.
- Giữ lại correlation fields.
- Gửi response về Agent gửi request.
- Ghi log và propagate Trace ID.
- Xử lý timeout, retry và duplicate delivery ở tầng communication.

Broker Worker không implement business logic của Inventory, Reservation, Substitution hoặc Procurement.

## 5. Shared Request Dispatcher

Shared Request Dispatcher là điểm hội tụ của hai cơ chế tiếp nhận request.

```mermaid
flowchart TD
    HTTP[HTTP Handler]
    BROKER[Broker Worker]
    DISPATCH[Shared Request Dispatcher]
    VALIDATE[Envelope / Request Validation]
    PROCESS[Business Processing]
    RESPONSE[Response Builder]

    HTTP --> DISPATCH
    BROKER --> DISPATCH
    DISPATCH --> VALIDATE
    VALIDATE --> PROCESS
    PROCESS --> RESPONSE

    RESPONSE --> HTTP
    RESPONSE --> BROKER
```

### 5.1. Responsibilities

- Nhận request từ HTTP Handler hoặc Broker Worker.
- Validate request theo contract.
- Chuyển request đến business modules.
- Thu thập kết quả xử lý.
- Tạo response theo API Contract và Message Envelope.
- Giữ các identifier cần thiết cho correlation và tracing.

### 5.2. Nguyên tắc

- Không tạo hai bản business logic cho Direct HTTP và Broker.
- Không để Broker Worker truy cập trực tiếp Inventory Database.
- Không giữ DB transaction trong lúc gọi External Agent hoặc Message Broker.
- Không thay đổi business semantics dựa trên transport mechanism.

## 6. Agent Discovery và External Agent Communication

### 6.1. Registry

Registry chịu trách nhiệm:

- Agent registration.
- Agent status.
- Heartbeat và lifecycle.
- Discovery theo capability.
- Resolve business endpoint.

Registry không phải Message Broker và không chuyển tiếp business request.

### 6.2. Direct Agent-to-Agent Communication

Khi Inventory Agent cần gọi External Agent theo synchronous flow:

```text
Inventory Agent
      |
      | Discover capability
      v
    Registry
      |
      | Agent Card / Endpoint
      v
Inventory Agent
      |
      | HTTP Request
      v
External Agent
      |
      | HTTP Response
      v
Inventory Agent
```

Supplier Offer trong core Procurement Planning sử dụng HTTP trực tiếp sau khi xác định được Supplier Agent phù hợp.

Không thay thế Supplier Offer HTTP flow bằng Broker chỉ vì hệ thống đã tích hợp Broker.

### 6.3. Broker Communication

Broker được sử dụng khi cần asynchronous message delivery giữa các Agent.

- Sender gửi message bằng `POST /send`.
- Receiver lấy message bằng `GET /receive`.
- Receiver xác nhận message bằng ACK.
- Response được gửi bằng một message mới và liên kết với request gốc.

## 7. Message Correlation và Trace Propagation

Các identifier có vai trò khác nhau:

| Field | Ý nghĩa |
|---|---|
| `message_id` | Định danh một message |
| `conversation_id` | Định danh workflow/conversation |
| `trace_id` | Theo dõi workflow xuyên các Agent |
| `reply_to` | Liên kết response với message request gốc |
| `Idempotency-Key` | Nhận diện cùng một business operation cần chống thực hiện side effect trùng |

Quy tắc:

- Mỗi message mới có `message_id` riêng.
- Response message có `reply_to` trỏ đến `message_id` của request tương ứng.
- Các message thuộc cùng workflow giữ cùng `conversation_id` và `trace_id`.
- Retry tạo message mới nhưng phải giữ correlation context.
- Retry side-effect operation phải giữ nguyên `Idempotency-Key`.

## 8. Failure Handling

### 8.1. Agent hoặc Network không khả dụng

- Áp dụng timeout cho network call.
- Chỉ retry lỗi transient phù hợp.
- Không retry business validation error.
- Khi retry side-effect operation, giữ nguyên `Idempotency-Key`.
- Nếu không thể phục hồi, trả lỗi theo Error Model.

### 8.2. Broker duplicate delivery

Broker có thể giao lại message nếu không nhận được ACK.

Tình huống:

```text
Broker
  |
  | Deliver message M1
  v
Inventory Agent
  |
  | Process request
  v
Send response
  |
  | ACK thất bại / mất kết nối
  v
Broker redelivers M1
  |
  v
Inventory Agent receives M1 again
```

Quy tắc:

- Không giả định mỗi message chỉ được giao đúng một lần.
- Consumer phải xử lý duplicate message an toàn.
- Không được tạo side effect lần thứ hai chỉ vì message được giao lại.
- Idempotency của business operation do TV4 chịu trách nhiệm ở tầng persistence và correctness.
- TV3 chịu trách nhiệm nhận diện message, correlation và điều phối retry.

### 8.3. Registry không khả dụng

- Có thể sử dụng Agent Card cache nếu đã có dữ liệu hợp lệ.
- Cached Agent Card không chứng minh endpoint đang online.
- Vẫn phải áp dụng timeout khi gọi endpoint.
- Làm mới discovery khi Registry hoạt động trở lại.

## 9. Ownership

| Thành phần | Owner |
|---|---|
| Frontend / Client | TV1 |
| API Client / Load Generator | TV1 |
| AI / NLU | TV2 |
| Substitution / Procurement | TV2 |
| Knowledge business logic | TV2 |
| Inventory Agent API | TV3 |
| Shared Request Dispatcher integration | TV3 |
| Broker Worker | TV3 |
| Registry Integration | TV3 |
| Identity / Broker authentication integration | TV3 |
| Agent-to-Agent Communication | TV3 |
| Timeout / Retry tầng network | TV3 |
| Logging / Tracing integration | TV3 |
| Inventory Database | TV4 |
| Inventory / Availability | TV4 |
| Reservation | TV4 |
| Transaction / Concurrency | TV4 |
| Idempotency persistence | TV4 |
| KnowledgeItem persistence | TV4 |

## 10. Integration Constraints

1. Direct HTTP và Broker Pull sử dụng chung business processing flow.
2. Broker Worker không truy cập trực tiếp Inventory Database.
3. Registry chỉ phục vụ discovery và lifecycle.
4. Broker chỉ phục vụ asynchronous message transport.
5. Supplier Offer trong core procurement sử dụng HTTP trực tiếp.
6. Mọi Agent giao tiếp qua network theo protocol đã thống nhất.
7. Không tự ý thay đổi Message Envelope, API Contract hoặc Error Model.
8. Không claim exactly-once delivery nếu hệ thống chỉ hỗ trợ at-least-once delivery và Idempotency.
9. Không giữ DB transaction trong lúc chờ network response.
10. Các thay đổi ảnh hưởng nhiều module phải được Owner liên quan thống nhất trước khi merge.