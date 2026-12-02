
# Supplier Offer Contract

## 1. Mục đích

Tài liệu định nghĩa cấu trúc dữ liệu và quy tắc trao đổi Supplier Offer giữa Inventory Agent và Supplier Agent.

Supplier Offer cung cấp thông tin về giá, số lượng hàng có thể cung cấp và thời gian đáp ứng đơn hàng.

Contract này là cơ sở để:

- TV2 triển khai Supplier Dataset và Procurement Planning Logic.
- TV3 triển khai Agent Protocol và giao tiếp với Supplier Agent.
- Các thành viên tích hợp mà không tự ý thay đổi cấu trúc dữ liệu chung.

## 2. Capability

Supplier Agent cần cung cấp capability:

`get_supplier_offer`

Capability này cho phép Inventory Agent yêu cầu thông tin báo giá của một sản phẩm từ Supplier Agent.

Request cần xác định:

- `product_id`: sản phẩm cần báo giá.
- `quantity`: số lượng cần mua, tương ứng với shortage.

`quantity` phải là số nguyên dương.

## 3. Supplier Offer Schema

### 3.1. Các trường dữ liệu tối thiểu

Theo phân công chung của nhóm, Supplier Offer sử dụng các field sau:

| Field | Type | Ý nghĩa |
|---|---|---|
| `supplier_id` | string | Định danh Supplier |
| `product_id` | string | Định danh sản phẩm |
| `price` | number | Giá trên một đơn vị sản phẩm, VND |
| `available_stock` | integer | Số lượng hàng Supplier có thể cung cấp |
| `lead_time` | integer | Thời gian đáp ứng, đơn vị ngày |
| `timestamp` | string | Thời điểm tạo Offer, ISO-8601 UTC |
| `TTL` | integer | Thời gian hiệu lực, đơn vị giây |
| `source_agent` | string | Agent cung cấp Offer |

### 3.2. Quy tắc validation

- `supplier_id`: không được rỗng.
- `product_id`: không được rỗng.
- `price`: phải lớn hơn 0.
- `available_stock`: số nguyên không âm.
- `lead_time`: số nguyên không âm.
- `timestamp`: phải là thời gian hợp lệ theo ISO-8601.
- `TTL`: số nguyên không âm.
- `source_agent`: không được rỗng.

Không tự suy đoán giá, stock hoặc lead time nếu Supplier Agent không cung cấp dữ liệu.

## 4. Offer Freshness và TTL

Supplier Offer có thời hạn hiệu lực được xác định bởi `timestamp` và `TTL`.

Công thức:

```text
expires_at = timestamp + TTL
```

Offer được xem là hết hạn khi:

```text
now >= expires_at
```

Quy tắc:

- Không sử dụng Offer đã hết hạn để lập Procurement Plan.
- `TTL = 0` nghĩa là Offer hết hạn ngay tại thời điểm tạo.
- Nếu Offer thiếu timestamp hoặc TTL không hợp lệ, không sử dụng Offer đó.
- Việc kiểm tra freshness phải được thực hiện trước khi Procurement Planner lựa chọn Supplier.

Không được xem Offer cũ là dữ liệu hiện tại chỉ vì Supplier Agent vẫn đang online.

## 5. Request Contract

Inventory Agent gửi yêu cầu báo giá tới Supplier Agent.

Ví dụ Payload:

```json
{
  "product_id": "PHY-LAB-01",
  "quantity": 12
}
```

Trong đó:

- `product_id`: sản phẩm cần mua.
- `quantity`: số lượng cần Supplier cung cấp, bằng shortage cần xử lý.

Request phải được đóng gói theo Message Envelope chung.

## 6. Response Contract

Supplier Agent trả về Supplier Offer trong Message Envelope.

Ví dụ Payload:

```json
{
  "supplier_id": "supplier-A",
  "product_id": "PHY-LAB-01",
  "price": 65000,
  "available_stock": 50,
  "lead_time": 2,
  "timestamp": "2026-12-02T09:00:00Z",
  "TTL": 300,
  "source_agent": "supplier-agent-A"
}
```

Quy tắc:

- `product_id` trong Response phải khớp với sản phẩm được yêu cầu.
- Response phải tham chiếu Request thông qua `reply_to` theo Message Envelope.
- `message_id` của Response phải là định danh mới.
- `conversation_id` và `trace_id` được giữ theo workflow ban đầu.
- Các field Supplier Offer nằm trực tiếp trong `payload`, không tự tạo thêm object lồng `offer`.

## 7. Procurement Feasibility Constraints

Supplier Offer được đánh giá theo các điều kiện:

### 7.1. Stock Constraint

```text
available_stock >= shortage
```

Supplier phải đáp ứng toàn bộ shortage.

Core không hỗ trợ chia số lượng cần mua cho nhiều Supplier.

### 7.2. Deadline Constraint

Nếu Request có deadline:

```text
lead_time phải đáp ứng deadline
```

