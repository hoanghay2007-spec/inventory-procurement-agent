# PROCUREMENT PLAN CONTRACT

## 1. Mục đích

Tài liệu quy định đầu ra nghiệp vụ của TV2 Procurement Planner khi Inventory còn Shortage và Procurement phù hợp.

Procurement Plan là **kế hoạch** thu mua, không phải giao dịch mua hàng, không xác nhận hàng đã nhập kho và không tạo Reservation.

**Trạng thái:** quy tắc feasibility, ranking và tie-break theo xác nhận TV2–TV3 ngày 08/12/2026. Cấu trúc `reason` và `rejected_offers` (mục 5.3, 5.4) là đề xuất của TV2, chờ consumer (TV1, TV3) review trong PR.

## 2. Input

Procurement Planner nhận dữ liệu nghiệp vụ đã được chuẩn hóa:

| Input | Ý nghĩa | Owner |
|---|---|---|
| `product_id` | Product cần thu mua | TV2/TV4 theo Product Resolution |
| `requested_quantity` | Số lượng người dùng yêu cầu | TV2 |
| `available_quantity` | Số lượng khả dụng từ Inventory | TV4 |
| `shortage` | Phần còn thiếu | Tính từ request và availability |
| `deadline` | Thời hạn cần đáp ứng, nếu có | Structured Request |
| `budget` | Ngân sách tối đa, nếu có | Structured Request |
| `offers` | Supplier Offers đã nhận | TV2 validation/normalization; transport do TV3 |
| `now` | Mốc thời gian dùng để đánh giá freshness và deadline | Được truyền vào để kiểm thử xác định |

```text
shortage = requested_quantity - available_quantity
```

Nếu `shortage <= 0`, không lập Procurement Plan.

Procurement Planner là pure business logic: không gọi network, Registry, Broker hoặc Database.

## 3. Feasibility Rules

Trước khi lọc, Planner áp dụng quy tắc Duplicate/Conflict/nhiều Offer theo `supplier-offer.md` mục 8.

Một Offer chỉ được xem xét nếu thỏa **tất cả**:

| # | Điều kiện | Reason khi bị loại |
|---|---|---|
| 1 | Offer hợp lệ theo `supplier-offer.md` mục 4 | `INVALID_OFFER` |
| 2 | `timestamp <= now + 5 phút` | `FUTURE_TIMESTAMP` |
| 3 | `product_id` khớp Product cần thu mua | `PRODUCT_MISMATCH` |
| 4 | `now < timestamp + TTL` | `STALE_OFFER` |
| 5 | `available_stock >= shortage` | `INSUFFICIENT_STOCK` |
| 6 | Nếu có deadline: `now + lead_time × 24 giờ <= deadline` | `MISSES_DEADLINE` |
| 7 | Nếu có budget: `price × shortage <= budget` | `OVER_BUDGET` |

Ngoài ra, Offer bị loại trước khi lọc với reason:
- `SUPERSEDED`: có Offer mới hơn của cùng Supplier cho cùng Product.
- `CONFLICTING_OFFER`: trùng khóa nhận diện nhưng nội dung khác nhau.

Một Offer có thể có nhiều reason; Planner ghi nhận đủ các reason của các điều kiện 3–7 để giải thích kết quả.

Core chỉ chọn một Supplier có thể đáp ứng toàn bộ Shortage. Không cộng stock của nhiều Supplier.

## 4. Supplier Ranking

Trong tập Offer đã qua Feasibility Filtering:

1. `total_cost = price × shortage` thấp nhất (so sánh bằng nhau tuyệt đối, không dùng tolerance).
2. Nếu bằng nhau, `lead_time` ngắn nhất.
3. Nếu vẫn bằng nhau, `supplier_id` theo thứ tự từ điển.

Kết quả luôn deterministic. Không sử dụng Weighted Score hoặc Reliability ranking.

## 5. Procurement Plan Result

### 5.1. Kết quả khả thi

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

`source_agent`, `lead_time`, `estimated_delivery` và `offer_timestamp` trong `selected_supplier` giữ provenance để giải thích lựa chọn và phục vụ Persistent Knowledge.

