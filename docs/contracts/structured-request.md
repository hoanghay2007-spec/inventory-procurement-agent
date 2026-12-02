# STRUCTURED REQUEST CONTRACT

## 1. Mục đích

Tài liệu quy định schema đầu vào chung được tạo từ Natural Language Request.

Luồng xử lý:

```text
Natural Language Request
          |
          v
       TV2 AI/NLU
          |
          v
   Structured Request
          |
          v
     Schema Validation
          |
          v
 Inventory / Procurement
```

Mục tiêu:

- Chuẩn hóa dữ liệu từ người dùng.
- Giúp TV2 và TV4 sử dụng chung một schema.
- Tránh suy đoán Product hoặc SKU.
- Phân biệt dữ liệu bắt buộc và tùy chọn.
- Hạn chế request không hợp lệ đi vào business processing.

## 2. Schema

Structured Request sử dụng JSON Object:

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

| Field | Type | Required | Ý nghĩa |
|---|---|---|---|
| `product` | String | Yes | SKU hoặc Product Reference đã resolve |
| `quantity` | Integer | Yes | Số lượng yêu cầu |
| `deadline` | String / null | No | Thời hạn cần đáp ứng |
| `budget` | Number / null | No | Ngân sách tối đa |
| `currency` | String | No | Đơn vị tiền tệ |
| `allow_substitute` | Boolean | No | Cho phép đề xuất sản phẩm thay thế |
| `require_reservation` | Boolean | No | Yêu cầu tạo Reservation |
| `constraints` | Object | No | Các điều kiện bổ sung |

## 4. Validation Rules

### 4.1. product

- Bắt buộc.
- Phải là SKU hoặc Product Reference đã resolve.
- Không được tự suy đoán SKU khi input chưa đủ rõ.
- Không được tự tạo Product ID không tồn tại trong Dataset.

Ví dụ input mơ hồ:

```text
"Tôi cần tài liệu Vật lý."
```

Không đủ thông tin để xác định một trong ba SKU:

```text
PHY-LAB-01
PHY-LAB-02
PHY-LAB-03
```

Ba SKU này là ba Product độc lập và không substitute cho nhau.

TV2 phải yêu cầu người dùng làm rõ hoặc trả thông tin thiếu; không tự chọn một SKU.

### 4.2. quantity

- Bắt buộc.
- Kiểu Integer.
- Giá trị phải lớn hơn 0.

Ví dụ hợp lệ:

```json
{
  "quantity": 30
}
```

Các trường hợp không hợp lệ:

```json
{"quantity": 0}
{"quantity": -5}
{"quantity": 2.5}
{"quantity": "30"}
```

### 4.3. deadline

- Optional đối với Product Search và Check Availability.
- Cần khi Procurement phải đáp ứng deadline.
- Phải biểu diễn dưới dạng datetime.

Ví dụ:

```text
2026-12-05T17:00:00+07:00
```

Không tự đặt deadline nếu người dùng không cung cấp.

Không tự suy đoán timezone khi thông tin thời gian chưa đủ rõ.

### 4.4. budget

- Optional.
- Kiểu Number.
- Giá trị phải lớn hơn hoặc bằng 0.
- Là ngân sách tối đa cho Procurement.

Quy tắc:

| Giá trị | Ý nghĩa |
|---|---|
| Omitted / null | Không đặt giới hạn ngân sách |
| `0` | Không có ngân sách dương cho Procurement |
| Greater than `0` | Tổng chi phí không được vượt quá budget |
| Less than `0` | `INVALID_REQUEST` |

`budget = 0` không đồng nghĩa với không giới hạn ngân sách.

Nếu không có phương án thu mua đáp ứng budget, Procurement Planner xử lý theo Procurement Contract.

### 4.5. currency

Core hiện chỉ sử dụng:

```text
VND
```

Không tự chuyển đổi tiền tệ.

Không tự diễn giải một ngân sách có currency không rõ ràng thành VND nếu điều đó có thể làm sai ý định người dùng.

Giá trị khác `VND` phải được validation theo quy tắc `INVALID_REQUEST` của schema hiện tại.

Nếu người dùng không cung cấp currency, sử dụng mặc định `VND`.

### 4.6. allow_substitute

- Kiểu Boolean.
- Default: `false`.

| Value | Ý nghĩa |
|---|---|
| `true` | Cho phép TV2 đề xuất Product thay thế |
| `false` | Không thực hiện Product Substitution |

Substitution chỉ là đề xuất.

Không tự động:

- Thay đổi Product gốc trong request.
- Tạo Reservation cho Product thay thế.
- Coi Product thay thế là Product người dùng đã xác nhận.

Người dùng phải xác nhận Product thay thế và gửi Reservation request riêng nếu cần.

### 4.7. require_reservation

- Kiểu Boolean.
- Default: `false`.

| Value | Ý nghĩa |
|---|---|
| `true` | Yêu cầu tạo Reservation nếu đủ toàn bộ số lượng |
| `false` | Chỉ xử lý request mà không tự tạo Reservation |

Nếu không đủ hàng:

- Không Partial Reservation.
- Không tự Reservation một phần.
- Trả Availability và Shortage.
- Không tự tạo Reservation sau Substitution hoặc Procurement.

