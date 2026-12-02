
# QUY ĐỊNH ĐÓNG GÓP VÀ PHÁT TRIỂN CODE

Tài liệu này quy định các nguyên tắc chung mà tất cả
thành viên phải tuân thủ khi phát triển dự án.

## 1. Nguyên tắc chung

- Mỗi thành viên chịu trách nhiệm về module được phân công.
- Thành viên tự thiết kế, lập trình và kiểm thử module của mình.
- Các Shared Contract phải được thống nhất trước khi triển khai.
- Không tự ý sửa Business Logic của thành viên khác.
- Không phát triển chức năng vượt quá phạm vi Core đã chốt.

## 2. Phân chia quyền sở hữu module

| Module | Người phụ trách |
|---|---|
| src/client | Minh Nghĩa |
| src/ai | Dương |
| src/procurement | Dương |
| src/knowledge | Dương |
| src/api | Minh Hằng |
| src/distributed | Minh Hằng |
| src/inventory | Đanh |
| src/reservation | Đanh |
| src/common | Cả nhóm |

Thành viên phụ trách module có trách nhiệm Review
các thay đổi ảnh hưởng đến module đó.

## 3. Quy tắc đặt tên

- File Python: snake_case.
- Function: snake_case.
- Variable: snake_case.
- Class: PascalCase.
- Constant: UPPER_SNAKE_CASE.
- Branch: feature/, fix/, test/, docs/, refactor/.

Ví dụ:

- inventory_service.py
- check_availability()
- product_id
- InventoryService
- DEFAULT_TIMEOUT

## 4. Quy chuẩn viết code

- Tuân thủ PEP 8.
- Đặt tên biến và function có ý nghĩa.
- Sử dụng Type Hints cho function.
- Viết Docstring cho Class và Function quan trọng.
- Hạn chế code trùng lặp.
- Tách biệt Business Logic khỏi API Handler.
- Không Hardcode Credential hoặc URL.
- Mỗi Function nên đảm nhiệm một trách nhiệm rõ ràng.

## 5. Quy trình Git

Không được commit trực tiếp vào main.

Trước khi bắt đầu công việc:

```bash
git checkout main
git pull origin main
git checkout -b feature/task-name
```

Sau khi hoàn thành:

```bash
git add .
git commit -m "feat(module): describe changes"
git push -u origin feature/task-name
```

Sau đó tạo Pull Request trên GitHub.

## 6. Quy tắc Commit Message

Sử dụng Conventional Commits.

Cấu trúc:

type(scope): description

Các loại Commit:

- feat: Thêm chức năng mới.
- fix: Sửa lỗi.
- docs: Cập nhật tài liệu.
- test: Bổ sung kiểm thử.
- refactor: Tái cấu trúc code.
- chore: Cập nhật cấu hình.
- perf: Tối ưu hiệu năng.

Ví dụ:

feat(inventory): add availability checking

fix(reservation): handle expiration

test(procurement): add planner tests

docs(api): update API contract

## 7. Quy tắc Pull Request

- Mọi thay đổi vào main phải thông qua Pull Request.
- Người tạo PR không tự Review PR của mình.
- Cần ít nhất một thành viên khác Review.
- Module Owner phải Review thay đổi ảnh hưởng đến module mình.
- CI phải chạy thành công trước khi Merge.
- Các Review Conversation phải được giải quyết.
- PR phải mô tả rõ nội dung thay đổi.

## 8. Quy tắc Shared Contract

Các nội dung sau phải được cả nhóm thống nhất:

- Business Flow.
- Reservation State Machine.
- Structured Request Schema.
- API Contract.
- Agent Card.
- Message Envelope.
- Supplier Offer Schema.
- Procurement Plan Schema.
- KnowledgeItem Schema.
- Idempotency Semantics.
- Transaction Boundary.

Không tự ý thay đổi:

- Field Name.
- Endpoint.
- State.
- Error Code.
- Schema.
- Business Semantics.

Nếu thay đổi ảnh hưởng nhiều module,
các Owner liên quan phải thống nhất trước khi Merge.

## 9. Quy tắc Distributed Systems

- Phải xác định Network Timeout.
- Không Retry vô hạn.
- Giữ nguyên Idempotency Key khi Retry cùng một nghiệp vụ.
- Phải xử lý Duplicate Message.
- Phải xử lý trường hợp Agent không khả dụng.
- Truyền Trace ID và Message ID xuyên suốt Workflow.
- Ghi nhận Error và Latency phù hợp.
- Bảo vệ dữ liệu khi xảy ra Concurrent Updates.

## 10. Quy tắc kiểm thử

- Viết Test cho chức năng đã triển khai.
- Unit Test cần độc lập khi có thể.
- Bổ sung Integration Test tại ranh giới các module.
- Kiểm thử cả trường hợp thành công và thất bại.
- Không Merge code khi Test thất bại.

## 11. Quy tắc bảo mật

Nghiêm cấm Commit các thông tin:

- API Key.
- JWT Token.
- Client Secret.
- Registry Ownership Credential.
- Registry Join Token.
- Private Key.
- Database Password.

Không ghi Credential hoặc Authorization Header vào Log.

## 12. Kiểm soát phạm vi

Chỉ triển khai các chức năng thuộc phạm vi Core
đã được nhóm thống nhất.

Mọi đề xuất thay đổi phạm vi phải được thảo luận
và thông qua bởi cả nhóm.
