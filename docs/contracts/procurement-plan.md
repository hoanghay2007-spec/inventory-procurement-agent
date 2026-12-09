# PROCUREMENT PLAN CONTRACT

## 1. Mục đích

Tài liệu quy định đầu ra nghiệp vụ của TV2 Procurement Planner khi Inventory còn Shortage và Procurement phù hợp.

Procurement Plan là **kế hoạch** thu mua, không phải giao dịch mua hàng, không xác nhận hàng đã nhập kho và không tạo Reservation.

**Trạng thái:**
- Feasibility, thứ tự xử lý, ranking, `selected_supplier`: TV2 chốt theo xác nhận TV2–TV3 ngày 08/12/2026 và review PR #11.
- `reason` và `rejected_offers`: **đề xuất của TV2**, là business-level field; **chưa phải schema tích hợp chính thức** cho tới khi TV1 và TV3 xác nhận. API Contract và Error Model không thay đổi.

## 2. Input

| Input | Type | Ý nghĩa | Owner |
|---|---|---|---|
| `product_id` | String | Product cần thu mua | TV2/TV4 theo Product Resolution |
| `requested_quantity` | Integer > 0 | Số lượng người dùng yêu cầu | TV2 |
| `available_quantity` | Integer ≥ 0 | Số lượng khả dụng từ Inventory | TV4 |
| `deadline` | Datetime có timezone / null | Thời hạn; chuẩn hóa UTC khi so sánh | Structured Request |
| `budget` | Integer VND ≥ 0 / null | Ngân sách tối đa; null = không giới hạn | Structured Request |
| `offers` | List | Offer thô nhận được (dạng dict), chưa validate | Transport do TV3 |
| `now` | Datetime UTC | **Evaluation timestamp**: tạo một lần ở đầu lần lập kế hoạch, dùng cho mọi Offer | Bên gọi Planner |

```text
shortage = requested_quantity - available_quantity
```

Nếu `shortage <= 0`, không lập Procurement Plan.

`budget` được xử lý như Integer VND, nhất quán với `price` và `total_cost`; việc ghi tương ứng vào `structured-request.md` thực hiện ở PR contract của Structured Request.

Procurement Planner là pure business logic: không gọi network, Registry, Broker hoặc Database.

## 3. Thứ tự xử lý Offer

Mỗi bước chỉ nhận các Offer còn lại sau bước trước. Mỗi Offer bị loại được ghi vào `rejected_offers` (mục 5.4).

| Bước | Xử lý | Reason khi bị loại |
|---|---|---|
| 1. Validate | Kiểm tra từng Offer theo `supplier-offer.md` mục 4 và normalization mục 9 | `INVALID_OFFER` |
| 2. Clock skew | `timestamp > now + 5 phút` | `FUTURE_TIMESTAMP` |
| 3. Product | `product_id` khác Product cần thu mua | `PRODUCT_MISMATCH` |
| 4. Duplicate/Conflict | Theo `identity_key` (`supplier-offer.md` mục 8.1): duplicate gộp thành một; conflict loại mọi bản của khóa | `CONFLICTING_OFFER` |
| 5. Offer mới nhất | Theo `group_key` (`supplier-offer.md` mục 8.2): giữ bản mới nhất; nếu bản mới nhất bị conflict thì không quay lại bản cũ | `SUPERSEDED` |
| 6. Feasibility | Đánh giá **đủ cả 4 điều kiện** dưới đây cho mỗi Offer còn lại (không dừng ở điều kiện đầu tiên) | Danh sách các reason vi phạm |

Bước 6 – điều kiện feasibility:

| Điều kiện | Reason khi vi phạm |
|---|---|
| `now < timestamp + TTL` | `STALE_OFFER` |
| `available_stock >= shortage` | `INSUFFICIENT_STOCK` |
| Nếu có deadline: `now + lead_time × 24 giờ <= deadline` | `MISSES_DEADLINE` |
| Nếu có budget: `price × shortage <= budget` | `OVER_BUDGET` |

Offer khả thi là Offer qua bước 6 với danh sách reason rỗng.

Core chỉ chọn một Supplier đáp ứng toàn bộ Shortage. Không cộng stock của nhiều Supplier.

