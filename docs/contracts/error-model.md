# ERROR MODEL CONTRACT

## 1. Mục đích

Tài liệu quy định cách biểu diễn và xử lý lỗi trong Inventory & Procurement Planning Agent.

Mục tiêu:

- Thống nhất Error Code giữa các module.
- Phân biệt System Error và Business Result.
- Thống nhất Response Status.
- Hỗ trợ Client hiển thị lỗi.
- Hỗ trợ TV3 xử lý Network Failure.
- Hỗ trợ TV4 bảo đảm Reservation và Idempotency Correctness.

## 2. Phân loại kết quả

Hệ thống sử dụng ba Response Status:

| Status | Ý nghĩa |
|---|---|
| `SUCCESS` | Request được xử lý thành công |
| `PARTIAL` | Có kết quả hữu ích nhưng một phần workflow không hoàn tất |
| `ERROR` | Request không thể được xử lý theo Error Model |

### 2.1. SUCCESS

Sử dụng khi request được xử lý thành công.

Ví dụ:

- Product Search thành công.
- Availability được trả về.
- Reservation được tạo thành công.
- Procurement Plan được tạo thành công.

### 2.2. PARTIAL

Sử dụng khi hệ thống vẫn trả được kết quả hữu ích nhưng một phần workflow không hoàn tất.

Ví dụ:

Supplier Agent unavailable nhưng Inventory Agent vẫn trả được:

- `available`
- `shortage`
- Warning về Procurement chưa hoàn tất.

Không được loại bỏ dữ liệu nghiệp vụ đã có chỉ vì một External Agent gặp lỗi.

### 2.3. ERROR

Sử dụng khi request không thể được xử lý theo quy tắc Error Model.

Ví dụ:

- Request không hợp lệ.
- Product không tồn tại.
- Reservation không tồn tại.
- Reservation state không hợp lệ.
- Network dependency thất bại và không thể phục hồi.
- Internal error.

## 3. Core Error Codes

Hệ thống sử dụng các Error Code sau:

| Error Code | Ý nghĩa | Ví dụ |
|---|---|---|
| `INVALID_REQUEST` | Request không hợp lệ | Thiếu product hoặc quantity không hợp lệ |
| `PRODUCT_NOT_FOUND` | Không tìm thấy sản phẩm | SKU không tồn tại |
| `RESERVATION_NOT_FOUND` | Không tìm thấy Reservation | Reservation ID không tồn tại |
| `INVALID_RESERVATION_STATE` | State hiện tại không cho phép operation | Fulfill Reservation đã CANCELLED |
| `RESERVATION_EXPIRED` | Reservation đã hết hạn | Reservation chuyển sang EXPIRED |
| `IDEMPOTENCY_CONFLICT` | Cùng Idempotency-Key nhưng payload khác | Reuse key cho operation khác |
| `TIMEOUT` | Operation vượt quá thời gian chờ | External Agent không phản hồi |
| `AGENT_UNAVAILABLE` | Agent hoặc dependency không khả dụng | Supplier Agent offline |
| `STALE_DATA` | Dữ liệu không còn hợp lệ về freshness | Supplier Offer hết TTL |
| `NO_FEASIBLE_PROCUREMENT` | Không tìm được phương án thu mua khả thi | Không Supplier nào đáp ứng điều kiện |
| `INTERNAL_ERROR` | Lỗi nội bộ không phân loại được | Unexpected processing failure |

Không tự ý thêm, đổi tên hoặc loại bỏ Core Error Code.

## 4. Error Response Structure

### 4.1. Envelope

Error Response sử dụng Shared Message Envelope.

Ví dụ:

```json
{
  "message_id": "msg-002",
  "conversation_id": "conv-001",
  "trace_id": "trace-001",
  "reply_to": "msg-001",
  "from": "inventory-agent",
  "to": "client",
  "type": "response",
  "status": "ERROR",
  "payload": {
    "error": {
      "error_code": "INVALID_REQUEST",
      "message": "Quantity must be greater than zero",
      "details": {
        "field": "quantity"
      }
    }
  }
}
```

