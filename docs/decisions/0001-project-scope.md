# ADR-0001: Project Scope and System Boundaries

- **Status:** Accepted
- **Date:** 2026-12-02
- **Owners:** All team members
- **Project:** Inventory & Procurement Planning Agent – Distributed Agent Network
- **Related Documents:** Project Scope, Work Assignment, Agent Communication Architecture

## 1. Context

Đồ án xây dựng một Inventory & Procurement Planning Agent hoạt động trong Distributed Agent Network.

Hệ thống tập trung giải quyết bài toán quản lý tồn kho, kiểm tra khả năng đáp ứng nhu cầu và lập kế hoạch thu mua khi thiếu hàng.

Đồ án cần chứng minh các đặc tính quan trọng của Distributed Systems:

- Agent hoạt động như network service độc lập.
- Giao tiếp giữa các Agent thông qua network.
- Service Discovery.
- Agent-to-Agent Communication.
- Timeout và Retry.
- Idempotency.
- Logging và Distributed Tracing.
- Transaction và Concurrency Correctness.
- Multi-Agent Integration thực tế.

Nhóm thống nhất xây dựng một hệ thống có phạm vi vừa đủ, ưu tiên correctness, khả năng tích hợp và test evidence thay vì mở rộng nhiều tính năng ngoài yêu cầu.

## 2. Decision: Core Functional Scope

Hệ thống triển khai các chức năng core sau:

| STT | Capability | Mô tả |
|---|---|---|
| 1 | Search Product | Tìm kiếm sản phẩm |
| 2 | Check Availability | Kiểm tra tồn kho và số lượng có thể đáp ứng |
| 3 | Create Reservation | Tạo Reservation |
| 4 | Fulfill Reservation | Hoàn tất Reservation |
| 5 | Cancel Reservation | Hủy Reservation |
| 6 | Reservation Expiration | Xử lý Reservation hết hạn |
| 7 | Product Substitution | Đề xuất sản phẩm thay thế |
| 8 | Procurement Planning | Lập kế hoạch thu mua khi thiếu hàng |
| 9 | Persistent Knowledge | Lưu trữ và truy vấn Knowledge |
| 10 | Agent Discovery | Khám phá Agent thông qua Registry |
| 11 | Agent-to-Agent Communication | Giao tiếp giữa các Agent qua network |
| 12 | Timeout / Retry | Xử lý lỗi giao tiếp tạm thời |
| 13 | Idempotency | Ngăn side effect bị thực hiện lặp |
| 14 | Logging / Tracing | Theo dõi hoạt động và request xuyên Agent |
| 15 | Multi-Agent Integration | Tích hợp thực tế với Agent bên ngoài |
| 16 | Concurrency Correctness | Đảm bảo tính đúng đắn khi có request đồng thời |

## 3. Decision: Out-of-Scope

Các chức năng và cơ chế sau không thuộc phạm vi core của phiên bản đồ án:

| Hạng mục | Quyết định |
|---|---|
| Payment | Không triển khai |
| Invoice | Không triển khai |
| Delivery | Không triển khai |
| Full E-commerce | Không triển khai |
| Multi-warehouse | Không triển khai |
| Multi-supplier Procurement | Không triển khai |
| Distributed Lock | Không triển khai |
| Replication | Không triển khai |
| Circuit Breaker | Không triển khai |
| Full Monitoring Dashboard | Không triển khai |
| Finance Agent | Không yêu cầu nếu không có nhóm đối tác phù hợp |
| Identity / Auth riêng | Không tự xây nếu hạ tầng lớp đã cung cấp cơ chế cần thiết |

Các cơ chế nằm ngoài phạm vi không được mô tả trong báo cáo như tính năng đã triển khai.

Nếu hạ tầng chung của lớp yêu cầu Authentication hoặc Authorization cho một giao tiếp cụ thể, Agent phải tích hợp theo hạ tầng đó. Điều này không đồng nghĩa nhóm phải xây dựng Identity System riêng.

## 4. Decision: Deployment and System Boundaries

### 4.1. Deployment Model

Inventory & Procurement Planning Agent phải chạy như một network service độc lập.

External Agent của nhóm khác cũng chạy độc lập.

Các Agent giao tiếp thông qua network, không gọi trực tiếp function nội bộ của nhau.

Core communication protocol:

- HTTP.
- JSON.

Các service có thể chạy trên cùng máy nhưng phải có process/port phù hợp để giao tiếp độc lập.

Docker Compose là tùy chọn, không bắt buộc.

### 4.2. Data Ownership

Inventory Database thuộc quyền quản lý của Inventory Agent.

Các Agent khác không được truy cập trực tiếp Inventory Database.

Mọi thao tác nghiệp vụ liên quan đến Inventory phải thông qua Agent API hoặc contract đã thống nhất.

### 4.3. System Boundary

