# BUSINESS FLOW CONTRACT

## 1. Mục đích

Quy định luồng nghiệp vụ chung của Inventory & Procurement Planning Agent, làm cơ sở để TV1, TV2, TV3 và TV4 triển khai các module độc lập.

## 2. Luồng xử lý tổng thể

User Request  
→ Client  
→ Inventory Agent API  
→ AI/NLU  
→ Structured Request  
→ Inventory Check  
→ Substitution / Procurement nếu cần  
→ Final Response  
→ Client hiển thị kết quả.

## 3. Quy tắc xử lý nghiệp vụ

### 3.1. Product Search

- Tìm sản phẩm theo SKU hoặc thông tin sản phẩm đã được resolve.
- Không tự suy đoán SKU khi yêu cầu không đủ rõ.
- Nếu có nhiều sản phẩm phù hợp, yêu cầu người dùng làm rõ.

### 3.2. Check Availability

Chỉ đọc các thông tin:

- `on_hand`
- `reserved`
- `available`

Check Availability không tạo side effect và không tự tạo Reservation.

### 3.3. Khi đủ hàng

- Nếu `require_reservation = false`: trả kết quả Availability.
- Nếu `require_reservation = true`: thực hiện Create Reservation.

### 3.4. Khi thiếu hàng

- Thiếu hàng không mặc định là lỗi hệ thống.
- Tính `shortage = requested_quantity - available`.
- Không hỗ trợ Partial Reservation.
- Không tự động Reservation một phần số lượng đang có.

Ví dụ: yêu cầu 30, khả dụng 18:
- `available = 18`
- `shortage = 12`
- Không tạo Reservation cho 18 sản phẩm.

### 3.5. Product Substitution

- Chỉ thực hiện khi `allow_substitute = true`.
- TV2 chịu trách nhiệm tìm sản phẩm thay thế phù hợp.
- Hệ thống chỉ đề xuất sản phẩm thay thế, không tự động Reservation.
- Người dùng phải xác nhận sản phẩm thay thế và gửi yêu cầu Reservation riêng.
- TV4 phải kiểm tra lại Availability trước khi tạo Reservation.

### 3.6. Procurement Planning

- Khi vẫn thiếu hàng sau bước Substitution, hệ thống có thể chuyển sang Supplier Agent và Procurement Planner nếu phù hợp.
- Procurement Planner chỉ lập kế hoạch thu mua.
- Procurement Plan không đồng nghĩa với hàng đã được nhập kho hoặc sẵn sàng Reservation.
- Procurement không tự động tạo Reservation.
- Nếu người dùng muốn Reservation sau đó, phải gửi yêu cầu riêng.
- Inventory Agent phải kiểm tra lại Availability trước khi tạo Reservation.

### 3.7. Procurement không khả thi

Khi không tìm được phương án thu mua đáp ứng các điều kiện của request:

- `status = ERROR`
- `error_code = NO_FEASIBLE_PROCUREMENT`
- Giữ lại thông tin `available` và `shortage`.
- Trả lý do không khả thi trong kết quả.

## 4. Reservation

Reservation chỉ được tạo khi:

- Người dùng yêu cầu Reservation.
- Availability được kiểm tra lại.
- Có đủ toàn bộ số lượng cần giữ.

Reservation State Machine:

`HELD → FULFILLED`

`HELD → CANCELLED`

`HELD → EXPIRED`

Không hỗ trợ Partial Reservation.

## 5. Nguyên tắc tích hợp

- Client giao tiếp với Inventory Agent qua HTTP/JSON.
- Các Agent giao tiếp qua network, không gọi trực tiếp function của Agent khác.
- Inventory Database thuộc quyền quản lý của Inventory Agent.
- External Agent không được truy cập trực tiếp Inventory Database.
- Các module phải tuân thủ API Contract, Message Envelope và schema chung.

## 6. Quyền sở hữu module

| Module | Owner |
|---|---|
| Frontend, Client & Test Support | TV1 |
| AI, Procurement, Dataset & Knowledge | TV2 |
| Agent Core & Distributed Integration | TV3 |
| Inventory, Reservation & Concurrency | TV4 |

## 7. Quy tắc thay đổi

Không tự ý thay đổi:

- Business semantics
- Field name
- Endpoint
- Error code
- Schema
- Reservation State Machine

Thay đổi ảnh hưởng nhiều module phải được các Owner liên quan thống nhất trước khi merge.
