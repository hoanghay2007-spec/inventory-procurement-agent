# KNOWLEDGE ITEM CONTRACT

> **Trạng thái:** DRAFT – chờ Nghĩa, Hằng, Đanh duyệt
> **Owner semantics:** Dương · **Owner persistence (bảng, index, migration):** Đanh
> **Nguồn:** Kick-off mục XVI; slide thầy "Agent có thể học từ Agent khác", "Stale knowledge / Conflict"
> Ký hiệu 🟡 = đề xuất mới của Dương, cần nhóm chốt.

## 1. Mục đích

Lưu lại tri thức Inventory Agent học được từ Agent khác (core: Supplier Offer) kèm nguồn gốc (provenance),
phiên bản và độ mới, bền vững qua restart.

"Học" ở đây là cập nhật persistent memory, không fine-tune model.

## 2. Schema

```json
{
  "knowledge_id": "know-001",
  "knowledge_type": "supplier_offer",
  "subject_id": "PHY-LAB-01",
  "content": {},
  "source_agent": "supplier-agent-A",
  "version": "v3",
  "timestamp": "2026-12-01T09:00:00Z",
  "expires_at": "2026-12-02T09:00:00Z",
  "confidence": null,
  "status": "VALID"
}
```

| Field | Quy tắc |
|---|---|
| `knowledge_id` | Do hệ thống sinh, duy nhất |
| `knowledge_type` | Core: `supplier_offer` |
| `subject_id` | Với `supplier_offer`: `product_id` |
| `content` | Nội dung tri thức; với `supplier_offer` là nguyên SupplierOffer |
| `source_agent` | Agent cung cấp tri thức (provenance), không được rỗng |
| `version` | Phiên bản do nguồn đặt |
| `timestamp` | Thời điểm nguồn phát hành tri thức (UTC) |
| `expires_at` | `timestamp + ttl_seconds` của offer |
| `confidence` | `0..1` hoặc `null` khi không có cơ sở đánh giá |
| `status` | `VALID`, `STALE`, `REVOKED` |

## 3. Trạng thái

| Status | Ý nghĩa |
|---|---|
| `VALID` | Còn hiệu lực, được dùng cho Procurement |
| `STALE` | Đã quá `expires_at` |
| `REVOKED` | Bị thay thế bởi tri thức mới hơn cùng nguồn, cùng chủ thể 🟡 |

Chỉ `VALID` và chưa hết hạn mới được dùng.

## 4. Vòng đời

```text
receive → validate → update → query → refresh → expire
```

1. **receive**: nhận SupplierOffer hợp lệ từ `get_supplier_offer`.
2. **validate**: đúng schema; `source_agent` khác rỗng; `timestamp` không lớn hơn `now` quá 5 phút 🟡; chưa hết hạn.
3. **update** 🟡 (g6) – khóa so sánh: `(knowledge_type, subject_id, source_agent, content.supplier_id)`:
   - Chưa có bản nào → lưu mới `VALID`.
   - Bản mới có `timestamp` lớn hơn → bản cũ chuyển `REVOKED`, lưu bản mới `VALID`.
   - Trùng `timestamp` và `version` → coi là bản trùng (duplicate), bỏ qua (idempotent).
   - Bản mới có `timestamp` nhỏ hơn → bỏ qua (tin cũ đến muộn), ghi log.
   - Trùng `timestamp` nhưng khác `version` → giữ bản đang có, ghi log `KNOWLEDGE_CONFLICT`.
4. **query**: trả các item `VALID` theo `knowledge_type` + `subject_id`; item quá hạn được chuyển `STALE` ngay lúc đọc (lazy expiration).
5. **refresh**: không còn item `VALID` → gọi lại `get_supplier_offer` (qua module Agent Core của Hằng).
6. **expire**: lazy khi query; có thể quét lúc khởi động (startup sweep) giống Reservation.

Các offer khác supplier cho cùng sản phẩm **không** phải conflict; chúng cùng tồn tại để Planner so sánh.

## 5. Phân chia trách nhiệm

| Dương | Đanh |
|---|---|
| Field, semantics, provenance, freshness | Bảng, kiểu dữ liệu, index, constraint, migration |
| Luật validate / update / query / expire | Đọc/ghi DB, transaction |

Interface đề xuất Đanh cung cấp 🟡:

```python
def save_knowledge_item(item: KnowledgeItem) -> None: ...
def find_knowledge_items(knowledge_type: str, subject_id: str,
                         statuses: list[str] | None = None) -> list[KnowledgeItem]: ...
def update_knowledge_status(knowledge_id: str, status: str) -> None: ...
```

Index gợi ý: `(knowledge_type, subject_id, status)`.

## 6. Yêu cầu kiểm thử

- Item còn sau khi restart service.
- Offer quá hạn → `STALE`, không được Planner dùng.
- Offer mới hơn cùng nguồn → bản cũ `REVOKED`.
- Offer trùng gửi lại → không tạo bản ghi mới.

## 7. Quy tắc thay đổi

Không tự ý đổi field name, status hoặc semantics. Thay đổi phải được Dương và Đanh thống nhất trước khi merge.
