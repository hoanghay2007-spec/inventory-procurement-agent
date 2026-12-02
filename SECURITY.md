
# QUY ĐỊNH BẢO MẬT

## 1. Thông tin nhạy cảm

Không được đưa các thông tin sau lên Repository:

- API Key.
- JWT Access Token.
- Client Secret.
- Registry Ownership Credential.
- Registry Join Token.
- Private Key.
- Database Password.

## 2. Quản lý cấu hình

- Sử dụng file .env cho cấu hình riêng trên máy.
- Sử dụng .env.example làm mẫu cấu hình chung.
- Lưu Credential bên ngoài Git Repository.

## 3. Quy định Logging

Nghiêm cấm ghi các thông tin sau vào Log:

- Authorization Header.
- JWT Token nguyên bản.
- Client Secret.
- Ownership Credential.
- Join Token.

## 4. Khi lộ Credential

Nếu Credential bị lộ:

1. Ngừng sử dụng Credential bị lộ.
2. Thông báo cho người phụ trách.
3. Yêu cầu thu hồi hoặc cấp lại Credential.
4. Xử lý thông tin nhạy cảm trong Git History nếu cần.
5. Kiểm tra lại Credential mới.

## 5. Kiểm soát truy cập

Chỉ những thành viên được cấp quyền mới
được truy cập Repository riêng tư của nhóm.