Offer không đáp ứng deadline sẽ bị loại.

Nếu Request không có deadline, không áp dụng deadline constraint.

### 7.3. Budget Constraint

Nếu Request có budget:

```text
total_cost <= budget
```

Trong đó:

```text
total_cost = price * shortage
```

Nếu không có budget, không áp dụng budget constraint.

### 7.4. Freshness Constraint

Offer phải còn hiệu lực tại thời điểm đánh giá.

Offer stale không được sử dụng dù các điều kiện stock, deadline và budget đều thỏa mãn.

## 8. Supplier Ranking

Sau khi loại các Offer không thỏa hard constraints, Procurement Planner xếp hạng các Offer còn hợp lệ theo thứ tự:

1. Total cost thấp nhất.
2. Nếu total cost bằng nhau, chọn lead time ngắn hơn.
3. Nếu vẫn bằng nhau và có dữ liệu reliability đáng tin cậy, ưu tiên reliability tốt hơn.

Không sử dụng weighted score trong Core.

Không tự tạo reliability nếu Supplier Agent không cung cấp dữ liệu đáng tin cậy.

## 9. Error và Trường hợp không khả thi

Các trường hợp cần xử lý:

- Không có Supplier Offer.
- Supplier không đủ stock.
- Supplier không đáp ứng deadline.
- Giá vượt budget.
- Offer đã hết hạn.
- Response sai schema.
- Supplier Agent không phản hồi hoặc timeout.

Nếu không tìm được phương án đáp ứng các điều kiện Procurement:

```text
status = ERROR
error_code = NO_FEASIBLE_PROCUREMENT
```

Response cần giữ lại thông tin Availability và Shortage đã xác định trước đó.

Không coi việc không tìm được Supplier phù hợp là `PRODUCT_NOT_FOUND`.

## 10. Giao tiếp giữa các Agent

Supplier Offer được trao đổi qua network giữa các Agent.

Quy tắc:

- Inventory Agent sử dụng Registry để tìm Supplier Agent phù hợp.
- Giao tiếp lấy Supplier Offer sử dụng HTTP Request/Response theo phương án tích hợp hiện tại của nhóm.
- Không gọi trực tiếp function nội bộ của Supplier Agent.
- Không truy cập trực tiếp Database của Supplier Agent.
- Không sử dụng Broker thay thế HTTP trong luồng Supplier Offer hiện tại nếu chưa có quyết định thay đổi từ nhóm.

Registry chịu trách nhiệm Service Discovery; giao thức truyền dữ liệu chịu trách nhiệm trao đổi Request/Response.

## 11. Timeout và Retry

Khi Supplier Agent không phản hồi:

- Áp dụng timeout ở tầng giao tiếp.
- Chỉ retry đối với lỗi tạm thời phù hợp.
- Không retry lỗi validation hoặc business constraint.
- Không sử dụng Offer stale sau khi retry.
- Khi Registry hoặc Supplier Agent không khả dụng, phải xử lý theo Error Model chung.

Retry Policy chi tiết thuộc `agent-communication.md` và `error-model.md`.

## 12. Module Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Hiển thị kết quả Procurement theo Response Contract |
| TV2 | Supplier Dataset, Offer data và Procurement feasibility/ranking |
| TV3 | Supplier Agent discovery, endpoint và Agent Protocol |
| TV4 | Không chịu Supplier business logic; chỉ phối hợp nếu dữ liệu cần persistence |

TV2 sở hữu semantics và logic Procurement.

TV3 sở hữu giao tiếp mạng và protocol giữa các Agent.

Không tự ý chuyển business logic Supplier hoặc Procurement sang TV3.

## 13. Pending Owner Confirmation

Có một khác biệt giữa hai tài liệu nguồn:

- `pccv-htpt.docx` quy định các field tối thiểu: `supplier_id`, `product_id`, `price`, `available_stock`, `lead_time`, `timestamp`, `TTL`, `source_agent`.
- Ví dụ Supplier Offer trong `phạm vi báo cáo.docx` sử dụng một số tên field mở rộng khác như `offer_id`, `unit_price`, `currency`, `ttl_seconds`, `version`, `reliability`.

Bản contract này giữ nguyên các field tối thiểu theo `pccv-htpt.docx`, không tự ý đổi tên hoặc gộp hai schema.

TV2 và TV3 cần xác nhận:

1. Có cần bổ sung `offer_id` hay không.
2. Có cần bổ sung `version` hay không.
3. Có cần bổ sung `reliability` hay không và nguồn dữ liệu nào được xem là đáng tin cậy.
4. Có cần đưa `currency` vào schema hay tiếp tục mặc định VND.
5. Có cần bổ sung field `ttl_seconds` hay giữ nguyên `TTL`.
6. Xác nhận HTTP Request/Response là phương án giao tiếp được sử dụng cho Supplier Offer.

Không tự ý thay đổi các field tối thiểu trước khi các Owner xác nhận.
