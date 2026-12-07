# SUPPLIER OFFER CONTRACT

## 1. Mục đích

Tài liệu quy định dữ liệu Supplier Offer được sử dụng làm đầu vào cho Procurement Planning và Persistent Knowledge.

Ranh giới ownership:

- **TV2:** Supplier Dataset, Offer Data, Offer Business Semantics, validation phục vụ Procurement và Supplier Ranking.
- **TV3:** Supplier Agent Service Shell, Endpoint, Agent Protocol, Message Envelope, Network Communication, Timeout/Retry và Trace Propagation.

## 2. Capability

Tên capability:

```text
get_supplier_offer
```

Capability yêu cầu Supplier Agent cung cấp Offer cho Product và Quantity cần thu mua. Capability và network call phải được đóng gói theo API/Message Envelope Contract do TV3 quản lý.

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

Giữ nguyên field name theo phân công nhóm. Không tự đổi:
- `price` thành `unit_price`;
- `lead_time` thành `lead_time_days`;
- `TTL` thành `ttl_seconds`.

Không tự thêm field bắt buộc như `offer_id`, `version` hoặc `reliability` khi chưa được các Owner thống nhất.

## 4. Field Semantics và Validation

Các quy tắc dưới đây là validation đề xuất để hỗ trợ tích hợp; đơn vị/giới hạn chưa được nguồn chốt phải giữ ở trạng thái Pending.

| Field | Quy tắc |
|---|---|
| `supplier_id` | String không rỗng |
| `product_id` | String không rỗng, phải khớp Product cần hỏi |
| `price` | Number; giá trị và currency phải được diễn giải nhất quán giữa các Supplier |
| `available_stock` | Integer không âm |
| `lead_time` | Integer; đơn vị cần Owner xác nhận |
| `timestamp` | Datetime có timezone rõ ràng |
| `TTL` | Integer; đơn vị cần Owner xác nhận |
| `source_agent` | String định danh Agent nguồn |

Không sử dụng Offer có Product không khớp hoặc dữ liệu không hợp lệ. Offer không hợp lệ phải được loại khỏi tập đầu vào Procurement; việc response tổng thể sai schema được xử lý theo Invalid Response của TV3.

## 5. Freshness và TTL

Freshness được xác định theo:

```text
expires_at = timestamp + TTL
now < expires_at  -> Offer còn hiệu lực
now >= expires_at -> Offer stale
```

Procurement Planner không được sử dụng Offer stale để chọn Supplier. Không được refresh timestamp của Offer cũ chỉ để làm Offer có vẻ còn mới.

Nếu Offer stale:
1. Loại Offer khỏi tập phương án hợp lệ.
2. Nếu cần, yêu cầu Supplier Agent cung cấp Offer mới thông qua Agent Core của TV3.
3. Nếu không có Offer hợp lệ, xử lý kết quả theo Procurement Contract và Error Model.

**Pending:** tài liệu phân công chưa chốt đơn vị của `TTL`, đơn vị của `lead_time`, và timestamp là thời điểm tạo hay cập nhật Offer. TV2 và TV3 phải xác nhận các đơn vị/ý nghĩa này trước khi dùng làm quy tắc triển khai hoặc so sánh deadline. Không mặc định `TTL` là seconds hoặc `lead_time` là ngày nếu chưa được xác nhận.

## 6. Supplier Offer Request

Capability:

```text
get_supplier_offer
```

Payload nghiệp vụ tối thiểu:

```json
{
  "product_id": "PEN-BLUE-01",
  "quantity": 12
}
```

- `product_id` là Product cần thu mua.
- `quantity` là Shortage cần Supplier đáp ứng và phải là Integer lớn hơn 0.
- Request chỉ yêu cầu báo giá/khả năng cung cấp; không tạo Reservation và không phát sinh giao dịch mua hàng.

Request/response thực tế phải tuân thủ Shared Message Envelope và API/Protocol Contract. Tài liệu này không định nghĩa Envelope riêng.

## 7. Supplier Offer Response

Response nghiệp vụ chứa Supplier Offer theo schema tại mục 3. Có thể trả một Offer hoặc nhiều Offer theo khả năng Supplier Agent; cardinality cần được TV2/TV3 xác nhận trước khi tích hợp.

Ví dụ một Offer:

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

Broker/Agent transport chỉ chuyển message, không diễn giải Supplier Offer. TV3 chịu correlation và trace propagation.

## 8. Procurement Feasibility Boundary

TV2 chịu Procurement Feasibility và Supplier Ranking. Planner sử dụng các thông tin của Offer để kiểm tra:

1. Product có khớp Product cần thu mua không.
2. Supplier Stock có đáp ứng toàn bộ Shortage không.
3. Lead Time có đáp ứng Deadline không, sau khi đơn vị được Owner xác nhận.
4. Total Cost có nằm trong Budget không.
5. Offer còn Fresh theo TTL đã được xác nhận không.

Công thức chi phí:

```text
total_cost = price * shortage
```

Nếu Budget không được cung cấp, không áp dụng giới hạn Budget. Core chỉ chọn một Supplier đáp ứng toàn bộ Shortage; không cộng stock từ nhiều Supplier để tạo phương án mua nhiều Supplier.

Không dùng Weighted Score nếu chưa có thống nhất của nhóm.

## 9. Failure Boundary

Phân biệt rõ:
- Không có Offer phù hợp: kết quả nghiệp vụ Procurement không khả thi.
- Supplier Agent timeout/unavailable: Communication Failure do TV3 xử lý.
- Response tổng thể sai schema: Invalid Response do TV3 xử lý ở integration boundary.
- Một Offer riêng lẻ sai field: TV2 loại Offer đó khỏi tập dữ liệu hợp lệ, đồng thời ghi nhận lỗi validation.

Status và error code của response cuối phải theo API Contract/Error Model; không tự định nghĩa response envelope hoặc error code mới tại đây.

## 10. Mock Supplier Agent

- Mock chỉ phục vụ development/test; không được tính là real cross-team integration.
- TV2 cung cấp Supplier Dataset và business logic tạo Offer.
- TV3 phụ trách service shell, endpoint, protocol và network communication.
- Dataset test nên có các trường hợp đủ/thiếu stock, trễ deadline, vượt budget và stale Offer sau khi đơn vị thời gian được chốt.

## 11. Ownership

| Nội dung | Owner |
|---|---|
| Supplier Dataset / Offer Semantics | TV2 |
| Offer Validation cho Procurement | TV2 |
| Procurement Feasibility / Ranking | TV2 |
| Mock Supplier Offer Data | TV2 |
| Supplier Agent Service / Endpoint | TV3 |
| Message Envelope / Protocol | TV3 |
| Timeout / Retry / Agent Unavailable | TV3 |
| Trace Propagation | TV3 |

Thay đổi ảnh hưởng cả TV2 và TV3 phải được hai Owner thống nhất trước khi merge.

## 12. Pending Owner Confirmation

1. Đơn vị chính thức của `price` và currency áp dụng.
2. Đơn vị chính thức của `lead_time`.
3. Đơn vị chính thức của `TTL`.
4. Timestamp là thời điểm tạo hay cập nhật Offer.
5. Quy tắc xử lý timestamp nằm trong tương lai.
6. Supplier Agent trả một Offer hay danh sách Offer.
7. Cách xử lý nhiều Offer của cùng một Supplier.

Không tự thêm field vào schema tối thiểu trước khi Owner xác nhận.
