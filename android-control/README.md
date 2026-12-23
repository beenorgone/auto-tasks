# Android Control

Ứng dụng Ubuntu điều khiển điện thoại Android qua USB bằng chuột/bàn phím, cùng CLI dành cho AI. Có bảng điều khiển desktop và giao diện Chrome chạy riêng trên máy tính này, không dùng dịch vụ đám mây hay cần phiên chat đang mở.

## Mở trong Chrome hoặc cửa sổ riêng

Menu ứng dụng Ubuntu có hai mục độc lập:

- **Android Control**: cửa sổ app chứa toàn bộ màn hình điện thoại, khung AI và công cụ; không có thanh địa chỉ Chrome.
- **Android Control — USB Manager**: bảng quản lý USB và scrcpy cũ, vẫn theo dõi USB khi đăng nhập.
- **Android Control — Chrome**: mở tab trong Chrome đang sử dụng. Launcher không chỉ định profile, không tạo user-data-dir mới và không dùng profile Playwright để chạy hằng ngày.

Giao diện Chrome có nút **Mở màn hình trong Chrome** để chạm, kéo, cuộn, gõ ngay trong tab; nút **Mở cửa sổ scrcpy riêng** để dùng cửa sổ độc lập. Chuyển chế độ sẽ kết thúc phiên trước, mỗi điện thoại có một chủ phiên để tránh thao tác xung đột và giảm tải.

Màn hình điều khiển dùng tối đa chiều cao cửa sổ và phần chiều rộng còn lại bên trái, giữ đúng tỷ lệ khi xoay máy. Công cụ nằm ở cột phải và cuộn riêng; nhóm **Lệnh AI & tái sử dụng** và **Gỡ lỗi USB & kết nối** có thể thu gọn. Dùng **Ẩn công cụ** để mở rộng vùng xem hoặc **Toàn màn hình** để chỉ xem vùng điều khiển (Esc để thoát). Trên điện thoại/màn hình hẹp, công cụ chuyển xuống dưới để giữ vùng xem lớn.

**Gõ trực tiếp:** chạm vào ô nhập trên hình điện thoại rồi gõ bằng bàn phím máy tính. Nút trên màn hình đổi thành **Bàn phím đã nối**. Hỗ trợ ký tự thường, bộ gõ tiếng Việt/IME, Backspace, Delete, Ctrl+A và Ctrl+V. Bộ gõ tiếng Việt có thể chốt theo từ (thường khi nhấn Space); ứng dụng chỉ gửi chữ đã chốt, không gửi Enter dùng để chốt IME. Enter ngoài IME hoạt động theo ứng dụng đang mở và có thể gửi tin. Sau khi dùng cột công cụ, bấm **Gõ trực tiếp** để nối lại bàn phím vào ô đang chọn trên điện thoại. Nội dung tạm của bộ gõ được xóa sau khi gửi hoặc mất focus.

Vùng **Nhập tiếng Việt vào điện thoại** nhận Unicode, dùng clipboard của scrcpy để dán vào ô bạn đang chọn. Chạm đúng ô trên điện thoại rồi bấm Dán; không tự Enter/gửi tin. Nội dung vùng soạn chỉ tồn tại trong tab, không lưu xuống đĩa. Cửa sổ scrcpy riêng dùng thao tác Alt+V như hướng dẫn bên dưới.

Giao diện web chỉ lắng nghe `127.0.0.1:17863`; chỉ mở bằng launcher để cấp mã phiên. Không cần chép đường dẫn có mã phiên cho người khác. Mã mở phiên nằm trong fragment rồi được xóa khỏi thanh địa chỉ; cookie HttpOnly/SameSite=Strict và kiểm tra Host/Origin bảo vệ API/WebSocket. Không mở ra LAN, không ghi video hoặc đồng bộ clipboard tự động. Đóng tab sẽ ngắt phiên trong tab; cửa sổ scrcpy riêng tồn tại đến khi đóng cửa sổ hoặc bấm Dừng.

