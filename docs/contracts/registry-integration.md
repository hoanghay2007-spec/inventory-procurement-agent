
# Registry Integration Contract

## 1. Mục đích

Tài liệu quy định cách Inventory Agent tích hợp với Agent Registry trong Distributed Agent Network.

Registry cung cấp các chức năng:

- Register Agent.
- Lookup Agent theo capability.
- Quản lý trạng thái Agent.
- Resolve endpoint.
- Duy trì vòng đời đăng ký thông qua Heartbeat.

Inventory Agent sử dụng Registry chung của lớp, không tự xây dựng một Registry thay thế.

TV3 là Owner chịu trách nhiệm tích hợp Registry.

## 2. Phạm vi tích hợp

Inventory Agent cần hỗ trợ các hoạt động:

| Operation | Mục đích |
|---|---|
| Register | Đăng ký Agent Card |
| Re-register | Đăng ký lại Agent đã có ID |
| Lookup | Tìm Agent theo capability |
| Resolve Endpoint | Lấy business endpoint của Agent |
| Heartbeat | Duy trì trạng thái đăng ký nếu Registry yêu cầu |
| Unregister | Hủy đăng ký khi cần |

Các hoạt động phải tuân thủ API và lifecycle protocol do nhóm Registry cung cấp.

Không tự định nghĩa endpoint hoặc payload mới nếu Registry đã quy định.

## 3. Agent Registration

### 3.1. Điều kiện trước khi Register

Trước khi đăng ký:

1. Inventory Agent HTTP service phải hoạt động.
2. Health URL phải truy cập được.
3. Health URL phải trả HTTP 2xx.
4. Agent Card phải chứa thông tin chính xác.
5. Business endpoint phải có thể truy cập từ các Agent khác nếu cần tích hợp liên máy.

Phân biệt:

- Health URL: dùng để kiểm tra Agent.
- Business Endpoint: nơi Client hoặc Agent khác gọi nghiệp vụ.

Không sử dụng `127.0.0.1` hoặc `localhost` làm business endpoint nếu Client ở máy khác.

### 3.2. Agent Card

Thông tin đăng ký phải phản ánh Agent thực tế.

Các field cơ bản:

- `agent_id`
- `name` nếu Registry yêu cầu
- `domain`
- `description` nếu Registry yêu cầu
- `capabilities`
- `endpoint`
- `version`

Ví dụ theo hướng dẫn Registry:

```json
{
  "agent_id": "team_08_text",
  "name": "Text Processing Agent",
  "domain": "text",
  "description": "Dich vu xu ly van ban",
  "capabilities": ["echo_text"],
  "endpoint": "http://192.168.1.20:8010/invoke",
  "version": "1.0"
}
```

Đây là ví dụ của tài liệu Registry, không phải Agent Card cuối cùng của nhóm.

Inventory Agent phải sử dụng Agent Card đã thống nhất trong `agent-card.md`.

### 3.3. Join Token

Khi tạo Agent ID mới, Registry có thể yêu cầu Join Token.

Quy tắc:

- Sử dụng Join Token do quản trị viên cấp.
- Không đưa Join Token vào Agent Card.
- Không commit Join Token vào Git.
- Không chia sẻ Join Token qua issue hoặc log công khai.
- Không dùng Join Token để chiếm hoặc thay đổi Agent ID đã tồn tại.

Nếu Agent ID đã được đăng ký, sử dụng credential hiện có để re-register.

Không tạo Agent ID mới chỉ để khởi động lại service.

## 4. Credential và Configuration

Sau khi đăng ký thành công, Registry cung cấp:

- Agent configuration JSON.
- Ownership credential.

Các file cần được lưu trong thư mục riêng tư bên ngoài Git repository.

Ví dụ:

```text
agent-config/
    agent-inventory.json
    agent-inventory.credential
    companion-kit/
```

Quy tắc:

