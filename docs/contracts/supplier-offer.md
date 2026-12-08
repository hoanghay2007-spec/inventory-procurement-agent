# SUPPLIER OFFER CONTRACT

## 1. Mục đích

Tài liệu quy định dữ liệu Supplier Offer được sử dụng làm đầu vào cho Procurement Planning và Persistent Knowledge.

Ranh giới ownership:

- **TV2:** Supplier Dataset, Offer Data, Offer Business Semantics, validation và normalization field nghiệp vụ phục vụ Procurement, Supplier Ranking.
- **TV3:** Supplier Agent Service Shell, Endpoint, Agent Protocol, Message Envelope, Network Communication, Timeout/Retry và Trace Propagation.

**Trạng thái:** các quy tắc đơn vị, freshness, duplicate/conflict và response payload đã được TV2 đề xuất và TV3 xác nhận ngày 08/12/2026 (xem mục 13).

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
| `price` | Integer | Giá VND cho một sản phẩm |
| `available_stock` | Integer | Số lượng Supplier có thể cung cấp |
| `lead_time` | Integer | Số ngày lịch từ lúc đặt đến lúc giao |
| `timestamp` | String | Thời điểm Supplier phát hành hoặc cập nhật Offer |
| `TTL` | Integer | Số giây Offer còn hiệu lực, tính từ `timestamp` |
| `source_agent` | String | ID của Agent cung cấp Offer |

Ví dụ:

```json
{
  "supplier_id": "supplier-A",
  "product_id": "PHY-LAB-01",
  "price": 65000,
  "available_stock": 50,
  "lead_time": 2,
  "timestamp": "2026-12-08T09:00:00Z",
  "TTL": 86400,
  "source_agent": "supplier-agent-A"
}
```

Giữ nguyên field name theo phân công nhóm. Không tự đổi:
- `price` thành `unit_price`;
- `lead_time` thành `lead_time_days`;
- `TTL` thành `ttl_seconds`.

Không thêm `offer_id`, `version` hoặc `reliability` vào Supplier Offer.

## 4. Field Semantics và Validation

| Field | Quy tắc |
|---|---|
| `supplier_id` | String không rỗng |
| `product_id` | String không rỗng, phải khớp Product cần hỏi |
| `price` | Integer > 0; đơn vị VND cho một sản phẩm. Core chỉ hỗ trợ VND, không chuyển đổi tiền tệ |
| `available_stock` | Integer ≥ 0 |
| `lead_time` | Integer ≥ 0; đơn vị ngày lịch |
| `timestamp` | Datetime ISO-8601 có timezone rõ ràng; chuẩn hóa về UTC khi so sánh |
| `TTL` | Integer > 0; đơn vị giây |
| `source_agent` | String không rỗng; ID của Agent cung cấp Offer (provenance) |

Không sử dụng Offer có Product không khớp hoặc dữ liệu không hợp lệ. Offer không hợp lệ phải được loại khỏi tập đầu vào Procurement và ghi log; việc response tổng thể sai schema được xử lý theo Invalid Response của TV3.

## 5. Freshness, TTL và Clock Skew

Freshness được xác định theo:

```text
expires_at = timestamp + TTL (giây)
now < expires_at  -> Offer còn hiệu lực
now >= expires_at -> Offer stale
```

- `now` là thời điểm hiện tại của Inventory Agent, chuẩn hóa UTC.
- Procurement Planner không được sử dụng Offer stale để chọn Supplier.
- Không được refresh timestamp của Offer cũ chỉ để làm Offer có vẻ còn mới.

**Timestamp ở tương lai:** nếu `timestamp > now + 5 phút`, loại Offer và ghi log cảnh báo.
Ngưỡng 5 phút là tolerance để phát hiện clock skew giữa các máy, **không phải** cơ chế đồng bộ clock. Các máy chạy Agent cần đồng bộ thời gian hệ thống.