## 4. Supplier Ranking

Trong tập Offer khả thi, sắp xếp tăng dần theo:

1. `total_cost = price × shortage` (so sánh bằng nhau tuyệt đối, không tolerance).
2. `lead_time`.
3. `supplier_id` theo thứ tự từ điển.
4. `source_agent` theo thứ tự từ điển (chỉ cần khi nhiều Agent nguồn cùng báo giá một `supplier_id`).

Chọn phần tử đầu tiên. Kết quả không phụ thuộc thứ tự Offer trong danh sách đầu vào. Không dùng Weighted Score hoặc Reliability ranking.

## 5. Procurement Plan Result

### 5.1. Top-level fields

| Field | Type | Bắt buộc | Quy tắc |
|---|---|---|---|
| `product_id` | String | Có | Product cần thu mua |
| `requested_quantity` | Integer > 0 | Có | Từ input |
| `available_quantity` | Integer ≥ 0 | Có | Từ input |
| `shortage` | Integer > 0 | Có | `requested_quantity - available_quantity` |
| `feasible` | Boolean | Có | `true` nếu có Offer khả thi |
| `selected_supplier` | Object / null | Có | Object khi `feasible = true`; `null` khi `false` |
| `total_cost` | Integer / null | Có | `= selected_supplier.total_cost` khi khả thi; `null` khi không |
| `currency` | String | Có | `VND` |
| `reason` | String / null | Có | `null` khi khả thi; mã mục 5.3 khi không khả thi |
| `rejected_offers` | List | Có | Có thể rỗng (mục 5.4) |

### 5.2. `selected_supplier`

Mọi field **bắt buộc và không null** khi `selected_supplier` khác null. Giá trị lấy từ Offer đã normalize và evaluation timestamp `now`.

| Field | Type | Quy tắc |
|---|---|---|
| `supplier_id` | String | Từ Offer |
| `source_agent` | String | Từ Offer (provenance) |
| `quantity` | Integer > 0 | `= shortage` |
| `price` | Integer > 0 | Từ Offer, VND/sản phẩm |
| `total_cost` | Integer > 0 | `= price × quantity` |
| `lead_time` | Integer ≥ 0 | Từ Offer, chu kỳ 24 giờ |
| `estimated_delivery` | Datetime UTC | `= now + lead_time × 24 giờ` |
| `offer_timestamp` | Datetime UTC | `timestamp` của Offer, đã chuẩn hóa UTC |

Ví dụ khả thi:

```json
{
  "product_id": "PHY-LAB-01",
  "requested_quantity": 30,
  "available_quantity": 18,
  "shortage": 12,
  "feasible": true,
  "selected_supplier": {
    "supplier_id": "supplier-A",
    "source_agent": "supplier-agent-A",
    "quantity": 12,
    "price": 65000,
    "total_cost": 780000,
    "lead_time": 2,
    "estimated_delivery": "2026-12-10T09:00:00Z",
    "offer_timestamp": "2026-12-08T08:00:00Z"
  },
  "total_cost": 780000,
  "currency": "VND",
  "reason": null,
  "rejected_offers": [
    {
      "supplier_id": "supplier-B",
      "source_agent": "supplier-agent-A",
      "timestamp": "2026-12-08T08:00:00Z",
      "reasons": ["INSUFFICIENT_STOCK"]
    }
  ]
}
```

Ví dụ không khả thi:

```json
{
  "product_id": "PHY-LAB-01",
  "requested_quantity": 30,
  "available_quantity": 18,
  "shortage": 12,
  "feasible": false,
  "selected_supplier": null,
  "total_cost": null,
  "currency": "VND",
  "reason": "NO_SUPPLIER_MEETS_ALL_CONSTRAINTS",
  "rejected_offers": [
    {"supplier_id": "supplier-A", "source_agent": "supplier-agent-A", "timestamp": "2026-12-08T08:00:00Z", "reasons": ["OVER_BUDGET"]},
    {"supplier_id": "supplier-B", "source_agent": "supplier-agent-A", "timestamp": "2026-12-08T08:00:00Z", "reasons": ["MISSES_DEADLINE"]},
    {"supplier_id": "supplier-C", "source_agent": "supplier-agent-A", "timestamp": "2026-12-08T08:00:00Z", "reasons": ["INSUFFICIENT_STOCK"]}
  ]
}
```