- Configuration JSON và credential được lưu theo hướng dẫn Registry.
- Không commit credential vào repository.
- Không gửi ownership credential cho Agent khác.
- Không ghi credential hoặc Authorization header vào log.
- Đường dẫn credential phải được cấu hình đúng trong Agent configuration.

Credential được sử dụng để xác thực quyền sở hữu Agent trong các thao tác lifecycle.

## 5. Registry Lifecycle Companion

Theo hướng dẫn Registry, Agent cần sử dụng Registry Lifecycle Companion để duy trì registration và Heartbeat.

Các bước tổng quát:

1. Khởi động HTTP Agent.
2. Kiểm tra Health URL trả HTTP 2xx.
3. Cấu hình Dashboard JSON path.
4. Cấu hình Agent health URL.
5. Chạy Registry Companion.
6. Kiểm tra trạng thái registration.
7. Giữ Companion hoạt động trong thời gian Agent cần duy trì trạng thái ONLINE.

Kết quả mong đợi:

```text
[INFO] Agent health: healthy
[INFO] Ownership verified; registration ONLINE
[INFO] Heartbeat accepted.
```

Lưu ý:

- Companion không tự khởi động HTTP Agent.
- Mỗi Agent ID chỉ sử dụng một Companion hoặc một lifecycle manager trên cùng một máy.
- Không chạy đồng thời nhiều cơ chế Heartbeat cho cùng Agent ID.

## 6. Heartbeat và Agent Status

Theo hướng dẫn Registry:

- Heartbeat mặc định được gửi 10 giây/lần.
- Registry cung cấp thông tin `last_heartbeat`.
- Registry cung cấp thông tin `lease_expires_at`.

Cần kiểm tra các giá trị này được cập nhật qua nhiều chu kỳ.

Khi Agent dừng và khởi động lại, trạng thái dự kiến:

```text
ONLINE
   |
   v
UNREGISTERED
   hoặc
UNREACHABLE
   |
   v
ONLINE
```

Cụ thể:

- Khi Companion phát hiện Agent dừng, Companion ngừng Heartbeat và cố gắng Unregister.
- Nếu Unregister không thành công, Agent có thể chuyển sang UNREACHABLE khi lease hết hạn.
- Khi Agent hoạt động lại, Companion sử dụng credential cũ để re-register.

Không tự triển khai một Heartbeat System khác thay thế Companion.

## 7. Agent Discovery

### 7.1. Lookup theo Capability

Client hoặc Agent cần tìm Provider có thể sử dụng Registry Lookup theo capability.

Ví dụ theo hướng dẫn Registry:

```http
GET /v1/agents?capability=echo_text
```

Ví dụ PowerShell:

```powershell
$registry = "https://103-180-134-53.sslip.io"

$providers = Invoke-RestMethod `
    "$registry/v1/agents?capability=echo_text"

$providers | Select-Object agent_id, status, endpoint
```

Đây là ví dụ endpoint trong tài liệu Registry.

Không tự thay đổi API path hoặc query parameter khi tích hợp.

### 7.2. Discovery Flow

```text
Inventory Agent
      |
      v
Lookup Capability
      |
      v
Agent Registry
      |
      v
Provider List
      |
      v
Check Agent Status
      |
      v
Resolve Business Endpoint
      |
      v
