# DocSync trên Ubuntu

Bộ cài cho Ubuntu có Python 3.10 trở lên và phiên đăng nhập có `systemd --user`. Cài bằng tài khoản thường, không dùng `sudo`.

```sh
tar -xzf DocSync-Ubuntu.tar.gz
cd DocSync-Ubuntu
./install.sh
```

Bộ cài hỏi từng đường dẫn. Nhấn Enter để giữ giá trị gợi ý, Tab để điền nốt tên thư mục. Thư mục chưa có sẽ được hỏi trước khi tạo. Dừng giữa chừng thì chưa có gì được cài.

| Mục | Tham số | Mặc định trên máy mới |
| --- | --- | --- |
| Thư mục làm việc (WIP) | `--wip` | `~/Documents/WIP & Reference` |
| Thư mục đích kế toán | `--accounting` | `~/Documents/DocSync Accounting` |
| Thư mục quét bổ sung | `--scan` | bỏ trống |
| Thư mục tải về | `--downloads` | bỏ trống |
| Remote rclone của Google Drive | `--rclone-remote` | bỏ trống (tắt Drive) |
| Bản sao Google Drive trên máy | `--drive-local` | `~/Documents/Drives/gDriveProjects` |

**Lưu ý:** mọi file nằm ngay trong thư mục quét bổ sung và thư mục tải về sẽ được chuyển vào kho kế toán hoặc WIP. File `.log` ở gốc WIP bị xóa. Thư mục kế toán và WIP phải tách riêng nhau.

## Cài không cần hỏi

```sh
./install.sh --yes --wip "$HOME/DocSync/WIP" --accounting "$HOME/DocSync/Ke toan" --downloads "$HOME/Downloads"
```

Với `--yes`, bộ cài chỉ tự tạo WIP và thư mục kế toán. Các thư mục khác phải có sẵn, nếu không bộ cài dừng.

- `--gui`: hỏi bằng cửa sổ (cần `zenity`).
- `--no-start`: cài nhưng chưa bật dịch vụ. Bật sau bằng `systemctl --user daemon-reload` và `systemctl --user enable --now ivar-document-sync-app.service ivar-watcher.service`.
- `--help`: xem mọi tham số.

## Dùng và đổi đường dẫn

Mở **DocSync** trong menu ứng dụng hoặc vào <http://127.0.0.1:8787/>.

- `~/.local/bin/docsync-ubuntu configure`: hỏi lại các đường dẫn rồi khởi động lại dịch vụ. Nhận cùng tham số như bộ cài. File đang có không bị di chuyển.
- `~/.local/bin/docsync-ubuntu status`: xem trạng thái dịch vụ.
- `~/.local/bin/docsync preview`: xem trước việc phân loại, chưa chuyển file.
- WIP, kho kế toán và hai thư mục quét cũng đổi được trong trang **Cài đặt**.

## Thiết lập thêm trên từng máy

- **Công cụ hệ thống:** cuối bước cài sẽ liệt kê công cụ còn thiếu. Cài đủ bằng `sudo apt install poppler-utils tesseract-ocr tesseract-ocr-vie php-cli php-mbstring php-xml php-zip rclone`.
- **Google Drive:** chạy `rclone config` trên máy đó để đăng nhập, rồi `docsync-ubuntu configure`. Bản sao Drive đầy đủ chỉ được đẩy lên khi có file `~/.rclone-filters-gprj`. Chỉ nên để một máy làm việc này.
- **Tài khoản ERP/EIM:** nhập lại trong **Workflows** và **File trong ngày**. Bộ cài không mang theo mật khẩu, cookie, cơ sở dữ liệu hay chứng từ.
- **Chrome:** nạp extension từ `~/.local/share/docsync/app/chrome-extension/docsync-sources`.

Bộ cài dừng nếu máy đã có DocSync, và chưa hỗ trợ nâng cấp đè lên bản cũ. Gói chứa quy tắc nội bộ, gồm số tài khoản ngân hàng công ty và cấu trúc thư mục Drive, nên chỉ chia sẻ trong công ty.

## Dựng bộ cài

```sh
packaging/docsync-ubuntu/build.sh output/DocSync-Ubuntu.tar.gz
python3 -m unittest test_docsync_ubuntu_package
```

Bộ dựng khởi động thử app và watcher từ gói trong một HOME trống. Thiếu module thì không xuất file.
