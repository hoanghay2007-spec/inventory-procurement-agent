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