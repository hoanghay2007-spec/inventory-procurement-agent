# PROCUREMENT PLAN CONTRACT

## 1. Mục đích

Tài liệu quy định đầu ra nghiệp vụ của TV2 Procurement Planner khi Inventory còn Shortage và Procurement phù hợp.

Procurement Plan là **kế hoạch** thu mua, không phải giao dịch mua hàng, không xác nhận hàng đã nhập kho và không tạo Reservation.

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
| `offers` | Supplier Offers đã nhận và validation | TV2; transport do TV3 |
| `now` | Mốc thời gian dùng để đánh giá freshness | Được truyền vào để kiểm thử xác định |

```text
shortage = requested_quantity - available_quantity
```

Nếu `shortage <= 0`, không cần lập Procurement Plan.

## 3. Feasibility Rules

TV2 chịu trách nhiệm kiểm tra tính khả thi của từng Supplier Offer. Một Offer chỉ được xem xét nếu:

1. `product_id` khớp Product cần thu mua.
2. `available_stock` đáp ứng toàn bộ Shortage.
3. `price * shortage` không vượt Budget nếu Budget được cung cấp.
4. `lead_time` đáp ứng Deadline nếu Deadline được cung cấp.
5. Offer còn Fresh theo `timestamp + TTL`.

Đơn vị của `lead_time` và `TTL` phải được xác nhận theo Supplier Offer Contract trước khi áp dụng so sánh thời gian trong implementation. Không tự giả định đơn vị khi chưa được Owner chốt.

Core chỉ chọn một Supplier có thể đáp ứng toàn bộ Shortage. Không cộng stock của nhiều Supplier để tạo một phương án thu mua nhiều Supplier.

## 4. Supplier Ranking

Trong tập Offer đã qua Feasibility Filtering:

1. Ưu tiên Total Cost thấp hơn.
2. Nếu Total Cost bằng nhau, ưu tiên Lead Time ngắn hơn sau khi đơn vị Lead Time được xác nhận.
3. Nếu vẫn bằng nhau, quy tắc tie-break cần được TV2 chốt và kiểm thử để bảo đảm kết quả deterministic.

Không sử dụng Weighted Score hoặc Reliability ranking khi chưa có dữ liệu và xác nhận của Owner.

## 5. Procurement Plan Result

Kết quả khả thi tối thiểu cần thể hiện:

```json
{
  "product_id": "PHY-LAB-01",
  "requested_quantity": 30,
  "available_quantity": 18,
  "shortage": 12,
  "feasible": true,
  "selected_supplier": {
    "supplier_id": "supplier-A",
    "quantity": 12,
    "price": 65000,
    "total_cost": 780000
  },
  "currency": "VND"
}
```

Kết quả không khả thi có thể thể hiện:

```json
{
  "product_id": "PHY-LAB-01",
  "requested_quantity": 30,
  "available_quantity": 18,
  "shortage": 12,
  "feasible": false,
  "selected_supplier": null,
  "total_cost": null,
  "currency": "VND"
}
```

Đây là cấu trúc minh họa cho kết quả nghiệp vụ; field bổ sung, reason code và rejected-offer detail cần TV2 thống nhất với các consumer trước khi trở thành schema bắt buộc.

## 6. Response và Error Boundary

- Procurement khả thi: trả Procurement Plan như một phần kết quả nghiệp vụ.
- Procurement không khả thi: theo Business Flow và Error Model hiện hành, trả `status = ERROR`, `error_code = NO_FEASIBLE_PROCUREMENT`; giữ lại Availability và Shortage nếu đã có.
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
- Một Offer khả thi: chọn đúng Supplier.
- Nhiều Offer khả thi: chọn theo ranking đã chốt.
- Không có Offer khả thi: `feasible = false`.
- Tie case: kết quả deterministic theo quy tắc đã được TV2 chốt.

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

## 10. Pending Owner Confirmation

1. Exact Procurement Plan schema và required/optional fields.
2. Currency/precision/rounding của `price` và `total_cost`.
3. Đơn vị `lead_time` và `TTL` theo Supplier Offer Contract.
4. Tie-break cuối cùng khi các Offer bằng nhau.
5. Reason code và cấu trúc rejected-offer details nếu cần cho UI/report.

Không tự điền các điểm Pending bằng giả định hoặc mở rộng phạm vi nghiệp vụ.
