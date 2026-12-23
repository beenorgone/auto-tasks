# DocSync Kho 0.2.0 — bộ cài Windows và Ubuntu

Một ứng dụng cho máy vận hành kho: quản lý nguồn tải GHTK/Shopee, tải theo tài khoản, nhật ký file và toàn bộ xử lý DocSync hiện tại. Mỗi máy có dữ liệu, log và cấu hình riêng. Bộ cài không chứa mật khẩu, cookie, cơ sở dữ liệu, tài khoản ERP/EIM hay chứng từ từ máy phát triển.

## Chọn bộ cài

| Máy kho | File cài | Yêu cầu |
| --- | --- | --- |
| Windows 10/11 x64 | `DocSync-Kho-0.2.0-Windows-x64-Setup.exe` | WSL 2 hiện hành, ảo hóa CPU bật, Internet, quyền quản trị khi Windows yêu cầu bật WSL |
| Ubuntu 22.04 trở lên | `DocSync-Kho-0.2.0-Ubuntu.deb` | Phiên desktop có systemd user, Python 3.10+, Internet để cài các gói hệ thống còn thiếu |

Cả hai dùng Google Chrome và phiên đăng nhập thật. Lần đầu cần kết nối extension trong từng Chrome Profile; Chrome yêu cầu người dùng tự duyệt bước Load unpacked. Mỗi tài khoản trên cùng site dùng một profile riêng. Cài app một lần; tài khoản người vận hành là người khởi tạo WSL/cấu hình app.

## Windows: thiết lập một lần

1. Mở bộ cài `.exe`, hoàn tất cài đặt và giữ chọn **Set up and open DocSync Kho**.
2. Khi Windows yêu cầu, người quản trị duyệt cài/bật WSL 2. Nếu cần khởi động lại, tự khởi động lại máy rồi bấm biểu tượng **DocSync Kho** để tiếp tục. Không tự ép khởi động lại.
3. Bộ thiết lập tải Ubuntu WSL chính thức khoảng 340 MB, kiểm SHA-256 cố định, tạo bản Linux riêng tên **DocSync-Warehouse** và cài các công cụ xử lý cần thiết. Tùy tốc độ mạng, bước này có thể mất nhiều phút.
4. App mở ở tab **Nguồn tải**. Trong Start Menu → **DocSync Kho**, chọn **Connect Chrome Profile**; thư mục extension và trang Chrome extensions được mở.
5. Trong Chrome: bật Developer mode → Load unpacked → chọn thư mục extension vừa mở. Tải lại trang DocSync. Lặp lại bước kết nối cho từng profile của tài khoản khác.
6. Trong DocSync đặt tên profile, thêm nguồn GHTK/Shopee, chọn mã shop/tên đăng nhập chính xác và đích xử lý. Thiết lập tài khoản EIM/Theanmarket ở Workflows nếu dùng đối soát tự động.

Hằng ngày chỉ mở **DocSync Kho**, chọn nguồn đúng tài khoản, bấm **Quét & tải**, và theo dõi trạng thái. Khi cần mở tài khoản khác, mở trang `http://127.0.0.1:8787/sources` trong profile tương ứng. Đăng nhập/OTP/CAPTCHA vẫn xử lý trên site.

Chrome và extension chạy trên Windows; DocSync chạy trong WSL. Thư mục Downloads Windows được tự nhận từ cấu hình Known Folder, ánh xạ sang `/mnt/<ổ đĩa>/...`; đường dẫn Chrome gửi về được kiểm tra trong đúng vùng tải riêng của lượt chạy. Thư mục Downloads mạng/UNC chưa hỗ trợ tự động. Giữ thư mục tải mặc định của Chrome trùng với Downloads đã cấu hình.

Dữ liệu app và SQLite nằm trong hệ thống file Linux để tránh lỗi khóa/I/O trên ổ Windows. Có thể xem tài liệu qua Explorer tại `\\wsl.localhost\DocSync-Warehouse\home\docsync\Documents\WIP & Reference`. Bộ khởi động giữ môi trường WSL hoạt động khi vận hành; không cần mở terminal. Không thay đổi hoặc dừng các distro WSL khác, không đổi distro mặc định.

## Ubuntu: thiết lập một lần

