
# Structured Request Contract

## 1. Mục đích

`Structured Request` là cấu trúc JSON chuẩn hóa đầu vào nghiệp vụ, được tạo bởi module AI/NLU từ yêu cầu ngôn ngữ tự nhiên của người dùng.

Contract này thống nhất dữ liệu trao đổi giữa các module AI/NLU, Inventory, Reservation và Procurement.

TV2 chịu trách nhiệm trích xuất và tạo `Structured Request`. Các module khác sử dụng dữ liệu theo đúng cấu trúc đã thống nhất, không tự diễn giải lại yêu cầu ngôn ngữ tự nhiên ban đầu.

## 2. Schema

Ví dụ một `Structured Request` hợp lệ:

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

## 3. Định nghĩa các trường

| Trường | Kiểu dữ liệu | Bắt buộc | Quy tắc |
|---|---|---|---|
| `product` | String | Có | SKU hoặc product reference đã được xác định |
| `quantity` | Integer | Có | Phải lớn hơn 0 |
| `deadline` | ISO-8601 datetime hoặc null | Không | Có thể bỏ qua khi chỉ search/check; cần được cung cấp nếu Procurement phải đáp ứng deadline |
| `budget` | Number hoặc null | Không | Phải lớn hơn hoặc bằng 0 |
| `currency` | String | Không | Mặc định là `VND`; hiện chỉ hỗ trợ `VND` |
| `allow_substitute` | Boolean | Không | Mặc định là `false` |
| `require_reservation` | Boolean | Không | Mặc định là `false` |
| `constraints` | JSON Object | Không | Hiện tại chỉ chấp nhận object rỗng `{}` |

## 4. Quy tắc validation

### 4.1. `product`

- Bắt buộc.
- Giá trị phải là SKU hoặc product reference đã được resolve.
- Không được tự suy đoán SKU khi mô tả sản phẩm chưa đủ rõ.
- Nếu không xác định được sản phẩm, AI/NLU phải yêu cầu người dùng làm rõ hoặc thông báo thiếu thông tin.

Ví dụ:

```text
Người dùng: "Tôi cần tài liệu Vật lý."
```

Nếu chưa thể phân biệt giữa `PHY-LAB-01`, `PHY-LAB-02` và `PHY-LAB-03`, hệ thống phải yêu cầu làm rõ, không tự chọn một SKU.

### 4.2. `quantity`

- Bắt buộc.
- Phải là số nguyên lớn hơn 0.
- Không chấp nhận số âm, số 0, số thập phân hoặc giá trị không phải số.

### 4.3. `deadline`

- Là trường tùy chọn đối với thao tác tìm kiếm sản phẩm và kiểm tra tồn kho.
- Cần có khi yêu cầu Procurement phải đáp ứng một thời hạn cụ thể.
- Sử dụng định dạng ISO-8601.
- Giá trị datetime phải có thông tin timezone để tránh hiểu sai thời điểm giữa các Agent.

Ví dụ:

```text
2026-12-05T17:00:00+07:00
```

### 4.4. `budget`

- Là trường tùy chọn.
- Nếu được cung cấp, giá trị phải là số lớn hơn hoặc bằng 0.
- Nếu bỏ qua hoặc có giá trị `null`, hệ thống hiểu là không đặt giới hạn ngân sách.
- Nếu giá trị bằng `0`, không có phương án Procurement có chi phí dương nào đáp ứng được ngân sách. Trường hợp này được xử lý theo kết quả nghiệp vụ `NO_FEASIBLE_PROCUREMENT`, không phải lỗi validation `INVALID_REQUEST`.
- Giá trị âm hoặc sai kiểu dữ liệu phải trả về `INVALID_REQUEST`.

### 4.5. `currency`

- Đơn vị tiền tệ mặc định là `VND`.
- Core hiện chỉ hỗ trợ `VND`.
- Nếu cung cấp đơn vị tiền tệ khác `VND`, request phải bị từ chối với `INVALID_REQUEST`.
- Contract hiện không định nghĩa chức năng quy đổi tiền tệ.

### 4.6. `allow_substitute`

- Kiểu dữ liệu: Boolean.
- Giá trị mặc định: `false`.
- `true`: cho phép hệ thống đề xuất sản phẩm thay thế nếu sản phẩm ban đầu không đáp ứng đủ nhu cầu.
- `false`: không thực hiện bước đề xuất sản phẩm thay thế.

Việc cho phép đề xuất sản phẩm thay thế không đồng nghĩa với việc tự động thay đổi sản phẩm hoặc tạo Reservation cho sản phẩm thay thế.

### 4.7. `require_reservation`