Nếu người dùng muốn Reservation sau đó, phải gửi request riêng và TV4 kiểm tra lại Availability.

### 4.8. constraints

- Kiểu JSON Object.
- Default: `{}`.

Ví dụ:

```json
{
  "constraints": {}
}
```

Các key cụ thể trong `constraints` chưa được định nghĩa đầy đủ trong phạm vi core.

Không tự thêm constraint mới hoặc bỏ qua constraint không được hỗ trợ mà không thông báo.

TV2 cần xác nhận schema constraint với Owner liên quan trước khi sử dụng.

## 5. Default Values

Các giá trị mặc định:

| Field | Default |
|---|---|
| `currency` | `VND` |
| `allow_substitute` | `false` |
| `require_reservation` | `false` |
| `constraints` | `{}` |

Các field không có default:

- `product`
- `quantity`

`deadline` và `budget` là optional.

## 6. Missing và Ambiguous Input

### 6.1. Missing Input

Nếu thiếu field bắt buộc:

- Không tạo Structured Request hợp lệ.
- Không chuyển request chưa đủ dữ liệu sang Inventory/Procurement.
- Yêu cầu người dùng bổ sung hoặc trả thông tin thiếu.

Ví dụ:

```text
"Tôi cần mua bút bi."
```

Nếu chưa xác định được Product cụ thể, TV2 phải yêu cầu làm rõ.

### 6.2. Ambiguous Product

Nếu một mô tả có thể ánh xạ tới nhiều SKU:

- Không tự chọn SKU.
- Không gọi Inventory bằng một SKU phỏng đoán.
- Yêu cầu clarification.

Đặc biệt, `PHY-LAB-01`, `PHY-LAB-02` và `PHY-LAB-03` không được coi là sản phẩm thay thế của nhau.

### 6.3. Invalid Input

Các trường hợp sai type, thiếu required field hoặc vi phạm validation phải được xử lý theo:

```text
INVALID_REQUEST
```

Không tự sửa dữ liệu đầu vào theo cách làm thay đổi ý nghĩa request.

## 7. Business Processing Rules

Sau khi Structured Request hợp lệ:

1. Resolve Product.
2. Check Availability.
3. Tính Shortage nếu thiếu hàng.
4. Nếu đủ hàng và `require_reservation = true`, có thể tạo Reservation.
5. Nếu thiếu hàng và `allow_substitute = true`, thực hiện Substitution theo rule của TV2.
6. Nếu vẫn thiếu và Procurement phù hợp, chuyển Procurement Planner.
7. Không tự động tạo Reservation sau Substitution hoặc Procurement.

Quy tắc chi tiết thuộc `business-flow.md`.

## 8. Example Requests

### 8.1. Check Availability

```json
{
  "product": "PEN-BLUE-01",
  "quantity": 30,
  "allow_substitute": false,
  "require_reservation": false
}
```

### 8.2. Request Reservation

```json
{
  "product": "PEN-BLUE-01",
  "quantity": 30,
  "allow_substitute": false,
  "require_reservation": true
}
```

Reservation chỉ được tạo nếu có đủ toàn bộ số lượng.

### 8.3. Allow Substitution

```json
{
  "product": "PEN-BLUE-01",
  "quantity": 30,
  "allow_substitute": true,
  "require_reservation": false
}
```

Hệ thống có thể đề xuất Product thay thế phù hợp. Người dùng phải xác nhận trước khi gửi request mới.

### 8.4. Procurement with Deadline and Budget

```json
{
  "product": "PHY-LAB-01",
  "quantity": 30,
  "deadline": "2026-12-05T17:00:00+07:00",
  "budget": 2000000,
  "currency": "VND",
  "allow_substitute": false,
  "require_reservation": false,
  "constraints": {}
}
```

Procurement Planner phải kiểm tra:

- Supplier Stock có đủ Shortage.
- Lead Time đáp ứng Deadline.
- Total Cost không vượt Budget.
- Supplier Offer còn Fresh.

Core chỉ chọn một Supplier đáp ứng toàn bộ Shortage.

## 9. Ownership

| Thành phần | Owner |
|---|---|
| Natural Language Processing | TV2 |
| Intent Extraction | TV2 |
| Product Resolution từ Natural Language | TV2 |
| Structured Request Generation | TV2 |
| Schema Validation | TV2 |
| Product / Inventory Lookup | TV4 |
| Availability | TV4 |
| Reservation | TV4 |
| Request Envelope và API | TV3 |
| Client Input / Clarification Display | TV1 |

TV2 chịu trách nhiệm tạo Structured Request hợp lệ.

TV4 chịu trách nhiệm kiểm tra dữ liệu Product và Inventory thực tế.

TV2 không tự hallucinate SKU, price hoặc stock.

## 10. Pending Owner Confirmation

1. Quy tắc timezone khi người dùng cung cấp thời gian không có UTC offset.
2. Schema và danh sách key hợp lệ trong `constraints`.
3. Quy tắc xử lý `null` so với omitted cho từng optional field.
4. Kiểu dữ liệu và giới hạn độ chính xác của `budget`.
5. Cách biểu diễn clarification response trong API Contract.

Các điểm Pending không được tự ý mở rộng schema hoặc làm thay đổi business semantics.