Call External Agent
```

Registry Discovery chỉ giúp tìm Agent phù hợp.

Sau Discovery, Inventory Agent vẫn phải:

- Kiểm tra dữ liệu trả về.
- Gọi đúng business endpoint.
- Thiết lập timeout.
- Xử lý Agent unavailable.
- Validate Response.
- Propagate Trace ID.

### 7.3. Client Discovery

Client chỉ thực hiện Discovery không cần Join Token hoặc ownership credential.

Không chia sẻ credential đăng ký Agent cho Client hoặc Agent khác.

## 8. Registry Availability

Nếu Registry tạm thời không khả dụng:

- Agent hiện tại không mặc định bị dừng.
- Agent đã biết có thể tiếp tục xử lý Request nếu endpoint vẫn truy cập được và thông tin còn phù hợp.
- Agent mới có thể không Discovery được.
- Không giả định Registry vẫn trả kết quả Lookup khi service bị lỗi.

Có thể sử dụng Agent Card đã cache nếu phù hợp.

Tuy nhiên:

- Cache không chứng minh Agent đích còn hoạt động.
- Request vẫn cần timeout.
- Phải xử lý Agent unavailable nếu endpoint không phản hồi.
- Khi Registry hoạt động lại, cần cập nhật thông tin Discovery.

Đây là chiến lược phía Inventory Agent, không phải cam kết về cơ chế cache của Registry.

## 9. Registry Error Handling

Các tình huống cần xử lý:

| Tình huống | Nguyên nhân / Cách xử lý |
|---|---|
| HTTP 403 khi tạo Agent ID | Kiểm tra Join Token |
| HTTP 401 khi re-register | Kiểm tra ownership credential và cấu hình credential path |
| Health unavailable | Kiểm tra Agent, host, port và Health URL |
| Agent UNREACHABLE | Kiểm tra Companion và Heartbeat |
| Card differs | Đối chiếu Dashboard với configuration JSON |
| Companion trùng instance | Chỉ chạy một lifecycle manager cho Agent ID |
| ONLINE nhưng Client không gọi được | Kiểm tra endpoint, IP, firewall, HTTP method và business authentication |
| Registry mất kết nối | Kiểm tra Internet/HTTPS, duy trì Companion để retry |

Không ánh xạ mọi lỗi Registry thành một Error Code mới.

Sử dụng Error Model chung khi trả lỗi về các module khác.

## 10. Security Requirements

- Join Token là thông tin bí mật.
- Ownership credential là thông tin bí mật.
- Không commit credential vào Git.
- Không ghi Authorization header vào log.
- Không gửi credential cho nhóm khác.
- Không dùng credential của Agent khác.
- Client Discovery không cần ownership credential.

Nếu Identity Gateway yêu cầu Authentication hoặc Authorization cho business endpoint, việc tích hợp phải tuân theo Identity Contract tương ứng.

Không tự định nghĩa Token Schema trong Registry Contract.

## 11. Module Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Sử dụng Agent Discovery khi cần tích hợp Client |
| TV2 | Cung cấp capability nghiệp vụ để công bố trong Agent Card |
| TV3 | Register, Re-register, Lookup, Heartbeat integration, endpoint resolution và network handling |
| TV4 | Cung cấp capability Inventory/Reservation thực tế |

TV3 là Owner của Registry Integration.

Các Owner module phải xác nhận capability thuộc phần mình trước khi TV3 công bố lên Registry.

## 12. Required Integration Tests

Các tình huống cần kiểm thử:

1. Register Agent thành công.
2. Re-register bằng credential cũ.
3. Lookup Agent theo capability.
4. Resolve đúng business endpoint.
5. Health URL không trả HTTP 2xx.
6. Companion ngừng hoạt động.
7. Agent dừng và khởi động lại.
8. Heartbeat được cập nhật.
9. Registry tạm thời không khả dụng.
10. Agent được Discovery nhưng business endpoint không truy cập được.

Minh chứng cần có:

- Agent Card đã đăng ký.
- Registration status ONLINE.
- Heartbeat được cập nhật.
- Discovery trả về đúng Agent.
- Agent khác gọi được business endpoint qua network.

## 13. Pending Owner Confirmation

Các nội dung cần TV3 xác nhận trong quá trình tích hợp:

1. Agent ID chính thức của nhóm.
2. Agent Card cuối cùng và các field Registry yêu cầu.
3. Capability thực tế được đăng ký.
4. Business endpoint và Health URL khi deploy.
5. Credential/configuration thực tế được cấp.
6. Quy trình vận hành Companion trên môi trường phát triển của nhóm.
7. Identity/Auth có bắt buộc với business endpoint hay không.

Không tự ý thay đổi Registry API, Heartbeat protocol hoặc credential lifecycle.
