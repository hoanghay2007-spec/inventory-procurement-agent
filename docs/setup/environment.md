# Environment Configuration

## 1. Purpose

Tài liệu quy định cách quản lý cấu hình môi trường cho Inventory & Procurement Planning Agent.

Các giá trị cấu hình phải được tách khỏi source code để thuận tiện chạy local, tích hợp và demo.

## 2. Environment File

Tạo file `.env` tại thư mục gốc repository.

File `.env.example` được commit để mô tả các biến cần thiết.

File `.env` thực tế không được commit.

## 3. Configuration Template

```env
# Application
APP_NAME=
APP_ENV=
HOST=
PORT=

# Agent Identity
AGENT_ID=
AGENT_VERSION=

# Registry
REGISTRY_URL=
AGENT_HEALTH_URL=
AGENT_ENDPOINT=
AGENT_CONFIG_FILE=
AGENT_CREDENTIAL_FILE=

# Message Broker
BROKER_URL=
PEER_AGENT_ID=
AGENT_SECRET_FILE=

# Identity
IDENTITY_URL=

# Ollama
OLLAMA_BASE_URL=
OLLAMA_MODEL=
OLLAMA_TIMEOUT=

# Database
DATABASE_URL=

# HTTP Client
HTTP_TIMEOUT=
MAX_RETRIES=

# Observability
LOG_LEVEL=
```

Các biến chưa có giá trị phải được Owner xác nhận trước khi sử dụng.

Không phải mọi thành phần đều bắt buộc có trong mọi môi trường. Ví dụ, Broker credentials chỉ cần khi bật Broker integration.

## 4. Configuration Ownership

| Configuration | Owner |
|---|---|
| APP_NAME, HOST, PORT | TV3 |
| AGENT_ID, Registry settings | TV3 |
| Broker settings | TV3 |
| Ollama settings | TV2 |
| DATABASE_URL | TV4 |
| Client settings | TV1 |
| Logging / Trace settings | TV3 |

## 5. Secret Management

Các dữ liệu sau được coi là secret:

- `client_secret`
- Access Token / JWT
- Registry Join Token
- Ownership credential
- Broker credential
- Các API key nếu có sử dụng dịch vụ bên ngoài.

Quy tắc:

1. Không hard-code secret.
2. Không commit secret vào Git.
3. Không đưa secret vào Agent Card.
4. Không ghi secret vào application log.
5. Credential Registry phải lưu ngoài Git repository.
6. File `.env` và credential phải được bảo vệ ở cấp máy cá nhân.

## 6. Git Ignore

Đảm bảo `.gitignore` có các mục tương ứng:

```gitignore
.env
.env.*
!.env.example

*.credential
agent-config/
```

Nếu nhóm có cấu hình mẫu không chứa secret, chỉ commit file mẫu đã được kiểm tra.

## 7. Validation

Application phải kiểm tra các cấu hình bắt buộc khi khởi động.

Ví dụ:

- Thiếu `AGENT_ID`: không khởi tạo Agent identity.
- Thiếu `OLLAMA_BASE_URL`: AI/NLU không thể gọi Ollama.
- Thiếu `DATABASE_URL`: không khởi tạo được persistence layer.
- Thiếu `BROKER_URL`: không bật Broker integration.

Không để lỗi cấu hình chỉ xuất hiện khi request nghiệp vụ đầu tiên được gửi.

## 8. Pending Configuration

Các giá trị sau cần được xác nhận:

- Application host/port.
- Registry URL.
- Broker URL.
- Agent ID.
- Ollama model.
- Database connection.
- Timeout cụ thể.

Không tự tạo giá trị production hoặc staging khi chưa có thông tin từ nhóm Infra.