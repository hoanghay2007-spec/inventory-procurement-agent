# Local Development Setup

## 1. Purpose

Hướng dẫn chuẩn bị và chạy môi trường phát triển local.

Mỗi thành viên có thể phát triển module độc lập bằng mock data/mock response theo shared contracts.

## 2. Clone Repository

```powershell
git clone <REPOSITORY_URL>
cd inventory-procurement-agent
```

`REPOSITORY_URL` thay bằng URL repository thực tế.

## 3. Create Python Virtual Environment

Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Nếu PowerShell chặn script activation, có thể chạy:

```powershell
.\.venv\Scripts\python.exe -m pip --version
```

Linux/macOS:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

## 4. Install Dependencies

Cài dependencies từ file quản lý của repository:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Nếu `requirements.txt` chưa được tạo, Owner phụ trách dependency cần thống nhất và bổ sung file này trước khi chạy lệnh cài đặt.

Các dependencies chính dự kiến:

- fastapi
- uvicorn
- pydantic
- httpx
- python-dotenv

Database driver và thư viện Ollama client được bổ sung theo implementation thực tế của TV2 và TV4.

## 5. Configure Environment

Tạo file `.env` từ template:

```powershell
Copy-Item .env.example .env
```

Điền các giá trị cấu hình theo `environment.md`.

Không commit file `.env`.

## 6. Setup Ollama

Cài đặt Ollama trên máy phát triển theo hướng dẫn chính thức của Ollama.

Kiểm tra runtime:

```bash
ollama --version
```

Kiểm tra model đã có:

```bash
ollama list
```

Nếu model chưa có, tải model đã được TV2 thống nhất:

```bash
ollama pull <MODEL_NAME>
```

Chạy model:

```bash
ollama run <MODEL_NAME>
```

Model name phải trùng với `OLLAMA_MODEL` trong `.env`.

Không tự chọn model khác giữa các thành viên nếu chưa thống nhất, vì kết quả inference và latency có thể khác nhau.

## 7. Run Inventory Agent

Khi TV3 đã hoàn thiện Agent API entrypoint, chạy theo lệnh tương ứng với tên module thực tế.

Ví dụ nếu entrypoint là `app.main:app`:

```bash
uvicorn app.main:app --host 0.0.0.0 --port <PORT>
```

`app.main:app` và `<PORT>` chỉ là placeholder minh họa, cần thay theo implementation đã merge.

## 8. Verify Service

Kiểm tra health:

```bash
curl http://127.0.0.1:<PORT>/health
```

Mở API documentation:

```text
http://127.0.0.1:<PORT>/docs
```

Health endpoint phải phản ánh trạng thái sẵn sàng của Agent API theo implementation.

Không mặc định rằng HTTP API healthy đồng nghĩa Ollama, Registry và Broker đều healthy.

## 9. Network Access

Nếu Agent cần được gọi từ máy khác:

- Bind service trên interface phù hợp.
- Sử dụng IP/hostname có thể truy cập từ máy Client.
- Kiểm tra firewall và port.
- Cấu hình business endpoint reachable trong Agent Card.
- Không công bố `127.0.0.1` hoặc `localhost` làm endpoint liên máy.

## 10. Development Rules

- Mỗi thành viên làm việc trên branch riêng.
- Không sửa trực tiếp module của thành viên khác.
- Dùng mock response đúng contract.
- Kiểm thử module độc lập trước khi tích hợp.
- Không commit `.env`, database file chứa dữ liệu riêng tư hoặc credential.
- Contract changes phải được Owner liên quan review.

## 11. Troubleshooting

| Symptom | Kiểm tra |
|---|---|
| Python command not found | Kiểm tra Python 3.11+ và PATH |
| Dependency import error | Kiểm tra virtual environment và requirements |
| Ollama connection error | Kiểm tra runtime và base URL |
| Model not found | Kiểm tra `ollama list` và `OLLAMA_MODEL` |
| Health endpoint unavailable | Kiểm tra Agent process, host và port |
| Remote Agent cannot connect | Kiểm tra IP, firewall và endpoint |
| Database error | Kiểm tra DBMS và `DATABASE_URL` |

