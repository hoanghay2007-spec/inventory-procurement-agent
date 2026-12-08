# TV1 — Frontend, Client & Test Support

Owner: TV1 (`@nghiahust27`, theo `.github/CODEOWNERS`).

Module này implement, từ phía Client, các phần TV1 chịu trách nhiệm theo
`pccv-htpt.docx` và `docs/contracts/api-contract.md`:

- API Client gọi Inventory Agent đúng Message Envelope / API Contract.
- CLI demo tối giản (không cần dashboard lớn).
- Load Generator hỗ trợ TV4 test concurrency.
- Fault Test Harness đơn giản (offline / timeout / duplicate).

Business logic (Inventory, Reservation, Procurement, AI/NLU) **không**
nằm ở đây — tất cả đều thuộc TV2/TV4, và hiện tại dispatcher của TV3
(`src/common/handler.py`) vẫn trả `"result": "MOCK"` cho mọi capability.

## Cấu trúc

| File | Vai trò |
|---|---|
| `exceptions.py` | `AgentError` và `ProtocolError` (phân biệt `http_status` / `envelope_status` / `retryable`) |
| `envelope.py` | Build & validate chặt Shared Message Envelope + correlation |
| `api_client.py` | `InventoryAgentClient` — HTTP client, tách HTTP vs Envelope status, retry ADR-0005, `Idempotency-Key` |
| `display.py` | Format kết quả ra màn hình (`availability`/`substitution`/`procurement_plan`/`reservation`/`error`) |
| `cli.py` | CLI demo: `health`, `call <capability> ...` có validate input & lỗi file/JSON |
| `load_generator.py` | Gửi N request đồng thời đúng payload từng capability |
| `fault_harness.py` | 3 kịch bản lỗi: `offline` / `timeout` (deterministic slow server) / `duplicate` |
| `samples/*.json` | Structured Request mẫu cho từng capability |

## Phân loại kiểm thử (Test Evidence)

Cần phân biệt rõ 3 mức độ test để tránh đánh giá nhầm tiến độ tích hợp:

1. **Unit tests (`tests/unit/test_client_api.py`)**
   - Chạy hoàn toàn in-memory bằng `httpx.MockTransport` (và `_SlowServer` cục bộ cho `fault_harness`), không cần chạy uvicorn hay Database.
   - Kiểm chứng: Envelope validation, correlation check, tách HTTP status vs Envelope status, retry policy (ADR-0005), `Idempotency-Key` giữ nguyên qua retry, `health()`, CLI input/file validation, Load Generator param/payload validation, Fault Harness.

2. **Smoke tests (HTTP Client + API shell / MOCK handler)**
   - Chạy CLI / Load Generator / Fault Harness với `uvicorn src.main:app` khi TV3 vẫn dùng `MOCK` handler trong `src/common/handler.py`.
   - Chỉ chứng minh giao tiếp HTTP, `POST /agent`, `GET /health`, `X-Trace-Id`, và Envelope round-trip hoạt động.
   - **Không** phải bằng chứng hoàn tất E2E business integration.

3. **E2E tests (chờ TV2 & TV4 đăng ký handler thật)**
   - Chạy luồng nghiệp vụ đầy đủ qua Agent API với AI/NLU, Substitution, Procurement (TV2) và Inventory, Reservation, Idempotency Persistence, DB (TV4).
   - Load Generator chỉ đo thông số phía HTTP (throughput, latency, phân bố `status`/`error_code`); việc kiểm chứng bất biến Database (`0 <= reserved <= on_hand`) và durable idempotency thuộc trách nhiệm TV4.

## Chạy thử (local)

```bash
pip install -r requirements.txt

# 1) Unit tests (không cần server)
pytest tests/unit/test_client_api.py -v

# 2) Smoke tests với API shell của TV3 (Terminal 1)
uvicorn src.main:app --host 127.0.0.1 --port 8000

# Terminal 2: CLI
python -m src.client.cli health
python -m src.client.cli call check_availability --input src/client/samples/check_availability.json
python -m src.client.cli call reserve_stock --input src/client/samples/reserve_stock.json
python -m src.client.cli call search_product --product "may tinh" --quantity 1

# Load generator (chỉ đo HTTP layer; kiểm tra DB invariant khi có TV4)
python -m src.client.load_generator --capability reserve_stock \
    --product PHY-LAB-01 --quantity 1 --concurrency 20 --idempotency-mode unique

python -m src.client.load_generator --capability reserve_stock \
    --product PHY-LAB-01 --quantity 1 --concurrency 20 --idempotency-mode shared

# Fault harness
python -m src.client.fault_harness offline
python -m src.client.fault_harness timeout
python -m src.client.fault_harness duplicate --base-url http://127.0.0.1:8000