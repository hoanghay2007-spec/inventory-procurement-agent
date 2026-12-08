# Integration Documentation

## 1. Purpose

Thư mục này lưu trữ tài liệu hướng dẫn tích hợp các module nội bộ và các External Agent trong dự án:

**Inventory & Procurement Planning Agent – Distributed Agent Network**

Mục tiêu:

- Thống nhất quy trình tích hợp giữa bốn thành viên.
- Đảm bảo các module tương thích với shared contracts.
- Tích hợp Inventory Agent với Registry và Message Broker.
- Thực hiện Multi-Agent Integration với các Agent thật thuộc nhóm khác.
- Kiểm thử reliability, concurrency, idempotency và observability.

## 2. Documentation Structure

| File | Description |
|---|---|
| `integration-flow.md` | Overall integration workflow |
| `module-integration.md` | Integration between TV1, TV2, TV3 and TV4 |
| `cross-team-integration.md` | Integration with external Agent teams |
| `failure-handling.md` | Distributed failure handling |
| `test-scenarios.md` | Integration test scenarios |

## 3. Integration Principles

1. Mỗi thành viên sở hữu và chịu trách nhiệm module của mình.
2. Các module giao tiếp qua contract đã thống nhất.
3. Không gọi trực tiếp function nội bộ của Agent thuộc nhóm khác.
4. External Agent không được truy cập trực tiếp Inventory Database.
5. Không tự ý thay đổi field, endpoint, state hoặc error semantics.
6. Thay đổi ảnh hưởng nhiều module phải được các Owner liên quan đồng ý.
7. Mock chỉ phục vụ Independent Development và kiểm thử ban đầu; không được tính là Real Multi-Agent Integration.

## 4. Integration Stages

Thực hiện theo thứ tự:

1. Independent Development.
2. Pair Integration.
3. End-to-End Integration.
4. Cross-Team Integration.
5. Experiments & Report.

## 5. Related Documentation

- `docs/contracts/`: Shared API, message và data contracts.
- `docs/decisions/`: Architecture Decision Records.
- `docs/setup/`: Environment, local development và infrastructure onboarding.

## 6. Ownership

- TV1: Client, Frontend, Load Generator, Demo và tổng hợp báo cáo tích hợp.
- TV2: AI/NLU, Dataset, Substitution, Procurement và Knowledge Logic.
- TV3: Agent Core, Protocol, Registry, Broker, Network Reliability, Multi-Agent Integration và Tracing.
- TV4: Database, Inventory, Reservation, Transaction, Concurrency và Idempotency Persistence.

Không sử dụng tài liệu này để thay đổi quyền sở hữu module đã được phân công.