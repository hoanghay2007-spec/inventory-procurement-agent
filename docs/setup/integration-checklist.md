# Integration Checklist

## 1. Purpose

Checklist xác nhận các module có thể tích hợp đúng contract và vận hành trong Distributed Agent Network.

Chỉ đánh dấu hoàn thành khi có test evidence hoặc log phù hợp.

## 2. Repository and Environment

- [ ] Repository clone thành công.
- [ ] Python 3.11+ hoạt động.
- [ ] Virtual environment được tạo.
- [ ] Dependencies cài đặt thành công.
- [ ] `.env` được cấu hình.
- [ ] `.env` không được commit.
- [ ] Credential được lưu ngoài Git.

## 3. Technology Stack

- [ ] FastAPI service khởi động được.
- [ ] Uvicorn chạy thành công.
- [ ] Pydantic v2 validation hoạt động.
- [ ] httpx client hoạt động.
- [ ] Ollama runtime hoạt động.
- [ ] Model Ollama đã được thống nhất.
- [ ] Structured Output được validate.
- [ ] Rule-based Fallback đã được kiểm thử.
- [ ] DBMS được TV4 xác nhận.

## 4. Inventory Agent API

- [ ] `POST /agent` hoạt động.
- [ ] `GET /health` trả HTTP 2xx.
- [ ] `/docs` truy cập được.
- [ ] Request sử dụng Message Envelope đúng contract.
- [ ] Response đúng schema.
- [ ] Invalid Request được xử lý.
- [ ] Trace ID được duy trì xuyên request.
- [ ] Business endpoint reachable từ máy khác.

## 5. Shared Contracts

- [ ] Structured Request được TV2 xác nhận.
- [ ] API Contract được TV1/TV3 xác nhận.
- [ ] Agent Card được xác nhận.
- [ ] Message Envelope được xác nhận.
- [ ] Supplier Offer được TV2/TV3 xác nhận.
- [ ] Procurement Plan được xác nhận.
- [ ] Reservation State Machine được TV4 xác nhận.
- [ ] Idempotency semantics được TV3/TV4 xác nhận.
- [ ] KnowledgeItem schema được xác nhận.
- [ ] Error Model được xác nhận.

## 6. Registry Integration

- [ ] Agent ID hợp lệ.
- [ ] Agent Card đúng capability.
- [ ] Health URL trả HTTP 2xx.
- [ ] Business endpoint reachable từ máy Client.
- [ ] Registry Companion chạy thành công.
- [ ] Registration status ONLINE.
- [ ] Heartbeat được cập nhật.
- [ ] Discovery theo capability hoạt động.
- [ ] Agent restart được kiểm thử.
- [ ] Không chạy hai Companion cho cùng Agent ID.

## 7. Broker Integration

- [ ] Broker URL được cấu hình.
- [ ] HTTPS được sử dụng theo yêu cầu hạ tầng.
- [ ] Identity Token được cấp thành công.
- [ ] Scope `broker:send` hoạt động.
- [ ] Scope `broker:receive` hoạt động.
- [ ] Scope `broker:ack` hoạt động.
- [ ] `POST /send` trả `202 Accepted`.
- [ ] `GET /receive` nhận được message.
- [ ] ACK được thực hiện đúng message.
- [ ] Duplicate delivery được kiểm thử.
- [ ] Sai danh tính bị từ chối.
- [ ] Không log Token hoặc credential.

## 8. Business Integration

- [ ] Search Product hoạt động.
- [ ] Check Availability hoạt động.
- [ ] Create Reservation hoạt động.
- [ ] Fulfill Reservation hoạt động.
- [ ] Cancel Reservation hoạt động.
- [ ] Reservation Expiration hoạt động.
- [ ] Product Substitution hoạt động.
- [ ] Procurement Planning hoạt động.
- [ ] Persistent Knowledge hoạt động.
- [ ] Thiếu hàng không mặc định là system error.
- [ ] Không thực hiện Partial Reservation.
- [ ] Procurement không tự động thực hiện giao dịch mua hàng.

## 9. Distributed Reliability

- [ ] HTTP timeout được kiểm thử.
- [ ] Agent unavailable được xử lý.
- [ ] Retry có giới hạn.
- [ ] Không retry business validation error.
- [ ] Retry cùng operation giữ nguyên Idempotency-Key.
- [ ] Retry message tạo `message_id` mới.
- [ ] Duplicate request không gây side effect lặp.
- [ ] Same key / same payload replay đúng.
- [ ] Same key / different payload trả conflict.
- [ ] Concurrent same key được kiểm thử.
- [ ] Transaction rollback được kiểm thử.
- [ ] Inventory invariant được kiểm tra.

## 10. Observability

- [ ] `trace_id` có trong log.
- [ ] `message_id` có trong log.
- [ ] Operation được ghi nhận.
- [ ] Latency được ghi nhận.
- [ ] Retry count được ghi nhận.
- [ ] Error được ghi nhận.
- [ ] Agent path được ghi nhận.
- [ ] Không log JWT hoặc secret.
- [ ] Có thể reconstruct workflow qua các Agent.

## 11. End-to-End and Cross-Team Integration

- [ ] TV1 Client gọi Inventory Agent.
- [ ] TV2 AI/NLU trả Structured Request.
- [ ] TV4 Inventory kiểm tra dữ liệu.
- [ ] TV2 Procurement xử lý shortage.
- [ ] TV3 gọi External Agent qua network.
- [ ] External Agent thật được tích hợp.
- [ ] Response cuối đúng contract.
- [ ] Có test evidence.
- [ ] Có logs và traces.
- [ ] Có screenshots phục vụ demo.

## 12. Completion Evidence

Mỗi module cần có:

- Test result.
- Log hoặc trace.
- Request/response sample.
- Kết quả chạy độc lập.
- Kết quả tích hợp.
- Báo cáo tương ứng.

Những phần chưa triển khai phải ghi rõ:

- `Mock`
- `Not Implemented`
- `Pending Integration`

Không đánh dấu hoàn thành chỉ dựa trên việc code đã tồn tại.