# USB Debug — nút trên điện thoại

App Android độc lập với bảng điều khiển trên máy tính. Tên hiển thị: **USB Debug**; package `local.androidcontrol.debug`. Đã cài vào hồ sơ chính trên Samsung SM-S908E và được cấp quyền `WRITE_SECURE_SETTINGS` một lần qua USB.

## Cách dùng

- Mở app **USB Debug** trong danh sách ứng dụng trên điện thoại. **Bật cả hai** bật Tùy chọn nhà phát triển trước, rồi bật USB debugging. **Tắt cả hai** tắt ADB qua Wi-Fi, tắt USB debugging và tắt cờ Tùy chọn nhà phát triển; phiên máy tính sẽ ngắt. App vẫn chạy trên điện thoại để bật lại.
- Có nút riêng cho USB debugging và nhà phát triển. Bật USB debugging cũng bật nhà phát triển nếu cần; tắt nhà phát triển đồng thời tắt cả hai kênh ADB. App không bật ADB qua Wi-Fi.
- Ô **USB Debug** đã được thêm vào bảng cài đặt nhanh. Kéo bảng xuống, có thể cần chuyển sang trang cuối. Ô sáng khi cả hai đang bật: chạm để tắt; ô tắt/một phần: chạm để bật cả hai. Nếu điện thoại khóa, Android yêu cầu mở khóa trước khi đổi.
- Nếu chưa thấy ô, bấm **Thêm nút vào bảng cài đặt nhanh** trong app hoặc dùng Chỉnh sửa nút của Samsung.
- Không cần máy tính, kết nối mạng, root hay dịch vụ trợ năng để dùng nút sau khi đã cấp quyền. App không gửi tin nhắn, không đọc danh bạ, không tự bật/tắt theo lịch hay khi khởi động máy.

Tiện ích chỉ thay các cờ gỡ lỗi được nêu trên; không reset những tùy chỉnh nhà phát triển khác. Android/OEM có thể chặn thay đổi bằng chính sách bảo mật hoặc Auto Blocker; app báo lỗi nếu giá trị đọc lại không khớp, không tìm cách vượt chặn. Không bảo đảm mọi ứng dụng bên thứ ba chấp nhận thiết bị chỉ bằng việc tắt các cờ này.

## Cấp quyền lại / cài vào máy khác

Cần bật Gỡ lỗi USB và cho phép máy tính trước khi cài. Nếu đã tắt và app bị gỡ/mất quyền: bật nhà phát triển thủ công trong Cài đặt → Thông tin điện thoại → Thông tin phần mềm → chạm Số hiệu bản tạo 7 lần, rồi bật Gỡ lỗi USB.

```bash
/usr/bin/python3 build.py
/usr/bin/python3 install.py
# Nếu có nhiều điện thoại:
/usr/bin/python3 install.py --serial SERIAL
```

Installer chỉ cài app, cấp quyền đã khai báo, thêm ô và mở giao diện; không đổi giá trị USB debugging/nhà phát triển. Chỉ cài vào user 0, không thao tác Secure Folder hoặc Dual Apps. Có thể thu hồi quyền bằng `adb shell pm revoke --user 0 local.androidcontrol.debug android.permission.WRITE_SECURE_SETTINGS`; khi đó phải bật thủ công trong Cài đặt để kết nối lại nếu đang tắt debug.

## Build và xác minh

APK: `build/USB-Debug.apk`. Build dùng Java 11 hiện có, compiler qua `java com.sun.tools.javac.Main`, SDK Android 35, build-tools 30.0.3, aapt2 8.6.1 và D8 8.6.27 từ Google. Các gói SDK có checksum được pin trong `build.py`, nằm ở `~/.local/share/android-control-build/`. Không cần Gradle hoặc tải thư viện vào điện thoại.

Khóa ký và mật khẩu riêng chỉ nằm ở `~/.local/state/android-control/phone-toggle-signing.jks` và `phone-toggle-signing.pass`, quyền file 0600, không đưa vào Git. Giữ chúng để ký bản cập nhật; không chia sẻ mật khẩu hoặc khóa. APK được xác minh chữ ký v2/v3 sau build. Manifest chỉ xin `WRITE_SECURE_SETTINGS`, không xin quyền mạng hay quyền đọc dữ liệu người dùng.

Build chạy 8 kiểm tra chính sách với kho cài đặt giả: thứ tự bật/tắt, tắt kênh Wi-Fi, bật USB độc lập, tắt nhà phát triển, quyền bị từ chối và đọc lại không khớp. Cài thật đã kiểm tra quyền và ô cài đặt nhanh; không tự bấm Tắt để thử làm mất kết nối của người dùng.

Tham khảo: [Settings.Global](https://developer.android.com/reference/android/provider/Settings.Global), [TileService](https://developer.android.com/reference/android/service/quicksettings/TileService).
