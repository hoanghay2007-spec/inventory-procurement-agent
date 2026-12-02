# SUPPLIER OFFER CONTRACT

## 1. Mục đích

Tài liệu quy định cấu trúc Supplier Offer được sử dụng trong Procurement Planning.

Supplier Offer cung cấp thông tin về khả năng đáp ứng nhu cầu thu mua của một Supplier đối với một Product.

Contract này là ranh giới phối hợp giữa:

- **TV2:** Supplier Dataset, Offer Data và Procurement Business Logic.
- **TV3:** Supplier Agent Service, Endpoint, Protocol và Network Communication.

## 2. Capability

Tên capability:

```text
get_supplier_offer
```

Capability này được sử dụng để yêu cầu Supplier Agent cung cấp Offer cho Product và Quantity cần thu mua.

## 3. Supplier Offer Schema

Các field tối thiểu theo phân công nhóm:

| Field | Type | Ý nghĩa |
|---|---|---|
| `supplier_id` | String | Định danh Supplier |
| `product_id` | String | SKU của Product |
| `price` | Number | Giá của Product |
| `available_stock` | Integer | Số lượng Supplier có thể cung cấp |
| `lead_time` | Integer | Thời gian đáp ứng |
| `timestamp` | String | Thời điểm Offer được tạo/cập nhật |
| `TTL` | Integer | Time To Live của Offer |
| `source_agent` | String | Agent cung cấp Offer |

Ví dụ:

```json
{
  "supplier_id": "supplier-A",
  "product_id": "PEN-BLUE-01",
  "price": 65000,
  "available_stock": 50,
  "lead_time": 2,
  "timestamp": "2026-12-01T09:00:00Z",
  "TTL": 86400,
  "source_agent": "supplier-agent-A"
}
```

Lưu ý:

- Giữ nguyên tên field theo `pccv-htpt.docx`.
- Không tự đổi `price` thành `unit_price`.
- Không tự đổi `lead_time` thành `lead_time_days`.
- Không tự đổi `TTL` thành `ttl_seconds`.
- Không tự thêm field bắt buộc nếu chưa được các Owner thống nhất.

## 4. Field Semantics và Validation

Các quy tắc kiểu dữ liệu dưới đây là contract đề xuất để hai module có thể tích hợp. Những đơn vị hoặc giới hạn chưa được tài liệu nguồn xác định phải được Owner xác nhận.

| Field | Quy tắc đề xuất |
|---|---|
| `supplier_id` | String không rỗng |
| `product_id` | String không rỗng, phải khớp Product cần hỏi |
| `price` | Number dương, tính theo VND trên một đơn vị Product |
| `available_stock` | Integer không âm |
| `lead_time` | Integer không âm, đơn vị ngày |
| `timestamp` | ISO-8601 datetime |
| `TTL` | Integer không âm, đơn vị giây |
| `source_agent` | String định danh Agent nguồn |

Các trường hợp cần xử lý:

- `available_stock = 0`: Offer không đáp ứng được nhu cầu có Shortage dương.
- `TTL = 0`: Offer hết hạn ngay tại thời điểm kiểm tra.
- `price <= 0`: Offer không hợp lệ theo validation đề xuất.
- `lead_time < 0`: Offer không hợp lệ.
- `product_id` khác Product được yêu cầu: không sử dụng Offer cho request hiện tại.

## 5. Freshness và TTL

Supplier Offer có hai thông tin thời gian:

- `timestamp`: thời điểm Offer được tạo hoặc cập nhật.
- `TTL`: khoảng thời gian Offer còn hiệu lực.

Thời điểm hết hạn:

```text
expires_at = timestamp + TTL
```

Quy tắc kiểm tra:

```text
now < expires_at  -> Offer còn hiệu lực
now >= expires_at -> Offer stale
```

Procurement Planner không được sử dụng Offer stale để chọn Supplier.

Không được tự refresh timestamp của Offer cũ để làm Offer có vẻ còn mới.

Nếu Offer stale:

1. Loại Offer khỏi tập phương án hợp lệ.
2. Nếu cần, yêu cầu Supplier Agent cung cấp Offer mới.
3. Nếu không có Offer hợp lệ, Procurement Planner trả kết quả không khả thi theo Procurement Contract.

Timestamp phải có timezone rõ ràng để tránh so sánh sai giữa các Agent.

## 6. Supplier Offer Request

Capability:

```text
get_supplier_offer
```

Payload đề xuất:

```json
{
  "product_id": "PEN-BLUE-01",
  "quantity": 12
}
```

Quy tắc:

- `product_id` là Product cần thu mua.
- `quantity` là Shortage cần Supplier đáp ứng.
- `quantity` phải là Integer lớn hơn 0.

Request này chỉ yêu cầu báo giá/khả năng cung cấp; không tạo Reservation và không phát sinh giao dịch mua hàng.

## 7. Supplier Offer Response

Response trả về Supplier Offer theo schema tại mục 3.

Ví dụ:

```json
{
  "supplier_id": "supplier-A",
  "product_id": "PEN-BLUE-01",
  "price": 65000,
  "available_stock": 50,
  "lead_time": 2,
  "timestamp": "2026-12-01T09:00:00Z",
  "TTL": 86400,
  "source_agent": "supplier-agent-A"
}
```

