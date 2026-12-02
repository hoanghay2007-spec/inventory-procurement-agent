# Integration Flow

## 1. Overview

Quá trình tích hợp gồm năm giai đoạn:

1. Independent Development.
2. Pair Integration.
3. End-to-End Integration.
4. Cross-Team Integration.
5. Experiments & Report.

Mỗi giai đoạn cần có kết quả kiểm thử trước khi chuyển sang giai đoạn tiếp theo.

## 2. Overall Architecture

```mermaid
flowchart TD
    U[User] --> C[Client / Frontend]
    C -->|HTTP + JSON| API[Inventory Agent API]
    API --> CORE[Agent Core]
    CORE --> NLU[AI / NLU - TV2]
    NLU --> REQ[Structured Request]
    REQ --> INV[Inventory / Reservation - TV4]
    INV --> DB[(Inventory Database)]

    CORE --> REG[Agent Registry]
    CORE --> EXT[External Agent]
    EXT --> SUP[Supplier Offer]
    SUP --> PLAN[Procurement Planner - TV2]
    PLAN --> CORE
    CORE --> C
```

External Agent chạy độc lập và chỉ giao tiếp với Inventory Agent qua network.

## 3. Stage 1 – Independent Development

| Owner | Work |
|---|---|
| TV1 | Client với mock response |
| TV2 | AI/NLU, Dataset và Procurement với local data |
| TV3 | Agent Service và Protocol với mock business logic |
| TV4 | Database, Inventory và Reservation với structured test input |

Expected result:

- Module có thể chạy hoặc kiểm thử độc lập.
- Input/output phù hợp contract.
- Có test cơ bản.
- Không phụ thuộc vào implementation chưa hoàn thành của thành viên khác.

## 4. Stage 2 – Pair Integration

Các cặp tích hợp:

| Pair | Integration scope |
|---|---|
| TV1 ↔ TV3 | Client gọi Agent API |
| TV2 ↔ TV4 | Procurement/AI sử dụng dữ liệu Inventory |
| TV2 ↔ TV3 | Agent Core tích hợp AI và Procurement |
| TV3 ↔ TV4 | Agent API gọi Inventory/Reservation |
| TV1 ↔ TV4 | Kiểm tra kết quả Inventory thông qua Agent API |

Expected result:

- Request và response tương thích.
- Error được xử lý đúng.
- Không truy cập trái quyền vào database.
- Các Owner xác nhận kết quả tích hợp.

## 5. Stage 3 – End-to-End Integration

Business flow:

```mermaid
sequenceDiagram
    participant U as User
    participant C as Client
    participant A as Inventory Agent
    participant N as AI/NLU
    participant I as Inventory
    participant P as Procurement
    participant S as Supplier Agent

    U->>C: Natural language request
    C->>A: POST /agent
    A->>N: Extract structured request
    N-->>A: Structured Request
    A->>I: Check availability
    I-->>A: Availability + shortage

    alt Sufficient stock
        opt require_reservation = true
            A->>I: Create reservation
            I-->>A: Reservation result
        end
    else Stock shortage
        opt allow_substitute = true
            A->>N: Check substitution
            N-->>A: Substitution suggestions
        end
        A->>S: Get Supplier Offer
        S-->>A: Supplier Offer
        A->>P: Build procurement plan
        P-->>A: Procurement Plan
    end

    A-->>C: Final Response
    C-->>U: Display result
```

Quy tắc:

- Check Availability không tạo side effect.
- Reservation chỉ được tạo khi `require_reservation=true`.
- Không hỗ trợ partial reservation.
- Không tự động reserve sau khi có Substitution hoặc Procurement Plan.
- Nếu một phần workflow thất bại nhưng còn kết quả hữu ích, xem xét trả `PARTIAL`.

## 6. Stage 4 – Cross-Team Integration

- Thay mock Agent bằng External Agent thật.
- Discovery qua Registry.
- Gọi Agent qua network.
- Validate response.
- Propagate trace.
- Kiểm thử partial failure.

Yêu cầu cuối cùng: ít nhất 3 Agent thuộc ít nhất 3 nhóm cùng tham gia một task.

## 7. Stage 5 – Experiments & Report

Các nội dung cần thử nghiệm:

- Concurrency.
- Idempotency.
- AI extraction.
- Procurement.
- Fault injection.
- Multi-Agent workflow.
- Trace reconstruction.

## 8. Completion Criteria

Chỉ chuyển sang nghiệm thu cuối khi:

- Các module hoạt động cùng nhau.
- Shared contracts được tuân thủ.
- Có Real Multi-Agent Integration.
- Có test evidence.
- Các lỗi và phần chưa triển khai được ghi rõ.