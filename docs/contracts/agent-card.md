
# Agent Card Contract

## 1. Mục đích

Agent Card là thông tin mô tả một Agent trong Distributed Agent Network.

Agent Card giúp các thành phần khác:

- Nhận diện Agent thông qua `agent_id`.
- Xác định domain mà Agent phụ trách.
- Khám phá các capability mà Agent cung cấp.
- Lấy endpoint để giao tiếp qua network.
- Kiểm tra trạng thái và phiên bản Agent.

TV3 là Owner của Agent Card và chịu trách nhiệm tích hợp với Agent Registry.

## 2. Agent Card Schema

### 2.1. Các trường tối thiểu

Theo `pccv-htpt.docx`, Agent Card cần có:

| Field | Type | Ý nghĩa |
|---|---|---|
| `agent_id` | string | Định danh duy nhất của Agent |
| `domain` | string | Lĩnh vực nghiệp vụ của Agent |
| `capabilities` | array of string | Danh sách capability được cung cấp |
| `endpoint` | string | Network endpoint của Agent |
| `status` | string | Trạng thái Agent |
| `version` | string | Phiên bản Agent |

`group_id` được sử dụng nếu cần phân biệt nhóm sở hữu Agent.

### 2.2. Các trường mở rộng trong tài liệu phạm vi

Ví dụ Agent Card trong `phạm vi báo cáo.docx` có thêm:

| Field | Type | Ý nghĩa |
|---|---|---|
| `group_id` | string | Định danh nhóm |
| `health_endpoint` | string | Endpoint kiểm tra sức khỏe Agent |

Các trường mở rộng này được giữ lại trong contract để phục vụ tích hợp, nhưng cần xác nhận với Registry về yêu cầu thực tế.

## 3. Inventory Procurement Agent Card

Ví dụ Agent Card của hệ thống:

```json
{
  "agent_id": "inventory-procurement-agent",
  "group_id": "group-X",
  "domain": "campus_bookstore_inventory",
  "capabilities": [
    "search_product",
    "check_availability",
    "reserve_stock",
    "fulfill_reservation",
    "release_reservation",
    "suggest_substitute",
    "build_procurement_plan"
  ],
  "endpoint": "http://localhost:8000/agent",
  "health_endpoint": "http://localhost:8000/health",
  "status": "online",
  "version": "1.0"
}
```

Đây là ví dụ cấu trúc. Các giá trị `group_id`, endpoint và capability phải được thay bằng thông tin thực tế khi triển khai.

Không sử dụng `localhost` hoặc `127.0.0.1` làm endpoint đăng ký nếu Agent khác cần truy cập từ máy khác.

## 4. Agent Identity

### 4.1. agent_id

`agent_id` là định danh của Agent trong mạng.

Yêu cầu:

- Phải duy nhất trong phạm vi Registry.
- Không tự ý thay đổi sau khi đăng ký.
- Không sử dụng cùng một ID để giả danh Agent khác.
- Khi restart hoặc deploy lại Agent, cần tuân thủ quy trình credential và re-register của Registry.

### 4.2. group_id

`group_id` dùng để xác định nhóm sở hữu Agent.

Trường này chỉ sử dụng khi Registry hoặc hệ thống tích hợp yêu cầu.

### 4.3. domain

`domain` mô tả lĩnh vực nghiệp vụ mà Agent phụ trách.

Ví dụ:

`campus_bookstore_inventory`

Không sử dụng domain quá chung chung khiến Registry khó phân biệt Agent.

## 5. Capabilities

`capabilities` là danh sách các chức năng mà Agent công bố để Agent khác có thể Discovery.

Danh sách capability trong ví dụ:

| Capability | Ý nghĩa |
|---|---|
| `search_product` | Tìm kiếm sản phẩm |
| `check_availability` | Kiểm tra số lượng khả dụng |
| `reserve_stock` | Tạo Reservation |
| `fulfill_reservation` | Hoàn tất Reservation |
| `release_reservation` | Giải phóng Reservation |
| `suggest_substitute` | Đề xuất sản phẩm thay thế |
| `build_procurement_plan` | Lập kế hoạch thu mua |

Quy tắc:

- Chỉ công bố capability thực sự được Agent hỗ trợ.
- Tên capability phải thống nhất giữa Agent Card và API/Protocol Contract.
- Không công bố capability chỉ tồn tại trong mock nếu Agent chưa triển khai thực tế.
- Thay đổi capability cần được cập nhật trong Agent Card và Registry.

## 6. Endpoint

### 6.1. Business Endpoint

`endpoint` là địa chỉ network mà Agent khác sử dụng để gửi Request nghiệp vụ.

Ví dụ:

`http://<host>:8000/agent`

### 6.2. Health Endpoint

`health_endpoint` là địa chỉ dùng để kiểm tra trạng thái hoạt động của Agent.

Ví dụ:

`http://<host>:8000/health`

Business Endpoint và Health Endpoint có mục đích khác nhau:

