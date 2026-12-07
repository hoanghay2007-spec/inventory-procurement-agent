# Development Setup Guide

## 1. Purpose

Tài liệu này hướng dẫn chuẩn bị môi trường, cấu hình và chạy Inventory & Procurement Planning Agent.

Mục tiêu:

- Giúp thành viên thiết lập môi trường phát triển thống nhất.
- Chạy Inventory Agent như một network service độc lập.
- Kết nối Ollama cho AI/NLU.
- Chuẩn bị Registry và Message Broker integration.
- Kiểm tra khả năng giao tiếp giữa các Agent.

## 2. Technology Stack

| Component | Technology |
|---|---|
| Language | Python 3.11+ |
| API Framework | FastAPI |
| ASGI Server | Uvicorn |
| Validation | Pydantic v2 |
| HTTP Client | httpx |
| DBMS | SQLite WAL hoặc PostgreSQL, theo quyết định TV4 |
| LLM Runtime | Ollama |
| Communication | HTTP/JSON + Message Broker |
| Discovery | Agent Registry |

## 3. Documentation Structure

- `environment.md`: Environment variables và cấu hình.
- `local-development.md`: Chuẩn bị và chạy môi trường local.
- `registry-onboarding.md`: Đăng ký và duy trì Agent trên Registry.
- `broker-onboarding.md`: Kết nối Message Broker.
- `integration-checklist.md`: Kiểm tra trước khi tích hợp.

## 4. Prerequisites

Cần chuẩn bị:

- Python 3.11 trở lên.
- Git.
- VS Code hoặc IDE tương đương.
- Ollama runtime.
- Model Ollama đã được nhóm thống nhất.
- Registry access và Agent credentials khi tích hợp.
- Broker access và Identity credentials khi tích hợp.

DBMS được cài đặt theo quyết định cuối cùng của TV4.

## 5. Setup Order

1. Clone repository.
2. Tạo Python virtual environment.
3. Cài dependencies.
4. Tạo file `.env` từ template.
5. Cài đặt và kiểm tra Ollama.
6. Cấu hình DBMS.
7. Chạy Inventory Agent.
8. Kiểm tra `GET /health`.
9. Kiểm tra API documentation tại `/docs`.
10. Thực hiện Registry onboarding.
11. Thực hiện Broker onboarding.
12. Chạy Integration Checklist.

## 6. Important Rules

- Không commit `.env` hoặc credential.
- Không hard-code service URL và secret.
- Không dùng localhost làm business endpoint cho Agent cần được gọi từ máy khác.
- Không chạy nhiều Registry Companion cho cùng Agent ID.
- Không truy cập trực tiếp Database của Agent khác.
- Không thay đổi shared contract nếu chưa có xác nhận của Owner liên quan.

## 7. Ownership

| Setup Area | Owner |
|---|---|
| Client setup | TV1 |
| Ollama / AI setup | TV2 |
| Agent API / Registry / Broker | TV3 |
| DBMS / Inventory setup | TV4 |
| End-to-End integration | All members |

## 8. Completion Criteria

Môi trường được coi là sẵn sàng khi:

- Python environment hoạt động.
- Dependencies cài đặt thành công.
- Ollama có thể trả lời request.
- Database khởi tạo thành công.
- Inventory Agent trả HTTP 2xx tại health endpoint.
- API documentation truy cập được.
- Registry registration hoạt động khi tích hợp.
- Broker send/receive/ACK hoạt động khi tích hợp.