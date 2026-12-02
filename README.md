
# Inventory & Procurement Planning Agent

**Đồ án Hệ thống phân tán – MI4034**

## 1. Giới thiệu dự án

Xây dựng hệ thống Inventory & Procurement Planning Agent
hoạt động trong môi trường Distributed Agent Network.

Hệ thống hỗ trợ quản lý tồn kho, đặt giữ hàng,
lập kế hoạch thu mua và giao tiếp với các Agent bên ngoài.

## 2. Các chức năng cốt lõi

- Tìm kiếm sản phẩm (Product Search).
- Kiểm tra khả năng đáp ứng tồn kho (Check Availability).
- Tạo đặt giữ hàng (Create Reservation).
- Xác nhận đặt giữ hàng (Fulfill Reservation).
- Hủy đặt giữ hàng (Cancel Reservation).
- Tự động hết hạn đặt giữ hàng (Reservation Expiration).
- Thay thế sản phẩm (Product Substitution).
- Lập kế hoạch thu mua (Procurement Planning).
- Knowledge lưu trữ lâu dài (Persistent Knowledge).
- Khám phá Agent (Agent Discovery).
- Giao tiếp giữa các Agent (Agent-to-Agent Communication).
- Timeout / Retry / Idempotency.
- Logging / Distributed Tracing.
- Kiểm soát đồng thời (Concurrency Control).

## 3. Phân công thành viên

| Thành viên | Phụ trách |
|---|---|
| TV1 | Frontend, Client, Test Support |
| TV2 | AI, Procurement, Dataset, Knowledge |
| TV3 | Agent Core, Distributed Integration |
| TV4 | Inventory, Reservation, Concurrency |

## 4. Cấu trúc dự án

```text
src/
  api/
  ai/
  procurement/
  inventory/
  reservation/
  distributed/
  knowledge/
  common/
  client/

docs/
data/
tests/
scripts/
config/
```

## 5. Kiến trúc hệ thống

- Giao tiếp cốt lõi: HTTP + JSON.
- Inventory Agent quản lý Inventory Database.
- Các Agent bên ngoài giao tiếp qua Network.
- Registry hỗ trợ Agent Registration và Discovery.
- Broker hỗ trợ giao tiếp bất đồng bộ.

Chi tiết xem tại `docs/architecture/`.

## 6. Công nghệ sử dụng

Các lựa chọn về Programming Language, Backend Framework,
DBMS, LLM Provider và Frontend Technology
sẽ được cập nhật sau khi nhóm thống nhất.

## 7. Cài đặt

Hướng dẫn cài đặt và cấu hình môi trường
sẽ được cập nhật sau khi chốt Technology Stack.

## 8. Quy trình phát triển

1. Cập nhật nhánh main mới nhất.
2. Tạo Feature Branch riêng.
3. Phát triển module được phân công.
4. Chạy kiểm thử.
5. Commit theo Conventional Commits.
6. Push branch lên GitHub.
7. Tạo Pull Request.
8. Chờ Review và Merge.

## 9. Quy định chung

- Không commit trực tiếp vào main.
- Không tự ý sửa Business Logic của thành viên khác.
- Không tự ý thay đổi Shared Contract.
- Viết Test cho chức năng đã triển khai.
- Không đưa Credential hoặc API Key lên GitHub.

## 10. Tài liệu dự án

- `docs/architecture/`: Tài liệu kiến trúc.
- `docs/contracts/`: API và Data Contract.
- `docs/integration/`: Tài liệu tích hợp hạ tầng.
- `docs/decisions/`: Các quyết định kiến trúc.

## 11. Bảo mật

Xem quy định tại `SECURITY.md`.

## 12. Phạm vi

Dự án được triển khai theo phạm vi Core
đã thống nhất trong tài liệu đồ án MI4034.
