# SYSTEM OVERVIEW

## 1. Mục đích

Tài liệu mô tả kiến trúc tổng thể của Inventory & Procurement Planning Agent – Distributed Agent Network.

Hệ thống được thiết kế như một Inventory Agent độc lập, có khả năng:

- Tiếp nhận request từ Client qua HTTP.
- Tiếp nhận task từ Base Agent hoặc External Agent qua Message Broker.
- Khám phá Agent khác thông qua Agent Registry.
- Giao tiếp với External Agent qua network.
- Xử lý Inventory, Reservation và Procurement Planning.
- Theo dõi workflow thông qua Logging và Distributed Tracing.

## 2. Tổng quan kiến trúc

Hệ thống gồm các nhóm thành phần:

1. Client / Frontend.
2. Inventory Agent Service.
3. Business Modules.
4. Inventory Database.
5. Shared Infrastructure.
6. External Agents.

### 2.1. Architecture Diagram

```mermaid
flowchart TB
    USER[User]
    CLIENT[Frontend / Client]
    BASE[Base Agent / External Agent]

    subgraph INFRA["Shared Infrastructure"]
        REGISTRY[Agent Registry]
        IDENTITY[Identity Service]
        BROKER[Message Broker]
        OBS[Observability Infrastructure]
    end

    subgraph APP["Inventory & Procurement Planning Agent"]
        API[HTTP API: POST /agent]
        WORKER[Broker Pull Worker]
        DISPATCH[Shared Request Dispatcher]

        subgraph BUSINESS["Business Modules"]
            AI[AI / NLU]
            SUB[Substitution]
            PROC[Procurement Planner]
            KNOW[Persistent Knowledge Logic]
            INV[Inventory]
            RES[Reservation]
        end

        DB[(Inventory Database)]
    end

    USER --> CLIENT
    CLIENT -->|HTTP / JSON| API

    BASE -->|POST /send| BROKER
    BROKER -->|GET /receive| WORKER
    WORKER --> DISPATCH
    API --> DISPATCH

    DISPATCH --> AI
    DISPATCH --> INV
    AI --> SUB
    AI --> PROC
    AI --> KNOW
    INV --> RES
    INV --> DB
    RES --> DB
    KNOW --> DB

    DISPATCH --> API
    DISPATCH --> WORKER
    WORKER -->|POST /send response| BROKER
    WORKER -->|ACK original message| BROKER
    BROKER --> BASE

    APP -.->|Registration / Discovery| REGISTRY
    APP -.->|JWT acquisition| IDENTITY
    APP -.->|Logs / Traces| OBS
```

## 3. Client / Frontend

Client chịu trách nhiệm:

- Tiếp nhận natural-language request từ User.
- Gửi request tới Inventory Agent.
- Hiển thị Product Information.
- Hiển thị Availability.
- Hiển thị Reservation Status.
- Hiển thị Procurement Result.
- Hiển thị Error hoặc Partial Result.
- Hiển thị Trace Information cơ bản.

Client giao tiếp với Inventory Agent qua HTTP/JSON.

Client không truy cập trực tiếp Inventory Database.

## 4. Inventory Agent Service

Inventory Agent là network service độc lập, chịu trách nhiệm tiếp nhận và điều phối request.

### 4.1. Direct HTTP Interface

Core endpoints:

| Endpoint | Method | Chức năng |
|---|---|---|
| `/agent` | POST | Tiếp nhận request nghiệp vụ |
| `/health` | GET | Health Check |

Các capability nghiệp vụ được tiếp nhận thông qua `POST /agent`.

### 4.2. Broker Pull Interface

Inventory Agent hỗ trợ asynchronous communication qua Message Broker.

TV3 triển khai Broker Worker để:

- Lấy message bằng `GET /receive`.
- Validate Message Envelope.
- Chuyển message vào Shared Request Dispatcher.
- Gửi response bằng `POST /send`.
- ACK message gốc.
- Propagate correlation fields và Trace ID.

Broker Worker không thay thế HTTP API và không implement business logic.

### 4.3. Shared Request Dispatcher

Hai đường tiếp nhận request cùng sử dụng Shared Request Dispatcher.

Trách nhiệm:

- Tiếp nhận request từ HTTP API hoặc Broker Worker.
- Validate request.
- Điều phối tới Business Modules.
- Tổng hợp kết quả.
- Tạo response theo Shared Contracts.

Không triển khai hai bộ business processing logic riêng cho Direct HTTP và Broker Pull.

## 5. Business Modules

### 5.1. AI / NLU – TV2

- Phân tích natural-language request.
- Trích xuất Product, Quantity, Deadline, Budget và Constraints.
- Tạo Structured Request.
- Validate input theo schema.
- Không tự hallucinate SKU, Price, Stock hoặc Constraint.

### 5.2. Substitution – TV2

- Áp dụng Substitution Rules.
- Phân biệt Hard Constraints và Soft Preferences.
- Đề xuất sản phẩm thay thế phù hợp.
- Không tự động Reservation sản phẩm thay thế.

### 5.3. Procurement Planner – TV2

- Nhận Shortage từ Inventory.
- Thu thập và đánh giá Supplier Offer.
- Kiểm tra Feasibility.
- Ranking các Supplier Offer hợp lệ.
- Tạo Procurement Plan.
- Không tự động cập nhật Inventory hoặc tạo Reservation.

### 5.4. Persistent Knowledge – TV2 và TV4

TV2 chịu trách nhiệm:

- Knowledge business rules.
- Provenance.
- Freshness.
- Update, Query và Expiration semantics.

TV4 chịu trách nhiệm:

- KnowledgeItem persistence.
- Database schema.
- Type, Index và Constraint.
- Migration và transaction.

### 5.5. Inventory – TV4