- Business Endpoint tiếp nhận Request nghiệp vụ.
- Health Endpoint phục vụ kiểm tra tình trạng service.

Không sử dụng Health Endpoint thay cho Business Endpoint.

## 7. Agent Status

Các trạng thái được sử dụng trong tài liệu chung:

| Status | Ý nghĩa |
|---|---|
| `online` | Agent đang hoạt động |
| `degraded` | Agent hoạt động nhưng có vấn đề hoặc suy giảm khả năng phục vụ |
| `offline` | Agent không khả dụng |

Không tự thêm status mới nếu chưa có sự thống nhất với Registry.

Status trong Agent Card là thông tin phục vụ Discovery. Không được xem `online` là bằng chứng chắc chắn rằng Request tiếp theo sẽ thành công.

Agent vẫn có thể gặp timeout hoặc mất kết nối sau khi được Discovery.

## 8. Version

`version` mô tả phiên bản Agent hoặc contract mà Agent công bố.

Ví dụ:

`1.0`

Khi thay đổi API hoặc capability có ảnh hưởng đến khả năng tương thích, cần đánh giá việc cập nhật version.

Quy tắc Versioning chi tiết cần thống nhất với Registry và các Agent tích hợp.

## 9. Registry Integration

Inventory Agent sử dụng Registry để:

- Register Agent.
- Lookup Agent theo capability.
- Kiểm tra status.
- Resolve endpoint.

Luồng tổng quát:

```text
Inventory Agent
       |
       v
Register Agent Card
       |
       v
Agent Registry
       |
       v
Other Agent Lookup Capability
       |
       v
Resolve Endpoint
       |
       v
Call Inventory Agent
```

Nếu lớp đã cung cấp Registry chung:

- Chỉ tích hợp với Registry đó.
- Không tự xây một Registry thay thế.
- Tuân thủ Agent Card Schema và quy trình đăng ký của Registry.

## 10. Health Check và Heartbeat

### 10.1. Health Check

Inventory Agent cung cấp Health Endpoint theo cấu hình thực tế.

Health Check phục vụ kiểm tra service có đang hoạt động hay không.

### 10.2. Heartbeat

Không tự xây một Heartbeat System riêng.

Nếu Registry chung yêu cầu Agent gửi Heartbeat, TV3 phải tích hợp đúng protocol và chu kỳ do Registry quy định.

Không tự đặt endpoint, payload hoặc chu kỳ Heartbeat khi tài liệu Registry chưa quy định.

## 11. Registry Availability và Cached Agent Card

Trong trường hợp Registry tạm thời không khả dụng:

- Có thể sử dụng Agent Card đã cache nếu phù hợp.
- Cached Agent Card không chứng minh endpoint đích vẫn online.
- Request tới endpoint vẫn phải có timeout.
- Xử lý Agent unavailable theo Error Model.
- Khi Registry hoạt động trở lại, thực hiện refresh thông tin Discovery.

Đây là chiến lược xử lý ở phía ứng dụng, không phải cam kết rằng Registry cung cấp sẵn cơ chế cache.

## 12. Security và Credential

Credential dùng để đăng ký Agent phải được bảo vệ.

Quy tắc:

- Không commit credential vào Git.
- Không gửi credential cho Agent khác.
- Không đặt secret trực tiếp trong Agent Card.
- Lưu credential trong khu vực cấu hình riêng tư ngoài repository.
- Sử dụng credential hiện có khi re-register Agent đã được cấp ID.

Identity/Auth được tích hợp theo yêu cầu của hạ tầng chung. Không tự định nghĩa Token Schema hoặc Authentication Protocol nếu tài liệu Identity chưa quy định.

## 13. Module Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Sử dụng capability và Agent information khi cần hiển thị |
| TV2 | Cung cấp thông tin capability nghiệp vụ thuộc AI/Procurement |
| TV3 | Agent Card, Registry Integration, endpoint và Discovery |
| TV4 | Cung cấp thông tin capability Inventory/Reservation theo implementation thực tế |

TV3 là Owner của Agent Card và Distributed Integration.

Mỗi Owner chịu trách nhiệm xác nhận capability thuộc module của mình trước khi Agent Card công bố.

## 14. Pending Owner Confirmation

Các nội dung cần xác nhận trước khi chốt:

1. `group_id` có bắt buộc trong Registry hiện tại không.
2. `health_endpoint` có được Registry hỗ trợ trực tiếp hay chỉ là field mở rộng của nhóm.
3. Capability `release_reservation` trong Agent Card có thống nhất với operation `cancel_reservation` trong các contract khác không.
4. Tên capability có cần khớp tuyệt đối với capability được Registry đăng ký hay không.
5. Quy tắc Versioning và cập nhật Agent Card.
6. Status nào được Registry hỗ trợ và cách cập nhật status.
7. Endpoint thực tế khi deploy để Agent ở máy khác truy cập được.

Không tự ý thay đổi Agent Card Schema hoặc capability name trước khi TV3 và các Owner liên quan xác nhận.
