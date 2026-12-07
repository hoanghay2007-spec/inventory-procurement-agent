# BUSINESS FLOW CONTRACT

## 1. Mục đích

Quy định luồng nghiệp vụ và cơ chế tiếp nhận request chung của Inventory & Procurement Planning Agent, làm cơ sở để TV1, TV2, TV3 và TV4 triển khai các module độc lập.

Hệ thống hỗ trợ hai cơ chế tiếp nhận request:

- Direct HTTP: Client gọi trực tiếp Inventory Agent.
- Broker Pull: Base Agent hoặc External Agent gửi message qua Message Broker để Inventory Agent tiếp nhận và xử lý bất đồng bộ.

Hai cơ chế sử dụng chung business processing flow, không triển khai hai bộ business logic riêng biệt.

## 2. Luồng tiếp nhận request

### 2.1. Direct HTTP

Client giao tiếp trực tiếp với Inventory Agent qua HTTP:

User Request
→ Client
→ POST /agent
→ Inventory Agent API
→ Shared Request Dispatcher
→ Business Processing Flow
→ HTTP Response
→ Client.

Core endpoints:

- `POST /agent`: tiếp nhận request nghiệp vụ.
- `GET /health`: kiểm tra trạng thái Inventory Agent.

### 2.2. Broker Pull

Base Agent hoặc External Agent có thể gửi nhiệm vụ cho Inventory Agent thông qua Message Broker.

Luồng xử lý:

1. Agent gửi request tới Broker bằng `POST /send`.
2. Inventory Agent sử dụng `GET /receive` để polling và lấy message gửi tới Agent ID của mình.
3. TV3 Broker Worker tiếp nhận và kiểm tra message.
4. Broker Worker chuyển request vào Shared Request Dispatcher.
5. Inventory Agent xử lý request theo cùng Business Processing Flow với Direct HTTP.
6. Inventory Agent gửi response về Agent gửi ban đầu thông qua Broker.
7. Sau khi xử lý và hoàn thành bước gửi response theo chính sách đã thống nhất, Broker Worker ACK message gốc.

Luồng tổng quát:

Base Agent / External Agent
→ Broker POST /send
→ Message Broker
→ Inventory Agent GET /receive
→ TV3 Broker Worker
→ Shared Request Dispatcher
→ Business Processing Flow
→ Broker POST /send (Response)
→ Base Agent / External Agent
→ ACK message gốc.

### 2.3. Nguyên tắc xử lý chung

- Direct HTTP và Broker Pull phải sử dụng chung business processing flow.
- Broker Worker thuộc trách nhiệm TV3.
- Broker chỉ đảm nhiệm asynchronous message transport, không thực hiện business logic tồn kho hoặc procurement.
- Registry đảm nhiệm Agent registration và discovery, không chuyển tiếp request nghiệp vụ.
- Broker `202 Accepted` chỉ xác nhận Broker đã tiếp nhận message, không có nghĩa Agent đích đã xử lý thành công.
- Broker có thể giao lại message khi chưa nhận được ACK. Consumer phải xử lý duplicate delivery an toàn.
- Không ACK một message trước khi hoàn thành việc xử lý theo chính sách ACK đã thống nhất.
- Khi gửi response qua Broker, phải giữ liên kết với request gốc thông qua `reply_to`, `conversation_id` và `trace_id`.
- Retry cùng một business operation phải tuân thủ Idempotency Contract.

## 3. Luồng xử lý nghiệp vụ tổng thể

Sau khi request được tiếp nhận qua Direct HTTP hoặc Broker Pull:

Request
→ Shared Request Dispatcher
→ AI/NLU
→ Structured Request
→ Inventory Check
→ Substitution / Procurement nếu cần
→ Reservation nếu đủ điều kiện và được yêu cầu
→ Final Response.

Đầu ra được trả về qua đúng cơ chế tiếp nhận ban đầu:

- Direct HTTP: trả HTTP response cho Client.
- Broker Pull: gửi response message qua Broker cho Agent gửi request.

## 4. Quy tắc xử lý nghiệp vụ

### 4.1. Product Search

- Tìm sản phẩm theo SKU hoặc thông tin sản phẩm đã được resolve.
- Không tự suy đoán SKU khi yêu cầu không đủ rõ.
- Nếu có nhiều sản phẩm phù hợp, yêu cầu người dùng làm rõ.
- `PHY-LAB-01`, `PHY-LAB-02` và `PHY-LAB-03` là ba SKU độc lập, không substitute cho nhau.

### 4.2. Check Availability

Chỉ đọc các thông tin:

- `on_hand`
- `reserved`
- `available`

Check Availability không tạo side effect và không tự tạo Reservation.

### 4.3. Khi đủ hàng

- Nếu `require_reservation = false`: trả kết quả Availability.
- Nếu `require_reservation = true`: thực hiện Create Reservation.

### 4.4. Khi thiếu hàng

- Thiếu hàng không mặc định là lỗi hệ thống.
- Tính `shortage = requested_quantity - available`.
- Không hỗ trợ Partial Reservation.
- Không tự động Reservation một phần số lượng đang có.

Ví dụ: yêu cầu 30, khả dụng 18:

- `available = 18`
- `shortage = 12`
- Không tạo Reservation cho 18 sản phẩm.

### 4.5. Product Substitution

