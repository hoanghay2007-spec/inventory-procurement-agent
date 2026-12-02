# Integration Test Scenarios

## 1. Purpose

Tài liệu định nghĩa các kịch bản kiểm thử tích hợp cho Inventory & Procurement Planning Agent.

Mục tiêu là xác nhận:

- Contract compatibility.
- Correct business workflow.
- Network reliability.
- Reservation correctness.
- Idempotency.
- Real Multi-Agent Integration.
- Observability.

## 2. Test Environment

Các thành phần:

- Client.
- Inventory Agent API.
- AI/NLU.
- Inventory/Reservation.
- Inventory Database.
- Registry.
- Broker khi sử dụng asynchronous communication.
- External Agent thật cho Cross-Team Integration.

Các test về concurrency và idempotency phải gọi qua Agent API, không gọi trực tiếp Database từ Client.

## 3. Functional Integration Tests

| ID | Scenario | Expected result |
|---|---|---|
| INT-01 | Search existing product | Product information returned |
| INT-02 | Search unknown product | `PRODUCT_NOT_FOUND` |
| INT-03 | Check available stock | Correct availability |
| INT-04 | Create reservation when sufficient stock | Reservation `HELD` |
| INT-05 | Reserve when stock is insufficient | No partial reservation |
| INT-06 | Fulfill valid reservation | `FULFILLED` and inventory updated |
| INT-07 | Cancel valid reservation | `CANCELLED` and reserved quantity released |
| INT-08 | Expired reservation | `EXPIRED` and reserved quantity released |
| INT-09 | Procurement feasible | Valid Procurement Plan |
| INT-10 | Procurement infeasible | `feasible=false` with reason |

## 4. AI and Procurement Tests

| ID | Scenario | Expected result |
|---|---|---|
| AI-01 | Valid natural-language request | Structured Request |
| AI-02 | Ambiguous product | Clarification, no guessed SKU |
| AI-03 | Missing quantity | Validation/clarification |
| AI-04 | Valid Supplier Offer | Offer accepted after validation |
| AI-05 | Stale Supplier Offer | Offer rejected |
| AI-06 | Offer stock below shortage | Offer filtered out |
| AI-07 | Offer exceeds budget | Offer filtered out |
| AI-08 | Offer misses deadline | Offer filtered out |
| AI-09 | Multiple feasible offers | Lowest total cost selected, then lead time |

Core procurement selects one supplier that covers the entire shortage. Multi-supplier procurement is out of scope.

## 5. Distributed Communication Tests

| ID | Scenario | Expected result |
|---|---|---|
| NET-01 | Discover Agent by capability | Agent Card returned |
| NET-02 | Resolve partner endpoint | Correct endpoint |
| NET-03 | Call available partner | Valid response |
| NET-04 | Partner offline | `AGENT_UNAVAILABLE` or useful `PARTIAL` result |
| NET-05 | Partner timeout | Timeout handled |
| NET-06 | Invalid partner response | Response rejected |
| NET-07 | Retry transient failure | Retry bounded |
| NET-08 | Registry unavailable | Cached discovery may be used, endpoint still checked |

## 6. Broker Tests

| ID | Scenario | Expected result |
|---|---|---|
| BR-01 | Send valid message | Broker returns 202 |
| BR-02 | Receive message | Receiver obtains envelope |
| BR-03 | ACK processed message | ACK accepted |
| BR-04 | Receive without valid token | 401 |
| BR-05 | Wrong identity or scope | 403 |
| BR-06 | Duplicate delivery | No duplicate business side effect |
| BR-07 | Trace propagation | Same workflow trace can be reconstructed |

Broker 202 means message accepted by Broker, not completed by receiver.

## 7. Concurrency and Idempotency Tests

| ID | Scenario | Expected result |
|---|---|---|
| DB-01 | Concurrent reservations for limited stock | No overbooking |
| DB-02 | Same key + same payload | Stored response replayed |
| DB-03 | Same key + different payload | `IDEMPOTENCY_CONFLICT` |
| DB-04 | Concurrent same key | At most one side effect |
| DB-05 | Retry after lost response | No duplicate reservation |
| DB-06 | Concurrent fulfill/cancel | Only one valid transition |
| DB-07 | Restart with HELD reservation | Expired reservation handled after restart |

Inventory invariant:

`0 <= reserved <= on_hand`

## 8. Observability Tests

| ID | Scenario | Expected result |
|---|---|---|
| OBS-01 | HTTP request | `X-Trace-Id` propagated |
| OBS-02 | Broker message | `trace_id` preserved |
| OBS-03 | Retry | `retry_count` recorded |
| OBS-04 | Multi-Agent workflow | Agent path reconstructable |
| OBS-05 | Authentication failure | No token or secret leaked |

## 9. Multi-Agent Acceptance Test

Yêu cầu:

- Inventory Agent thuộc nhóm hiện tại.
- Ít nhất hai partner Agent thật.
- Tổng cộng ít nhất ba Agent thuộc ít nhất ba nhóm.
- Các Agent cùng tham gia một task thực tế.

Evidence cần lưu:

- Agent IDs.
- Capabilities.
- Discovery result.
- Request/response.
- Trace ID.
- Timestamp.
- Kết quả workflow.
- Lỗi đã thử nghiệm và cách xử lý.

Mock Agent không được tính vào số lượng Agent thật.

## 10. Test Evidence

Mỗi test cần ghi:

| Field | Description |
|---|---|
| Test ID | Mã test |
| Date | Thời điểm chạy |
| Owner | Người thực hiện |
| Input | Request hoặc test data |
| Expected | Kết quả mong đợi |
| Actual | Kết quả thực tế |
| Status | PASS / FAIL / BLOCKED |
| Evidence | Log, screenshot hoặc response |

Không đánh dấu PASS nếu chỉ có code mà chưa chạy test.

## 11. Final Acceptance

- [ ] Functional integration passed.
- [ ] AI/Procurement integration passed.
- [ ] Registry discovery passed.
- [ ] Agent-to-Agent communication passed.
- [ ] Broker tests passed nếu Broker được sử dụng.
- [ ] Concurrency tests passed.
- [ ] Idempotency tests passed.
- [ ] Failure handling tests passed.
- [ ] Observability evidence available.
- [ ] Real Multi-Agent Integration completed.
- [ ] Mock và Not Implemented components được ghi rõ.