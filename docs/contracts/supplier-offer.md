# SUPPLIER OFFER CONTRACT

## 1. Mục đích

Tài liệu quy định dữ liệu Supplier Offer được sử dụng làm đầu vào cho Procurement Planning và Persistent Knowledge.

Ranh giới ownership:

- **TV2:** Supplier Dataset, Offer Data, Offer Business Semantics, normalization và validation field nghiệp vụ phục vụ Procurement, Supplier Ranking.
- **TV3:** Supplier Agent Service Shell, Endpoint, Agent Protocol, Message Envelope, Network Communication, Timeout/Retry và Trace Propagation.

**Trạng thái:** đơn vị, freshness, duplicate/conflict và response payload do TV2 đề xuất, TV3 xác nhận ngày 08/12/2026; bổ sung theo review PR #11 (mục 5, 8, 9, 10).

## 2. Capability

```text
get_supplier_offer
```

Capability yêu cầu Supplier Agent cung cấp Offer cho Product và Quantity cần thu mua. Capability và network call được đóng gói theo API/Message Envelope Contract do TV3 quản lý.

## 3. Supplier Offer Schema (canonical)

| Field | Type | Ý nghĩa |
|---|---|---|
| `supplier_id` | String | Định danh Supplier |
| `product_id` | String | SKU của Product |
| `price` | Integer | Giá VND cho một sản phẩm |
| `available_stock` | Integer | Số lượng Supplier có thể cung cấp |
| `lead_time` | Integer | Số chu kỳ 24 giờ từ lúc đặt đến lúc giao (mục 10) |
| `timestamp` | String (ISO-8601) | Thời điểm Supplier phát hành hoặc cập nhật Offer |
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

Canonical Offer gồm **đúng 8 field** trên. Không tự đổi `price` → `unit_price`, `lead_time` → `lead_time_days`, `TTL` → `ttl_seconds`. Không thêm `offer_id`, `version`, `reliability`, `currency`.

## 4. Field Semantics và Validation

| Field | Quy tắc |
|---|---|
| `supplier_id` | String không rỗng |
| `product_id` | String không rỗng |
| `price` | Integer > 0, đơn vị VND cho một sản phẩm. Core chỉ hỗ trợ VND, không chuyển đổi tiền tệ |
| `available_stock` | Integer ≥ 0 |
| `lead_time` | Integer ≥ 0, đơn vị chu kỳ 24 giờ |
| `timestamp` | ISO-8601 **bắt buộc có timezone**; thiếu timezone là không hợp lệ |
| `TTL` | Integer > 0, đơn vị giây. Core **không áp dụng giới hạn trên** |
| `source_agent` | String không rỗng |

- Không ép kiểu ngầm: chuỗi `"65000"` hoặc số thập phân `65000.5` cho field Integer là không hợp lệ.
- Field ngoài 8 field canonical (nếu Agent gửi kèm) bị bỏ qua, không đưa vào Offer canonical.
- Offer không hợp lệ bị loại khỏi đầu vào Procurement và ghi log; response tổng thể sai schema được xử lý theo Invalid Response của TV3.

## 5. Timestamp Normalization, Freshness và Clock Skew

### 5.1. Normalization

- `timestamp` được parse thành thời điểm có timezone rồi **chuẩn hóa về UTC** trước mọi so sánh, trước khi tạo khóa nhận diện (mục 8) và trước khi lưu Knowledge.
- So sánh theo **thời điểm (instant)**, không theo chuỗi gốc. Ví dụ `2026-12-08T09:00:00+07:00` và `2026-12-08T02:00:00Z` là cùng một `timestamp`.
- Độ chính xác: tới micro giây (độ chính xác datetime của Python). Supplier nên gửi `timestamp` tới giây.

### 5.2. Evaluation timestamp `now`

Mỗi lần đánh giá Offer (một lần lập Procurement Plan hoặc một lần nhận Offer vào Knowledge) dùng **một** `now` UTC được tạo một lần ở đầu lần đánh giá, áp dụng cho mọi Offer, freshness, clock skew, deadline và `estimated_delivery`.