```mermaid
flowchart TD
    CLIENT[Client / Frontend]
    IA[Inventory & Procurement Agent]
    AI[AI / NLU]
    INV[Inventory / Reservation]
    DB[(Inventory Database)]
    REG[Agent Registry]
    EXT[External Agent]
    BROKER[Message Broker]

    CLIENT -->|HTTP / JSON| IA

    IA --> AI
    IA --> INV
    INV --> DB

    IA -->|Discovery / Registration| REG
    IA -->|HTTP / JSON| EXT
    IA <-->|Async Messaging| BROKER
```

## 5. Decision: Business Workflow

Luồng nghiệp vụ chuẩn:

```mermaid
flowchart TD
    U[User] --> C[Client]
    C --> API[Inventory Agent API]
    API --> AI[AI / NLU]
    AI --> SR[Structured Request]
    SR --> IC[Inventory Check]

    IC -->|Sufficient Stock| R{require_reservation?}
    R -->|Yes| RES[Create Reservation]
    R -->|No| OUT[Final Response]

    IC -->|Insufficient Stock| SUB{allow_substitute?}
    SUB -->|Yes| PS[Product Substitution]
    SUB -->|No| SUP[Supplier Agent]

    PS --> CHECK{Still Shortage?}
    CHECK -->|Yes| SUP
    CHECK -->|No| OUT

    SUP --> PP[Procurement Planner]
    PP --> OUT
    RES --> OUT
    OUT --> C
```

Các quy tắc nghiệp vụ:

1. Check Availability là thao tác chỉ đọc.
2. Thiếu hàng không mặc định là lỗi hệ thống.
3. Reservation chỉ được tạo khi request yêu cầu Reservation.
4. Core không hỗ trợ Partial Reservation.
5. Khi thiếu hàng, hệ thống xác định shortage và tiếp tục substitution/procurement nếu phù hợp với request.
6. Product Substitution không tự động thay đổi sản phẩm hoặc tạo Reservation khi chưa có xác nhận phù hợp.
7. Procurement Planning tạo kế hoạch thu mua, không đồng nghĩa với việc đã thực hiện giao dịch mua hàng.

## 6. Decision: Team Ownership

Mỗi thành viên là Owner của module được phân công.

| Thành viên | Module Ownership |
|---|---|
| TV1 | Frontend, Client, Load Generator, Test Support, Demo |
| TV2 | AI/NLU, Dataset, Product Substitution, Procurement, Knowledge Logic |
| TV3 | Agent Core, API/Protocol, Registry, Broker, Network Reliability, Multi-Agent Integration, Tracing |
| TV4 | Inventory Database, Inventory, Reservation, Transaction, Concurrency, Idempotency Persistence |

Nguyên tắc:

- Mỗi Owner tự thiết kế, triển khai, kiểm thử và báo cáo module của mình.
- Các contract ảnh hưởng nhiều module phải được thống nhất trước khi implementation.
- Sau khi contract được chốt, các thành viên có thể phát triển độc lập bằng mock data/mock response.
- Không tự ý thay đổi field name, endpoint, state, error code, schema hoặc business semantics.
- Thay đổi ảnh hưởng từ hai module trở lên cần Owner liên quan xác nhận.
- Người tích hợp không sửa thay business logic của module khác.

## 7. Consequences

### Positive Consequences

- Giới hạn rõ phạm vi triển khai.
- Giảm phụ thuộc giữa các module.
- Cho phép phát triển độc lập bằng mock.
- Tập trung vào các đặc tính Distributed Systems cần chứng minh.
- Dễ tổ chức kiểm thử End-to-End và Cross-Team Integration.
- Phân định rõ trách nhiệm khi phát sinh lỗi.

### Constraints

- Không mở rộng sang các chức năng thương mại điện tử ngoài phạm vi.
- Không xây lại hạ tầng Registry, Broker hoặc Identity đã được lớp cung cấp.
- Không để External Agent truy cập trực tiếp Database.
- Không thay đổi shared contract khi chưa có xác nhận của Owner liên quan.

## 8. Acceptance Criteria

Decision này được coi là được tuân thủ khi:

- Hệ thống chỉ triển khai các chức năng nằm trong Core Functional Scope.
- Inventory Agent chạy độc lập như một network service.
- External Agent giao tiếp qua network.
- Inventory Database chỉ do Inventory Agent quản lý.
- Các module có Owner rõ ràng.
- Shared Contracts được thống nhất trước khi tích hợp.
- Các chức năng chưa triển khai được ghi rõ là Mock hoặc Not Implemented.
- Có test evidence cho các chức năng và đặc tính phân tán đã triển khai.

## 9. References

- `phạm vi báo cáo.docx`
- `pccv-htpt.docx`
- `docs/architecture/agent-communication.md`
- `docs/contracts/`