1. Mở file `.deb` bằng trình cài phần mềm Ubuntu và chọn Install. Nếu trình cài desktop không xử lý gói cục bộ, quản trị viên dùng `sudo apt install ./DocSync-Kho-0.2.0-Ubuntu.deb`.
2. Mở **DocSync Kho** từ menu ứng dụng. Lần đầu app hỏi các đường dẫn cần dùng (WIP, kho kế toán, thư mục quét, Downloads, Google Drive), sau đó bật dịch vụ DocSync/watcher theo phiên đăng nhập.
3. Bấm phải biểu tượng ứng dụng → **Kết nối Chrome Profile**, rồi Load unpacked trong Chrome. Lặp lại cho từng profile.
4. Thêm nguồn và thiết lập Workflows như trên. Hằng ngày mở app và làm việc trong Nguồn tải / File & lịch sử.

Gói dành cho máy cài mới. Nếu máy đã có DocSync, bộ thiết lập dừng để giữ nguyên dữ liệu; không tự ghi đè cấu hình hay service của bản đang dùng. Ubuntu/WSL lưu app dưới `~/.local/share/docsync/app`, trạng thái dưới `~/.local/share/docsync/state`, cấu hình ở `~/.config/docsync`, vùng nhận mặc định ở `~/Documents/WIP & Reference` và đích kế toán ở `~/Documents/DocSync Accounting`.

## Gỡ cài và dữ liệu

Windows gỡ launcher bằng Settings → Apps. Dữ liệu, runtime WSL, chứng từ và log vẫn được giữ dưới `%LOCALAPPDATA%\DocSyncWarehouse\Data`, `Runtime` và trong distro. Bộ gỡ không chạy `wsl --unregister`, không xóa chứng từ, cookie Chrome hay thông tin tài khoản. Ubuntu gỡ gói bằng trình quản lý phần mềm; dữ liệu người dùng/dịch vụ đã thiết lập vẫn được giữ. Trước khi thanh lý máy, sao lưu và xử lý thông tin đăng nhập theo quy trình quản trị riêng.

## Trạng thái kiểm chứng và giới hạn

- Gói không có cấu hình/tài khoản từ máy nguồn. Workflow gửi dữ liệu mặc định chưa được bật trên máy cài mới.
- Đã xây dựng bộ cài Windows và Ubuntu từ cùng payload. Các bước kiểm tra cấu trúc, mã nguồn và thử bộ chạy trên Linux được ghi trong báo cáo bàn giao.
- Máy dựng là Linux; chưa kiểm chứng cài mới, UAC, reboot, WSL networking và tải thật qua Chrome trên Windows. Cần một lần chạy nghiệm thu trên máy Windows kho trước khi dùng vận hành chính thức.
- Bộ cài Windows hiện chưa ký số. Không hướng dẫn vượt qua cảnh báo bảo mật của Windows/Chrome; quản trị viên kiểm tra bản phát hành và chính sách máy.
- Chưa có tự động cập nhật, chuyển phiên đăng nhập giữa máy hoặc tự cấu hình đích ERP theo shop. Bản cài mới không tự nâng cấp một bản đã có. Có thể giữ riêng file theo nguồn khi chưa xác nhận đích xử lý.
- Khi máy đăng xuất hoặc WSL bị tắt, công việc dừng; mở app để khởi động lại và tiếp tục phần file chưa nhận. Chưa cài tác vụ tự khởi chạy trước đăng nhập Windows.

## Dành cho người dựng bộ cài

```sh
python3 packaging/docsync-desktop/build.py --makensis /path/to/makensis --output /path/to/release
```

Dùng NSIS chính thức/gói hệ điều hành và `dpkg-deb`; bộ dựng không cài công cụ lên máy đích phát triển và không chạy installer. File `release.json` và `SHA256SUMS` đi cùng bộ cài. Ubuntu rootfs được ghim bằng SHA-256 từ [Canonical](https://cloud-images.ubuntu.com/wsl/releases/24.04/current/SHA256SUMS); cách dùng WSL và systemd dựa trên [Microsoft WSL](https://learn.microsoft.com/en-us/windows/wsl/basic-commands) và [WSL systemd](https://learn.microsoft.com/en-us/windows/wsl/systemd/).