### 5.3. Thuật toán chọn `reason` khi không khả thi (đề xuất TV2)

Ký hiệu:
- `R`: tập Offer thô nhận được (input `offers`).
- `E`: tập Offer **được đánh giá feasibility**, tức các Offer vào bước 6 của mục 3.
- `U`: hợp (union) mọi reason của các Offer trong `E`.

Áp dụng theo thứ tự, dừng ở dòng đầu tiên đúng:

| # | Điều kiện | `reason` |
|---|---|---|
| 1 | `R` rỗng | `NO_OFFERS` |
| 2 | `E` rỗng (mọi Offer bị loại ở bước 1–5) | `NO_VALID_OFFERS` |
| 3 | `U = {STALE_OFFER}` | `ALL_OFFERS_STALE` |
| 4 | `U = {INSUFFICIENT_STOCK}` | `INSUFFICIENT_SUPPLIER_STOCK` |
| 5 | `U = {MISSES_DEADLINE}` | `NO_SUPPLIER_MEETS_DEADLINE` |
| 6 | `U = {OVER_BUDGET}` | `NO_SUPPLIER_WITHIN_BUDGET` |
| 7 | Còn lại (`U` có từ 2 reason trở lên) | `NO_SUPPLIER_MEETS_ALL_CONSTRAINTS` |

Như vậy: mọi Offer cùng fail đúng một điều kiện → reason riêng của điều kiện đó; các Offer fail những điều kiện khác nhau, hoặc một Offer fail nhiều điều kiện → `NO_SUPPLIER_MEETS_ALL_CONSTRAINTS`. Lý do chi tiết của từng Offer luôn nằm trong `rejected_offers`.

`reason` là **business explanation**, không phải Error Code. Error Code của response vẫn là `NO_FEASIBLE_PROCUREMENT` theo Error Model hiện hành.

### 5.4. `rejected_offers` (đề xuất TV2)

Phạm vi: **mọi** Offer bị loại ở bước 1–6 của mục 3.

| Quy tắc | Chi tiết |
|---|---|
| Một phần tử cho mỗi Offer bị loại | Các lý do của Offer đó nằm chung trong `reasons` |
| Duplicate | Không phải bị loại; các bản trùng được gộp, không tạo phần tử |
| Conflict | **Một** phần tử cho mỗi `identity_key` bị conflict, `reasons = ["CONFLICTING_OFFER"]`; tất cả bản của khóa đó đều bị loại |
| Superseded | Một phần tử cho mỗi Offer cũ hơn, `reasons = ["SUPERSEDED"]` |
| Thứ tự | Sắp xếp theo `supplier_id`, `source_agent`, `timestamp`, rồi reason đầu tiên; giá trị null xếp sau cùng |

Schema phần tử:

| Field | Type | Null khi |
|---|---|---|
| `supplier_id` | String / null | Offer `INVALID_OFFER` không có `supplier_id` dạng String không rỗng |
| `source_agent` | String / null | Offer `INVALID_OFFER` không có `source_agent` dạng String không rỗng |
| `timestamp` | Datetime UTC / null | Luôn null với `INVALID_OFFER`; các trường hợp khác là `timestamp` đã chuẩn hóa UTC |
| `reasons` | List (≥ 1 phần tử) | Không bao giờ null |

Không tạo Offer giả với giá trị mặc định chỉ để đưa vào danh sách; field không đọc được là `null`.

## 6. Response và Error Boundary

- Procurement khả thi: trả Procurement Plan như một phần kết quả nghiệp vụ.
- Procurement không khả thi: theo Business Flow và Error Model hiện hành, `status = ERROR`, `error_code = NO_FEASIBLE_PROCUREMENT`; giữ Availability, Shortage và Procurement Plan.
- Không thêm Error Code mới. `reason` và `rejected_offers` nằm trong payload nghiệp vụ; chỉ trở thành schema tích hợp chính thức sau khi TV1/TV3 xác nhận và cập nhật API Contract.
- Supplier Agent timeout/unavailable: TV3 xử lý theo quy tắc `PARTIAL`/`ERROR` của API Contract và Error Model.
- Invalid response từ External Agent: TV3 xử lý ở integration boundary; validation từng Offer thuộc TV2.