Cài phần Chrome trên máy khác bằng `/usr/bin/python3 install.py --web`. Phần web dùng môi trường `.venv` riêng và `requirements-web.txt`; cần Chrome hỗ trợ WebCodecs H.264. Nếu trình duyệt không giải mã được, dùng cửa sổ scrcpy riêng. Nếu tab bị chặn phiên, đóng cửa sổ/tab đang điều khiển rồi thử lại.

## Mở và dùng lại

1. Tìm **Android Control** trong danh sách ứng dụng Ubuntu.
2. Cắm cáp USB có truyền dữ liệu. Bật Gỡ lỗi USB, mở khóa điện thoại và cho phép máy tính này.
3. Cửa sổ điện thoại tự mở khi máy đã được cấp quyền. Nếu có nhiều máy, chọn đúng máy trong bảng điều khiển.
4. Dùng chuột để chạm/cuộn, bàn phím để gõ. Nút Zalo/Lark/Telegram chỉ mở ứng dụng, không gửi tin.
5. Soạn tiếng Việt bằng bộ gõ trên máy tính, sao chép nội dung, chọn đúng ô trên điện thoại rồi **Alt+V** để dán. **Ctrl+V** cũng được scrcpy hỗ trợ ở chế độ bàn phím SDK; Alt+V là lệnh dán rõ ràng. Kiểm tra người nhận/nội dung rồi tự bấm Gửi.

**Alt+H** về màn hình chính, **Alt+B** quay lại, **Alt+F** toàn màn hình. Không giữ Alt khi gõ thông thường. Nội dung clipboard không đồng bộ tự động; chỉ chuyển khi bạn chủ động dán. Phiên không ghi âm, không chuyển âm thanh, không ghi màn hình.

Tự khởi động bộ theo dõi USB khi đăng nhập Ubuntu đã được cài. Đóng bảng điều khiển bằng X sẽ ẩn bảng, bộ theo dõi tiếp tục chạy; mở Android Control lần nữa để hiện lại. **Thoát hoàn toàn** dừng cả bộ theo dõi và các cửa sổ do ứng dụng mở. Đóng cửa sổ điện thoại không tự mở lại cho tới lần cắm USB tiếp theo hoặc bấm Mở màn hình.

Thiết lập mặc định để giảm nhiệt: video tối đa 1280 px, 30 FPS, 4 Mbps, không truyền âm thanh trừ khi chủ động bật **Nghe trên máy tính**. Có tùy chọn tắt màn hình vật lý trong lúc điều khiển; mặc định không bật. Ứng dụng không đổi sạc, hiệu năng, quyền app, lịch trình hay tối ưu pin của điện thoại.

## Cài đặt nhanh từ máy tính

Mở nhóm **Cài đặt nhanh điện thoại** trong cột phải của Chrome, hoặc bấm **Cài đặt nhanh** trong app desktop. Có độ sáng tự động/thủ công, thời gian tắt màn hình, âm lượng chuông và đa phương tiện, rung khi đổ chuông, sạc nhanh/siêu nhanh có dây và tăng cường xử lý.

Ứng dụng đọc trạng thái khi mở nhóm, không tự ghi khi kéo thanh hoặc đánh dấu. Bấm **Áp dụng** của từng nhóm để ghi những mục đã đổi; sau đó trạng thái được đọc lại để xác nhận. **Đọc lại** lấy trạng thái mới; đọc thường được lưu đệm ngắn để giảm tải ADB. Mục điện thoại không hỗ trợ bị khóa. Độ sáng thủ công bị khóa khi đang chọn tự động.

Nếu Android chặn thay đổi âm lượng vì Im lặng/Không làm phiền, giao diện báo lỗi và không tự đổi chế độ âm thanh. Tạm tắt USB debugging vẫn dùng hộp thoại riêng; API cài đặt nhanh không nhận lệnh tùy ý, không tắt Wi-Fi/Bluetooth, không reset máy hay sửa tài khoản.

## Tạm tắt USB debugging để dùng ứng dụng trên điện thoại