Nếu Offer stale:
1. Loại Offer khỏi tập phương án hợp lệ.
2. Nếu cần, yêu cầu Supplier Agent cung cấp Offer mới thông qua Agent Core của TV3.
3. Nếu không có Offer hợp lệ, xử lý kết quả theo Procurement Contract và Error Model.

## 6. Supplier Offer Request

Capability:

```text
get_supplier_offer
```

Payload nghiệp vụ tối thiểu:

```json
{
  "product_id": "PHY-LAB-01",
  "quantity": 12
}
```

- `product_id` là Product cần thu mua.
- `quantity` là Shortage cần Supplier đáp ứng và phải là Integer lớn hơn 0.
- Request chỉ yêu cầu báo giá/khả năng cung cấp; không tạo Reservation và không phát sinh giao dịch mua hàng.

Request/response thực tế phải tuân thủ Shared Message Envelope và API/Protocol Contract. Tài liệu này không định nghĩa Envelope riêng.

## 7. Supplier Offer Response

Payload nghiệp vụ là **danh sách** Offer; danh sách có thể rỗng:

```json
{
  "offers": [
    {
      "supplier_id": "supplier-A",
      "product_id": "PHY-LAB-01",
      "price": 65000,
      "available_stock": 50,
      "lead_time": 2,
      "timestamp": "2026-12-08T09:00:00Z",
      "TTL": 86400,
      "source_agent": "supplier-agent-A"
    }
  ]
}
```

- `{"offers": []}` nghĩa là Supplier Agent không có Offer; đây là kết quả nghiệp vụ, không phải lỗi communication.
- Đây là payload nghiệp vụ. Khi truyền qua Agent Network vẫn đóng gói theo Message Envelope và protocol của TV3; TV2 và TV3 xác nhận capability response payload trước khi chốt implementation tích hợp.

Broker/Agent transport chỉ chuyển message, không diễn giải Supplier Offer. TV3 chịu correlation và trace propagation.

## 8. Nhiều Offer, Duplicate và Conflict

Khóa nhận diện Offer trong phạm vi dữ liệu hiện tại:

```text
(source_agent, supplier_id, product_id, timestamp)
```

| Trường hợp | Xử lý |
|---|---|
| Trùng cả 4 field, nội dung giống nhau | Duplicate: chỉ xử lý một lần |
| Trùng cả 4 field, nội dung khác nhau | Conflict: ghi log, loại các bản xung đột khỏi tập Offer hợp lệ (hoặc yêu cầu lấy lại dữ liệu). Không âm thầm giữ một bản bất kỳ |
| Cùng `supplier_id` + `product_id`, khác `timestamp` | Chỉ dùng Offer có `timestamp` mới nhất; Offer cũ hơn bị thay thế (superseded) |
| Offer mới nhất của một Supplier bị conflict | Không tự chọn theo thứ tự nhận message, không quay lại dùng Offer cũ hơn; Supplier đó bị loại khỏi lần lập kế hoạch này và ghi log |

`version` của KnowledgeItem (nếu có) phục vụ vòng đời Knowledge và không thay thế cho version của Supplier Offer; Supplier Offer không có field `version` trong contract hiện tại.

## 9. Normalization và Adapter

Agent của nhóm khác có thể trả field khác contract. Phân chia trách nhiệm:

- **TV3:** Message Envelope, protocol, transport, network communication, invalid response ở tầng tổng thể.
- **TV2:** mapping/normalization các field nghiệp vụ Supplier Offer về đúng 8 field ở mục 3 trước khi đưa vào Procurement Planner.

Offer không thể chuẩn hóa về đủ 8 field hợp lệ bị loại và ghi log.

## 10. Procurement Feasibility Boundary

TV2 chịu Procurement Feasibility và Supplier Ranking. Planner sử dụng các thông tin của Offer để kiểm tra:

1. Product có khớp Product cần thu mua không.
2. Supplier Stock có đáp ứng toàn bộ Shortage không.
3. Lead Time có đáp ứng Deadline không.
4. Total Cost có nằm trong Budget không.
5. Offer còn Fresh theo TTL không.