### 4.2. Error Object

| Field | Type | Ý nghĩa |
|---|---|---|
| `error_code` | String | Core Error Code |
| `message` | String | Mô tả lỗi |
| `details` | Object | Thông tin bổ sung |

Quy tắc:

- `error_code` phải thuộc danh sách Core Error Codes.
- `message` phải ngắn gọn và dễ hiểu.
- `details` chứa thông tin bổ sung nếu có.
- Không trả stack trace hoặc secret cho Client.
- Không đưa JWT, credential hoặc token vào error payload.

### 4.3. Preserve Business Data

Khi lỗi xảy ra sau khi đã có kết quả nghiệp vụ hữu ích, hệ thống phải giữ lại dữ liệu đó nếu có thể.

Ví dụ Procurement không khả thi:

```json
{
  "status": "ERROR",
  "payload": {
    "error": {
      "error_code": "NO_FEASIBLE_PROCUREMENT",
      "message": "No supplier satisfies the procurement constraints",
      "details": {
        "reason": "NO_SUPPLIER_MEETS_DEADLINE"
      }
    },
    "availability": {
      "product_id": "PEN-BLUE-01",
      "requested_quantity": 30,
      "available": 18,
      "shortage": 12
    },
    "substitution": null,
    "procurement_plan": {
      "feasible": false,
      "selected_supplier": null,
      "total_cost": null,
      "reason": "NO_SUPPLIER_MEETS_DEADLINE"
    },
    "reservation": null
  }
}
```

Không được làm mất Availability và Shortage chỉ vì Procurement không khả thi.

## 5. INSUFFICIENT_STOCK Semantics

`INSUFFICIENT_STOCK` không mặc định là system error.

### 5.1. Check Availability / Procurement

Nếu chỉ kiểm tra tồn kho hoặc lập kế hoạch thu mua:

```text
available < requested_quantity
```

Trả business result:

```json
{
  "available": 18,
  "shortage": 12,
  "procurement_required": true
}
```

Không bắt buộc trả `ERROR`.

### 5.2. Reservation yêu cầu đủ số lượng

Nếu operation yêu cầu Reservation toàn bộ số lượng nhưng tồn kho không đủ:

- Không tạo Partial Reservation.
- Không tăng `reserved` một phần.
- Không tạo Reservation cho phần số lượng khả dụng.
- Có thể trả `INSUFFICIENT_STOCK` theo quy định trong phạm vi báo cáo.

Ví dụ:

```json
{
  "status": "ERROR",
  "payload": {
    "error": {
      "error_code": "INSUFFICIENT_STOCK",
      "message": "Insufficient stock for full reservation",
      "details": {
        "requested_quantity": 30,
        "available": 18,
        "shortage": 12
      }
    },
    "availability": {
      "available": 18,
      "shortage": 12
    },
    "reservation": null
  }
}
```

`INSUFFICIENT_STOCK` là ngoại lệ được nêu trong Business Semantics, không thuộc danh sách 11 Core Error Codes dùng chung.

## 6. NO_FEASIBLE_PROCUREMENT

Theo Business Flow hiện tại của nhóm:

- Procurement không khả thi trả `status = ERROR`.
- `error_code = NO_FEASIBLE_PROCUREMENT`.
- Giữ lại `available` và `shortage`.
- Trả lý do không khả thi trong kết quả.
- Không tạo Reservation.

Ví dụ:

```json
{
  "status": "ERROR",
  "payload": {
    "error": {
      "error_code": "NO_FEASIBLE_PROCUREMENT",
      "message": "No feasible procurement plan",
      "details": {
        "reason": "NO_SUPPLIER_MEETS_DEADLINE"
      }
    },
    "availability": {
      "available": 18,
      "shortage": 12
    },
    "procurement_plan": {
      "feasible": false,
      "selected_supplier": null,
      "total_cost": null
    },
    "reservation": null
  }
}
```

Không tự chuyển sang `SUCCESS` hoặc `PARTIAL` nếu nhóm chưa thống nhất thay đổi Business Flow.

## 7. Network và Agent Errors

