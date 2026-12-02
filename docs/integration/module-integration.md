# Module Integration

## 1. Purpose

Quy định cách tích hợp bốn module nội bộ:

- TV1 – Frontend, Client & Test Support.
- TV2 – AI, Procurement, Dataset & Knowledge.
- TV3 – Agent Core & Distributed Integration.
- TV4 – Inventory, Reservation & Concurrency.

Mỗi thành viên giữ quyền sở hữu implementation của module mình.

## 2. Ownership Boundary

| Module | Owner | Input | Output |
|---|---|---|---|
| Client | TV1 | User input | Agent API request |
| AI/NLU | TV2 | Natural-language request | Structured Request |
| Agent Core | TV3 | Message Envelope | Coordinated response |
| Inventory | TV4 | Product ID, quantity | Availability |
| Reservation | TV4 | Reservation command | Reservation result |
| Procurement | TV2 | Shortage, Supplier Offer | Procurement Plan |
| Database | TV4 | Inventory/Reservation operations | Persistent state |

## 3. Integration Interfaces

### 3.1 Client ↔ Agent Core

TV1 gọi Agent API theo contract chung.

Core endpoints:

- `POST /agent`
- `GET /health`

Request body sử dụng Message Envelope đã thống nhất.

Client không được:

- Gọi trực tiếp Inventory Database.
- Tự tính toán hoặc cập nhật reservation state.
- Tự triển khai Agent-to-Agent communication.

### 3.2 Agent Core ↔ AI/NLU

TV3 chuyển input cho module TV2 theo interface đã thống nhất.

TV2 chịu trách nhiệm:

- Intent extraction.
- Product extraction.
- Quantity, deadline và budget extraction.
- Structured Request validation.
- Xử lý input thiếu hoặc mơ hồ.
- Substitution và Procurement business logic.

AI output phải được validate trước khi chuyển cho các module tiếp theo.

Không tự đoán SKU, stock, price hoặc constraint còn thiếu.

### 3.3 Agent Core ↔ Inventory/Reservation

TV3 gửi command qua interface của module TV4.

TV4 chịu trách nhiệm:

- Product lookup.
- Check Availability.
- Create Reservation.
- Fulfill Reservation.
- Cancel Reservation.
- Reservation Expiration.
- Transaction correctness.
- Idempotency persistence.

TV3 không tự cập nhật database hoặc tự triển khai Reservation State Machine thay TV4.

### 3.4 Agent Core ↔ Procurement

TV3 chịu trách nhiệm communication và orchestration.

TV2 chịu trách nhiệm:

- Supplier Offer semantics.
- Feasibility filtering.
- Supplier ranking.
- Procurement Plan generation.

TV4 không chịu trách nhiệm lựa chọn Supplier.

## 4. Pair Integration Procedure

Mỗi cặp thực hiện:

1. Đọc contract liên quan.
2. Chuẩn bị input test chung.
3. Chạy hai module độc lập.
4. Kết nối qua interface.
5. Kiểm tra output.
6. Kiểm tra invalid input và error.
7. Ghi lại kết quả.
8. Owner hai module xác nhận.

## 5. Contract Change Rules

Nếu thay đổi ảnh hưởng từ hai module trở lên:

1. Mô tả field hoặc behavior cần thay đổi.
2. Nêu lý do và tác động.
3. Lấy xác nhận từ các Owner bị ảnh hưởng.
4. Cập nhật tài liệu trong `docs/contracts/`.
5. Cập nhật test.
6. Chạy lại Pair Integration.

Không tự đổi field name, endpoint, state, error code hoặc business semantics trong một module riêng lẻ.

## 6. Completion Criteria

- [ ] Các module giao tiếp đúng interface.
- [ ] Request/response đúng contract.
- [ ] Không có truy cập database trái quyền.
- [ ] Error được truyền đúng tầng.
- [ ] Owner của các module xác nhận tích hợp.
- [ ] Có test evidence.