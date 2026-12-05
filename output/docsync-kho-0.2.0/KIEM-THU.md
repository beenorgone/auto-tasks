# Kiểm tra bản DocSync Kho 0.2.0

- 41 kiểm thử Python: đạt (desktop setup, đường dẫn Windows/WSL, nguồn tải, app và workflows).
- 6 kiểm thử JavaScript: đạt (GHTK, Shopee, đúng tài khoản và cách ly tải chưa xác định).
- PowerShell: phân tích cú pháp và 4 kiểm tra hàm đạt; chỉ nạp hàm, không chạy phần cài Windows.
- NSIS: dựng .exe thành công, coi cảnh báo là lỗi; gói trích xuất có đủ payload, extension và script UTF-8 BOM.
- Ubuntu: dựng .deb, trích xuất, cài với HOME/XDG tạm bằng tài khoản thường, kiểm tra app/API hoạt động và nhật ký nguồn trống.
- Kiểm tra cài lặp từ chối ghi đè và giữ nguyên cấu hình: đạt.
- Kiểm tra SHA-256 của hai artifact: đạt. Không đóng gói processed.db, vendors.db, nguồn tải đã lưu hay thông tin tài khoản.
- Kiểm tra desktop entry, cú pháp shell và git diff whitespace: đạt.

Chưa kiểm chứng: cài gói qua Ubuntu Software trên máy kho sạch; bật WSL/UAC, reboot, localhost forwarding và vận hành Windows thực tế; tải thật qua extension trên máy kho.

Thử trình cài im lặng trong Wine bị hết thời gian ở bước khởi tạo Wine; không được tính là kiểm thử Windows đạt. Môi trường thử Wine riêng đã dừng. Cần nghiệm thu trên Windows thật trước khi dùng chính thức.