TV3 chịu trách nhiệm xử lý lỗi ở communication layer.

| Tình huống | Error Code / Handling |
|---|---|
| Network timeout | `TIMEOUT` |
| External Agent offline | `AGENT_UNAVAILABLE` |
| Registry unavailable | Xử lý theo Registry Integration và khả năng phục hồi |
| Broker unavailable | Retry có giới hạn; nếu thất bại thì xử lý theo communication failure |
| Invalid External Agent response | Xử lý theo Error Model |
| Supplier Offer hết TTL | `STALE_DATA` |

Quy tắc:

- Có timeout cho network call.
- Retry chỉ áp dụng với lỗi transient phù hợp.
- Không retry business validation error.
- Retry cùng business operation phải giữ nguyên `Idempotency-Key`.
- Khi không thể phục hồi, trả kết quả theo API Contract.
- Nếu vẫn còn kết quả hữu ích, cân nhắc `PARTIAL` thay vì làm mất toàn bộ kết quả.

## 8. Reservation Errors

TV4 chịu trách nhiệm business correctness của Reservation.

| Tình huống | Error Code |
|---|---|
| Reservation ID không tồn tại | `RESERVATION_NOT_FOUND` |
| Operation không hợp lệ với state hiện tại | `INVALID_RESERVATION_STATE` |
| Reservation đã hết hạn | `RESERVATION_EXPIRED` |
| Không đủ tồn kho cho Reservation toàn bộ | `INSUFFICIENT_STOCK` |
| Cùng key nhưng payload khác | `IDEMPOTENCY_CONFLICT` |

Quy tắc:

- Không thực hiện state transition không hợp lệ.
- Không tạo side effect khi validation thất bại.
- Reservation và Inventory update phải tuân thủ Transaction Contract.
- Duplicate request phải tuân thủ Idempotency Contract.

## 9. HTTP Status Mapping

HTTP status mapping phải được TV1 và TV3 thống nhất.

Bảng đề xuất:

| HTTP Status | Envelope Status | Trường hợp |
|---|---|---|
| `200 OK` | `SUCCESS` | Xử lý thành công |
| `200 OK` | `PARTIAL` | Có kết quả một phần |
| `400 Bad Request` | `ERROR` | `INVALID_REQUEST` |
| `404 Not Found` | `ERROR` | Resource không tồn tại |
| `409 Conflict` | `ERROR` | State conflict hoặc Idempotency conflict |
| `500 Internal Server Error` | `ERROR` | `INTERNAL_ERROR` |
| `503 Service Unavailable` | `ERROR` | Agent/dependency unavailable |
| `504 Gateway Timeout` | `ERROR` | Network timeout |

Đây là đề xuất ở tầng HTTP, không phải HTTP mapping được quy định đầy đủ trong tài liệu phạm vi.

HTTP status và Envelope status có ý nghĩa khác nhau:

- HTTP status: kết quả giao tiếp ở tầng HTTP.
- Envelope status: kết quả xử lý request ở tầng Agent.

## 10. Ownership

| Thành phần | Owner |
|---|---|
| Error Envelope | TV3 phối hợp nhóm |
| HTTP Error Mapping | TV1 + TV3 |
| Network Error Handling | TV3 |
| Timeout / Retry | TV3 |
| External Agent Failure | TV3 |
| AI / Procurement Business Errors | TV2 |
| Inventory / Reservation Errors | TV4 |
| Idempotency Conflict | TV4 |
| Error Display | TV1 |

Không thành viên nào tự ý thay đổi Error Code hoặc Business Semantics đã thống nhất.

## 11. Pending Owner Confirmation

1. HTTP status mapping cuối cùng giữa TV1 và TV3.
2. `INSUFFICIENT_STOCK` được biểu diễn trong Error Object và HTTP status như thế nào.
3. Chính sách phân biệt `PARTIAL` và `ERROR` khi External Agent thất bại.
4. Quy tắc xử lý invalid response từ External Agent.
5. Error details tối thiểu cho từng Core Error Code.

Các nội dung Pending không được tự ý bổ sung Core Error Code mới.