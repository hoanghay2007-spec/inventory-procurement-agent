# ADR-0005: Distributed Reliability Policy

- **Status:** Accepted with pending details
- **Date:** 2026-12-02
- **Owners:** TV3, TV4
- **Related:** ADR-0002, ADR-0004

## 1. Context

Trong Distributed Agent Network, request có thể thất bại do timeout, Agent unavailable, network interruption hoặc duplicate message.

Nhóm cần phân định trách nhiệm giữa Communication Layer và Business Correctness Layer.

## 2. Decision: Timeout

Mọi network call phải có timeout hữu hạn.

Timeout thể hiện caller không nhận được response trong thời gian quy định. Timeout không chứng minh Receiver đã crash hoặc chưa thực hiện side effect.

Không sử dụng request chờ vô hạn.

Timeout cụ thể được cấu hình theo từng dependency, không hard-code rải rác trong business logic.

## 3. Decision: Retry

Retry chỉ áp dụng cho lỗi transient phù hợp, ví dụ:

- `TIMEOUT`
- `AGENT_UNAVAILABLE`

Không retry business validation error hoặc business infeasibility.

Retry policy prototype:

- Tối đa 3 lần retry.
- Exponential Backoff.
- Không retry vô hạn.
- Không retry lỗi không thể khắc phục bằng việc gửi lại request.

Khi retry cùng business operation:

- Giữ nguyên Idempotency-Key.
- Giữ nguyên `conversation_id`.
- Giữ nguyên `trace_id`.
- Nếu tạo message mới, sử dụng `message_id` mới.

## 4. Decision: Idempotency

Các side-effect operation phải được bảo vệ khỏi việc thực hiện lặp.

HTTP request sử dụng `Idempotency-Key` theo Idempotency Contract.

Quy tắc:

| Trường hợp | Kết quả |
|---|---|
| Same key + same payload | Replay stored response |
| Same key + different payload | `IDEMPOTENCY_CONFLICT` |
| Concurrent same key | Tối đa một business side effect |

TV3 chịu trách nhiệm truyền key đúng khi retry.

TV4 chịu trách nhiệm persistence, deduplication và correctness của side effect.

Không coi `message_id` là thay thế cho `Idempotency-Key`.

## 5. Decision: Broker Delivery

Broker được xử lý theo hướng có thể giao message trùng.

Receiver phải:

- Kiểm tra message trước khi dispatch.
- Xử lý duplicate delivery.
- Chỉ ACK theo kết quả xử lý thực tế.
- Không coi `202 Accepted` là business success.

Không giả định exactly-once delivery.

Cơ chế deduplication bền vững và xử lý message sau restart phải phối hợp giữa TV3 và TV4.

## 6. Decision: Partial Failure

Một dependency failure không nhất thiết khiến toàn bộ workflow trở thành `ERROR`.

Nếu hệ thống vẫn có thể trả kết quả nghiệp vụ hữu ích, sử dụng `PARTIAL` theo API Contract.

Ví dụ:

Supplier Agent unavailable nhưng Inventory Agent vẫn trả được:

- Product information.
- Availability.
- Shortage.
- Warning về procurement chưa hoàn tất.

Không che giấu dependency failure.

## 7. Decision: Business Result vs System Error

Phân biệt:

- Business infeasibility: nghiệp vụ không đáp ứng được điều kiện.
- System error: hệ thống không thể xử lý đúng operation.

Thiếu hàng không mặc định là system error.

Không tìm được Supplier Offer phù hợp không tự động đồng nghĩa với lỗi network hoặc internal error.

Business result phải được biểu diễn theo Response Contract.

## 8. Transaction Boundary

TV4 chịu trách nhiệm local transaction liên quan đến Inventory và Reservation.

Một transaction cần bao phủ các thao tác persistence liên quan để đảm bảo correctness, ví dụ:

```text
Claim / Check Idempotency Key
        |
        v
Conditional Inventory Update
        |
        v
Insert Reservation
        |
        v
Save Stable Operation Result
        |
        v
COMMIT
```

Nếu thao tác thất bại, rollback transaction.

Không giữ Database Transaction mở trong lúc gọi LLM, Registry, Broker hoặc External Agent.

## 9. Out-of-Scope Reliability Mechanisms

Không triển khai hoặc tuyên bố đã triển khai:

- Distributed Lock.
- Replication.
- Circuit Breaker.
- Custom Message Broker.
- Custom Service Registry.

## 10. Ownership

| Nội dung | Owner |
|---|---|
| Network Timeout | TV3 |
| Communication Retry | TV3 |
| Agent Unavailable Handling | TV3 |
| Invalid External Response | TV3 |
| Message Delivery / ACK | TV3 |
| Idempotency Persistence | TV4 |
| Duplicate Side-effect Protection | TV4 |
| Transaction / Rollback | TV4 |
| Concurrency Correctness | TV4 |

## 11. Pending Confirmation

- Timeout cụ thể cho từng dependency.
- Retry delay cụ thể.
- Broker redelivery policy.
- Persistent message processing state.
- Quy tắc phục hồi message sau restart.

## 12. References

- `pccv-htpt.docx`
- `phạm vi báo cáo.docx`
- `huong-dan-su-dung-broker.pdf`
- `infra-guide.pdf`
- `docs/contracts/idempotency.md`
- `docs/contracts/error-model.md`