# Distributed Failure Handling

## 1. Purpose

Quy định cách xử lý lỗi trong quá trình giao tiếp giữa Client, Inventory Agent và External Agent.

Phân biệt:

- Business failure: nghiệp vụ không đáp ứng điều kiện.
- Communication failure: lỗi giao tiếp mạng hoặc Agent.
- Validation failure: request/response không đúng contract.
- Persistence failure: lỗi transaction hoặc database.

## 2. Responsibility

| Failure area | Owner |
|---|---|
| Client timeout display | TV1 |
| AI/NLU validation | TV2 |
| Network timeout/retry | TV3 |
| Invalid Agent response | TV3 |
| Registry discovery failure | TV3 |
| Broker communication | TV3 |
| Database transaction failure | TV4 |
| Idempotency persistence | TV4 |
| Reservation concurrency | TV4 |

## 3. Timeout

Mọi network request đến External Agent phải có timeout.

Khi timeout:

1. Ghi nhận operation thất bại.
2. Ghi nhận Agent đích và trace.
3. Xác định operation có được phép retry hay không.
4. Không giữ database transaction trong lúc chờ network.
5. Nếu không thể hoàn tất workflow, trả lỗi hoặc `PARTIAL` tùy dữ liệu còn sử dụng được.

Timeout là trạng thái không xác định chắc chắn kết quả xử lý phía remote. Không được mặc định rằng remote chưa thực hiện side effect.

## 4. Retry

Retry chỉ áp dụng với lỗi transient phù hợp.

Chính sách retry đề xuất cho prototype:

- Tối đa 3 lần retry.
- Exponential backoff.
- Không retry vô hạn.
- Không retry lỗi validation hoặc business rule.
- Giữ nguyên Idempotency-Key khi retry cùng business operation.

Khi tạo message mới cho lần retry:

| Field | Behavior |
|---|---|
| `message_id` | Tạo mới |
| `conversation_id` | Giữ nguyên |
| `trace_id` | Giữ nguyên trong cùng workflow |
| `idempotency_key` | Giữ nguyên |

Retry transport không thay thế persistent deduplication.

## 5. Idempotency

Áp dụng cho side-effect operations:

- `reserve_stock`
- `fulfill_reservation`
- `cancel_reservation`

Semantics:

| Case | Expected behavior |
|---|---|
| New key | Execute operation |
| Same key + same payload | Replay stored response |
| Same key + different payload | `IDEMPOTENCY_CONFLICT` |
| Concurrent same key | At most one business side effect |

TV3 chịu trách nhiệm giữ key khi retry cùng business operation.

TV4 chịu trách nhiệm lưu key, request hash và stored response trong database.

## 6. Duplicate Message

Message Broker có thể giao lại message khi chưa nhận được ACK.

Receiver phải:

1. Kiểm tra message đã được xử lý hay chưa.
2. Không thực hiện side effect lần thứ hai.
3. Trả lại kết quả đã lưu nếu phù hợp.
4. ACK theo quy tắc Broker sau khi xử lý.

Không coi `message_id` mới là một business operation mới nếu nó là retry của cùng operation; cần kiểm tra Idempotency-Key.

## 7. Registry Failure

Khi Registry không khả dụng:

- Không thể thực hiện discovery mới.
- Có thể sử dụng thông tin discovery đã cache nếu còn phù hợp.
- Cache không chứng minh endpoint vẫn đang hoạt động.
- Vẫn phải kiểm tra endpoint thực tế bằng network request.
- Khi Registry phục hồi, thực hiện discovery lại khi cần.

Registry Companion không thay thế HTTP Agent và không tự khởi động Agent.

## 8. Broker Failure

Các tình huống cần phân biệt:

| Situation | Meaning |
|---|---|
| HTTP 202 | Broker đã tiếp nhận message |
| HTTP 401 | Authentication không hợp lệ |
| HTTP 403 | Không đủ scope hoặc identity không khớp |
| HTTP 503 | Broker không thể xác thực do JWKS unavailable theo hướng dẫn hạ tầng |
| Receive timeout | Chưa nhận được message trong thời gian chờ |

Không ghi token hoặc secret vào log.

## 9. Partial Failure

Dùng `PARTIAL` khi hệ thống vẫn có kết quả hữu ích nhưng một phần workflow không hoàn tất.

Ví dụ:

- Inventory Check thành công.
- Có shortage.
- Supplier Agent timeout.
- Hệ thống vẫn trả được availability và shortage.

Không chuyển business infeasibility thành communication error.

## 10. Out of Scope

Không triển khai trong core:

- Circuit Breaker.
- Distributed Lock.
- Replication.
- Full monitoring dashboard.

## 11. Completion Criteria

- [ ] Timeout được kiểm soát.
- [ ] Retry có giới hạn.
- [ ] Idempotency-Key được giữ khi retry.
- [ ] Duplicate message không tạo side effect lặp.
- [ ] Registry failure được xử lý.
- [ ] Broker failure được phân loại.
- [ ] Partial result được trả đúng semantics.
- [ ] Không log credential hoặc token.