Procurement Plan không tạo Reservation. Người dùng gửi yêu cầu riêng và TV4 kiểm tra lại Availability trước khi Reservation.

## 7. Interface Boundary

TV2 sở hữu pure business logic đánh giá Offer và lập kế hoạch; không gọi network, Registry hoặc Broker từ Planner.

TV3: discovery Supplier Agent, Agent-to-Agent request/response, Message Envelope, trace propagation, timeout/retry, Agent Unavailable, validate response ở integration boundary.

TV4: Availability thực tế, Inventory/Reservation state và persistence, transaction/concurrency.

## 8. Test Cases bắt buộc (cho PR implementation của Planner)

1. `shortage <= 0`: không tạo Plan.
2. Mỗi reason bước 1–6 với một Offer: `INVALID_OFFER`, `FUTURE_TIMESTAMP`, `PRODUCT_MISMATCH`, `CONFLICTING_OFFER`, `SUPERSEDED`, `STALE_OFFER`, `INSUFFICIENT_STOCK`, `MISSES_DEADLINE`, `OVER_BUDGET`.
3. Một Offer vi phạm nhiều điều kiện ở bước 6: đủ mọi reason trong `reasons`.
4. Từng `reason` của mục 5.3 (7 mã), gồm trường hợp mixed constraints.
5. Clock skew đúng ngưỡng: `now + 4:59`, `now + 5:00` chấp nhận; `now + 5:01` loại.
6. Duplicate với hai timezone cùng instant (`+07:00` và `Z`): chỉ xử lý một lần.
7. Conflict: cả hai bản bị loại; một phần tử `CONFLICTING_OFFER`.
8. Superseded; bản mới nhất bị conflict thì không quay lại bản cũ.
9. Hai `source_agent` cùng `supplier_id`: không thay thế nhau; ranking deterministic.
10. Biên: stock đúng bằng shortage, giao đúng deadline, chi phí đúng bằng budget → khả thi; `budget = 0` không phải không giới hạn; stale đúng tại `expires_at`.
11. Ranking: `total_cost` → `lead_time` → `supplier_id` → `source_agent`; hoán đổi thứ tự Offer đầu vào không đổi kết quả.
12. Kiểm tra toàn bộ `rejected_offers[].reasons` và thứ tự, không chỉ `feasible = false`.

TV3 kiểm thử timeout, Agent unavailable và invalid external response; TV4 kiểm thử Inventory/Reservation.

## 9. Ownership

| Nội dung | Owner |
|---|---|
| Procurement Plan semantics / schema | TV2 |
| Feasibility / Ranking | TV2 |
| Supplier Dataset / Offer business validation | TV2 |
| Supplier Agent communication | TV3 |
| Availability / Reservation | TV4 |
| Persistence / transaction | TV4 |

Thay đổi ảnh hưởng nhiều module phải được các Owner liên quan thống nhất trước khi merge.

## 10. Quyết định đã chốt và mục còn chờ

Đã chốt:

| # | Nội dung | Quyết định |
|---|---|---|
| 1 | Currency/precision | VND, Integer; `total_cost = price × shortage` |
| 2 | Đơn vị `lead_time`, `TTL` | Theo `supplier-offer.md` mục 13 |
| 3 | Evaluation timestamp | Một `now` cho mỗi lần lập kế hoạch |
| 4 | Thứ tự xử lý Offer | Mục 3 |
| 5 | Ranking và tie-break | `total_cost` → `lead_time` → `supplier_id` → `source_agent` |
| 6 | `selected_supplier` | Mục 5.2 |

Chờ TV1 (hiển thị) và TV3 (đóng gói response) xác nhận trước khi thành schema tích hợp chính thức:

| # | Nội dung | Đề xuất |
|---|---|---|
| 7 | `reason` | Mục 5.3 |
| 8 | `rejected_offers` | Mục 5.4 |
