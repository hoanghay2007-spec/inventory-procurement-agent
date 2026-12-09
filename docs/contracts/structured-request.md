# STRUCTURED REQUEST CONTRACT

## 1. Mục đích

Tài liệu quy định schema đầu vào nghiệp vụ được TV2 AI/NLU tạo ra để TV4 xử lý Inventory/Reservation và TV2 xử lý Procurement.

Structured Request là business input nằm trong `payload.input` của request. Nó không thay thế Shared Message Envelope hoặc API Contract do TV3 quản lý.

## 2. Schema

Các field tối thiểu theo phân công nhóm:

```json
{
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

## 3. Field Definitions

| Field | Type | Required | Default | Ý nghĩa |
|---|---|---|---|---|
| `product` | String | Yes | — | SKU hoặc Product Reference đã resolve |
| `quantity` | Integer | Yes | — | Số lượng yêu cầu, phải lớn hơn 0 |
| `deadline` | String / null | No | `null` | Thời hạn cần đáp ứng, biểu diễn datetime có timezone |
| `budget` | Integer / null | No | `null` | Ngân sách tối đa cho Procurement, đơn vị VND |
| `currency` | String | No | `VND` | Đơn vị tiền tệ; Core hiện chỉ hỗ trợ VND |
| `allow_substitute` | Boolean | No | `false` | Cho phép đề xuất Product thay thế |
| `require_reservation` | Boolean | No | `false` | Yêu cầu tạo Reservation nếu đủ toàn bộ số lượng |
| `constraints` | Object | No | `{}` | Các điều kiện bổ sung đã được Owner liên quan xác nhận |

Không thêm field `intent` vào Structured Request ở contract này. Loại capability được biểu diễn ở `payload.capability` theo API/Message Envelope Contract của TV3.

## 4. Validation Rules

### 4.1. Product

- Bắt buộc.
- Phải là SKU hoặc Product Reference đã resolve.
- Không tự suy đoán hoặc tự tạo SKU.
- Nếu mô tả ánh xạ tới nhiều SKU, TV2 phải yêu cầu người dùng làm rõ.
- Product Resolution từ ngôn ngữ tự nhiên thuộc TV2; xác nhận Product/Inventory thực tế thuộc module tương ứng của TV4.

### 4.2. Quantity

- Bắt buộc, kiểu Integer.
- Giá trị phải lớn hơn 0.
- Không tự ép kiểu chuỗi hoặc số thập phân thành Integer nếu làm thay đổi ý nghĩa request.

### 4.3. Deadline

- Optional đối với Product Search và Check Availability.
- Cần khi Procurement phải đáp ứng deadline.
- Trong Structured Request, `deadline` phải là datetime có timezone rõ ràng, ví dụ `2026-12-05T17:00:00+07:00`. Structured input không có timezone là không hợp lệ.
- Không tự đặt deadline khi người dùng không cung cấp.

Quy tắc khi TV2 AI/NLU chuyển câu tiếng Việt thành `deadline` (TV2 xác nhận Pending 1):

| Trường hợp trong câu | Xử lý |
|---|---|
| Có ngày và giờ, không ghi múi giờ (vd. "17h thứ 6", "8h30 ngày 20/12") | Hiểu theo giờ Việt Nam `Asia/Ho_Chi_Minh` (`+07:00`) — múi giờ hoạt động của nhà sách |
| Chỉ có ngày, không có giờ (vd. "trước thứ 6", "ngày 20/12", "ngày mai") | **Không tự gán giờ**; yêu cầu người dùng làm rõ (`AMBIGUOUS_DEADLINE`) |
| Khoảng thời gian tương đối (vd. "trong 3 ngày", "2 ngày nữa") | `now + N × 24 giờ`, cùng semantics chu kỳ 24 giờ với `lead_time` |
| Ngày/giờ không tồn tại (vd. 31/02, 25h) hoặc đã qua | Yêu cầu làm rõ (`INVALID_DEADLINE`) |
| Ngày dạng dd/mm không có năm | Năm hiện tại; nếu ngày đó đã qua thì năm sau |

`now` là thời điểm xử lý request. So sánh thời gian luôn quy về UTC.

### 4.4. Budget và Currency

- `budget` là optional, kiểu **Integer VND** (TV2 xác nhận Pending 4); giá trị phải lớn hơn hoặc bằng 0. Không làm tròn: giá trị không nguyên là không hợp lệ.
- Omitted/null nghĩa là không đặt giới hạn Budget; `0` là ngân sách bằng 0, không phải không giới hạn.
- Core hiện chỉ hỗ trợ `VND`; không tự chuyển đổi tiền tệ.
- Nếu người dùng không cung cấp currency, dùng mặc định `VND`.
- Currency không hỗ trợ hoặc không rõ ràng phải được validation/clarification, không tự diễn giải thành VND (`UNSUPPORTED_CURRENCY`).
- Khi NLU đọc câu tiếng Việt: chỉ nhận khoản tiền có đơn vị rõ (vd. "2 triệu", "500k", "2.000.000đ"). Nhiều khoản tiền **khác nhau** trong cùng câu → không tự chọn, yêu cầu làm rõ (`AMBIGUOUS_BUDGET`). Cùng một khoản viết nhiều cách được coi là một.

### 4.5. Boolean và Constraints

- `allow_substitute` mặc định `false`; chỉ bật khi người dùng cho phép.
- `require_reservation` mặc định `false`; chỉ bật khi người dùng yêu cầu.
- Reservation chỉ được tạo nếu đủ toàn bộ số lượng; không Partial Reservation.
- `constraints` mặc định là object rỗng. Các key cụ thể chưa được định nghĩa đầy đủ; không tự thêm hoặc bỏ qua constraint chưa được hỗ trợ mà không thông báo.

## 5. Default Values

| Field | Default |
|---|---|
| `currency` | `VND` |
| `allow_substitute` | `false` |
| `require_reservation` | `false` |
| `constraints` | `{}` |
| `deadline` | `null` |
| `budget` | `null` |

`product` và `quantity` không có default và là field bắt buộc.

## 6. Missing và Ambiguous Input

Nếu thiếu `product` hoặc `quantity`, sai type hoặc vi phạm validation:

- Không chuyển request chưa hợp lệ sang business processing.
- Trả lỗi theo Error Model hiện hành, sử dụng `INVALID_REQUEST`.
- Với Product mơ hồ, yêu cầu người dùng làm rõ; không tự chọn SKU.

Lý do làm rõ do TV2 AI/NLU sinh ra (nội dung nghiệp vụ, không phải Error Code mới):

| Lý do | Khi nào |
|---|---|
| `AMBIGUOUS_PRODUCT` | Mô tả khớp nhiều SKU |
| `MISSING_PRODUCT` | Không xác định được Product |
| `MISSING_QUANTITY` | Không có, hoặc có nhiều số lượng khác nhau |
| `INVALID_QUANTITY` | Số lượng không phải Integer > 0 |
| `AMBIGUOUS_DEADLINE` | Có ngày nhưng không có giờ |
| `INVALID_DEADLINE` | Ngày/giờ không tồn tại hoặc đã qua |
| `AMBIGUOUS_BUDGET` | Nhiều khoản tiền khác nhau |
| `UNSUPPORTED_CURRENCY` | Tiền tệ khác VND |
| `UNSUPPORTED_REQUEST` | Yêu cầu ngoài phạm vi hỗ trợ |

Clarification là nội dung nghiệp vụ của TV2. Cách biểu diễn ra HTTP/Broker response phải tuân thủ API Contract, Error Model và Message Envelope của TV3; tài liệu này không định nghĩa một Envelope riêng.

## 7. Business Processing Boundary

Sau khi Structured Request hợp lệ, Business Flow chung quy định thứ tự xử lý:

1. Resolve/validate Product.
2. Check Availability.
3. Nếu đủ hàng và `require_reservation = true`, chuyển yêu cầu tạo Reservation cho TV4.
4. Nếu thiếu hàng, tính Shortage; không Partial Reservation.
5. Nếu `allow_substitute = true`, TV2 có thể đề xuất Product thay thế theo Substitution Rules; người dùng phải xác nhận.
6. Nếu vẫn thiếu và phù hợp, TV2 lập Procurement Plan.
7. Procurement Plan không nhập kho và không tự tạo Reservation.
8. Nếu người dùng muốn Reservation sau đó, phải gửi yêu cầu riêng; TV4 kiểm tra lại Availability.

Không định nghĩa lại API endpoint, capability, Envelope, response status hoặc Error Code trong tài liệu này.

## 8. Ownership

| Nội dung | Owner |
|---|---|
| Natural Language Processing / AI-NLU | TV2 |
| Product Resolution từ ngôn ngữ tự nhiên | TV2 |
| Structured Request Generation và validation | TV2 |
| Procurement business logic | TV2 |
| Product/Inventory lookup thực tế | TV4 |
| Availability / Reservation | TV4 |
| API, Envelope, capability dispatch và communication | TV3 |
| Client clarification display | TV1 |

Thay đổi field, type, requiredness hoặc business semantics ảnh hưởng từ hai module trở lên phải được các Owner liên quan thống nhất trước khi merge.

## 9. Pending Owner Confirmation

Đã chốt (TV2, Owner của Structured Request; xem mục 4.3, 4.4, 6):

1. ~~Quy tắc timezone khi người dùng cung cấp thời gian không có UTC offset.~~ Câu tiếng Việt: `+07:00`; chỉ có ngày thì hỏi lại; Structured input bắt buộc có timezone.
4. ~~Precision/rounding của `budget`.~~ Integer VND, không làm tròn.

Còn chờ:

2. Danh sách key hợp lệ và schema chi tiết của `constraints`.
3. Quy tắc omitted so với explicit `null` cho từng optional field.
5. Cách biểu diễn clarification cụ thể trong response UI/API (TV1, TV3).

Không tự điền các điểm còn chờ bằng giả định hoặc mở rộng schema khi chưa có Owner xác nhận.
