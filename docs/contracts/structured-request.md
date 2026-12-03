# STRUCTURED REQUEST CONTRACT

> **Trạng thái:** DRAFT – chờ Nghĩa, Hằng, Đanh duyệt
> **Owner semantics:** Dương (AI/NLU) · **Consumer:** Hằng (Agent API), Đanh (Inventory/Reservation)
> **Nguồn:** Kick-off mục VI; `business-flow.md` mục 3.1
> Ký hiệu 🟡 = đề xuất mới của Dương, cần nhóm chốt.

## 1. Mục đích

Quy định cấu trúc dữ liệu mà AI/NLU tạo ra từ yêu cầu ngôn ngữ tự nhiên (tiếng Việt),
để Hằng điều phối và Đanh thực hiện thao tác tồn kho.

## 2. Pipeline

```text
Natural-language text
→ LLM (Ollama, qwen2.5:3b) với JSON schema ràng buộc output
   (lỗi / timeout → Rule-based fallback)
→ Chuẩn hóa bằng code (deadline, budget, currency)
→ Schema validation (Pydantic)
→ Business validation (SKU tồn tại – Đanh lookup)
→ StructuredRequest  hoặc  Clarification
```

Nguyên tắc:

- LLM **không** được tự tạo SKU, giá, tồn kho hoặc constraint không có trong câu.
- LLM chỉ được chọn `product` trong danh mục SKU hợp lệ; không xác định được → `UNKNOWN` → Clarification.
- Ngày tương đối ("thứ 6 này", "tuần sau") do **code** quy đổi, không để LLM tự tính.
- Gọi LLM nằm **ngoài** mọi DB transaction.

## 3. Schema

```json
{
  "intent": "build_procurement_plan",
  "product": "PHY-LAB-01",
  "quantity": 30,
  "deadline": "2026-12-05T17:00:00+07:00",
  "budget": 2000000,
  "currency": "VND",
  "allow_substitute": false,
  "require_reservation": true,
  "constraints": {}
}
```

## 4. Quy tắc field

| Field | Kiểu | Bắt buộc | Mặc định | Quy tắc |
|---|---|---|---|---|
| `intent` 🟡 | enum string | Có | — | Xem mục 5 |
| `product` | string | Có | — | SKU đã resolve, phải có trong Product Dataset |
| `quantity` | integer | Có | — | `> 0` |
| `deadline` | string ISO-8601 có offset | Không | `null` | Input/hiển thị dùng `+07:00`; DB lưu UTC (do Đanh xử lý). Cần khi procurement có deadline |
| `budget` | number | Không | `null` | `≥ 0`, đơn vị theo `currency` |
| `currency` | string | Có | `"VND"` | Core chỉ hỗ trợ `VND` |
| `allow_substitute` | boolean | Có | `false` | Chỉ `true` khi người dùng nói rõ chấp nhận thay thế |
| `require_reservation` | boolean | Có | `false` | Chỉ `true` khi người dùng yêu cầu giữ hàng |
| `constraints` | object | Có | `{}` | Ràng buộc bổ sung (vd. thuộc tính sản phẩm) |

Chuẩn hóa (do code thực hiện):

- "2 triệu", "2tr", "2.000.000đ" → `2000000`.
- "thứ 6", "thứ sáu tuần này" → ngày thứ 6 gần nhất ≥ hôm nay, mặc định `17:00:00+07:00` 🟡.
- Không có thông tin → để `null` / giá trị mặc định, **không đoán**.

## 5. Intent 🟡 (g1)

Schema kick-off chưa có field xác định loại thao tác. Đề xuất thêm `intent`:

| intent | Ý nghĩa | Side effect |
|---|---|---|
| `search_product` | Tìm sản phẩm | Không |
| `check_availability` | Kiểm tra tồn kho | Không |
| `reserve_stock` | Kiểm tra + giữ hàng (`require_reservation = true`) | Có (module của Đanh) |
| `build_procurement_plan` | Kiểm tra + lập kế hoạch mua bù nếu thiếu | Không |

`fulfill_reservation` / `release_reservation` cần `reservation_id`, đề xuất gọi qua structured API,
**không** qua NLU trong phiên bản core.

## 6. Clarification 🟡 (g2)

Khi thiếu field bắt buộc hoặc mơ hồ (vd. "Tôi cần tài liệu Vật lý" – không rõ PHY-LAB-01/02/03),
không thêm error code mới; dùng `INVALID_REQUEST`:

```json
{
  "status": "ERROR",
  "error_code": "INVALID_REQUEST",
  "payload": {
    "reason": "AMBIGUOUS_PRODUCT",
    "missing_fields": ["product"],
    "clarification_question": "Bạn cần tài liệu thí nghiệm Vật lý đại cương 1, 2 hay 3?",
    "candidates": ["PHY-LAB-01", "PHY-LAB-02", "PHY-LAB-03"]
  }
}
```

`reason` gợi ý: `AMBIGUOUS_PRODUCT`, `MISSING_QUANTITY`, `INVALID_QUANTITY`, `UNSUPPORTED_REQUEST`.

## 7. Interface module 🟡

```python
def parse_request(text: str, now: datetime) -> StructuredRequest | Clarification: ...
```

- `now` truyền từ ngoài vào để quy đổi ngày tương đối và để test lặp lại được.
- Hằng gọi hàm này trong `POST /agent` với capability `process_inventory_request`.
- Kết quả ghi log kèm `trace_id` và phương thức trích xuất (`llm` / `rule_based`).

## 8. Quy tắc thay đổi

Không tự ý đổi field name, kiểu dữ liệu, giá trị mặc định hoặc semantics.
Thay đổi phải được Dương, Hằng, Đanh thống nhất trước khi merge.