Công thức:

```text
total_cost         = price * shortage
estimated_delivery = now + lead_time * 24 giờ
Offer đáp ứng deadline  <=>  estimated_delivery <= deadline
```

- Cộng đúng `lead_time × 24 giờ` vào `now`; không làm tròn về đầu hoặc cuối ngày.
- `now` và `deadline` đều được chuẩn hóa về UTC trước khi so sánh. Deadline nhập theo giờ Việt Nam (`+07:00`) được quy đổi, không bị diễn giải lại.
- Nếu Deadline không được cung cấp, không áp dụng điều kiện deadline.
- Nếu Budget không được cung cấp, không áp dụng giới hạn Budget. `budget = 0` là ngân sách bằng 0.

Core chỉ chọn một Supplier đáp ứng toàn bộ Shortage; không cộng stock từ nhiều Supplier để tạo phương án mua nhiều Supplier.

Không dùng Weighted Score. Thứ tự xếp hạng theo `procurement-plan.md`.

## 11. Failure Boundary

Phân biệt rõ:
- Không có Offer phù hợp: kết quả nghiệp vụ Procurement không khả thi.
- Supplier Agent timeout/unavailable: Communication Failure do TV3 xử lý.
- Response tổng thể sai schema: Invalid Response do TV3 xử lý ở integration boundary.
- Một Offer riêng lẻ sai field: TV2 loại Offer đó khỏi tập dữ liệu hợp lệ, đồng thời ghi nhận lỗi validation.

Status và error code của response cuối phải theo API Contract/Error Model; không tự định nghĩa response envelope hoặc error code mới tại đây.

## 12. Mock Supplier Agent

- Mock chỉ phục vụ development/test; không được tính là real cross-team integration.
- TV2 cung cấp Supplier Dataset và business logic tạo Offer.
- TV3 phụ trách service shell, endpoint, protocol và network communication.
- Dataset test có các trường hợp: đủ/thiếu stock, trễ deadline, vượt budget, stale Offer, timestamp tương lai, duplicate, conflict và tie-break.

## 13. Quyết định đã chốt (08/12/2026)

TV2 đề xuất, TV3 xác nhận bằng văn bản ngày 08/12/2026:

| # | Nội dung (trước đây Pending) | Quyết định |
|---|---|---|
| 1 | Đơn vị `price`, currency | VND cho một sản phẩm, Integer > 0; core chỉ VND |
| 2 | Đơn vị `lead_time` | Ngày lịch, Integer ≥ 0; giao dự kiến = `now + lead_time × 24 giờ` |
| 3 | Đơn vị `TTL` | Giây, Integer > 0, tính từ `timestamp` |
| 4 | Ý nghĩa `timestamp` | Thời điểm Supplier phát hành hoặc cập nhật Offer; ISO-8601 có timezone; so sánh ở UTC |
| 5 | Timestamp ở tương lai | `> now + 5 phút` → loại Offer, ghi log cảnh báo |
| 6 | Một hay nhiều Offer | Danh sách `{"offers": [...]}`, có thể rỗng |
| 7 | Nhiều Offer của cùng Supplier | Dùng `timestamp` mới nhất; duplicate/conflict theo mục 8 |

## 14. Ownership

| Nội dung | Owner |
|---|---|
| Supplier Dataset / Offer Semantics | TV2 |
| Offer Validation / Normalization cho Procurement | TV2 |
| Procurement Feasibility / Ranking | TV2 |
| Mock Supplier Offer Data | TV2 |
| Supplier Agent Service / Endpoint | TV3 |
| Message Envelope / Protocol | TV3 |
| Timeout / Retry / Agent Unavailable | TV3 |
| Trace Propagation | TV3 |

Thay đổi ảnh hưởng cả TV2 và TV3 phải được hai Owner thống nhất trước khi merge.