Trong bảng điều khiển, chọn đúng điện thoại rồi bấm **Tạm tắt USB debugging → Tắt và ngắt điều khiển**. Ứng dụng đóng phiên scrcpy, đánh thức điện thoại, mở Tùy chọn nhà phát triển và gửi lệnh tắt Gỡ lỗi USB. Đây là thay đổi cài đặt chỉ thực hiện khi bạn bấm xác nhận, không chạy tự động lúc kết nối.

Khi kết nối biến mất, bảng hiển thị **Đã ngắt USB**, không báo lỗi mất cáp thông thường và không thử mở lại scrcpy liên tục. Việc ngắt kết nối không tự chứng minh cài đặt đã tắt, nên hãy kiểm tra công tắc Gỡ lỗi USB trên điện thoại. Nếu lệnh không hoàn tất và USB vẫn còn kết nối sau 20 giây, ứng dụng trở lại trạng thái sẵn sàng để bạn thử lại. Trạng thái chờ được lưu khi đóng/mở ứng dụng.

Để điều khiển lại: mở khóa điện thoại → **Cài đặt → Tùy chọn nhà phát triển → bật Gỡ lỗi USB**, chọn Cho phép nếu được hỏi. Android Control tự nhận lại; nếu đã tắt tự mở màn hình, bấm Mở màn hình điện thoại. Có nút **Hướng dẫn bật lại** ngay cạnh nút tạm tắt.

