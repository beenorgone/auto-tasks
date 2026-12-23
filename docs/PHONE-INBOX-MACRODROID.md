# Chứng từ từ điện thoại → `00_INBOX` (MacroDroid + Syncthing)

Luồng: MacroDroid **sao chép** file chứng từ mới vào `Documents/DocSync-Outbox` trên điện thoại
→ Syncthing đồng bộ qua LAN/relay vào `~/Documents/WIP & Reference/00_INBOX`
→ DocSync nhận như file đặt tay vào Inbox.

Khi DocSync chuyển file khỏi `00_INBOX`, Syncthing xóa bản sao trong `DocSync-Outbox`.
File gốc trong Download/Zalo không bị đụng vì MacroDroid chỉ sao chép.

## Máy Ubuntu (đã cấu hình)

- `syncthing.service` (user) đã bật và tự chạy khi đăng nhập. Giao diện: <http://127.0.0.1:8384>.
- Thư mục Syncthing: id `docsync-phone-inbox`, đường dẫn `WIP & Reference/00_INBOX`, Send & Receive,
  chia sẻ với thiết bị **Samsung 22** (`6RZFLEH…`). Không bật versioning.
- Watcher theo dõi trực tiếp `00_INBOX`, bỏ qua file bắt đầu bằng `.`
  (file tạm `.syncthing.*.tmp`, thư mục `.stfolder`). Hồ sơ ZIP mua vào và GHTK/Shopee được xử lý
  ngay. Các file khác lên Kanban ở lượt organizer tiếp theo (6 giờ/lần) hoặc ngay khi bấm Quét trên web.
- Mọi file nằm ở `00_INBOX` cũng được gửi ngược sang điện thoại. Đừng dùng `00_INBOX` để lưu lâu dài.

## Điện thoại — Syncthing

1. Cài **Syncthing-Fork** (Play Store/F-Droid), mở app để thiết bị kết nối lại với máy
   `beenorgone-VivoBook-ASUS156`.
2. Chấp nhận thư mục chia sẻ **docsync-phone-inbox**:
   - Đường dẫn: `/storage/emulated/0/Documents/DocSync-Outbox`
   - Loại: **Send & Receive** (để nhận lại lệnh xóa khi DocSync đã xử lý).
3. Trong cài đặt app: cho chạy nền, tắt tối ưu pin cho Syncthing-Fork.
   Có thể chỉ chạy khi có Wi-Fi nếu muốn tiết kiệm 4G.

## Điện thoại — MacroDroid

### Macro 1: "Chứng từ tải về → DocSync"

- **Trigger**: *File Changed* → thư mục `Download` (cấp quyền thư mục khi được hỏi),
  sự kiện *Created*. Nếu cần, thêm một trigger tương tự cho `Download/Zalo` hoặc thư mục ngân hàng
  hay dùng.
- **Action**: *Wait* 5 giây (để file tải xong).
- **Action**: *File Operation* → **Copy**
  - Nguồn: cùng thư mục với trigger
  - Loại file: tùy chỉnh `pdf, xml, xls, xlsx, zip, docx`
  - Đích: `Documents/DocSync-Outbox`
  - Không ghi đè (Syncthing và DocSync đã tự xử lý trùng theo SHA-256)
- **Constraint** (nên có): bỏ qua nếu tên file chứa từ khóa cá nhân, hoặc chỉ chạy trong giờ làm việc.

### Macro 2: Ảnh chứng từ (chủ động, không tự động)

Không tự sao chép cả `DCIM/Camera` hay ảnh chụp màn hình vì ảnh cá nhân sẽ lẫn vào kho kế toán.
Khi chụp UNC hay hóa đơn, mở **My Files** và sao chép ảnh vào `Documents/DocSync-Outbox`.
Có thể tạo Quick Tile trong MacroDroid để mở thẳng thư mục này (*Action: Open file/folder*).

## Kiểm tra

1. Thả một PDF thử vào `DocSync-Outbox` trên điện thoại.
2. Trên máy: file xuất hiện trong `WIP & Reference/00_INBOX` (xem tiến độ tại <http://127.0.0.1:8384>).
3. Bấm Quét trên DocSync. Sau khi Apply, file rời Inbox và bản sao trên điện thoại cũng biến mất.

## Tắt

- Tạm dừng: Syncthing web → thư mục `docsync-phone-inbox` → Pause.
- Gỡ hẳn: xóa thư mục khỏi Syncthing trên cả hai máy. File còn lại trong `00_INBOX` được giữ nguyên.
- Tắt Syncthing: `systemctl --user disable --now syncthing` (thư mục `mobile-audio` cũng ngừng đồng bộ).