### 5.3. Freshness

```text
expires_at = timestamp + TTL (giây)
now <  expires_at -> Offer còn hiệu lực
now >= expires_at -> Offer stale
```

Không refresh `timestamp` của Offer cũ để làm Offer có vẻ còn mới.

### 5.4. Timestamp ở tương lai (clock skew)

```text
timestamp <= now + 5 phút -> chấp nhận
timestamp >  now + 5 phút -> loại Offer (FUTURE_TIMESTAMP) và ghi log cảnh báo
```

Ví dụ: `now + 4:59` và `now + 5:00` được chấp nhận; `now + 5:01` bị loại.
Ngưỡng 5 phút là tolerance để phát hiện clock skew, **không phải** cơ chế đồng bộ clock; các máy chạy Agent cần đồng bộ thời gian hệ thống.

## 6. Supplier Offer Request

Payload nghiệp vụ tối thiểu:

```json
{
  "product_id": "PHY-LAB-01",
  "quantity": 12
}
```

- `quantity` là Shortage cần Supplier đáp ứng, Integer > 0.
- Request chỉ yêu cầu báo giá/khả năng cung cấp; không tạo Reservation và không phát sinh giao dịch mua hàng.

Request/response thực tế tuân thủ Shared Message Envelope và API/Protocol Contract; tài liệu này không định nghĩa Envelope riêng.

## 7. Supplier Offer Response

Payload nghiệp vụ là **danh sách** Offer, có thể rỗng:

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

- `{"offers": []}`: Supplier Agent không có Offer; là kết quả nghiệp vụ, không phải lỗi communication.
- Khi truyền qua Agent Network vẫn đóng gói theo Message Envelope và protocol của TV3. Broker/Agent transport không diễn giải Supplier Offer; TV3 chịu correlation và trace propagation.

## 8. Khóa nhận diện, Duplicate, Conflict và Offer mới nhất

### 8.1. Khóa nhận diện

```text
identity_key = (source_agent, supplier_id, product_id, timestamp chuẩn hóa UTC)
```

| Trường hợp | Xử lý |
|---|---|
| Trùng `identity_key`, nội dung 8 field giống nhau | **Duplicate**: chỉ xử lý một lần |
| Trùng `identity_key`, nội dung khác nhau | **Conflict**: loại **tất cả** bản của khóa đó, ghi log. Không chọn một bản bất kỳ, không chọn theo thứ tự nhận message |

### 8.2. Offer mới nhất và source authority

```text
group_key = (source_agent, supplier_id, product_id)
```

- Trong mỗi `group_key`, chỉ dùng Offer có `timestamp` (UTC) **mới nhất**; Offer cũ hơn bị loại với lý do `SUPERSEDED`.
- Nếu `timestamp` mới nhất của nhóm thuộc một khóa bị conflict: loại cả nhóm trong lần đánh giá này, **không quay lại** dùng Offer cũ hơn.
- **Source authority:** mỗi `source_agent` chỉ có thẩm quyền với Offer do chính nó gửi. Offer của các `source_agent` khác nhau về cùng `supplier_id`/`product_id` **không thay thế nhau** và được đánh giá như các phương án độc lập; Ranking quyết định theo mục 4 của `procurement-plan.md` (deterministic, không phụ thuộc thứ tự nhận message).

## 9. Normalization và Adapter Boundary

| Trách nhiệm | Owner |
|---|---|
| Message Envelope, protocol, transport, network, invalid response ở tầng tổng thể | TV3 |
| Mapping/normalization field nghiệp vụ của Supplier Offer về canonical | TV2 |

Quy tắc normalization:

1. Adapter chỉ **đổi tên** field nguồn sang field canonical theo bảng mapping được ghi rõ cho từng Agent nguồn (ví dụ `cost` → `price`). Không suy diễn giá trị.
2. **Không tự sinh giá trị mặc định** cho field bắt buộc. Thiếu field bắt buộc → Offer không hợp lệ.
3. Không ép kiểu ngầm (mục 4). Đổi đơn vị chỉ khi bảng mapping của nguồn ghi rõ (ví dụ phút → giây); nếu không ghi rõ thì coi là không hợp lệ.
4. `timestamp` được chuẩn hóa UTC theo mục 5.1.
5. Offer không normalize được bị loại với lý do `INVALID_OFFER` và ghi log; **không** đưa raw Offer không hợp lệ vào Procurement Planner.

