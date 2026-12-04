# SUPPLIER OFFER CONTRACT

> **Trạng thái:** DRAFT – chờ Nghĩa, Hằng, Đanh duyệt
> **Owner semantics, dataset, offer logic:** Dương · **Endpoint, protocol, network call:** Hằng
> **Nguồn:** Kick-off mục XI
> Ký hiệu 🟡 = đề xuất mới của Dương, cần nhóm chốt.

## 1. Mục đích

Quy định dữ liệu báo giá (offer) mà Supplier Agent trả về cho Inventory Agent,
làm đầu vào cho Procurement Planner và Persistent Knowledge.

## 2. Schema

```json
{
  "offer_id": "offer-001",
  "supplier_id": "supplier-A",
  "product_id": "PHY-LAB-01",
  "unit_price": 65000,
  "currency": "VND",
  "available_stock": 50,
  "lead_time_days": 2,
  "timestamp": "2026-12-01T09:00:00Z",
  "ttl_seconds": 86400,
  "source_agent": "supplier-agent-A",
  "version": "v3",
  "reliability": null
}
```

## 3. Quy tắc field

| Field | Kiểu | Bắt buộc | Quy tắc |
|---|---|---|---|
| `offer_id` | string | Có | Duy nhất theo `source_agent` |
| `supplier_id` | string | Có | Định danh nhà cung cấp |
| `product_id` | string | Có | SKU trong Product Dataset |
| `unit_price` | integer | Có | `> 0`, đơn vị `currency` |
| `currency` | string | Có | Core: `VND` |
| `available_stock` | integer | Có | `≥ 0` |
| `lead_time_days` | integer | Có | `≥ 0`, số ngày lịch từ lúc đặt đến lúc giao |
| `timestamp` | string ISO-8601 UTC | Có | Thời điểm Supplier phát hành offer |
| `ttl_seconds` | integer | Có | `> 0`, thời gian offer còn hiệu lực |
| `source_agent` | string | Có | `agent_id` của Agent cung cấp offer (provenance) |
| `version` | string | Có | Phiên bản offer do nguồn đặt |
| `reliability` | number \| null | Không | `0..1`; `null` khi không có dữ liệu tin cậy |

## 4. Freshness

```text
expires_at = timestamp + ttl_seconds
offer fresh  ⇔  now < expires_at
offer stale  ⇔  now ≥ expires_at
```

- Offer stale bị loại khỏi Procurement Planner và được tính vào KPI *stale-data detection*.
- `now` lấy theo đồng hồ của Inventory Agent (UTC). Hệ phân tán không có đồng hồ chung,
  nên chấp nhận lệch đồng hồ nhỏ; offer có `timestamp` lớn hơn `now` quá 5 phút bị coi là
  không hợp lệ 🟡.

## 5. Capability `get_supplier_offer`

Request payload (bên trong Message Envelope, theo `message-envelope.md`):

```json
{
  "capability": "get_supplier_offer",
  "input": {
    "product_id": "PHY-LAB-01",
    "quantity": 12,
    "deadline": "2026-12-05T17:00:00+07:00"
  }
}
```

Response payload 🟡:

```json
{
  "offers": [ { "...": "SupplierOffer như mục 2" } ]
}
```

- Danh sách có thể rỗng (không có offer).
- Supplier không lọc theo deadline/budget; việc lọc thuộc Procurement Planner.

## 6. Kiểm tra offer nhận được

- Sai schema / thiếu field bắt buộc → loại offer đó, ghi log kèm `trace_id`, không làm hỏng các offer còn lại.
- Response không đúng định dạng tổng thể → Hằng xử lý như *invalid response*.
- Partner thật dùng format khác → Hằng viết adapter chuyển sang schema này; `source_agent` = `agent_id` của partner.
- Offer hợp lệ được lưu thành KnowledgeItem (`knowledge_type = "supplier_offer"`, xem `knowledge-item.md`).

## 7. Mock Supplier Agent

- Chỉ dùng trong development; **không** tính là real cross-team integration.
- Dương cung cấp dữ liệu (`data/suppliers/`) và hàm sinh offer; Hằng dựng service, endpoint, protocol.
- Dataset mock cố ý có offer stale, thiếu hàng, trễ deadline, vượt budget và hòa giá để kiểm thử.

## 8. Quy tắc thay đổi

Không tự ý đổi field name, kiểu dữ liệu hoặc semantics. Thay đổi phải được Dương và Hằng thống nhất trước khi merge.
