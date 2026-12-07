# AGENT CARD CONTRACT

## 1. Mục đích

Agent Card mô tả danh tính, domain, capabilities và endpoint của Inventory & Procurement Planning Agent trong Distributed Agent Network.

Agent Card được sử dụng cho:

- Agent Registration.
- Agent Discovery.
- Capability Lookup.
- Resolve Endpoint.
- Hỗ trợ các Agent khác xác định khả năng của Inventory Agent.

Registry lưu thông tin Agent nhưng không khởi động Agent và không chuyển tiếp business request.

## 2. Agent Card Schema

### 2.1. Các trường chính

| Field | Type | Required | Ý nghĩa |
|---|---|---|---|
| `agent_id` | String | Yes | Định danh duy nhất của Agent |
| `name` | String | Yes | Tên hiển thị của Agent |
| `domain` | String | Yes | Domain nghiệp vụ |
| `description` | String | Yes | Mô tả chức năng Agent |
| `capabilities` | Array of String | Yes | Danh sách capability được cung cấp |
| `endpoint` | String | Yes | Endpoint theo cơ chế đăng ký Agent |
| `version` | String | Yes | Phiên bản Agent |
| `group_id` | String | Optional | ID nhóm nếu sử dụng |
| `status` | String | Registry-managed | Trạng thái Agent trong Registry |

Các trường `name` và `description` được sử dụng theo mẫu Agent Card của Registry Infrastructure.

`group_id` là trường tùy chọn theo phân công chung của nhóm.

`status` phản ánh trạng thái lifecycle do Registry quản lý; không tự đặt giá trị ONLINE trong Agent Card để thay thế heartbeat.

### 2.2. Agent Card của nhóm

Ví dụ cấu hình cho Inventory & Procurement Planning Agent:

```json
{
  "agent_id": "team_x_inventory",
  "name": "Inventory & Procurement Planning Agent",
  "domain": "inventory_procurement",
  "description": "Campus bookstore inventory and procurement agent",
  "capabilities": [
    "search_product",
    "check_availability",
    "reserve_stock",
    "fulfill_reservation",
    "cancel_reservation",
    "suggest_substitute",
    "build_procurement_plan"
  ],
  "endpoint": "<business-endpoint-reachable-from-other-machines>",
  "version": "1.0"
}
```

Đây là mẫu contract. Trước khi đăng ký thực tế, nhóm phải thay:

- `team_x_inventory` bằng Agent ID được Registry cấp hoặc chấp nhận.
- `endpoint` bằng endpoint phù hợp với chế độ kết nối đã thống nhất.
- `capabilities` bằng danh sách capability thực sự được triển khai.

Không sử dụng nguyên giá trị placeholder trong môi trường tích hợp.

## 3. Capability Contract

At the current TV3 integration stage, the shared dispatcher recognizes the capability names below and returns an explicit `MOCK` result until TV2/TV4 handlers are registered. Recognition by the dispatcher is not evidence that the business capability is implemented or production-ready. Agent Card publication must therefore be limited to capabilities verified as available in the running deployment.


Các capability dự kiến của Inventory Agent:

| Capability | Chức năng | Business Owner |
|---|---|---|
| `search_product` | Tìm kiếm sản phẩm | TV4 phối hợp TV2 |
| `check_availability` | Kiểm tra tồn kho khả dụng | TV4 |
| `reserve_stock` | Tạo Reservation | TV4 |
| `fulfill_reservation` | Hoàn tất Reservation | TV4 |
| `cancel_reservation` | Hủy Reservation | TV4 |
| `suggest_substitute` | Đề xuất sản phẩm thay thế | TV2 |
| `build_procurement_plan` | Lập kế hoạch thu mua | TV2 |

### 3.1. Quy tắc

- Capability phải phản ánh chức năng thực tế của Agent.
- Không quảng bá capability chưa được triển khai hoặc chưa sẵn sàng.
- Các capability nghiệp vụ được tiếp nhận thông qua API Contract.
- Capability name phải thống nhất giữa Agent Card, Registry Discovery và request payload.
- Không tự ý thay đổi capability name khi chưa có sự đồng ý của các Owner liên quan.

### 3.2. Capability naming cần xác nhận

Trong tài liệu phạm vi ban đầu có capability `release_reservation`, trong khi contract hiện tại sử dụng `cancel_reservation`.

Hai tên này chưa được tự động coi là alias của nhau.

TV3 và TV4 phải xác nhận tên cuối cùng trước khi đăng ký Agent Card thực tế. Trong thời gian chờ xác nhận, ví dụ trên sử dụng `cancel_reservation` theo Core Business Flow.

## 4. Endpoint và Health URL

### 4.1. Business Endpoint

Business Endpoint là nơi Client hoặc Agent khác gửi request nghiệp vụ đến Inventory Agent.

Ví dụ:

```text
http://192.168.1.20:8000/agent
```

Đây chỉ là địa chỉ minh họa.

Quy tắc:

- Endpoint phải đúng với API Contract.
- Nếu Client chạy trên máy khác, endpoint phải reachable từ máy Client.
- Không đăng ký `127.0.0.1` hoặc `localhost` làm business endpoint cho kết nối liên máy.
- Phải kiểm tra firewall, host, port và HTTP method.

### 4.2. Health URL

Health URL dùng để Registry Lifecycle Companion kiểm tra trạng thái sẵn sàng của Agent.

Ví dụ:

```text
http://127.0.0.1:8000/health
```

Health URL:

- Phải trả HTTP 2xx khi Agent sẵn sàng.
- Được cấu hình riêng cho Companion.
- Không đồng nghĩa với Business Endpoint.
- Không tự thay thế Registry Heartbeat.

### 4.3. Direct HTTP và Broker Pull

Inventory Agent hỗ trợ hai cơ chế tiếp nhận request:

**Direct HTTP**

Client hoặc Agent khác gọi business endpoint trực tiếp.

**Broker Pull**

Inventory Agent chủ động lấy message qua Broker bằng `GET /receive`.

Theo hướng dẫn Registry, khi đăng ký Agent chạy chế độ Broker Pull, endpoint trên Agent Card được điền:

```text
https://pull.invalid
```

Đây là giá trị quy ước cho chế độ Pull, không phải business endpoint để Client gọi trực tiếp.

Vì nhóm dự kiến hỗ trợ đồng thời Direct HTTP và Broker Pull, TV3 cần xác nhận với Registry Infra cách biểu diễn hai cơ chế trên trong một Agent Card. Không tự giả định Registry hỗ trợ hai endpoint trong cùng một Card.

Trong thời gian chưa có xác nhận, phải phân biệt rõ:

- Direct HTTP business endpoint.
- Registry endpoint value cho Broker Pull mode.
- Health URL dành cho Companion.

## 5. Agent Registration và Lifecycle

Quy trình đăng ký:

1. Khởi động Inventory Agent HTTP service.
2. Kiểm tra Health URL trả HTTP 2xx.
3. Đăng ký Agent Card trên Registry Dashboard.
4. Sử dụng Join Token nếu tạo Agent ID mới.
5. Lưu ownership credential và cấu hình JSON an toàn ngoài Git repository.
6. Khởi động Registry Lifecycle Companion.
7. Kiểm tra trạng thái ONLINE và Heartbeat.

Quy tắc:

- Không tự xây lại Registry.
- Không tự triển khai một hệ thống Heartbeat thay thế Companion.
- Không chạy hai Companion hoặc lifecycle manager cho cùng Agent ID trên một máy.
- Khi Agent đã có ID, sử dụng credential tương ứng để re-register.
- Không tạo Agent ID mới chỉ để khởi động lại Agent.

## 6. Discovery

Agent khác có thể tìm Inventory Agent thông qua Registry theo capability.

Discovery flow:

```text
External Agent
      |
      | Query capability
      v
   Registry
      |
      | Matching Agent Card
      v
External Agent
      |
      | Resolve endpoint
      v
Inventory Agent
```

Quy tắc:

- Registry Discovery chỉ cung cấp thông tin Agent.
- Discovery thành công không chứng minh endpoint đang online tại thời điểm gọi.
- Client phải xử lý timeout và Agent Unavailable.
- Nếu dùng Cached Agent Card, cache không thay thế kiểm tra khả năng kết nối thực tế.

## 7. Security

- Join Token chỉ sử dụng khi đăng ký Agent ID mới.
- Ownership credential và file cấu hình JSON phải lưu ngoài Git repository.
- Không commit credential, client_secret hoặc Join Token.
- Không ghi Authorization header hoặc JWT thô vào log.
- Không chia sẻ ownership credential cho nhóm khác.
- Các thao tác Broker Authentication tuân theo Identity và Broker Integration Contract.

## 8. Ownership

| Nội dung | Owner |
|---|---|
| Agent Card Schema | TV3 phối hợp cả nhóm |
| Agent ID và Registry Registration | TV3 |
| Capability/API exposure | TV3 |
| Business capability implementation | TV2 / TV4 theo module |
| Health endpoint | TV3 |
| Registry Lifecycle Companion | TV3 |
| Agent Discovery | TV3 |
| Agent Card validation | TV3 |

TV3 chịu trách nhiệm tích hợp Registry, không thay thế business implementation của TV2 hoặc TV4.

## 9. Integration Checklist

Trước khi công bố Agent Card cho các nhóm khác:

- [ ] Agent ID hợp lệ và duy nhất.
- [ ] Name, domain và description chính xác.
- [ ] Capabilities khớp với chức năng đã triển khai.
- [ ] Capability names được các Owner xác nhận.
- [ ] Business endpoint phù hợp với chế độ kết nối.
- [ ] Business endpoint reachable từ máy khác nếu dùng Direct HTTP.
- [ ] Health URL trả HTTP 2xx.
- [ ] Agent Card đã đăng ký trên Registry.
- [ ] Registry Lifecycle Companion đang hoạt động.
- [ ] Agent status là ONLINE.
- [ ] Heartbeat được cập nhật.
- [ ] Agent khác có thể Discovery theo capability.
- [ ] Không có credential hoặc secret trong Git repository.