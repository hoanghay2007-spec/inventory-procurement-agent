# REGISTRY INTEGRATION CONTRACT

## 1. Mục đích

Tài liệu quy định cách Inventory & Procurement Planning Agent tích hợp với Agent Registry của lớp MI4034.

Registry được sử dụng để:

- Đăng ký Agent.
- Quản lý Agent Card.
- Duy trì Agent Status và Heartbeat.
- Discovery Agent theo capability.
- Resolve business endpoint.

Inventory Agent chỉ tích hợp với Registry chung, không tự xây dựng Registry riêng.

## 2. Thành phần và trách nhiệm

| Thành phần | Trách nhiệm |
|---|---|
| Inventory Agent | Cung cấp HTTP service và Agent Card |
| Agent Registry | Registration, Discovery, Agent Status |
| Registry Dashboard | Đăng ký Agent và quản lý thông tin Agent |
| Registry Lifecycle Companion | Kiểm tra Health URL và duy trì Heartbeat |
| Identity | Cấp `client_secret` phục vụ Broker Authentication |
| Message Broker | Asynchronous message transport |

**Lưu ý:** Registry không khởi động Inventory Agent và không chuyển tiếp business request. Companion cũng không thay thế HTTP service của Inventory Agent. <FileCite ref_id="turn45file7"/>

## 3. Agent Registration

### 3.1. Điều kiện trước khi đăng ký

Trước khi đăng ký Agent, cần chuẩn bị:

- Inventory Agent HTTP service đang chạy.
- Health URL trả HTTP 2xx.
- Business endpoint đã xác định.
- Agent ID hợp lệ.
- Agent Card đúng schema.
- Join Token do Registry Administrator cấp nếu tạo Agent ID mới.

### 3.2. Agent ID

Theo Registry Guide:

- Chỉ sử dụng chữ cái, chữ số, `_` và `-`.
- Độ dài tối đa 64 ký tự.
- Ký tự đầu tiên phải là chữ cái hoặc chữ số.

Regex tương ứng:

```regex
^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$
```

Agent ID phải duy nhất trong Registry.

### 3.3. Agent Card

Ví dụ:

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
  "endpoint": "http://<reachable-host>:<port>/agent",
  "version": "1.0"
}
```

Đây là mẫu. Khi đăng ký thật, phải sử dụng Agent ID và endpoint thực tế.

Không sử dụng `localhost` hoặc `127.0.0.1` làm business endpoint khi Agent khác cần gọi từ máy khác.

### 3.4. Đăng ký trên Dashboard

Quy trình:

1. Khởi động Inventory Agent.
2. Kiểm tra Health URL.
3. Truy cập Registry Dashboard.
4. Chọn đăng ký Agent.
5. Điền Agent Card.
6. Nhập Join Token nếu tạo ID mới.
7. Hoàn tất đăng ký.
8. Tải ownership credential và file JSON cấu hình.
9. Lưu các file ngoài Git repository.

Registry Dashboard theo hướng dẫn:

`https://103-180-134-53.sslip.io/`

Registry Health:

`https://103-180-134-53.sslip.io/v1/health`

Không đưa Join Token vào Agent Card hoặc source code.

## 4. Business Endpoint và Health URL

Hai URL có mục đích khác nhau.

### 4.1. Business Endpoint

Business endpoint là nơi Client hoặc Agent khác gửi request nghiệp vụ.

Ví dụ:

```text
http://192.168.1.20:8000/agent
```

Yêu cầu:

- Phải đúng với API Contract.
- Phải truy cập được từ máy Client/Agent khác nếu sử dụng Direct HTTP liên máy.
- Không sử dụng loopback address cho kết nối liên máy.
- Phải kiểm tra host, port, firewall và HTTP method.

### 4.2. Health URL

Health URL được Registry Lifecycle Companion sử dụng để kiểm tra trạng thái sẵn sàng của Inventory Agent.

Ví dụ:

```text
http://127.0.0.1:8000/health
```

Yêu cầu:

- Sử dụng HTTP GET.
- Trả HTTP 2xx khi Agent sẵn sàng.
- Được cấu hình riêng trong Companion.
- Không thay thế business endpoint.
- Không thay thế Registry Heartbeat.

Health URL có thể sử dụng `127.0.0.1` khi Companion chạy cùng máy với Inventory Agent. <FileCite ref_id="turn45file2"/> <FileCite ref_id="turn45file5"/>

## 5. Direct HTTP và Broker Pull Registration

Inventory Agent dự kiến hỗ trợ:

1. Direct HTTP qua business endpoint.
2. Broker Pull qua Message Broker.

### 5.1. Direct HTTP Mode

Agent Card sử dụng business endpoint thực tế:

```text
http://<reachable-host>:<port>/agent
```

Client hoặc Agent khác Discovery Agent Card rồi gọi trực tiếp endpoint này.

### 5.2. Broker Pull Mode

Theo Agent Team Guide, nếu Agent chạy chế độ Pull theo hướng dẫn Broker, endpoint trong Agent Card được điền:

```text
https://pull.invalid
```