### 5.2. Kết quả không khả thi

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
  "reason": "NO_SUPPLIER_MEETS_DEADLINE",
  "rejected_offers": [
    {
      "supplier_id": "supplier-C",
      "source_agent": "supplier-agent-A",
      "timestamp": "2026-12-08T08:00:00Z",
      "reasons": ["MISSES_DEADLINE"]
    }
  ]
}
```

### 5.3. `reason` khi không khả thi (đề xuất TV2)

| reason | Khi nào |
|---|---|
| `NO_OFFERS` | Không nhận được Offer nào |
| `NO_VALID_OFFERS` | Mọi Offer đều không hợp lệ, timestamp tương lai, sai Product hoặc conflict |
| `ALL_OFFERS_STALE` | Mọi Offer còn lại đều stale |
| `INSUFFICIENT_SUPPLIER_STOCK` | Mọi Offer còn lại đều thiếu stock |
| `NO_SUPPLIER_MEETS_DEADLINE` | Mọi Offer còn lại đều trễ deadline |
| `NO_SUPPLIER_WITHIN_BUDGET` | Mọi Offer còn lại đều vượt budget |
| `NO_SUPPLIER_MEETS_ALL_CONSTRAINTS` | Các Offer bị loại vì các lý do khác nhau |

"Offer còn lại" là Offer không bị loại vì `SUPERSEDED`, `INVALID_OFFER`, `FUTURE_TIMESTAMP`, `PRODUCT_MISMATCH` hoặc `CONFLICTING_OFFER`.

`reason` là thông tin nghiệp vụ trong payload, **không** phải Error Code mới. Error Code của response vẫn là `NO_FEASIBLE_PROCUREMENT` theo Error Model.

### 5.4. `rejected_offers` (đề xuất TV2)

Danh sách Offer bị loại, mỗi phần tử gồm `supplier_id`, `source_agent`, `timestamp` và `reasons`. Không có `offer_id`; Offer được nhận diện theo khóa ở `supplier-offer.md` mục 8. Phần tử có field không đọc được dùng giá trị `null` cho field đó.

## 6. Response và Error Boundary

- Procurement khả thi: trả Procurement Plan như một phần kết quả nghiệp vụ.
- Procurement không khả thi: theo Business Flow và Error Model hiện hành, trả `status = ERROR`, `error_code = NO_FEASIBLE_PROCUREMENT`; giữ lại Availability, Shortage và Procurement Plan (có `reason`).
- Supplier Agent timeout/unavailable: TV3 xử lý communication failure. Nếu workflow vẫn có kết quả hữu ích, phân loại response theo quy tắc `PARTIAL`/`ERROR` trong API Contract và Error Model; TV2 không tự định nghĩa status hoặc Error Code mới.
- Invalid response từ External Agent: TV3 xử lý integration boundary; validation business của từng Offer thuộc TV2.

Procurement Plan không tự tạo Reservation. Người dùng phải gửi yêu cầu riêng và TV4 kiểm tra lại Availability trước khi Reservation.

## 7. Interface Boundary

TV2 sở hữu pure business logic để đánh giá Offer và lập kế hoạch. TV2 không tự gọi network, Registry hoặc Broker từ Procurement Planner.

TV3 chịu:
- Discovery/resolve Supplier Agent.
- Agent-to-Agent request/response.
- Message Envelope và trace propagation.
- Timeout/retry và Agent Unavailable.
- Validate response ở communication/integration boundary.

TV4 chịu:
- Availability thực tế.
- Inventory/Reservation state và persistence.
- Transaction/concurrency correctness.

## 8. Test Cases

Các test tối thiểu cho TV2:
- Shortage bằng 0 hoặc âm: không tạo Procurement Plan.
- Offer sai Product: không được chọn.
- Supplier Stock nhỏ hơn Shortage: không được chọn.
- Offer vượt Budget: không được chọn.
- Offer trễ Deadline: không được chọn.
- Offer stale: không được chọn.
- Offer có timestamp tương lai quá 5 phút: không được chọn.
- Offer duplicate: chỉ xử lý một lần.
- Offer conflict (trùng khóa, khác nội dung): không được chọn, ghi log.
- Nhiều Offer cùng Supplier: chỉ dùng Offer mới nhất.
- Một Offer khả thi: chọn đúng Supplier.
- Nhiều Offer khả thi: chọn theo ranking.
- Tie case: kết quả deterministic theo `lead_time` rồi `supplier_id`.
- Không có Offer khả thi: `feasible = false` với `reason` đúng.

TV3 kiểm thử timeout, Agent unavailable và invalid external response; TV4 kiểm thử correctness của Inventory/Reservation độc lập.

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

Đã chốt (TV2 đề xuất, TV3 xác nhận 08/12/2026):

| # | Nội dung | Quyết định |
|---|---|---|
| 1 | Currency/precision `price`, `total_cost` | VND, số nguyên; `total_cost = price × shortage` |
| 2 | Đơn vị `lead_time`, `TTL` | Theo `supplier-offer.md` mục 13 |
| 3 | Tie-break cuối cùng | `total_cost` → `lead_time` → `supplier_id` theo thứ tự từ điển |

Chờ consumer review trong PR:

| # | Nội dung | Đề xuất |
|---|---|---|
| 4 | Exact schema và required/optional fields | Mục 5.1, 5.2 |
| 5 | Reason code và rejected-offer details cho UI/report | Mục 5.3, 5.4 (TV1 hiển thị, TV3 đóng gói response) |

Không tự mở rộng phạm vi nghiệp vụ ngoài các mục trên.