## 10. Procurement Feasibility Boundary

TV2 chịu Procurement Feasibility và Supplier Ranking (chi tiết trong `procurement-plan.md`). Các công thức dùng chung:

```text
total_cost         = price × shortage                 (Integer VND)
estimated_delivery = now + lead_time × 24 giờ          (UTC)
đáp ứng deadline  <=>  estimated_delivery <= deadline   (deadline chuẩn hóa UTC)
```

- `lead_time` là số **chu kỳ 24 giờ cố định** tính từ `now`; không phải ngày lịch, không phải ngày làm việc, không làm tròn về đầu/cuối ngày.
- Deadline nhập theo giờ Việt Nam (`+07:00`) được quy đổi UTC trước khi so sánh. `estimated_delivery == deadline` được chấp nhận.
- Không có Deadline → không áp dụng điều kiện deadline. Không có Budget → không giới hạn; `budget = 0` là ngân sách bằng 0.
- Core chọn một Supplier đáp ứng toàn bộ Shortage; không cộng stock từ nhiều Supplier. Không dùng Weighted Score.

## 11. Failure Boundary

- Không có Offer phù hợp: kết quả nghiệp vụ Procurement không khả thi.
- Supplier Agent timeout/unavailable: Communication Failure do TV3 xử lý.
- Response tổng thể sai schema: Invalid Response do TV3 xử lý ở integration boundary.
- Một Offer riêng lẻ sai field: TV2 loại Offer đó và ghi nhận `INVALID_OFFER`.

Status và error code của response cuối theo API Contract/Error Model; tài liệu này không định nghĩa envelope hoặc error code mới.

## 12. Mock Supplier Agent

- Mock chỉ phục vụ development/test; không tính là real cross-team integration.
- TV2 cung cấp Supplier Dataset và business logic tạo Offer; TV3 phụ trách service shell, endpoint, protocol và network communication.
- Mock tạo payload theo **whitelist đúng 8 field canonical**; metadata của dataset (ví dụ `age_seconds`, `test_note`, `version` của dataset, `currency` ở root) không được đưa vào Offer.
- Mock dùng **một** `now` cho mỗi request và **một** `source_agent` cố định.

## 13. Quyết định đã chốt

| # | Nội dung | Quyết định | Nguồn |
|---|---|---|---|
| 1 | Đơn vị `price`, currency | VND cho một sản phẩm, Integer > 0; core chỉ VND | TV2–TV3, 08/12 |
| 2 | Đơn vị `lead_time` | Chu kỳ 24 giờ cố định, Integer ≥ 0 | TV2–TV3, 08/12; làm rõ theo review #11 |
| 3 | Đơn vị `TTL` | Giây, Integer > 0, không giới hạn trên trong core | TV2–TV3, 08/12; review #11 |
| 4 | Ý nghĩa `timestamp` | Thời điểm Supplier phát hành hoặc cập nhật Offer; ISO-8601 có timezone; chuẩn hóa UTC | TV2–TV3, 08/12 |
| 5 | Timestamp ở tương lai | `> now + 5 phút` → loại, ghi log | TV2–TV3, 08/12 |
| 6 | Một hay nhiều Offer | Danh sách `{"offers": [...]}`, có thể rỗng | TV2–TV3, 08/12 |
| 7 | Duplicate/conflict | Theo `identity_key` sau chuẩn hóa UTC (mục 8.1) | TV2–TV3, 08/12; review #11 |
| 8 | Offer mới nhất, nhiều nguồn | `group_key` gồm `source_agent`; không thay thế chéo nguồn (mục 8.2) | Review #11 |
| 9 | Evaluation timestamp | Một `now` cho mỗi lần đánh giá (mục 5.2) | Review #11 |
| 10 | Adapter | Quy tắc mục 9 | Review #11 |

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
