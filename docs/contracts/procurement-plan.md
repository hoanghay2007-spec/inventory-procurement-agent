# PROCUREMENT PLAN CONTRACT

> **Trạng thái:** DRAFT – chờ Nghĩa, Hằng, Đanh duyệt
> **Owner:** Dương
> **Nguồn:** Kick-off mục XII; `business-flow.md` mục 3.4, 3.6, 3.7
> Ký hiệu 🟡 = đề xuất mới của Dương, cần nhóm chốt.

## 1. Mục đích

Quy định đầu ra của Procurement Planner: chọn **một** Supplier đáp ứng toàn bộ phần thiếu hàng (shortage).

Procurement Plan chỉ là **kế hoạch**: không nhập kho, không tạo Reservation.
Muốn giữ hàng sau đó, người dùng phải gửi yêu cầu riêng và Đanh kiểm tra lại availability.

## 2. Đầu vào

```text
product_id, requested_quantity, available_quantity (từ Đanh),
deadline (có thể null), budget (có thể null), offers (danh sách SupplierOffer), now
shortage = requested_quantity - available_quantity
```

Nếu `shortage ≤ 0` thì không lập kế hoạch.

## 3. Thuật toán

### Phase 1 – Feasibility Filtering

Một offer hợp lệ khi thỏa **tất cả**:

| # | Điều kiện | Lý do loại |
|---|---|---|
| 1 | `offer.product_id == product_id` | `PRODUCT_MISMATCH` |
| 2 | `now < offer.timestamp + offer.ttl_seconds` | `STALE_OFFER` |
| 3 | `offer.available_stock ≥ shortage` | `INSUFFICIENT_STOCK` |
| 4 | Nếu có deadline: `now + lead_time_days (ngày lịch) ≤ deadline` 🟡 (g5) | `MISSES_DEADLINE` |
| 5 | Nếu có budget: `shortage × unit_price ≤ budget` 🟡 (g4) | `OVER_BUDGET` |

### Phase 2 – Ranking

Trong các offer hợp lệ:

1. `total_price = shortage × unit_price` nhỏ nhất (so sánh **bằng nhau tuyệt đối**, không dùng tolerance).
2. Bằng nhau → `lead_time_days` nhỏ hơn.
3. Vẫn bằng → `reliability` cao hơn, **chỉ khi** mọi offer đang hòa đều có `reliability` khác `null`.
4. Vẫn bằng → `supplier_id` theo thứ tự chữ cái, để kết quả luôn xác định (deterministic) 🟡.

Không dùng weighted score. Không chia đơn cho nhiều supplier.

## 4. Schema – khả thi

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
    "unit_price": 65000,
    "total_price": 780000,
    "lead_time_days": 2,
    "offer_version": "v3",
    "offer_timestamp": "2026-12-01T09:00:00Z"
  },
  "total_cost": 780000,
  "currency": "VND",
  "reason": null,
  "rejected_offers": []
}
```

## 5. Schema – không khả thi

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
    { "offer_id": "offer-002", "supplier_id": "supplier-B", "reasons": ["MISSES_DEADLINE"] }
  ]
}
```

### `reason` khi không khả thi 🟡

| reason | Khi nào |
|---|---|
| `NO_OFFERS` | Không nhận được offer nào |
| `ALL_OFFERS_STALE` | Mọi offer đều stale |
| `INSUFFICIENT_SUPPLIER_STOCK` | Mọi offer (còn fresh) đều thiếu hàng |
| `NO_SUPPLIER_MEETS_DEADLINE` | Mọi offer (còn fresh) đều trễ deadline |
| `NO_SUPPLIER_WITHIN_BUDGET` | Mọi offer (còn fresh) đều vượt budget |
| `NO_SUPPLIER_MEETS_ALL_CONSTRAINTS` | Mỗi offer bị loại vì lý do khác nhau |

### `rejected_offers` 🟡

Liệt kê từng offer bị loại và lý do, để kết quả giải thích được (báo cáo mục 7.8) và để Nghĩa hiển thị.

## 6. Ánh xạ sang response của Agent

Theo `business-flow.md` mục 3.7:

- Khả thi → `status = SUCCESS`, payload chứa plan.
- Không khả thi → `status = ERROR`, `error_code = NO_FEASIBLE_PROCUREMENT`, payload vẫn giữ `available_quantity`, `shortage` và plan (có `reason`).
- Supplier Agent không phản hồi → Hằng xử lý theo failure policy (`PARTIAL`/`ERROR`), không do Planner quyết định.

## 7. Interface module 🟡

```python
def build_procurement_plan(
    product_id: str,
    requested_quantity: int,
    available_quantity: int,
    offers: list[SupplierOffer],
    now: datetime,
    deadline: datetime | None = None,
    budget: int | None = None,
) -> ProcurementPlan: ...
```

Hàm thuần (pure function): không gọi network, không ghi DB, nên kiểm thử độc lập được.

## 8. Quy tắc thay đổi

Không tự ý đổi field name, reason code hoặc thứ tự ranking. Thay đổi phải được cả nhóm thống nhất.