- Chỉ thực hiện khi `allow_substitute = true`.
- TV2 chịu trách nhiệm tìm sản phẩm thay thế phù hợp theo Substitution Rules.
- Các sản phẩm không được phép substitute theo business rules không được đề xuất thay thế.
- Hệ thống chỉ đề xuất sản phẩm thay thế, không tự động Reservation.
- Người dùng phải xác nhận sản phẩm thay thế và gửi yêu cầu Reservation riêng.
- TV4 phải kiểm tra lại Availability trước khi tạo Reservation.

Ví dụ minh họa:

```json
{
  "substitution": {
    "original_product_id": "PEN-BLUE-01",
    "suggested_products": [
      {
        "product_id": "PEN-BLUE-02",
        "product_name": "Bút bi xanh loại B",
        "available_quantity": 40,
        "reason": "Same category and required attributes"
      }
    ],
    "user_confirmation_required": true
  }
}
```

Lưu ý: Các SKU trong ví dụ phải tồn tại trong Product Dataset và được TV2 xác nhận là phù hợp với Substitution Rules.

### 4.6. Procurement Planning

- Khi vẫn thiếu hàng sau bước Substitution, hệ thống có thể chuyển sang Supplier Agent và Procurement Planner nếu phù hợp.
- Procurement Planner chỉ lập kế hoạch thu mua.
- Procurement Plan không đồng nghĩa với hàng đã được nhập kho hoặc sẵn sàng Reservation.
- Procurement không tự động tạo Reservation.
- Nếu người dùng muốn Reservation sau đó, phải gửi yêu cầu riêng.
- Inventory Agent phải kiểm tra lại Availability trước khi tạo Reservation.

### 4.7. Procurement không khả thi

Khi không tìm được phương án thu mua đáp ứng các điều kiện của request:

- `status = ERROR`
- `error_code = NO_FEASIBLE_PROCUREMENT`
- Giữ lại thông tin `available` và `shortage`.
- Trả lý do không khả thi trong kết quả.

## 5. Reservation

Reservation chỉ được tạo khi:

- Người dùng yêu cầu Reservation.
- Availability được kiểm tra lại.
- Có đủ toàn bộ số lượng cần giữ.

Reservation State Machine:

`HELD → FULFILLED`

`HELD → CANCELLED`

`HELD → EXPIRED`

Không hỗ trợ Partial Reservation.

Ví dụ Reservation:

```json
{
  "reservation": {
    "reservation_id": "res-001",
    "product": {
      "product_id": "PEN-BLUE-01",
      "product_name": "Bút bi xanh loại A"
    },
    "quantity": 30,
    "status": "HELD",
    "timestamps": {
      "created_at": "2026-12-02T09:00:00Z",
      "expires_at": "2026-12-02T09:15:00Z",
      "updated_at": "2026-12-02T09:00:00Z",
      "status_changed_at": "2026-12-02T09:00:00Z"
    },
    "inventory_snapshot": {
      "on_hand": 50,
      "reserved": 30,
      "available": 20
    }
  }
}
```

Lưu ý: `product_id` và `product_name` trong ví dụ phải khớp với cùng một bản ghi trong Product Dataset.

## 6. Nguyên tắc tích hợp

### 6.1. HTTP Communication

- Client giao tiếp trực tiếp với Inventory Agent qua HTTP/JSON.
- Core business endpoint là `POST /agent`.
- Health endpoint là `GET /health`.
- Các capability nghiệp vụ được tiếp nhận thông qua `POST /agent`.

### 6.2. Broker Communication

- Base Agent và External Agent có thể gửi request bất đồng bộ thông qua Message Broker.
- Inventory Agent sử dụng Broker Pull để nhận message.
- TV3 phụ trách Broker Worker, token integration, send, receive, ACK và message dispatch.
- Request nhận qua Broker phải tuân thủ Message Envelope và các contract chung.
- Response được gửi qua Broker và liên kết với request gốc bằng `reply_to`.
- Broker delivery có thể trùng lặp; việc xử lý side effect phải tuân thủ Idempotency Contract.

### 6.3. Registry và Agent Discovery

- Registry dùng cho Agent registration, heartbeat và discovery.
- Registry không thay thế Message Broker.
- Registry không chuyển tiếp request nghiệp vụ.
- Agent Card phải khai báo business endpoint phù hợp với cơ chế kết nối đã triển khai.
- Business endpoint phải truy cập được từ máy Client/Agent khác khi sử dụng Direct HTTP liên máy.
- Health URL được cấu hình riêng cho Registry Lifecycle Companion theo hướng dẫn Registry.

### 6.4. Database Ownership

- Các Agent giao tiếp qua network, không gọi trực tiếp function của Agent khác.
- Inventory Database thuộc quyền quản lý của Inventory Agent.
- External Agent không được truy cập trực tiếp Inventory Database.
- Các module phải tuân thủ API Contract, Message Envelope và schema chung.

## 7. Quyền sở hữu module

| Module | Owner |
|---|---|
| Frontend, Client & Test Support | TV1 |
| AI, Procurement, Dataset & Knowledge | TV2 |
| Agent Core & Distributed Integration | TV3 |
| Inventory, Reservation & Concurrency | TV4 |

TV3 chịu trách nhiệm tích hợp Direct HTTP API, Registry, Broker và Agent-to-Agent Communication.

TV3 không thay thế business logic của TV2 hoặc transaction/concurrency implementation của TV4.

## 8. Quy tắc thay đổi

Không tự ý thay đổi:

- Business semantics
- Field name
- Endpoint
- Error code
- Schema
- Reservation State Machine
- Message Envelope semantics
- Cơ chế Idempotency

Thay đổi ảnh hưởng nhiều module phải được các Owner liên quan thống nhất trước khi merge.