Đây là giá trị quy ước cho Pull Mode, không phải địa chỉ HTTP service thực tế để Client gọi nghiệp vụ. <FileCite ref_id="turn45file0"/>

### 5.3. Dual-entry

Nhóm dự kiến hỗ trợ đồng thời Direct HTTP và Broker Pull.

Tuy nhiên, tài liệu hạ tầng hiện tại mô tả hai cách khai báo endpoint theo từng chế độ. Chưa có căn cứ để khẳng định Registry hỗ trợ hai endpoint độc lập trong cùng một Agent Card.

Do đó:

- Không tự thêm `business_endpoint` hoặc `broker_endpoint` vào Agent Card khi Registry chưa hỗ trợ.
- Không đăng ký `https://pull.invalid` rồi sử dụng nó như business endpoint.
- TV3 cần xác nhận với Registry Infra cách đăng ký phù hợp cho Agent hỗ trợ cả hai cơ chế.
- Trong khi chờ xác nhận, giữ riêng cấu hình runtime của Direct HTTP endpoint, Broker URL và Health URL.

## 6. Registry Lifecycle Companion

### 6.1. Mục đích

Registry Lifecycle Companion chạy cạnh Inventory Agent để:

- Kiểm tra Health URL.
- Duy trì registration lifecycle.
- Gửi Heartbeat.
- Phát hiện Agent không còn sẵn sàng.
- Hỗ trợ Agent đăng ký lại khi khởi động.

Companion không khởi động Inventory Agent. HTTP service phải chạy trước khi khởi động Companion.

### 6.2. Cấu hình

Các thành phần cần chuẩn bị:

```text
agent-config/
    agent-team_x_inventory.json
    agent-team_x_inventory.credential

companion-kit/
    registry-companion-start.cmd
    registry-companion-start.sh
    registry_companion_launcher.py
    registry-companion.pyz
```

Tên file chỉ mang tính minh họa.

JSON và credential phải được lưu ngoài Git repository.

Trường `AGENT_CREDENTIAL_FILE` trong JSON tham chiếu tới credential file theo cấu hình Companion.

### 6.3. Khởi động

Trình tự:

1. Khởi động Inventory Agent HTTP service.
2. Kiểm tra Health URL trả HTTP 2xx.
3. Chạy Registry Companion Launcher.
4. Chọn Dashboard JSON.
5. Nhập Health URL.
6. Hoàn thành bước kiểm tra.
7. Kiểm tra log xác nhận Registration ONLINE.
8. Kiểm tra Heartbeat accepted.
9. Giữ Companion chạy trong quá trình Agent hoạt động.

### 6.4. Lifecycle Rules

- Mỗi Agent ID chỉ sử dụng một Companion hoặc một lifecycle manager.
- Không chạy đồng thời Companion và SDK Heartbeat cho cùng Agent ID.
- Khi Agent đã được đăng ký, sử dụng ownership credential cũ để re-register.
- Không tạo Agent ID mới chỉ để khởi động lại service.
- Khi thay đổi JSON hoặc đường dẫn cấu hình, sử dụng quy trình New Setup theo Registry Guide.

Registry Companion là thành phần riêng với Broker Worker. Không gộp hai trách nhiệm này thành một cơ chế. <FileCite ref_id="turn45file2"/>

## 7. Ownership Credential và Join Token

Hai loại credential có mục đích khác nhau.

| Credential | Mục đích |
|---|---|
| Join Token | Đăng ký Agent ID mới |
| Ownership Credential | Duy trì Registry lifecycle, Heartbeat và các thao tác quản lý Agent |
| Client Secret | Đổi lấy JWT để gọi Broker |

Quy tắc:

- Join Token không được dùng thay ownership credential.
- Ownership credential không được dùng thay JWT Broker.
- Client Secret chỉ được lưu an toàn ngoài Git.
- Không gửi credential cho nhóm khác.
- Không ghi credential vào source code hoặc logs.
- Khi re-register Agent đã tồn tại, sử dụng credential cũ.

## 8. Discovery

### 8.1. Mục đích

Agent Discovery giúp tìm Agent cung cấp capability cần thiết.

Ví dụ workflow:

```text
Inventory Agent
      |
      | Query capability
      v
   Registry
      |
      | Matching Agent Card
      v
Inventory Agent
      |
      | Resolve endpoint
      v
External Agent
```

### 8.2. Quy tắc

- Discovery theo capability.
- Sử dụng Agent Card để resolve endpoint.
- Kiểm tra endpoint trước khi gọi.
- Discovery thành công không bảo đảm endpoint vẫn online.
- Network call phải có timeout.
- Xử lý Agent Unavailable theo Error Model.

### 8.3. Registry API v1.0 đã được hướng dẫn công bố

Base URL mặc định:

```text
https://103-180-134-53.sslip.io
```

Health:

```http
GET /v1/health
```

Discovery theo capability (không cần Join Token hoặc ownership credential):

```http
GET /v1/agents?capability={capability}
```

Response được hướng dẫn sử dụng như danh sách Provider, với các field tối thiểu cần đọc là `agent_id`, `status`, `endpoint`. Không có kết quả phù hợp thì trả mảng rỗng `[]`.

