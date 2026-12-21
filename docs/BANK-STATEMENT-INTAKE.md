# Sao kê kế toán — nhiều nguồn

Điểm đích là **Kế toán → Import → Nạp sao kê mới**: file từ nguồn dùng cùng bộ nhập với tải tay,
xuất hiện trong **Các lượt import** và hàng đợi hiện có. Báo cáo tiền về/EIM đọc dữ liệu sau nhập.

Hai đường nhận file độc lập:

* **Google Drive → Kế toán trực tiếp trên server:** cấu hình tại Kế toán/Tài chính → Nguồn sao kê, dùng tài khoản
  Storage Link đã kết nối. Không dùng rclone hay máy cá nhân làm cầu nối. Mỗi thư mục Drive là một nguồn;
  thư mục con khai riêng. Nguồn mới mặc định tắt, quét lại mỗi 6 giờ và xử lý từng đợt trên cron server.
* **Nhiều thư mục trên máy → DocSync:** khai thư mục tuyệt đối tại Kế toán → Nguồn sao kê; mở `/bank-statements` trong app local, đồng bộ nguồn
  rồi cấp quyền đọc trên máy. Quét đệ quy 15 phút/lần trong watcher hiện hữu, file ổn định ít nhất 20 giây; tối đa 20 nguồn,
  2.000 file/nguồn. Nguồn lỗi không ngăn nguồn khác. Không dịch chuyển/xóa file gốc.

Nguồn máy dùng credential ERP hiện hữu của từng người (Workflows); phía site cần Application Password đã duyệt,
quyền ngân hàng và luồng riêng `erp_bank_statements`. API mới:
`POST /wp-json/ivar/v1/intake/bank-statements` multipart `file`, `sha256`, `source_id`, `file_id`, `revision`. Cấu hình được đọc qua
`GET /wp-json/ivar/v1/intake/bank-statements/sources` (chỉ nguồn DocSync của chủ credential).
Không có chế độ dựng nháp/phát hành hóa đơn trong luồng này.

XLSX/CSV ≤ 10 MB, tối đa 20.000 dòng; ERP kiểm kỳ, số dư và xác định tài khoản duy nhất từ nội dung, không đoán
theo tên thư mục. File trùng SHA trên cùng tài khoản trả `duplicate`; dòng chồng kỳ/Sepay dùng dedup ngân hàng chung.
PDF/ảnh/XLS/ZIP và file lớn cần kế toán kiểm tra, được hiện ở hàng cần xử lý. Không báo hoàn tất khi API chưa xác nhận.
Lỗi mạng thử lại tối đa 4 lần; lỗi quyền dừng để người vận hành xử lý rồi bấm Thử lại file lỗi.

`/bank-statements` hiện tổng trạng thái và 100 file gần nhất, tìm trong phạm vi đã nêu. Kết quả xử lý có ID lượt nhập
ERP để mở tab Import kiểm tra. Trạng thái nguồn/quét và kết quả giao nhận riêng; app hiển thị không đồng nghĩa watcher
đang chạy. Nguồn mới được lưu tắt; bật khi ERP/guard đã triển khai và tài khoản ngân hàng có số TK nhận diện.

Báo cáo ở ERP Tài chính → Tiền về & hóa đơn. Nguồn GHTK/Viettel/Shopee/GHN/Khác; loại tiền từ Hà Mạnh Tuấn
và nộp tiền mặt khỏi báo cáo, không loại khỏi sổ. GHTK có bằng chứng shop/ngày/tiền ròng mới đối chiếu tự động;
các nguồn khác cần liên kết/chứng từ phù hợp. Chỉ cảnh báo thiếu HĐ để kế toán xử lý bù.

Triển khai cần đồng bộ theme Finance (schema 1.19), MU App Password Guard, EIM và Storage Link trước khi bật nguồn;
DocSync cần restart app và watcher sau khi code đã được kiểm tra. Không cần tạo service mới.

Nguồn DocSync cũng cấu hình tại Kế toán. Trên máy chọn **Đồng bộ nguồn Kế toán**, rồi cấp quyền đọc cho nguồn
trên đúng máy. Nguồn cũ giữ lịch sử/cho phép đọc; đồng bộ theo đúng đường dẫn để liên kết mã nguồn server.
Nguồn chưa liên kết hoặc đã tắt ở Kế toán không được gửi. Cấu hình hết hạn mà không đồng bộ được thì dừng gửi;
server kiểm lại mã nguồn, enabled và chủ credential cho từng upload. Không còn tạo/sửa đường dẫn nguồn ở máy.
Server lưu bản gốc riêng tư ngoài webroot, liên kết lượt nhập; EIM chỉ dùng dữ liệu ngân hàng qua API.