Không có bật lại từ máy tính hay hẹn giờ bật lại: [ADB qua USB cần Gỡ lỗi USB được bật](https://developer.android.com/tools/adb). Ứng dụng không chuyển sang Wi-Fi để giữ quyền điều khiển, không tắt toàn bộ Tùy chọn nhà phát triển hoặc vượt kiểm tra của ứng dụng khác. Một số ứng dụng kiểm tra thêm chế độ nhà phát triển hay điều kiện bảo mật khác; tính năng này chỉ tắt USB debugging, không bảo đảm mọi ứng dụng sẽ chấp nhận.

## CLI cho AI

Chạy từ thư mục này bằng `/usr/bin/python3 cli.py ...`:

```bash
./android-control devices
./android-control open lark
./android-control snapshot
./android-control tap --token TOKEN_FROM_SNAPSHOT --node 4
./android-control snapshot
./android-control text --token NEW_TOKEN 'hello world'
./android-control snapshot
./android-control key --token NEW_TOKEN back
./android-control snapshot
./android-control scroll --token NEW_TOKEN up
./android-control screenshot /tmp/android-screen.png
./android-control mirror
```

Thêm `--serial SERIAL` **trước** tên lệnh nếu có nhiều điện thoại. `open` nhận các tên zalo/lark/telegram/settings hoặc package Android. Chỉ chọn thiết bị USB được xác nhận bằng `adb devices -l`; không kết nối Wi-Fi tự động.

`snapshot` trả JSON gồm package đang hiển thị, phần tử và token. `tap` dùng ID phần tử từ snapshot, không nhận tọa độ tùy ý. Trước hành động, CLI đọc lại giao diện và so sánh hash toàn màn hình. Token hết hạn sau 60 giây và chỉ dùng một lần, kể cả khi lệnh thất bại. Nếu giao diện thay đổi, lệnh bị chặn: **đọc snapshot mới**, không lặp bấm theo tọa độ cũ.

`text` chỉ nhập ASCII một dòng vào EditText đang focus; không tự Enter hoặc gửi tin. Unicode dùng cửa sổ scrcpy và clipboard. Đây là giới hạn hiện tại của CLI, không cài bàn phím/phần mềm trợ giúp lên điện thoại. AI có thể chọn nút Gửi bằng `tap` khi được người dùng giao rõ người nhận và nội dung; ứng dụng không có cơ chế gửi hàng loạt hay tự đoán người nhận.

Khi AI thao tác, để điện thoại yên, tránh sử dụng song song. Kiểm tra giao diện giúp giảm nhầm lẫn nhưng vẫn có khoảng thời gian rất ngắn giữa kiểm tra và chạm; không bảo đảm loại bỏ hoàn toàn việc màn hình đổi đúng lúc đó. Nếu có chuyển động/lỗi đọc XML, dừng và đọc lại. Không gửi tin thật để kiểm thử.

## Cài đặt và kiểm tra

Yêu cầu: Linux x86_64, `/usr/bin/python3` với PyGObject GTK3, phiên desktop, cáp USB. Máy này đã có các thành phần GTK. Cài trên máy khác: `sudo apt install python3-gi gir1.2-gtk-3.0`.

```bash
/usr/bin/python3 install.py
/usr/bin/python3 app.py
/usr/bin/python3 -m unittest test_core test_app test_phone_settings -v
.venv/bin/python -m unittest test_web -v
```

Installer tải scrcpy chính thức v5.1 từ [Genymobile/scrcpy](https://github.com/Genymobile/scrcpy/releases/tag/v5.1), kiểm tra SHA-256 đã pin trong mã và cài riêng dưới `~/.local/state/android-control/runtime`. Không thay scrcpy/ADB toàn hệ thống. Cả GUI và CLI dùng ADB đi kèm runtime để tránh xung đột phiên bản. Bản Snap hiện có trên máy dừng ADB server khi thoát, vì vậy launcher này tránh bản Snap.

Shortcut desktop: `~/.local/share/applications/android-control.desktop`. Tự khởi động: `~/.config/autostart/android-control.desktop`. Bỏ tự khởi động bằng cách xóa riêng file autostart; mã nguồn và launcher vẫn còn. Thư mục state lưu preferences và hash token (không lưu XML/nội dung tin), quyền file riêng cho người dùng. Ảnh chụp chỉ lưu khi gọi `screenshot`; lệnh không ghi đè file có sẵn. Nhật ký scrcpy chỉ lưu thông tin kết nối/kỹ thuật, được ghi đè mỗi phiên.

## Sự cố và giới hạn

- **Unauthorized / Cần cho phép:** mở khóa, cho phép gỡ lỗi USB. Nếu Auto Blocker chặn, cần tắt nó khi dùng điều khiển. Có thể bật lại sau phiên; điều khiển sẽ không tiếp tục khi USB debugging bị chặn.
- **Không thấy máy:** thử cáp dữ liệu/cổng USB khác, mở CLI `devices`.
- **Màn hình đen ở ứng dụng bảo mật:** một số màn hình ngân hàng/DRM/Secure Folder chặn chụp/điều khiển. Không tìm cách vượt chặn.
- **CLI snapshot thất bại:** khóa màn hình, UI tùy biến hoặc animation có thể khiến UIAutomator không đọc được. Dùng cửa sổ trực tiếp hoặc thử lại khi giao diện ổn định.
- **Không có quyền gửi tin tự động mặc định:** cắm USB không chạy kịch bản nhắn tin. Người dùng điều khiển thủ công hoặc giao yêu cầu cụ thể cho AI trong một phiên làm việc.
- Không có cam kết rằng việc dùng công cụ điều khiển không ảnh hưởng chính sách bên thứ ba. Không sửa APK, giả lập danh tính hay vượt xác thực.

Tài liệu scrcpy: [bàn phím](https://github.com/Genymobile/scrcpy/blob/master/doc/keyboard.md), [phím tắt](https://github.com/Genymobile/scrcpy/blob/master/doc/shortcuts.md).

## AI cạnh màn hình

Khung **Trợ lý thao tác** nằm ngay cạnh màn hình điện thoại, độc lập với thanh cài đặt. Khi ẩn công cụ hoặc mở toàn màn hình, khung AI vẫn nằm trong vùng điều khiển. Màn hình hẹp chuyển khung xuống dưới. Ô yêu cầu chỉ tồn tại trong tab; **Chép yêu cầu cho AI** không gọi dịch vụ AI và không chạy lệnh trên điện thoại. Dán yêu cầu vào phiên AI đang sử dụng; các lệnh CLI có thể mở từ nhóm bên dưới.

## Chuyển giữa app và Chrome

Launcher **Android Control** chạy `web_launch.py --app`, dùng chế độ cửa sổ app của Chrome trên profile thường dùng. **Android Control — Chrome** mở tab thường. Cả hai dùng cùng máy chủ cục bộ và cùng tính năng. Nút **Chuyển sang app / Chuyển sang Chrome** trên đầu giao diện bàn giao phiên video hiện tại và mở lại đúng điện thoại ở cửa sổ đích. Không bật USB qua Wi-Fi. Chỉ một cửa sổ điều khiển một điện thoại mỗi lần. Cửa sổ nguồn vẫn mở để bạn giữ bản nháp và tự đóng khi sẵn sàng; bản nháp, trạng thái đọc màn hình và tiến độ quy trình không được chuyển. Quy trình và phím tắt đã lưu dùng chung qua localStorage của profile Chrome. Dừng quy trình/chờ chuyển tệp hoàn tất trước khi đổi cửa sổ.

## Thao tác nhanh, quy trình và chuyển tệp

- Thanh ngay trên màn hình mobile có Back, Home, app gần đây, tăng/giảm âm lượng, xoay màn hình và màn hình vật lý. Điều khiển yêu cầu phiên video đang mở.
- **Phím tắt** dùng Alt+Shift+B/H/R cho Back/Home/gần đây, 1/2/3 mở Lark/Zalo/Telegram, K nối bàn phím. Có thể đổi ký tự và khôi phục mặc định. Phím tắt không chạy khi con trỏ ở ô nhập để tránh xung đột IME.
- **Quy trình thao tác** cho phép xếp tối đa 20 bước mở app, điều hướng hoặc đọc màn hình; lưu tối đa 20 quy trình trên máy này. Bấm **Bắt đầu**, để điện thoại yên và xác nhận từng bước. Mỗi thao tác kiểm tra token màn hình một lần, hết hạn sau 60 giây; đổi app ngoài dự kiến sẽ dừng. Dừng không hoàn tác bước đã gửi. Không ghi/lặp tọa độ, không tự soạn/gửi tin, không có bước shell tùy ý.
- **Đọc màn hình cho AI** đọc UI khi bấm, hiển thị để kiểm tra. **Chép yêu cầu cho AI** đưa cả trạng thái tham khảo vào clipboard nếu đã đọc; không tự gọi mô hình AI. Nội dung chỉ ở RAM/tab, có nút xóa; trạng thái cũ không được dùng để thực thi. Trang mật khẩu/khóa/capture bị chặn không được vượt qua.
- **Chuyển tệp vào điện thoại** nhận một tệp mỗi lần, tối đa 100 MB. Chọn hoặc kéo thả rồi bấm chuyển. Tệp vào `Download/Android-Control/` với tiền tố ngẫu nhiên tránh ghi đè. Không tự mở/tự gửi tệp trong Zalo/Lark. Tệp tạm trên máy tính được xóa sau khi hoàn tất hoặc lỗi. Nếu ngắt USB khi đang chuyển, kiểm tra tệp dở trên điện thoại trước khi thử lại.

Giao thức xoay màn hình dùng [control message của scrcpy v5.1](https://github.com/Genymobile/scrcpy/blob/v5.1/app/src/control_msg.h), cùng phiên USB hiện tại.

### Icon riêng của cửa sổ app

Cửa sổ app dùng đường dẫn ổn định `/android-control/`, favicon PNG/SVG và định danh launcher riêng để dock/Alt+Tab nhận **Android Control**, giữ profile Chrome đang dùng. Installer đăng ký `StartupWMClass` cho X11 và desktop aliases tương ứng profile cho Wayland; không đổi cấu hình hay tạo profile Chrome mới. Cửa sổ đã mở bằng đường dẫn cũ cần đóng rồi mở lại để nhận định danh mới. Tham khảo [cách Chromium đặt định danh cửa sổ](https://chromium.googlesource.com/chromium/src/+/HEAD/chrome/browser/shell_integration_linux.cc) và [tên desktop shortcut](https://chromium.googlesource.com/chromium/src/+/refs/heads/lkgr/chrome/browser/web_applications/os_integration/web_app_shortcut_linux.cc).

## Video nổi Picture-in-Picture (PiP)

1. Mở màn hình điện thoại trong Android Control (tab Chrome hoặc cửa sổ app).
2. Mở YouTube/trình phát video trên điện thoại, chọn video và bật toàn màn hình ngang nếu muốn khung video lớn.
3. Bấm **PiP** trên đầu màn hình điều khiển. Kéo/đổi kích thước cửa sổ nổi, rồi chuyển sang công việc khác hoặc thu nhỏ app gốc. Giữ app/tab gốc mở; đóng tab, ngắt USB, đổi thiết bị hoặc chuyển cửa sổ sẽ đóng PiP.
4. Cửa sổ nổi có phát/tạm dừng, âm lượng và **Về app**. Đóng PiP vẫn giữ phiên màn hình chính. PiP chỉ hiển thị, không chuyển chạm từ hình nổi vào app điện thoại.

Mặc định âm thanh phát trên điện thoại. Chọn **Nghe trên máy tính** ở nhóm **Video nổi** hoặc nút âm thanh trong PiP để chuyển toàn bộ âm thanh đầu ra của điện thoại sang máy tính. Loa điện thoại có thể im lặng; bấm trả âm thanh về điện thoại để tắt chuyển. Không thu microphone, không ghi âm/video, không tự bật khi mở PiP. Tiến trình âm thanh dừng khi phiên video kết thúc hoặc máy chủ đóng. Âm thanh/hình có thể có độ trễ khác nhau; ứng dụng chặn capture có thể không phát được âm thanh.

PiP hiển thị màn hình hiện tại, bao gồm thông báo nếu xuất hiện; chuyển app trên điện thoại sẽ đổi nội dung PiP. Không tự bật Không làm phiền hay thay đổi cài đặt thông báo. Dùng [Document Picture-in-Picture của Chrome](https://developer.chrome.com/docs/web-platform/document-picture-in-picture) để có cửa sổ nổi và nút riêng; trình duyệt cũ có thể dùng video PiP cơ bản. Luồng hình USB dùng lại phiên đang mở, chỉ vẽ thêm khi PiP hoạt động; không quay/giải mã thêm một luồng video.

**Netflix và video DRM:** có thể chỉ thấy khung đen vì nội dung không cho phép phản chiếu. PiP không bỏ qua DRM/FLAG_SECURE. Khi bị chặn, dùng Netflix/trình phát chính thức trên máy tính. Xem [giới hạn Netflix của scrcpy](https://github.com/Genymobile/scrcpy/issues/5405) và [âm thanh scrcpy v5.1](https://github.com/Genymobile/scrcpy/blob/v5.1/doc/audio.md).

### PiP bị cửa sổ khác che trên GNOME/Wayland

Một số phiên GNOME/Wayland không giữ PiP của Chrome trên cùng dù đã dùng đúng API. Cài tiện ích GNOME [PiP on top](https://extensions.gnome.org/extension/4691/pip-on-top/) để hệ thống ghim cửa sổ PiP:

```bash
/usr/bin/python3 desktop_pip.py --install
```

GNOME hiện hộp thoại xác nhận **Cài đặt** rồi tải phiên bản tương thích từ kho Extensions. Không cần khởi động lại Chrome hay đăng xuất nếu cài qua lệnh này. Tiện ích áp dụng cho các cửa sổ PiP được nhận diện, kể cả PiP của ứng dụng khác. Tắt bằng `gnome-extensions disable pip-on-top@rafostar.github.com` nếu muốn bỏ cơ chế tự ghim.

Trên GNOME/Wayland, Android Control ưu tiên video PiP chuẩn vì Chrome dùng tên app gốc cho Document PiP; tiện ích không nhận diện đúng cửa sổ này. Video PiP chuẩn có tiêu đề được tiện ích hỗ trợ. Nút âm thanh vẫn dùng ở giao diện chính. Các môi trường khác giữ Document PiP với nút điều khiển riêng. Giao diện đọc trạng thái hỗ trợ ghim, báo rõ khi chưa bật; không tự cài tiện ích hoặc tự bật quyền từ trang web. Tạm thời có thể dùng menu cửa sổ PiP (Alt+Space) → **Always on Top / Luôn ở trên cùng**. Đọc [giới hạn Chromium/Wayland](https://nickdiego.dev/blog/chromium-ozone-wayland-the-last-mile-stretch/).

## Nhóm mở nhanh app

Thanh bên dưới view-actions có **Chat Apps** (Lark, Zalo số 2, Zalo số 1, Telegram) và **Media** (YouTube, YT Music, Spotify). Bấm từng app để mở trên điện thoại đang chọn; không mở cả nhóm cùng lúc. **⚙ Nhóm app** mở cài đặt: thêm/xóa nhóm và app, sửa tên nút, package và Android user ID, rồi bấm **Lưu nhóm app**. Tối đa 8 nhóm, 12 app mỗi nhóm; cấu hình lưu trong localStorage của profile Chrome hiện tại. Nút Mặc định chỉ nạp bản nháp, cần Lưu để áp dụng.

Zalo số 1 dùng user 0; Zalo số 2 dùng `dual`, tự nhận diện profile có tên Dual/Dual Messenger. Nếu firmware không cung cấp tên phù hợp, cần điền user ID thực của bản nhân đôi trong settings; ứng dụng báo lỗi thay vì mở nhầm user 0. Không hỗ trợ vượt giới hạn profile/Secure Folder. App chưa cài hoặc bị Android chặn sẽ báo lỗi.

## Lưu tệp / ảnh về máy tính

Bấm **↓ Lưu tệp / ảnh** trên thanh màn hình, hoặc mở nhóm cùng tên trong cột công cụ. Chọn Download, DCIM, Pictures, Documents, Movies hoặc Music, rồi **Đọc thư mục**. Bấm thư mục con để mở, bấm tệp để chọn, sau đó **Lưu tệp đã chọn**. Danh sách có 200 mục mỗi trang, nút **Trang tệp tiếp** khi còn mục. Đổi thư mục gốc và bấm Đọc thư mục để quay lại trang đầu. **Lưu ảnh màn hình** tải PNG của màn hình hiện tại khi bạn chủ động bấm; nội dung bảo vệ vẫn tuân theo giới hạn chụp của Android.

Tệp được sao chép qua USB, tối đa 100 MB mỗi tệp, rồi chuyển tới trình tải xuống của Chrome. Vị trí lưu theo cấu hình tải xuống của Chrome; xem bằng Ctrl+J. Thao tác Lưu giữ nguyên tệp gốc, không tự mở tệp và không đọc thư mục riêng app/Secure Folder. Với ảnh hoặc tài liệu trong Lark/Zalo, trước tiên dùng Lưu/Tải xuống trong ứng dụng để đưa vào thư mục dùng chung. Tệp tạm trên máy tính được xóa sau khi hoàn tất hoặc lỗi; danh sách tệp chỉ giữ trong tab.

### Xem trước và xóa

Mỗi tệp có nút **Xem** và **Xóa**; thư mục có nút **Xóa** bên cạnh nút mở. Chọn tệp rồi bấm **Xem trước** cũng được. Preview hỗ trợ PNG/JPEG/GIF/WebP/BMP, PDF, văn bản UTF-8 (TXT/MD/CSV/JSON/XML/YAML/log/mã nguồn), MP4/WebM và âm thanh MP3/M4A/WAV/OGG nếu Chrome hỗ trợ codec. Giới hạn preview là 20 MB, riêng văn bản 1 MB. HTML, SVG, Office và định dạng khác cần tải về để mở. Preview chỉ tải khi bấm, nội dung nằm trong bộ nhớ tab; đóng preview sẽ giải phóng URL/media, tệp tạm máy chủ được dọn sau mỗi yêu cầu.

**Xóa** hiển thị đúng đường dẫn, kiểm tra lại mục và yêu cầu bấm **Xóa vĩnh viễn**. Xóa thư mục bao gồm toàn bộ nội dung và không có thùng rác/hoàn tác. Không cho xóa các thư mục gốc Download/DCIM/Pictures/Documents/Movies/Music hoặc xóa qua đường dẫn liên kết. Xác nhận gắn với thiết bị và đường dẫn, dùng một lần, hết hạn sau 60 giây. Nếu mục đã thay đổi hoặc hết hạn, đọc lại và xác nhận lại. Không có thao tác xóa tự động.
