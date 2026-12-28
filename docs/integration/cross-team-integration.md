# Cross-Team Integration

## 1. Purpose

Tài liệu hướng dẫn tích hợp Inventory & Procurement Planning Agent với Agent thuộc các nhóm khác trong mạng lưới Agent của lớp.

Mục tiêu nghiệm thu:

**Ít nhất 3 Agent thuộc ít nhất 3 nhóm cùng tham gia một task.**

Inventory Agent của nhóm là Agent thứ nhất. Vì vậy cần ít nhất hai partner Agent thật.

Mock Supplier Agent chỉ phục vụ development, không được tính là Real Cross-Team Integration.

## 2. Responsibility

TV3 là đầu mối kỹ thuật:

- Liên hệ partner team.
- Thống nhất capability và communication contract.
- Registry Discovery.
- Resolve endpoint.
- Agent-to-Agent Communication.
- Timeout/retry.
- Validate response.
- Trace propagation.
- Multi-Agent coordination.

TV2 phối hợp xác định dữ liệu và business semantics của Supplier Offer/Procurement.

## 3. Partner Selection

Trước khi tích hợp cần xác định:

| Information | Description |
|---|---|
| Team | Nhóm sở hữu Agent |
| Agent ID | Định danh Agent |
| Capability | Chức năng Agent cung cấp |
| Endpoint | Business endpoint có thể truy cập qua network |
| Request schema | Cấu trúc request |
| Response schema | Cấu trúc response |
| Protocol | HTTP hoặc Broker |
| Availability | Điều kiện hoạt động và giới hạn |

Không giả định capability hoặc schema của partner khi chưa được nhóm đó xác nhận.

## 4. Integration Workflow

```mermaid
sequenceDiagram
    participant I as Inventory Agent
    participant R as Registry
    participant E as External Agent

    I->>R: Discover by capability
    R-->>I: Agent Card / endpoint
    I->>I: Validate discovered information
    I->>E: HTTP request
    E-->>I: Response
    I->>I: Validate response
    I->>I: Continue workflow
```

Các bước:

1. Partner đăng ký Agent lên Registry.
2. Inventory Agent tìm Agent theo capability.
3. Resolve endpoint từ Agent Card.
4. Gửi request theo contract của partner.
5. Nhận và validate response.
6. Kết hợp kết quả vào workflow.
7. Ghi nhận trace và kết quả tích hợp.

Registry được dùng cho registration và discovery; không tự xây lại Registry.

## 5. Communication Rules

### Direct HTTP

Dùng khi cần request-response trực tiếp.

- Gọi business endpoint của partner.
- Sử dụng timeout.
- Validate HTTP status và response schema.
- Không gọi function nội bộ của partner.

### Message Broker

Dùng khi workflow cần giao tiếp bất đồng bộ.

Các endpoint theo Broker infrastructure:

- `POST /send`
- `GET /receive?agent_id=...&wait=20`
- `POST /messages/{message_id}/ack`

HTTP `202` chỉ có nghĩa Broker tiếp nhận message, không có nghĩa Agent đích đã xử lý xong.

Receiver ACK sau khi xử lý message theo quy tắc đã thống nhất.

## 6. Security

- Sử dụng Identity/Broker infrastructure của lớp theo hướng dẫn.
- Không tự tạo cơ chế Identity thay thế hạ tầng chung.
- Không đưa credential vào source code hoặc Git.
- Không ghi JWT, Authorization header, client secret, ownership credential hoặc join token vào log.

## 7. Partner Failure

Khi partner không phản hồi:

- Áp dụng timeout.
- Retry có giới hạn nếu lỗi thuộc nhóm transient.
- Không retry vô hạn.
- Không giả định request timeout đồng nghĩa partner chưa xử lý.
- Với side-effect operation, phải giữ nguyên Idempotency-Key khi retry.
- Nếu vẫn có kết quả Inventory hữu ích, xem xét trả `PARTIAL`.

## 8. Acceptance Criteria

- [ ] Có ít nhất hai partner Agent thật.
- [ ] Các Agent thuộc ít nhất ba nhóm.
- [ ] Discovery qua Registry thành công.
- [ ] Resolve endpoint thành công.
- [ ] Request/response đúng contract partner.
- [ ] Có ít nhất một task thực sự phối hợp ba Agent.
- [ ] Có trace evidence.
- [ ] Có kiểm thử partner offline hoặc timeout.
- [ ] Có tài liệu mô tả phần mock và phần real integration.

## 9. TV3 Integration Execution Status (PR #40)

This section records the current execution state. It does not mark real cross-team integration as complete.

### 9.1 Verified in-repository

- Direct HTTP AgentClient discovers providers through Registry and validates the callable endpoint.
- Direct HTTP requests propagate `X-Trace-Id`, `conversation_id`, and a stable `Idempotency-Key` when supplied.
- Response validation checks `reply_to`, `conversation_id`, `trace_id`, sender and recipient.
- Retry is bounded and enabled only when an idempotency key is supplied.
- Broker request/response correlation and Broker worker ACK trace propagation are implemented.
- PR #40 adds structured success/failure events for Direct HTTP invocation paths.

These are code-level and automated-test capabilities. They are not evidence that an external class Agent has been reached.

### 9.2 External partner inputs required

Real execution is BLOCKED until partner teams provide and confirm:

| Required input | Partner-provided value |
|---|---|
| Team / owner | Pending |
| Agent ID | Pending |
| Capability | Pending |
| Communication mode (HTTP or Broker) | Pending |
| Callable HTTP endpoint, if HTTP | Pending |
| Request schema and example | Pending |
| Response schema and example | Pending |
| Availability / timeout expectations | Pending |
| Test window and contact | Pending |

Do not call `https://pull.invalid` as an HTTP endpoint. For Broker Pull Agents, use Registry only for discovery/identity and communicate through the class Broker contract.

### 9.3 Execution checklist

- [ ] Confirm two real partner Agents from two other teams.
- [ ] Verify both Agent Cards are ONLINE in Registry.
- [ ] Confirm each partner capability and payload contract with its owner.
- [ ] Execute one workflow involving Inventory Agent and both real partner Agents.
- [ ] Capture discovery results, Agent IDs, message IDs, conversation ID and Trace ID.
- [ ] Verify trace continuity across each Agent hop.
- [ ] Exercise one partner timeout/offline case and record the actual result.
- [ ] If Broker is used, verify 202 is treated only as Broker acceptance; verify receiver processing and ACK separately.
- [ ] Attach sanitized logs / response evidence and mark each test PASS, FAIL or BLOCKED.

### 9.4 Current status

**BLOCKED — partner metadata and real Agent access have not yet been supplied in this repository context.**

Do not count mocks, MockTransport tests, or local test doubles as real cross-team integration. Do not claim the three-Agent acceptance criterion until a real workflow with at least three Agents from at least three teams has been executed and evidenced.
