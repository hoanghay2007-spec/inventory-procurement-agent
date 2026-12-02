
# Error Model

## 1. Mục đích

Tài liệu này định nghĩa mô hình xử lý lỗi dùng chung trong Inventory & Procurement Planning Agent.

Mục tiêu:

- Thống nhất Error Code giữa các module và Agent.
- Chuẩn hóa cấu trúc Error Response.
- Phân biệt lỗi hệ thống, lỗi giao tiếp và kết quả nghiệp vụ.
- Bảo toàn thông tin hữu ích khi một phần workflow thất bại.
- Hỗ trợ Client hiển thị lỗi và hỗ trợ Distributed Tracing.

Tài liệu này chỉ quy định interface và semantics của lỗi. Mỗi Module Owner tự triển khai xử lý lỗi trong module của mình.

## 2. Error Response Structure

Khi Request không thể được xử lý theo yêu cầu, Response sử dụng status `ERROR`.

Cấu trúc:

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
      "message": "Request validation failed",
      "details": {}
    }
  }
}
```

### Các trường Error

| Field | Kiểu dữ liệu | Ý nghĩa |
|---|---|---|
| `error_code` | String | Mã lỗi thuộc danh sách Core Error Codes |
| `message` | String | Mô tả ngắn gọn về lỗi |
| `details` | JSON Object | Thông tin bổ sung liên quan đến lỗi |

Quy tắc:

- `error_code` phải thuộc danh sách đã thống nhất.
- `message` phải dễ hiểu và không chứa thông tin nhạy cảm.
- `details` chứa thông tin bổ sung nếu có; có thể là object rỗng `{}`.
- Không đưa JWT, Authorization header, client secret hoặc credential vào Error Response.

## 3. Core Error Codes

Danh sách mã lỗi được phép sử dụng:

| Error Code | Ý nghĩa |
|---|---|
| `INVALID_REQUEST` | Request thiếu dữ liệu bắt buộc, sai kiểu dữ liệu hoặc vi phạm schema |
| `PRODUCT_NOT_FOUND` | Không tìm thấy sản phẩm được yêu cầu |
| `RESERVATION_NOT_FOUND` | Không tìm thấy Reservation tương ứng |
| `INVALID_RESERVATION_STATE` | Reservation không ở trạng thái cho phép thực hiện thao tác |
| `RESERVATION_EXPIRED` | Reservation đã hết hạn |
| `IDEMPOTENCY_CONFLICT` | Cùng Idempotency Key nhưng Request Payload khác nhau |
| `TIMEOUT` | Không nhận được phản hồi trong khoảng thời gian cho phép |
| `AGENT_UNAVAILABLE` | Agent đích không khả dụng |
| `STALE_DATA` | Dữ liệu không còn đủ mới để sử dụng |
| `NO_FEASIBLE_PROCUREMENT` | Không tìm được phương án Procurement đáp ứng các điều kiện |
| `INTERNAL_ERROR` | Lỗi nội bộ không thuộc các trường hợp đã định nghĩa |

Không tự ý đổi tên, thêm hoặc xóa Error Code nếu chưa có sự thống nhất của các Owner liên quan.

## 4. Phân loại lỗi

### 4.1. Request Validation Errors

Bao gồm:

- `INVALID_REQUEST`
- `PRODUCT_NOT_FOUND`

Các lỗi này xuất hiện khi dữ liệu đầu vào không hợp lệ hoặc sản phẩm không tồn tại.

Không retry một Request bị lỗi validation nếu dữ liệu đầu vào chưa được sửa.

### 4.2. Reservation Errors

Bao gồm:

- `RESERVATION_NOT_FOUND`
- `INVALID_RESERVATION_STATE`
- `RESERVATION_EXPIRED`

Các lỗi này liên quan đến việc tìm kiếm và thay đổi trạng thái Reservation.

TV4 là Owner xử lý Reservation State Machine và bảo đảm tính đúng đắn của các transition.

### 4.3. Idempotency Error

`IDEMPOTENCY_CONFLICT` xảy ra khi:

- Một Request sử dụng Idempotency Key đã tồn tại.
- Payload của Request mới khác Payload đã được ghi nhận cho Key đó.

Quy tắc:

- Cùng Key và cùng Payload: replay kết quả đã lưu.
- Cùng Key nhưng khác Payload: trả `IDEMPOTENCY_CONFLICT`.
- Request trùng đồng thời không được tạo nhiều business side effect.

TV3 chịu trách nhiệm truyền Idempotency Key khi retry.

TV4 chịu trách nhiệm deduplication và bảo vệ business side effect.

### 4.4. Communication Errors

Bao gồm:

- `TIMEOUT`
- `AGENT_UNAVAILABLE`

Các lỗi này phản ánh vấn đề giao tiếp giữa các Agent hoặc giữa Client và Agent.

Quy tắc retry:

- Chỉ retry lỗi tạm thời có khả năng phục hồi.
- Tối đa 3 lần retry.
- Sử dụng Exponential Backoff.
- Với side-effect operation, phải giữ nguyên Idempotency Key.
- Không retry vô hạn.

TV3 chịu trách nhiệm xử lý communication reliability.

### 4.5. Data Freshness Error

`STALE_DATA` được sử dụng khi dữ liệu nhận được không còn đủ mới để sử dụng.

Ví dụ: Supplier Offer đã hết TTL.

Không sử dụng dữ liệu Supplier Offer hết hạn để xây dựng Procurement Plan.

Việc xác định freshness và xử lý dữ liệu thuộc trách nhiệm của module Owner tương ứng.

### 4.6. Procurement Error

`NO_FEASIBLE_PROCUREMENT` xảy ra khi không tìm được phương án Procurement đáp ứng các điều kiện của Request.

Ví dụ:

- Không có Supplier cung cấp sản phẩm cần thiết.
- Không có Supplier đáp ứng deadline.
- Tổng chi phí vượt budget.
- Không có Supplier đủ available stock cho toàn bộ shortage.

Core hiện chỉ hỗ trợ chọn một Supplier đáp ứng toàn bộ shortage, không chia đơn hàng cho nhiều Supplier.

Khi Procurement không khả thi, hệ thống cần bảo toàn các thông tin Inventory đã thu thập được, chẳng hạn:

- `available`
- `shortage`
- `procurement_required`

Không được xóa kết quả kiểm tra tồn kho chỉ vì Procurement thất bại.

### 4.7. Internal Error

`INTERNAL_ERROR` được sử dụng cho lỗi nội bộ không thuộc các trường hợp đã định nghĩa.

Không đưa stack trace, database credentials hoặc thông tin nội bộ nhạy cảm vào Response gửi Client.

Thông tin kỹ thuật chi tiết cần được ghi nhận trong hệ thống Logging/Observability theo contract tương ứng.

## 5. Business Result và System Error

Không phải mọi kết quả không đáp ứng yêu cầu đều là System Error.

### 5.1. Insufficient Stock

`INSUFFICIENT_STOCK` không thuộc danh sách Core Error Codes mặc định.

Khi chỉ thực hiện Check Availability hoặc kiểm tra để lập Procurement Plan:

```text
available < requested_quantity
```

Hệ thống trả về business result:

```json
{
  "product_id": "PHY-LAB-01",
  "requested_quantity": 30,
  "on_hand": 50,
  "reserved": 32,
  "available": 18,
  "shortage": 12,
  "procurement_required": true
}
```

Thiếu hàng không mặc định là lỗi hệ thống.

### 5.2. Reservation yêu cầu đủ số lượng

Nếu thao tác yêu cầu tạo Reservation cho toàn bộ số lượng nhưng Inventory không đủ:

- Không tạo Partial Reservation.
- Không tự động giữ một phần số lượng.
- Có thể trả `INSUFFICIENT_STOCK` như một business error cho operation yêu cầu reserve đủ số lượng.

`INSUFFICIENT_STOCK` trong trường hợp này là business result/error riêng của operation, không được tự ý thêm vào danh sách Core Error Codes.

## 6. Response Status Semantics

| Status | Ý nghĩa |
|---|---|
| `SUCCESS` | Operation hoàn thành thành công |
| `PARTIAL` | Có kết quả hữu ích nhưng một phần workflow chưa hoàn tất |
| `ERROR` | Operation không thể được xử lý theo yêu cầu |

Ví dụ `PARTIAL`:

Supplier Agent không khả dụng nhưng Inventory Agent vẫn trả được Availability và Shortage.

Trong trường hợp này, Response có thể giữ lại kết quả Inventory cùng warning về Procurement chưa hoàn tất.

Không sử dụng `ERROR` để thay thế `PARTIAL` khi hệ thống vẫn có thể trả kết quả hữu ích theo workflow.

## 7. Distributed Error Handling

### 7.1. Timeout

Khi Agent không phản hồi trong thời gian cho phép:

- Ghi nhận lỗi `TIMEOUT`.
- Bảo toàn `trace_id`.
- Nếu retry cùng workflow, giữ nguyên `conversation_id`.
- Với side-effect operation, giữ nguyên Idempotency Key.

### 7.2. Agent Unavailable

Khi Agent đích không khả dụng:

- Ghi nhận `AGENT_UNAVAILABLE`.
- Không giả định Agent đã thực hiện hoặc chưa thực hiện side effect nếu chưa có kết quả xác nhận.
- Với operation có side effect, sử dụng Idempotency để xử lý retry an toàn.

### 7.3. Partial Failure

Khi một Agent bên ngoài thất bại:

- Giữ lại kết quả đã thu thập hợp lệ.
- Không giả mạo kết quả từ Agent không phản hồi.
- Trả `PARTIAL` nếu workflow vẫn có kết quả hữu ích.
- Trả `ERROR` nếu không thể tạo ra kết quả đáp ứng yêu cầu.

### 7.4. Retry Boundary

TV3 xử lý retry ở tầng communication.

TV4 xử lý deduplication và business correctness ở tầng persistence/transaction.

Retry không thay thế Idempotency.

## 8. Module Ownership

| Thành viên | Trách nhiệm |
|---|---|
| TV1 | Hiển thị Error Response, timeout và partial result cho người dùng |
| TV2 | Xử lý lỗi AI/NLU, Product, Substitution và Procurement trong phạm vi module |
| TV3 | Xử lý timeout, Agent unavailable, invalid response, communication retry và trace propagation |
| TV4 | Xử lý Reservation errors, Idempotency conflict và transaction correctness |

Các Owner không tự ý sửa Error Code hoặc semantics thuộc module khác.

## 9. Pending Owner Confirmation

Các nội dung sau cần được Owner liên quan xác nhận trước khi implementation:

1. Mapping giữa từng `error_code` và HTTP status code.
2. Schema chi tiết của `details` cho từng Error Code.
3. Quy tắc xác định khi nào trả `PARTIAL` thay vì `ERROR` trong từng workflow.
4. Có cần chuẩn hóa thêm error code cho lỗi authentication/authorization từ Identity Infra hay không.
5. Quy tắc phân biệt Agent timeout và Agent unavailable trong các tình huống thực tế.

Không tự thêm Error Code mới hoặc tự thay đổi HTTP status mapping trước khi thống nhất.