- Kiểu dữ liệu: Boolean.
- Giá trị mặc định: `false`.
- `true`: yêu cầu tạo Reservation nếu lượng hàng khả dụng đáp ứng đủ `quantity`.
- `false`: chỉ kiểm tra và trả kết quả mà không yêu cầu tạo Reservation.

Core không hỗ trợ Partial Reservation. Nếu lượng hàng khả dụng không đủ, hệ thống không được tự động giữ một phần số lượng.

Việc Procurement hoặc đề xuất sản phẩm thay thế hoàn tất không đồng nghĩa với việc tự động tạo Reservation. Muốn giữ hàng sau đó, người dùng phải gửi yêu cầu Reservation riêng và hệ thống phải kiểm tra lại Availability.

### 4.8. `constraints`

- Kiểu dữ liệu: JSON Object.
- Giá trị hiện tại được chấp nhận: `{}`.
- Chưa có danh sách key constraint nào được nhóm chuẩn hóa.
- Không tự thêm hoặc diễn giải các key chưa được thống nhất.
- Nếu object chứa key chưa được hỗ trợ, request phải bị từ chối với `INVALID_REQUEST`.

## 5. Xử lý dữ liệu thiếu hoặc không hợp lệ

AI/NLU không được tự tạo hoặc suy đoán các thông tin nghiệp vụ chưa có căn cứ, bao gồm:

- Product SKU.
- Quantity.
- Deadline.
- Budget.
- Constraints.

Quy tắc xử lý:

| Trường hợp | Cách xử lý |
|---|---|
| Thiếu `product` | Yêu cầu bổ sung thông tin |
| Thiếu `quantity` | Yêu cầu bổ sung thông tin |
| Product không đủ rõ để xác định SKU | Yêu cầu người dùng làm rõ |
| `quantity` không phải số nguyên dương | `INVALID_REQUEST` |
| `budget` âm hoặc sai kiểu | `INVALID_REQUEST` |
| `currency` không phải `VND` | `INVALID_REQUEST` |
| `constraints` chứa key chưa hỗ trợ | `INVALID_REQUEST` |
| Thiếu `deadline` trong thao tác không cần deadline | Chấp nhận |
| Budget bằng 0 nhưng Procurement cần chi phí dương | `NO_FEASIBLE_PROCUREMENT` |

Request không hợp lệ không được chuyển tiếp như một yêu cầu nghiệp vụ hợp lệ đến Inventory hoặc Reservation.

## 6. Phân định trách nhiệm giữa các thành viên

| Thành viên | Trách nhiệm liên quan |
|---|---|
| TV2 – AI/NLU | Trích xuất thông tin, resolve product reference, validation và tạo Structured Request |
| TV2 – Procurement | Sử dụng deadline, budget, currency, allow_substitute và constraints trong phạm vi nghiệp vụ |
| TV4 – Inventory/Reservation | Tiếp nhận product, quantity và áp dụng quy tắc Inventory/Reservation |
| TV3 – Agent Core/API | Truyền request giữa các module và Agent, bảo toàn ý nghĩa dữ liệu |
| TV1 – Client | Gửi yêu cầu người dùng và hiển thị kết quả hoặc yêu cầu làm rõ |

Tài liệu này chỉ quy định interface. Mỗi thành viên tự triển khai và kiểm thử module thuộc phạm vi phụ trách.

## 7. Ranh giới của Contract

- `Structured Request` định nghĩa dữ liệu đầu vào nghiệp vụ đã chuẩn hóa.
- `Message Envelope` định nghĩa cấu trúc message dùng để truyền request giữa các Agent.
- `API Contract` định nghĩa cách truyền Message Envelope qua HTTP.
- `Structured Request` không định nghĩa database schema hoặc cơ chế persistence.
- `Structured Request` không cho phép tự động tạo Partial Reservation.
- `allow_substitute = true` chỉ cho phép đề xuất sản phẩm thay thế, không tự động xác nhận thay đổi sản phẩm.

## 8. Các điểm cần xác nhận trước khi triển khai

Các nội dung sau cần được Owner liên quan xác nhận:

- Cách xử lý thống nhất giữa trường bị bỏ qua và trường có giá trị `null` đối với các field tùy chọn, ngoại trừ quy tắc `budget` đã nêu tại mục 4.4.
- Nếu nhóm mở rộng `constraints`, TV2 và các Owner liên quan phải thống nhất danh sách key, kiểu dữ liệu và ý nghĩa nghiệp vụ trước khi triển khai.
- Cách xử lý deadline không có timezone cần được TV2 xác nhận; không tự suy đoán timezone.

Không tự bổ sung quy tắc ngoài những nội dung đã được nhóm thống nhất.