Tra cứu trạng thái Agent:

```http
GET /v1/agents/{agent_id}/status
```

Các field trạng thái được tài liệu nêu gồm `agent_id`, `status`, `last_heartbeat`, `lease_expires_at`.

Ví dụ:

```bash
curl "https://103-180-134-53.sslip.io/v1/agents?capability=check_availability"
curl "https://103-180-134-53.sslip.io/v1/agents/team_x_inventory/status"
```

Quy tắc triển khai:
- Chỉ gọi GET công khai cho Discovery/Status; không gửi Join Token hoặc ownership credential từ Client.
- Parse response có kiểm tra kiểu dữ liệu; response sai schema phải báo Registry protocol error, không được âm thầm chọn endpoint.
- Chỉ chọn Provider có status `ONLINE` và capability khớp yêu cầu.
- Không hard-code business endpoint; lấy endpoint từ Agent Card trả về.
- Discovery trả rỗng là kết quả hợp lệ, không phải lỗi transport.
- Dùng timeout hữu hạn. Registry unavailable phải được phân biệt với không có Provider.
- Status/heartbeat chỉ là snapshot; endpoint vẫn có thể unreachable sau discovery.

### 8.4. Registration và Lifecycle qua Companion

Hướng dẫn Registry quy định đăng ký Agent qua Dashboard, tải JSON + ownership credential và chạy Registry Lifecycle Companion. Companion kiểm tra Health URL, duy trì heartbeat, re-register khi Agent khởi động lại và unregister best-effort khi dừng.

TV3 tích hợp quy trình vận hành này bằng Companion Kit chính thức; không tự tạo endpoint registration/heartbeat/unregister, không chạy song song hai lifecycle manager cho cùng Agent ID. File JSON và credential đặt ngoài Git.

## 9. Registry Failure Handling

### 9.1. Registry Unavailable

Khi Registry tạm thời không khả dụng:

- Không giả định Agent Discovery mới sẽ thành công.
- Có thể sử dụng Cached Agent Card nếu đã có.
- Cached Agent Card không chứng minh endpoint đang online.
- Network call vẫn phải có timeout.
- Companion tiếp tục retry theo cơ chế của Registry.
- Sau khi Registry phục hồi, kiểm tra registration và Heartbeat.

### 9.2. Agent Unreachable

Nếu Registry báo UNREACHABLE:

- Kiểm tra Inventory Agent có đang chạy.
- Kiểm tra Health URL.
- Kiểm tra host và port.
- Kiểm tra Companion có đang chạy.
- Kiểm tra ownership credential.
- Kiểm tra Agent ID và JSON cấu hình.

### 9.3. Restart

Khi Inventory Agent restart:

1. Khởi động HTTP service.
2. Kiểm tra Health URL.
3. Khởi động lại Companion launcher.
4. Xác nhận Registration ONLINE.
5. Xác nhận Heartbeat được chấp nhận.

## 10. Security

- Không commit Join Token.
- Không commit ownership credential.
- Không commit Client Secret.
- Không commit file JSON chứa thông tin bí mật.
- Không ghi Authorization header hoặc JWT thô vào logs.
- Không chia sẻ credential trong issue công khai hoặc ảnh chụp.
- Chỉ dùng credential đúng mục đích.

## 11. Ownership

| Thành phần | Owner |
|---|---|
| Agent Card | TV3 phối hợp nhóm |
| Agent Registration | TV3 |
| Registry Companion | TV3 |
| Health URL integration | TV3 |
| Heartbeat lifecycle | TV3 |
| Agent Discovery | TV3 |
| Endpoint resolution | TV3 |
| Business capability implementation | TV2 / TV4 theo module |
| Broker Worker | TV3 |
| Broker Authentication | TV3 |

TV3 chỉ tích hợp Registry, không xây dựng Registry hoặc Identity Service thay cho nhóm Infrastructure.

## 12. Integration Checklist

- [ ] Inventory Agent HTTP service hoạt động.
- [ ] Health URL trả HTTP 2xx.
- [ ] Agent ID hợp lệ.
- [ ] Agent Card đúng schema.
- [ ] Capability khớp chức năng thực tế.
- [ ] Business endpoint reachable từ máy khác khi dùng Direct HTTP.
- [ ] Agent đã đăng ký trên Registry.
- [ ] Ownership credential được lưu an toàn.
- [ ] Client Secret được lưu an toàn.
- [ ] Companion hoạt động.
- [ ] Registration status là ONLINE.
- [ ] Heartbeat được chấp nhận.
- [ ] Discovery theo capability thành công.
- [ ] Agent restart và re-register thành công.
- [ ] Không có secret hoặc credential trong Git.

## 13. Pending Owner Confirmation

1. Cách đăng ký Agent Card cho dual-entry Direct HTTP và Broker Pull.
2. Capability names cuối cùng, đặc biệt `cancel_reservation` và `release_reservation`.
3. Registry API endpoint và payload chi tiết theo phiên bản triển khai thực tế.
4. Cách sử dụng Cached Agent Card khi Registry tạm unavailable.
5. Cấu hình deployment endpoint thực tế của nhóm.