Response khi tích hợp Agent-to-Agent phải tuân theo Message Envelope và API/Protocol Contract đang được TV3 quản lý.

Không tự định nghĩa một Message Envelope riêng cho Supplier Offer.

## 8. Procurement Feasibility

Procurement Planner sử dụng Supplier Offer để kiểm tra tính khả thi.

### Phase 1 – Feasibility Filtering

Loại Offer nếu không đáp ứng một trong các điều kiện:

1. `available_stock` nhỏ hơn Shortage.
2. `lead_time` không đáp ứng Deadline.
3. Tổng chi phí vượt Budget.
4. Offer đã stale.
5. Offer không khớp Product cần thu mua.

Công thức:

```text
total_cost = price * shortage
```

Điều kiện ngân sách:

```text
total_cost <= budget
```

Nếu Budget không được cung cấp, không áp dụng giới hạn Budget.

### Phase 2 – Ranking

Trong các Offer hợp lệ:

1. Total Cost thấp nhất.
2. Nếu Total Cost bằng nhau, chọn Lead Time ngắn hơn.
3. Nếu vẫn bằng nhau và có Reliability Data đáng tin cậy, ưu tiên Reliability tốt hơn.

Không sử dụng Weighted Score trong Core.

### Supplier Selection Constraint

Core chỉ chọn một Supplier đáp ứng toàn bộ Shortage.

Ví dụ:

```text
shortage = 12

Supplier A:
available_stock = 10

Supplier B:
available_stock = 15
```

Supplier A bị loại vì không đủ số lượng.

Supplier B có thể được xem xét nếu các điều kiện còn lại đều hợp lệ.

Không cộng Stock của Supplier A và Supplier B để tạo một phương án mua hàng nhiều Supplier.

## 9. No Feasible Offer

Nếu không có Offer đáp ứng tất cả điều kiện:

```json
{
  "product_id": "PEN-BLUE-01",
  "requested_quantity": 30,
  "available_quantity": 18,
  "shortage": 12,
  "feasible": false,
  "selected_supplier": null,
  "total_cost": null,
  "currency": "VND",
  "reason": "NO_SUPPLIER_MEETS_DEADLINE"
}
```

Đây là kết quả nghiệp vụ hợp lệ, không mặc định là lỗi hệ thống.

Phân biệt:

- Supplier không đáp ứng Deadline: Business Infeasibility.
- Supplier Agent không phản hồi: Communication Failure.
- Response sai schema: Invalid Response.
- Offer stale: Không đủ dữ liệu hợp lệ để chọn Supplier.

Không gộp các trường hợp trên thành cùng một lỗi.

## 10. Ownership và Integration Boundary

| Nội dung | Owner |
|---|---|
| Supplier Dataset | TV2 |
| Offer Business Semantics | TV2 |
| Offer Validation phục vụ Procurement | TV2 |
| Procurement Feasibility | TV2 |
| Supplier Ranking | TV2 |
| Mock Supplier Offer Data | TV2 |
| Supplier Agent Service Shell | TV3 |
| Supplier Endpoint | TV3 |
| Network Communication | TV3 |
| Timeout / Retry | TV3 |
| Message Envelope / Trace Propagation | TV3 |

TV3 không tự thay đổi Procurement Business Logic.

TV2 không tự thay đổi Agent Protocol hoặc Network Endpoint.

Mọi thay đổi ảnh hưởng cả hai module phải được TV2 và TV3 thống nhất trước khi merge.

## 11. Test Cases

Các test case tối thiểu:

| Case | Input / Condition | Expected Result |
|---|---|---|
| Valid Offer | Tất cả field hợp lệ | Offer được chấp nhận |
| Insufficient Stock | Stock nhỏ hơn Shortage | Loại Offer |
| Deadline Not Met | Lead Time vượt Deadline | Loại Offer |
| Over Budget | Total Cost vượt Budget | Loại Offer |
| Stale Offer | `now >= timestamp + TTL` | Loại Offer |
| Wrong Product | Product ID không khớp | Loại Offer |
| Zero Stock | `available_stock = 0` | Không đáp ứng Shortage dương |
| Invalid Price | Price không hợp lệ | Reject Offer |
| No Feasible Offer | Không có Offer hợp lệ | `feasible = false` |
| Supplier Timeout | Supplier Agent không phản hồi | TV3 xử lý Communication Failure |
| Invalid Response | Response không đúng schema | TV3 báo Invalid Response |

## 12. Pending Owner Confirmation

Các điểm sau cần TV2 và TV3 xác nhận trước khi code tích hợp:

1. Đơn vị chính thức của `price` và `lead_time`.
2. Đơn vị chính thức của `TTL`.
3. `timestamp` là thời điểm tạo Offer hay cập nhật Offer gần nhất.
4. Quy tắc xử lý Offer có timestamp nằm trong tương lai.
5. Có sử dụng `reliability` trong Supplier Dataset hay không.
6. Cách biểu diễn Supplier Error trong Message Envelope.
7. Supplier Agent trả một Offer hay danh sách Offer trong một response.
8. Cách xử lý nhiều Offer của cùng một Supplier.

Không tự thêm field vào schema tối thiểu trước khi hai Owner xác nhận.