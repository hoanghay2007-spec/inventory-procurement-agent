# Registry Onboarding

## 1. Purpose

Hướng dẫn đăng ký Inventory Agent vào Agent Registry chung của lớp và duy trì lifecycle.

Tích hợp theo tài liệu chính thức của Registry Infrastructure. Không tự xây Registry hoặc heartbeat protocol riêng.

## 2. Prerequisites

Trước khi onboarding:

- Inventory Agent HTTP service đã chạy.
- `GET /health` trả HTTP 2xx.
- Agent ID đã được xác định.
- Agent Card đã được chuẩn bị.
- Có Registry Join Token nếu tạo Agent ID mới.
- Có ownership credential nếu re-register Agent đã tồn tại.

## 3. Agent Card

Chuẩn bị Agent Card theo Registry Contract.

Các thông tin cần kiểm tra:

- `agent_id`
- `group_id` nếu sử dụng
- `domain`
- `capabilities`
- `endpoint`
- `status`
- `version`

Health URL được cấu hình riêng trong Registry Companion.

Business endpoint phải truy cập được từ máy Agent khác.

Không dùng localhost làm business endpoint cho giao tiếp liên máy.

## 4. Credential Handling

Registry credential phải lưu ngoài Git repository.

Ví dụ cấu trúc thư mục riêng tư:

```text
agent-config/
├── agent-config.json
└── agent-config.credential
```

Quy tắc:

- Không commit thư mục này.
- Không gửi ownership credential cho nhóm khác.
- Không ghi Join Token vào Agent Card.
- Agent ID đã tồn tại phải dùng credential cũ để re-register.
- Không tạo Agent ID mới chỉ để khởi động lại service.

## 5. Registry Companion Setup

Thực hiện theo hướng dẫn Registry:

1. Bật HTTP Agent.
2. Tải Registry Companion Kit theo hướng dẫn của Registry.
3. Giải nén Companion Kit vào thư mục có quyền ghi, ngoài Git repository.
4. Chạy launcher phù hợp với hệ điều hành.
5. Chọn Dashboard JSON path.
6. Nhập Agent health URL.
7. Xác nhận bước kiểm tra và registration.
8. Giữ Companion chạy để duy trì lifecycle.

Windows launcher:

```powershell
registry-companion-start.cmd
```

Linux launcher:

```bash
sh ./registry-companion-start.sh
```

Companion không tự khởi động HTTP Agent. Phải chạy Agent trước.

Mỗi Agent ID chỉ dùng một Companion hoặc một lifecycle manager.

## 6. Verify Registration

Kiểm tra Registry Dashboard:

- Đúng Agent ID.
- Agent Card đúng capability.
- Endpoint đúng.
- Status ONLINE.
- Heartbeat được cập nhật.

Theo Registry Guide, heartbeat mặc định là 10 giây/lần. Kiểm tra `last_heartbeat` và `lease_expires_at` trên Dashboard.

Thử tắt/bật HTTP Agent trong khi Companion vẫn chạy để kiểm tra lifecycle.

## 7. Discovery Test

Client chỉ discovery không cần Join Token hoặc ownership credential.

Thử tìm Agent theo capability thông qua Registry API theo hướng dẫn Registry.

Ví dụ:

```powershell
$registry = "<REGISTRY_URL>"
$capability = "<CAPABILITY_NAME>"

Invoke-RestMethod "$registry/v1/agents?capability=$capability"
```

Kiểm tra:

- Agent ID.
- Status.
- Endpoint.
- Capability phù hợp.

Sau discovery, thử gọi business endpoint từ máy Client.

Discovery thành công không chứng minh business endpoint luôn sẵn sàng.

## 8. Troubleshooting

| Symptom | Action |
|---|---|
| 403 khi tạo Agent ID | Kiểm tra Join Token |
| 401 khi re-register | Kiểm tra ownership credential và file config |
| Health unavailable | Bật Agent và kiểm tra health URL |
| UNREACHABLE | Kiểm tra Companion và heartbeat |
| Duplicate Companion | Chỉ chạy một lifecycle manager cho Agent ID |
| ONLINE nhưng Client không gọi được | Kiểm tra endpoint, IP, firewall và business auth |
| Registry unavailable | Kiểm tra Internet/HTTPS; Companion sẽ retry theo hướng dẫn |

## 9. Security Checklist

- Không commit credential.
- Không đưa Join Token vào Agent Card.
- Không log Authorization header.
- Không chia sẻ ownership credential.
- Không để Companion Kit hoặc credential trong repository.

## 10. References

- `huong_dan_ket_noi_agent_registry.pdf`
- `infra-guide.pdf`
- `agent-team-guide.pdf`
- `docs/contracts/registry-integration.md`