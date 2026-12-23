# Sao kê kế toán — desktop ưu tiên

Nguồn thuộc **Kế toán → Nguồn sao kê**; kết quả vào **Import → Nạp sao kê mới / Các lượt import** và hàng đợi hiện hữu.
EIM đọc sổ ngân hàng qua API để so biên bản và hóa đơn; không sở hữu cấu hình nguồn hoặc phát hành hóa đơn trong luồng này.

Khai nhiều thư mục DocSync bằng đường dẫn tuyệt đối trên máy. Nguồn Drive giữ kết nối/thư mục gốc và khai thêm
`desktop_path` tới bản sao local. Không còn cron đọc file Drive trên server. Đồng bộ nguồn xuống DocSync,
cấp quyền đọc từng thư mục trên đúng máy. Nguồn mới mặc định tắt; máy chỉ giữ chấp thuận đọc, Kế toán quản lý cấu hình.

Trước khi mở/hash/bóc tách file, DocSync kiểm quyền rồi gọi preflight tra **cùng tài khoản + cùng kỳ từ/đến**.
Ngày trong tên file thắng năm/quý của thư mục; chưa đủ nhận diện thì cần Force. Kỳ đã có được bỏ qua dù đổi tên,
đổi nguồn hoặc khác định dạng: không đọc lại, không bổ sung bản gốc, không ghi đè lượt cũ. Force yêu cầu xác nhận,
cho đọc lại để tạo lượt kiểm mới qua dedup ngân hàng; giao dịch cũ không bị sửa đè hoặc cộng tiền lần hai.

**Chạy ngay trên desktop** tại DocSync gửi yêu cầu và xử lý một file ngay. Tại Kế toán, nút cùng tên gửi job tới máy;
DocSync nhận trong chu kỳ kiểm cấu hình 30 giây (phụ thuộc vòng watcher). Có trạng thái chờ/đang chạy/xong/lỗi và
**Dừng lượt yêu cầu**. Dừng có hiệu lực với các file chờ sau khi máy nhận lệnh. Lịch thường: quét đệ quy 15 phút,
file ổn định 20 giây, tối đa 20 nguồn và 2.000 file/nguồn. Không dịch chuyển hoặc xóa bản gốc.

Sao kê **ACB doanh nghiệp** (`51364767_SAOKE_TK_YYYYMM.xlsx`): để ở WIP, Documents hoặc Downloads, organizer chuyển vào
`ngan hang/sao ke/<năm>/Q<quý>`, rồi luồng trên tự nạp vào tài khoản tiền có cùng Số TK nhận diện. Tài khoản cá nhân nhận hộ công ty
(ACB, Techcombank, VietinBank) vào kho riêng `Accounting - Ke toan/Private/ngan hang/sao ke/<năm>/Q<quý>`; kho này không phải
nguồn nạp ERP. Danh sách TK ở `docsync_statements.py` (`COMPANY_ACCOUNTS`, `PRIVATE_ACCOUNTS`); TK chưa khai và kỳ vắt hai quý
theo quy tắc sao kê chung. ACB chốt kỳ theo
ngày hiệu lực, nên giao dịch cuối tháng có thể nằm trong file tháng sau.

Parser PHP desktop được sinh từ đúng source Finance, không có bản parser viết riêng:

```sh
php tools/build-finance-statement-desktop.php --output=/path/to/DocSync/statement-parser
```

Chạy lệnh trong repo theme sau mỗi lần thay parser/domain, đồng bộ bundle cùng phiên bản site. DocSync kiểm manifest
và fingerprint trước khi đọc sao kê. Cần PHP CLI với mbstring, zip, XML. Chỉ XLSX/CSV ≤ 10 MB, 20.000 dòng,
XLSX giải nén ≤ 40 MB. Desktop kiểm mẫu/tài khoản/kỳ/số dư; gửi raw rows và bản gốc riêng tư. Server kiểm lại
raw rows, SHA và quyền, dùng bộ nhập hiện hữu. Bản gốc giữ ngoài webroot, tải cần quyền/PIN/nonce.
PDF/ảnh/XLS/ZIP hiện cần kế toán kiểm, chưa OCR. Bảng DocSync hiển thị 100 file gần nhất.

API dưới `/wp-json/ivar/v1/intake/bank-statements`:

- `GET /access`: chẩn đoán quyền và parser version, không mở file.
- `GET /sources`: chỉ nguồn có đường dẫn desktop thuộc chủ credential, kèm job mới nhất.
- `GET /preflight`: `source_id`, `file_id` tương đối, `force=0/1`; trả `exists/new/needs_identity/force_allowed`.
- `POST /run`: yêu cầu chạy nguồn đã bật; `POST /progress`: báo trạng thái/counts của đúng job chưa dừng.
- `POST` multipart: `file`, `sha256`, `source_id`, `file_id`, `revision`, `force`, `desktop_payload` JSON theo protocol `ivar_fin_statement_desktop/v1`.

Lỗi 403 `fin_statement_denied`: nếu `/intake/flows` thiếu hẳn `erp_bank_statements`, cần triển khai **cả hai file MU
App Password Guard** từ theme vào `wp-content/mu-plugins/` đúng cấu trúc. Pull theme chưa cập nhật MU.
Sau đó duyệt riêng **Nạp sao kê ngân hàng** cho user của credential DocSync trong Cài đặt ERP → Integrations →
Ứng dụng kết nối; user còn cần quyền import ngân hàng, nguồn thuộc chủ và tính năng `bank_import` đang bật.
Không tự cấp tất cả luồng. DocSync báo lỗi nguồn và dừng trước khi đọc file nếu thiếu quyền. Sửa xong đồng bộ nguồn
và bấm Chạy ngay. Mất mạng thử lại tối đa 4 lần, chưa được API xác nhận thì không đánh dấu đã nhập.

Triển khai theme schema 1.20, MU Guard và bundle desktop cùng nhau; restart app/watcher sau kiểm thử.
Chỉ báo khoản chưa khớp/thiếu hóa đơn để kế toán xử lý bù. Sao kê ghi Có là bằng chứng tiền về; tiền từ Hà Mạnh Tuấn
hoặc nộp tiền mặt được loại khỏi báo cáo này, vẫn giữ sổ.
