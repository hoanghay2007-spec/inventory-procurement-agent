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
Mọi thứ dưới đây vẫn chạy và test được ngay hôm nay với MOCK đó; khi
TV2/TV4 đăng ký handler thật, không cần sửa gì ở client.

## Cấu trúc

| File | Vai trò |
|---|---|
| `envelope.py` | Build/parse Shared Message Envelope |
| `api_client.py` | `InventoryAgentClient` — HTTP client, timeout/retry, Idempotency-Key |
| `display.py` | Format kết quả ra màn hình (availability/substitution/procurement_plan/reservation/error) |
| `cli.py` | CLI demo: `health`, `call <capability> ...` |
| `load_generator.py` | Gửi N request đồng thời để test concurrency |
| `fault_harness.py` | 3 kịch bản lỗi: offline / timeout / duplicate |
| `samples/*.json` | Structured Request mẫu cho từng capability |

## Chạy thử (local)

```bash
pip install -r requirements.txt

# Terminal 1: chạy Agent (TV3's entrypoint)
uvicorn src.main:app --host 127.0.0.1 --port 8000

# Terminal 2: chạy test suite của TV1 (không cần server, dùng MockTransport)
pytest tests/unit/test_client_api.py -v

# Terminal 2: dùng CLI
python -m src.client.cli health
python -m src.client.cli call check_availability --input src/client/samples/check_availability.json
python -m src.client.cli call reserve_stock --input src/client/samples/reserve_stock.json
python -m src.client.cli call search_product --product "may tinh" --quantity 1

# Load test cho TV4 (concurrency trên cùng 1 SKU)
python -m src.client.load_generator --capability reserve_stock \
    --product PHY-LAB-01 --quantity 1 --concurrency 20 --idempotency-mode unique

# Idempotency replay test (cùng 1 key cho mọi request)
python -m src.client.load_generator --capability reserve_stock \
    --product PHY-LAB-01 --quantity 1 --concurrency 20 --idempotency-mode shared

# Fault harness
python -m src.client.fault_harness offline
python -m src.client.fault_harness timeout --base-url http://127.0.0.1:8000
python -m src.client.fault_harness duplicate --base-url http://127.0.0.1:8000
```

> Lưu ý môi trường: nếu chạy nhiều lệnh trong cùng một script có server
> chạy nền (`uvicorn ... &`), hãy đóng stdin cho các lệnh client
> (`... < /dev/null`) — một số shell sẽ treo nếu không, vì tiến trình nền
> vẫn giữ stdin mở.

## Đã test

51/51 test hiện có trong repo pass (bao gồm 15 test mới của TV1 trong
`tests/unit/test_client_api.py`), cộng với smoke test thủ công từng
lệnh CLI/load generator/fault harness chạy với server thật (uvicorn) —
tất cả trả kết quả đúng với MOCK envelope hiện tại của TV3.

## Việc cần làm tiếp (gợi ý cho TV1)

1. **Báo TV3**: `src/api/routes.py` trả `payload.error.code`, nhưng
   `error-model.md` quy định field là `error_code`. Client đã handle cả
   hai nhưng cần chốt một tên trước khi merge thật.
2. **Chốt với TV3** (api-contract.md mục 12, các điểm Pending):
   - Giá trị timeout cụ thể cho Client (đang để tạm `10s`, 2 lần retry,
     backoff 0.5s/1.0s — xem `DEFAULT_*` trong `api_client.py`).
   - Port chạy thật của Agent (đang mặc định `127.0.0.1:8000`).
   - Schema chi tiết của `GET /health` response.
3. Khi TV2/TV4 đăng ký handler thật (không còn trả `MOCK`), chạy lại
   đúng các lệnh ở trên để xác nhận hiển thị kết quả (availability thật,
   reservation HELD/FULFILLED/CANCELLED/EXPIRED, procurement plan,
   substitution) đúng như `display.py` kỳ vọng.
4. Dùng `load_generator.py` cùng TV4 để lấy bằng chứng cho mục
   "Concurrency Experiment" trong báo cáo (7.9 KPI Results, phần TV1
   tổng hợp theo `sửa-kick-off-htpt.docx`).
5. Dùng output của `fault_harness.py` làm evidence cho mục
   "7.4 Fault Injection – phần harness" trong báo cáo.
6. Nếu muốn một giao diện web đơn giản thay CLI: cần TV3 bật CORS trên
   FastAPI app trước (hiện chưa có `CORSMiddleware`); không tự thêm vào
   `src/api/` vì đó là module của TV3.