- Product lookup.
- Availability calculation.
- Quản lý quantity state.
- Kiểm tra điều kiện đủ hàng.
- Cung cấp dữ liệu Inventory cho Reservation.

### 5.6. Reservation – TV4

- Create Reservation.
- Fulfill Reservation.
- Cancel Reservation.
- Reservation Expiration.
- Quản lý Reservation State Machine.
- Đảm bảo Transaction và Concurrency Correctness.
- Idempotency persistence.

## 6. Inventory Database

Inventory Database thuộc quyền quản lý của Inventory Agent.

Các nhóm dữ liệu chính:

- Product.
- Inventory.
- Reservation.
- ProcessedRequest.
- KnowledgeItem.

Nguyên tắc:

1. Chỉ Inventory Agent truy cập trực tiếp Inventory Database.
2. External Agent không truy cập trực tiếp Database.
3. Inventory và Reservation side effects phải tuân thủ Transaction Boundary.
4. Idempotency persistence thuộc TV4.
5. KnowledgeItem persistence thuộc TV4, phối hợp với TV2.

## 7. Shared Infrastructure

### 7.1. Agent Registry

Chức năng:

- Agent Registration.
- Agent Discovery.
- Capability Lookup.
- Agent Status.
- Heartbeat và Lifecycle.

Registry không chuyển tiếp business request.

### 7.2. Identity Service

Dùng để cấp JWT cho các thao tác Broker theo hướng dẫn Identity Infrastructure.

TV3 chịu trách nhiệm:

- Lấy JWT.
- Quản lý token lifecycle.
- Refresh token khi cần.
- Sử dụng đúng audience và scope.
- Không ghi token hoặc secret vào log.

Việc tích hợp Identity chỉ áp dụng theo yêu cầu và contract của hạ tầng lớp.

### 7.3. Message Broker

Message Broker phục vụ asynchronous communication.

Các thao tác chính:

- `POST /send`
- `GET /receive`
- `POST /messages/{message_id}/ack`

Broker hỗ trợ gửi, nhận và xác nhận message giữa các Agent.

Broker không thực hiện business logic của Inventory Agent.

### 7.4. Observability Infrastructure

Phục vụ Logging và Distributed Tracing.

Các thông tin tối thiểu:

- `trace_id`
- `message_id`
- `conversation_id`
- `operation`
- `agent_path`
- `latency`
- `retry_count`
- `error`

Không ghi JWT, client_secret, ownership credential hoặc Join Token vào log.

## 8. External Agents

External Agents là các Agent độc lập thuộc nhóm khác.

Inventory Agent giao tiếp với External Agents qua network.

Các hình thức giao tiếp:

- Direct HTTP/JSON sau khi discovery qua Registry.
- Asynchronous messaging qua Broker khi workflow cần.

Trong core Procurement Planning:

- Supplier Offer sử dụng HTTP trực tiếp sau khi discovery.
- Procurement Planner đánh giá Supplier Offer.
- Không truy cập trực tiếp Database của Supplier Agent.

External Agent tự quản lý dữ liệu và service của mình.

## 9. Communication Boundaries

| Source | Destination | Communication | Mục đích |
|---|---|---|---|
| Client | Inventory Agent | HTTP/JSON | Direct request |
| Base Agent | Broker | HTTP | Gửi task |
| Inventory Agent | Broker | HTTP | Pull, send response, ACK |
| Inventory Agent | Registry | HTTP | Registration / Discovery |
| Inventory Agent | Identity | HTTP | JWT acquisition |
| Inventory Agent | External Agent | HTTP/JSON | Agent-to-Agent request |
| Inventory Agent | Inventory Database | Database connection | Persistence |
| Inventory Agent | Observability | Theo infra contract | Logs / Traces |

## 10. Deployment Principles

- Inventory Agent chạy như một network service độc lập.
- External Agents chạy độc lập.
- Các Agent giao tiếp qua network, không gọi trực tiếp function của Agent khác.
- Core protocol là HTTP + JSON.
- Database thuộc quyền quản lý của Inventory Agent.
- Có thể chạy các service trên cùng máy nhưng khác process/port.
- Docker Compose là optional, không bắt buộc.
- Business endpoint phải phù hợp với cơ chế kết nối đã đăng ký trên Registry.
- Health URL được cấu hình riêng cho Registry Lifecycle Companion.

## 11. Ownership

| Thành phần | Owner |
|---|---|
| Frontend / Client | TV1 |
| Load Generator / Test Support | TV1 |
| AI / NLU | TV2 |
| Substitution | TV2 |
| Procurement Planner | TV2 |
| Knowledge Business Logic | TV2 |
| Inventory Agent API | TV3 |
| Shared Request Dispatcher Integration | TV3 |
| Broker Worker | TV3 |
| Registry / Identity / Broker Integration | TV3 |
| Agent-to-Agent Communication | TV3 |
| Logging / Tracing Integration | TV3 |
| Inventory Database | TV4 |
| Inventory / Availability | TV4 |
| Reservation | TV4 |
| Transaction / Concurrency | TV4 |
| Idempotency Persistence | TV4 |
| KnowledgeItem Persistence | TV4 |

## 12. Scope Constraints

Không mở rộng kiến trúc vượt quá Core Scope đã thống nhất.

Các thành phần ngoài phạm vi core:

- Payment.
- Invoice.
- Delivery.
- Full E-commerce.
- Multi-Warehouse.
- Multi-Supplier Procurement.
- Distributed Lock.
- Replication.
- Circuit Breaker.
- Full Monitoring Dashboard.
- Finance Agent nếu không có partner Agent thật phù hợp.

Các thành phần không triển khai phải được ghi rõ là Mock, Not Implemented hoặc Future Work, không được mô tả như chức năng đã hoàn thành.