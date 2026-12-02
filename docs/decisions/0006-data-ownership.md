# ADR-0006: Data Ownership and Module Boundaries

- **Status:** Accepted
- **Date:** 2026-12-02
- **Owners:** All team members
- **Related:** ADR-0001, ADR-0002, ADR-0005

## 1. Context

Hệ thống gồm nhiều module có trách nhiệm khác nhau. Nếu nhiều thành viên cùng thay đổi dữ liệu hoặc business logic của một module, nguy cơ phát sinh inconsistency và integration conflict sẽ tăng.

Nhóm cần xác định rõ quyền sở hữu dữ liệu, logic và trách nhiệm kiểm thử.

## 2. Decision: Module Ownership

Mỗi module có một Owner chính.

| Module | Owner | Responsibility |
|---|---|---|
| Frontend / Client | TV1 | User interaction, request submission, result display |
| Load Generator / Demo | TV1 | Tạo tải, hỗ trợ kiểm thử và demo |
| AI / NLU | TV2 | Natural Language Processing, Structured Request |
| Product Dataset | TV2 | Product data và dataset |
| Product Substitution | TV2 | Substitute suggestion |
| Procurement | TV2 | Supplier Offer evaluation và Procurement Plan |
| Persistent Knowledge Logic | TV2 | Knowledge business rules |
| Agent Core / API | TV3 | Agent service, dispatcher, API |
| Registry Integration | TV3 | Register, Discovery, Resolve Endpoint |
| Broker Integration | TV3 | Send, Receive, ACK |
| Communication Reliability | TV3 | Timeout, Retry, Agent unavailable |
| Observability | TV3 | Logging, Trace propagation |
| Inventory Database | TV4 | Database schema và persistence |
| Inventory | TV4 | Stock và Availability correctness |
| Reservation | TV4 | Reservation state machine |
| Transaction / Concurrency | TV4 | Atomic update, transaction, concurrency |
| Idempotency Persistence | TV4 | Key, request hash, stored response |

## 3. Decision: Data Ownership

### 3.1. Inventory Data

Inventory Database thuộc quyền sở hữu của Inventory Agent và do TV4 quản lý.

Các Agent khác không truy cập trực tiếp Database.

Mọi thao tác đọc/ghi Inventory phải đi qua Agent API hoặc interface nội bộ được thống nhất.

### 3.2. Procurement Data

TV2 sở hữu business semantics của:

- Supplier Offer.
- Procurement feasibility.
- Supplier ranking.
- Procurement Plan.

TV3 chịu trách nhiệm communication với External Supplier Agent.

TV4 không tự triển khai Procurement business logic.

### 3.3. Knowledge Data

TV2 sở hữu Knowledge semantics và business lifecycle.

TV4 chịu trách nhiệm persistence nếu Knowledge được lưu trong Database do TV4 quản lý, theo schema đã được thống nhất.

Không tự ý thêm field hoặc thay đổi KnowledgeItem semantics mà chưa có xác nhận của Owner liên quan.

### 3.4. Communication Data

TV3 sở hữu các thành phần:

- Agent Card integration.
- Message Envelope transport.
- Message routing.
- Trace propagation.
- Broker delivery handling.

TV3 không sở hữu business state của Reservation hoặc Inventory.

## 4. Decision: Contract Ownership

Các shared contracts phải được thống nhất trước khi module integration.

| Contract | Primary Owner | Related Owners |
|---|---|---|
| Business Flow | All | All |
| Structured Request | TV2 | TV1, TV3, TV4 |
| API Contract | TV3 | TV1, TV2, TV4 |
| Agent Card | TV3 | All |
| Message Envelope | TV3 | All |
| Supplier Offer | TV2 | TV3 |
| Procurement Plan | TV2 | TV3 |
| Reservation State Machine | TV4 | All |
| Idempotency Semantics | TV4 | TV3 |
| KnowledgeItem Schema | TV2 | TV4 |
| Transaction Boundary | TV4 | TV3 |
| Observability Contract | TV3 | All |

Contract thay đổi phải có xác nhận của các Owner bị ảnh hưởng.

## 5. Decision: Development Independence

Sau khi shared contracts được thống nhất:

- Mỗi thành viên phát triển module độc lập.
- Có thể dùng mock data và mock response.
- Không cần chờ module khác hoàn thiện mới bắt đầu phát triển.
- Khi tích hợp, thay mock bằng implementation thực tế.
- Không hard-code kết quả để che lỗi module khác.

## 6. Decision: Integration Responsibility

Nguyên tắc xử lý lỗi:

- Module nào lỗi, Owner module đó chịu trách nhiệm xử lý.
- Người tích hợp chịu trách nhiệm xác định integration boundary và cung cấp reproduction evidence.
- Không sửa thay business logic của module khác nếu chưa có sự thống nhất của Owner.

Thứ tự tích hợp:

1. Independent Development.
2. Pair Integration.
3. End-to-End Integration.
4. Cross-Team Integration.
5. Experiments and Report.

## 7. Consequences

### Advantages

- Trách nhiệm rõ ràng.
- Giảm xung đột khi phát triển song song.
- Hạn chế coupling giữa các module.
- Dễ xác định nguyên nhân lỗi.
- Contract-first integration giúp các module phát triển độc lập.

### Trade-offs

- Cần phối hợp khi thay đổi shared contract.
- Một số thay đổi cần nhiều Owner review.
- Mock response phải phản ánh đúng contract để tránh lỗi khi thay bằng implementation thật.

## 8. Acceptance Criteria

- Mỗi module có Owner.
- Mỗi shared contract có Owner chịu trách nhiệm.
- Không có module truy cập trái quyền vào Database của module khác.
- Các thay đổi cross-module được xác nhận trước khi merge.
- Có mock request/response cho quá trình phát triển độc lập.
- Có test evidence sau khi tích hợp.
- Những phần chưa triển khai được ghi rõ Mock hoặc Not Implemented.

## 9. References

- `pccv-htpt.docx`
- `phạm vi báo cáo.docx`
- `docs/contracts/`
- `docs/architecture/agent-communication.md`