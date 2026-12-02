# ADR-0002: Agent Communication Model

- **Status:** Accepted
- **Date:** 2026-12-02
- **Owners:** TV1, TV2, TV3, TV4
- **Primary Owner:** TV3
- **Related:** ADR-0001, `docs/architecture/agent-communication.md`

## 1. Context

Hệ thống gồm Inventory Agent và các Agent độc lập trong Distributed Agent Network. Các Agent cần giao tiếp qua network, hỗ trợ cả request-response trực tiếp và asynchronous messaging.

Nhóm cần thống nhất communication model để tránh mỗi module tự triển khai một protocol khác nhau.

## 2. Decision

Sử dụng kết hợp hai mô hình:

- Direct Communication qua HTTP/JSON.
- Indirect Communication qua Message Broker.

### 2.1. Direct HTTP

Sử dụng cho các business request cần request-response trực tiếp.

Core endpoints của Inventory Agent:

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/agent` | Nhận Agent Request |
| GET | `/health` | Health Check |

Inventory Agent gọi External Agent qua business endpoint được công bố trong Agent Card.

### 2.2. Message Broker

Sử dụng cho asynchronous communication.

Các API Broker:

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/send` | Gửi message |
| GET | `/receive?agent_id=...&wait=20` | Nhận message |
| POST | `/messages/{message_id}/ack` | ACK message |

`202 Accepted` chỉ xác nhận Broker đã tiếp nhận message, không xác nhận business operation đã hoàn tất.

Receiver chịu trách nhiệm xử lý message và ACK theo Broker Contract.

### 2.3. Registry

Registry chỉ phục vụ:

- Register Agent.
- Agent Discovery.
- Resolve Agent Endpoint.
- Theo dõi trạng thái Agent theo cơ chế Registry cung cấp.

Registry không vận chuyển business message.

### 2.4. Message Envelope

HTTP Agent Request sử dụng Message Envelope chung.

Các trường định danh chính:

- `message_id`
- `conversation_id`
- `trace_id`
- `from`
- `to`
- `type`
- `payload`

Không tạo một Message Envelope riêng cho từng module.

## 3. Communication Flow

```mermaid
flowchart TD
    C[Client] -->|HTTP / JSON| API[Inventory Agent API]
    E[External Agent] -->|HTTP / JSON| API
    E -->|Async Message| B[Message Broker]
    B -->|Receive / Poll| W[Inventory Receive Worker]
    API --> CORE[Agent Core]
    W --> CORE
    CORE -->|Discovery| R[Agent Registry]
    CORE -->|HTTP / JSON| S[Supplier Agent]
```

Hai ingress HTTP và Broker phải dispatch vào cùng Agent Core, không tạo hai bộ business logic độc lập.

## 4. Reliability Decisions

- Network call phải có timeout.
- Retry chỉ áp dụng cho lỗi transient phù hợp.
- Không retry vô hạn.
- Retry cùng business operation phải giữ nguyên Idempotency-Key.
- Retry tạo message mới thì `message_id` mới, nhưng giữ `trace_id` và `conversation_id` của workflow.
- Receiver phải xử lý duplicate delivery từ Broker.
- Không giả định Broker cung cấp exactly-once delivery.

## 5. Consequences

### Advantages

- Phân biệt rõ synchronous và asynchronous communication.
- Có thể tích hợp Agent bên ngoài qua network.
- Giảm coupling giữa các Agent.
- Hỗ trợ message queue và ACK.
- Thống nhất trace xuyên các communication channel.

### Trade-offs

- Phải quản lý duplicate message.
- Broker worker cần lifecycle và error handling riêng.
- Asynchronous workflow cần quy ước response message nếu Sender cần kết quả nghiệp vụ.
- Registry cache không đảm bảo Agent endpoint vẫn hoạt động.

## 6. Ownership

- TV3: HTTP API, Agent Core, Broker, Registry, Discovery, Timeout/Retry và Tracing.
- TV1: Client gọi API và hiển thị kết quả.
- TV2: Business capability phía AI/NLU, Substitution và Procurement.
- TV4: Database correctness và persistent idempotency.

## 7. Pending Details

- Response message convention cho asynchronous workflow.
- Broker redelivery và ACK failure policy cụ thể.
- Timeout cụ thể cho từng External Agent.
- Message processing state persistence qua restart.

Các chi tiết này phải được thống nhất trong contract liên quan, không tự suy diễn từ ADR.

## 8. References

- `docs/architecture/agent-communication.md`
- `docs/contracts/api-contract.md`
- `docs/contracts/message-envelope.md`
- `docs/contracts/broker-integration.md`
- `docs/contracts/registry-integration.md`
- `huong-dan-su-dung-broker.pdf`
- `huong_dan_ket_noi_agent_registry.pdf`