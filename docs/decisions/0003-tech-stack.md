# ADR-0003: Technology Stack

- **Status:** Accepted with pending details
- **Date:** 2026-12-02
- **Owners:** All team members
- **Related:** ADR-0001, ADR-0002

## 1. Context

Nhóm cần thống nhất công nghệ triển khai để đảm bảo các module có thể phát triển độc lập và tích hợp thành Inventory & Procurement Planning Agent.

Các tiêu chí lựa chọn:

- Tương thích với hạ tầng Agent của lớp.
- Hỗ trợ HTTP/JSON và schema validation.
- Dễ chạy local và demo.
- Có khả năng kiểm thử.
- Phù hợp thời gian và tài nguyên của nhóm.

## 2. Technology Decisions

| Hạng mục | Công nghệ | Quyết định |
|---|---|---|
| Programming Language | Python 3.11+ | Chọn |
| API Framework | FastAPI + Uvicorn | Chọn |
| Validation | Pydantic v2 | Chọn |
| HTTP Client | httpx | Chọn |
| DBMS | SQLite WAL hoặc PostgreSQL | TV4 xác nhận lựa chọn cuối |
| LLM Runtime | Ollama | Chọn |
| LLM Fallback | Rule-based | Chọn |
| Communication | HTTP/JSON + Message Broker | Chọn |
| Service Discovery | Agent Registry | Dùng hạ tầng lớp |
| Authentication | Identity Infrastructure | Dùng khi hạ tầng yêu cầu |
| Observability | Structured Logging + Trace ID | Chọn |

## 3. LLM Architecture Decision

Ollama là LLM runtime chính, chạy local.

```mermaid
flowchart TD
    A[User Request] --> B[AI / NLU]
    B --> C[Ollama Runtime]
    C --> D[Local Model]
    D --> E[Structured Output]
    E --> F[Pydantic Validation]
    F -->|Valid| G[Structured Request]
    F -->|Invalid| H[Rule-based Fallback]
    C -->|Timeout / Unavailable| H
    H --> G
```

Quy định:

1. TV2 chịu trách nhiệm tích hợp Ollama trong AI/NLU.
2. Model cụ thể được chọn sau khi kiểm tra tài nguyên phần cứng.
3. Output phải được validate bằng Pydantic v2.
4. Output chưa qua validation không được chuyển vào business modules.
5. Nếu Ollama timeout, unavailable hoặc output không hợp lệ, sử dụng Rule-based Fallback.
6. Fallback không được tự đoán SKU, quantity hoặc thông tin nghiệp vụ còn thiếu.
7. LLM không được trực tiếp thực hiện Database write hoặc Reservation transition.

## 4. Configuration

Thông tin cấu hình được đặt trong `.env`, không hard-code:

```env
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_TIMEOUT=20
```


Không commit API key, credential hoặc secret vào Git.

## 5. DBMS Decision

Hai phương án được giữ lại:

- SQLite với WAL mode: gọn, không cần DB server riêng.
- PostgreSQL: phù hợp hơn nếu nhóm cần thực nghiệm concurrency trên DBMS server.

TV4 là Owner quyết định DBMS cuối cùng và chịu trách nhiệm kiểm thử transaction, concurrency và persistence.

Không tự coi SQLite WAL là giải pháp thay thế mọi đặc tính concurrency của PostgreSQL.

## 6. Consequences

### Advantages

- Python tương thích tốt với hệ sinh thái Agent Integration.
- FastAPI hỗ trợ API documentation tự động.
- Pydantic giúp chuẩn hóa schema validation.
- httpx hỗ trợ timeout và HTTP communication.
- Ollama cho phép chạy LLM local, không phụ thuộc API LLM bên ngoài.

### Trade-offs

- Ollama cần tài nguyên CPU/RAM/GPU.
- Inference latency phụ thuộc model và phần cứng.
- Model local vẫn có thể trả output không hợp lệ.
- SQLite và PostgreSQL có khác biệt về concurrency behavior.

## 7. Ownership

- TV1: Client/Frontend.
- TV2: Ollama, AI/NLU, Dataset, Substitution, Procurement và Knowledge.
- TV3: FastAPI, Uvicorn, httpx, Agent Core và Distributed Integration.
- TV4: DBMS, Inventory, Reservation, Transaction và Concurrency.

## 8. Pending Confirmation

- TV4 xác nhận SQLite WAL hay PostgreSQL.
- Đã chốt: `qwen2.5:3b` (TV2, 09/12/2026).
- Đã đo (TV2): laptop CPU, RAM 16 GB, GPU tích hợp Intel Iris Xe, Ollama 0.40.19; eval rate ≈ 11,5 tokens/s; một lần trích xuất structured output ≈ 8,5 s (lần đầu ≈ 12 s do nạp model).
- Timeout: `OLLAMA_TIMEOUT=20` giây; quá thời gian thì dùng Rule-based Fallback. Client gọi `POST /agent` với input dạng text cần timeout lớn hơn mức này.
- Output schema cho Ollama: JSON Schema sinh từ Pydantic model của Structured Request (truyền qua tham số `format` của Ollama); chi tiết trong PR NLU của TV2.

## 9. References

- `pccv-htpt.docx`
- `phạm vi báo cáo.docx`
- `agent-team-guide.pdf`
- `infra-guide.pdf`