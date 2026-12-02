# ADR-0004: Agent Identity and Registry

- **Status:** Accepted
- **Date:** 2026-12-02
- **Primary Owner:** TV3
- **Related:** ADR-0002, `docs/contracts/registry-integration.md`

## 1. Context

Các Agent cần có định danh ổn định để đăng ký, khám phá và giao tiếp trong Distributed Agent Network.

Nhóm không tự xây dựng Service Registry hoặc Identity Provider nếu hạ tầng chung của lớp đã cung cấp.

## 2. Decision: Agent Identity

Mỗi Agent có một `agent_id` duy nhất trong phạm vi Registry.

Agent Card công bố thông tin cần thiết để Agent khác có thể khám phá và gọi dịch vụ.

Các thông tin tối thiểu theo phân công:

- `agent_id`
- `group_id` nếu sử dụng
- `domain`
- `capabilities`
- `endpoint`
- `status`
- `version`

Health endpoint được cấu hình theo hướng dẫn Registry Companion.

Business endpoint phải reachable từ máy Client/Agent khác. Không sử dụng `localhost` hoặc `127.0.0.1` làm endpoint cho giao tiếp liên máy.

## 3. Decision: Registry Integration

Sử dụng Agent Registry chung của lớp.

TV3 chịu trách nhiệm:

- Register Agent.
- Lookup theo capability.
- Resolve endpoint.
- Theo dõi trạng thái đăng ký.
- Tích hợp Companion/Lifecycle theo yêu cầu Registry.

Không tự xây Registry mới.

Không tự xây heartbeat system thay thế Registry. Nếu Registry yêu cầu Companion gửi heartbeat, TV3 phải tích hợp đúng protocol.

## 4. Decision: Identity and Credentials

Khi hạ tầng lớp yêu cầu Authentication/Authorization:

- Sử dụng Identity Infrastructure.
- Không tự xây Token Issuer.
- Không hard-code secret.
- Không commit credential vào Git.
- Không ghi Token, Join Token hoặc ownership credential vào log.

Registry Join Token và ownership credential chỉ sử dụng theo đúng mục đích mà Registry quy định.

Broker sử dụng Bearer Token theo Identity Infrastructure.

Các scope Broker:

- `broker:send`
- `broker:receive`
- `broker:ack`

Broker audience:

`urn:mi4304:staging:broker`

Broker phải kiểm tra danh tính `sub` phù hợp với `from` hoặc `agent_id` của operation tương ứng.

## 5. Discovery Flow

```mermaid
sequenceDiagram
    participant A as Inventory Agent
    participant R as Agent Registry
    participant E as External Agent

    A->>R: Discover by capability
    R-->>A: Agent Card
    A->>A: Resolve endpoint
    A->>E: HTTP business request
    E-->>A: HTTP response
    A->>A: Validate response
```

Discovery thành công không đồng nghĩa External Agent chắc chắn đang hoạt động. Request vẫn cần timeout và failure handling.

## 6. Registry Failure

Khi Registry unavailable:

- Không giả định Agent Card cache là bằng chứng Agent đang online.
- Có thể dùng cache hợp lệ nếu ứng dụng đã có dữ liệu.
- Khi gọi endpoint, vẫn phải timeout và xử lý lỗi.
- Khi Registry phục hồi, thực hiện refresh/re-register theo lifecycle contract.

Không tự định nghĩa TTL hoặc heartbeat interval khác với Registry Infrastructure.

## 7. Consequences

### Advantages

- Có định danh thống nhất trong mạng Agent.
- Hỗ trợ Service Discovery.
- Không phải vận hành Registry riêng.
- Credential và Token theo hạ tầng chung.

### Trade-offs

- Agent phụ thuộc Registry cho discovery mới.
- Registry outage ảnh hưởng khả năng khám phá Agent.
- Cached Agent Card có thể chứa endpoint đã lỗi thời.
- Credential phải được quản lý an toàn ngoài Git.

## 8. Ownership

TV3 là Owner tích hợp Registry, Agent Card, Discovery và Agent lifecycle.

Các thành viên khác sử dụng Agent ID, capability và endpoint theo contract đã thống nhất; không tự thay đổi thông tin đăng ký.

## 9. References

- `huong_dan_ket_noi_agent_registry.pdf`
- `agent-team-guide.pdf`
- `infra-guide.pdf`
- `docs/contracts/registry-integration.md`