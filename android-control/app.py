#!/usr/bin/python3
"""Android Control desktop: local USB dashboard and scrcpy lifecycle."""
import concurrent.futures
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gio, GLib, Gtk, Gdk
import core

CSS = b'''
window { background: #f5f7fb; color: #1d2939; }
label { font-family: Sans; font-size: 14px; }
.title { font-size: 25px; font-weight: bold; }
.muted { color: #667085; }
.card { background: white; border: 1px solid #e4e7ec; border-radius: 12px; padding: 14px; }
.step { font-size: 13px; color: #667085; }
.active { background: #e8f0fe; border-color: #4285f4; }
button { border-radius: 8px; padding: 8px 15px; }
button.primary { background: #1a73e8; color: white; border-color: #1a73e8; }
.help { font-size: 13px; color: #475467; }
'''


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id='local.androidcontrol.USB', flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.worker = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        self.busy = False
        self.mirrors = {}
        self.mirror_leases = {}
        self.seen = set()
        self.retry_after = {}
        self.stopped = set()
        self.current_devices = []
        self.preferences = {'auto_open': True, 'screen_off': False}
        self.held = False
        self.closing = False
        self.pause_pending = False
        self.paused_usb = None
        try:
            self.preferences.update(json.loads((core.DATA / 'preferences.json').read_text()))
        except (OSError, ValueError):
            pass
        saved_pause = self.preferences.get('paused_usb')
        if (isinstance(saved_pause, dict) and isinstance(saved_pause.get('serial'), str)
                and isinstance(saved_pause.get('requested_at'), (int, float))):
            self.paused_usb = saved_pause

    def do_activate(self):
        if hasattr(self, 'window'):
            self.window.present(); return
        self.hold(); self.held = True
        css = Gtk.CssProvider(); css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window = Gtk.ApplicationWindow(application=self)
        self.window.set_title('Android Control')
        self.window.set_default_size(860, 740)
        self.window.connect('delete-event', self.hide_window)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_border_width(24)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(box); self.window.add(scroll)
        self.add_label(box, 'Android Control', 'title')
        self.add_label(box, 'Cắm USB → cho phép kết nối → mở màn hình → thao tác', 'muted')
        steps = Gtk.Box(spacing=10); box.pack_start(steps, False, False, 0)
        self.steps = []
        for name in ['1 · Kết nối USB', '2 · Cho phép', '3 · Sẵn sàng', '4 · Điều khiển', '5 · Tạm tắt debug']:
            card = Gtk.Box(); card.get_style_context().add_class('card')
            self.add_label(card, name, 'step'); steps.pack_start(card, True, True, 0); self.steps.append(card)
        self.status = self.add_label(box, 'Đang tìm điện thoại…')
        self.device_combo = Gtk.ComboBoxText(); box.pack_start(self.device_combo, False, False, 0)
        self.device_combo.connect('changed', lambda *_: self.update_buttons())
        actions = Gtk.Box(spacing=10); box.pack_start(actions, False, False, 0)
        self.open_button = self.button(actions, 'Mở màn hình điện thoại', self.open_selected, True)
        self.stop_button = self.button(actions, 'Dừng điều khiển', self.stop_selected)
        self.button(actions, 'Kiểm tra lại', lambda *_: self.poll())
        self.button(actions, 'Mở trên Chrome', self.open_chrome)
        self.button(actions, 'Mở toàn bộ app', self.open_dashboard)
        self.button(actions, 'Cài đặt nhanh', self.open_quick_settings)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.get_style_context().add_class('card'); box.pack_start(card, False, False, 0)
        self.add_label(card, 'Mở nhanh ứng dụng')
        apps = Gtk.Box(spacing=8); card.pack_start(apps, False, False, 0)
        self.app_buttons = []
        for label, package in [('Zalo', 'zalo'), ('Lark', 'lark'), ('Telegram', 'telegram'), ('Cài đặt', 'settings')]:
            self.app_buttons.append(self.button(apps, label, lambda _, p=package: self.open_app(p)))
        pause_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        pause_card.get_style_context().add_class('card'); box.pack_start(pause_card, False, False, 0)
        self.add_label(pause_card, 'Dùng ứng dụng yêu cầu tắt USB debugging')
        pause_actions = Gtk.Box(spacing=10); pause_card.pack_start(pause_actions, False, False, 0)
        self.pause_button = self.button(pause_actions, 'Tạm tắt USB debugging', self.confirm_pause_usb)
        self.button(pause_actions, 'Hướng dẫn bật lại', self.show_resume_help)
        self.add_label(pause_card, 'Tắt gỡ lỗi sẽ ngắt điều khiển. Bật lại trực tiếp trên điện thoại:\n'
                       'Cài đặt → Tùy chọn nhà phát triển → Gỡ lỗi USB.', 'help')
        self.auto = Gtk.CheckButton(label='Tự mở màn hình khi cắm lại điện thoại đã cấp quyền')
        self.auto.set_active(bool(self.preferences['auto_open'])); box.pack_start(self.auto, False, False, 0)
        self.off = Gtk.CheckButton(label='Tắt màn hình vật lý khi bắt đầu điều khiển để giảm nhiệt')
        self.off.set_active(bool(self.preferences['screen_off'])); box.pack_start(self.off, False, False, 0)
        self.auto.connect('toggled', self.save_preferences); self.off.connect('toggled', self.save_preferences)
        self.add_label(box, 'Nhắn tin tiếng Việt: soạn trên máy tính, sao chép → đặt con trỏ đúng ô trên điện thoại → Alt+V.\n'
                       'Bạn tự kiểm tra người nhận và bấm Gửi trong cửa sổ điện thoại.\n'
                       'Alt+H: màn hình chính · Alt+B: quay lại · Alt+F: toàn màn hình.', 'help')
        self.add_label(box, 'AI: dùng cli.py devices / snapshot / open / tap / text / scroll / screenshot.\n'
                       'Mỗi thao tác dùng snapshot mới; nếu màn hình thay đổi, lệnh bị chặn.\n'
                       'Không mở cổng mạng. Không lưu nội dung tin nhắn hay ghi màn hình tự động.', 'help')
        self.detail = self.add_label(box, '', 'help')
        footer = Gtk.Box(spacing=10); box.pack_end(footer, False, False, 0)
        self.button(footer, 'Xem hướng dẫn', self.show_help)
        self.button(footer, 'Thoát hoàn toàn', self.quit_all)
        self.window.show_all()
        if '--background' in sys.argv: self.window.hide()
        self.poll(); GLib.timeout_add_seconds(3, self.poll)

    def do_startup(self):
        Gtk.Application.do_startup(self)
        release = Gio.SimpleAction.new('release-control', None)
        release.connect('activate', lambda *_: self.release_for_browser())
        self.add_action(release)

    def add_label(self, box, text, cls=None):
        label = Gtk.Label(label=text); label.set_xalign(0); label.set_line_wrap(True)
        if cls: label.get_style_context().add_class(cls)
        box.pack_start(label, False, False, 0); return label

    def button(self, box, text, callback, primary=False):
        button = Gtk.Button(label=text); button.connect('clicked', callback)
        if primary: button.get_style_context().add_class('primary')
        box.pack_start(button, False, False, 0); return button

    def hide_window(self, *_):
        self.window.hide(); return True

    def save_preferences(self, *_):
        self.preferences = core.update_preferences({'auto_open': self.auto.get_active(),
                            'screen_off': self.off.get_active(), 'paused_usb': self.paused_usb})

    def selected(self):
        serial = self.device_combo.get_active_id()
        if not serial: raise core.ControlError('Chưa chọn điện thoại USB đã cấp quyền.')
        return serial

    def update_buttons(self):
        serial = self.device_combo.get_active_id()
        running = serial in self.mirrors and self.mirrors[serial].poll() is None
        paused = self.paused_usb is not None and self.paused_usb['serial'] == serial
        self.open_button.set_sensitive(bool(serial) and not running and not paused)
        self.stop_button.set_sensitive(bool(running))
        self.pause_button.set_sensitive(bool(serial) and self.paused_usb is None and not self.pause_pending)
        for button in self.app_buttons: button.set_sensitive(bool(serial) and not paused)

    def poll(self):
        if self.closing: return False
        if self.busy: return True
        self.busy = True
        future = self.worker.submit(core.devices)
        future.add_done_callback(lambda f: GLib.idle_add(self.received_devices, f))
        return True

    def received_devices(self, future):
        if self.closing: return False
        self.busy = False
        try: found = future.result()
        except Exception as exc:
            self.status.set_text('Không đọc được ADB. Kiểm tra cáp và chạy install.py.'); self.detail.set_text(str(exc)); return False
        previous = self.device_combo.get_active_id()
        signature = [(d['serial'], d['state'], d['model']) for d in found]
        if signature != self.current_devices:
            self.current_devices = signature
            self.device_combo.remove_all()
            for d in found:
                if d['state'] == 'device': self.device_combo.append(d['serial'], d['model'] + ' · ' + d['serial'])
            if not previous or not self.device_combo.set_active_id(previous): self.device_combo.set_active(0)
        ready = {d['serial'] for d in found if d['state'] == 'device'}
        if not self.pause_pending:
            saved_pause = core.read_preferences().get('paused_usb')
            if saved_pause is None or (isinstance(saved_pause, dict) and
                    isinstance(saved_pause.get('serial'), str) and
                    isinstance(saved_pause.get('requested_at'), (int, float))):
                self.paused_usb = saved_pause
        # A requested pause survives closing/reopening the dashboard. USB absence
        # alone cannot prove the setting is off (a cable can also be unplugged).
        if self.paused_usb:
            paused_serial = self.paused_usb['serial']
            if paused_serial not in ready:
                if not self.paused_usb.get('saw_disconnect'):
                    self.paused_usb['saw_disconnect'] = True
                    self.save_preferences()
            elif not self.pause_pending and (self.paused_usb.get('saw_disconnect') or
                    time.time() - self.paused_usb['requested_at'] > 20):
                recovered = self.paused_usb.get('saw_disconnect')
                self.paused_usb = None
                self.save_preferences()
                self.seen.discard(paused_serial)
                self.retry_after.pop(paused_serial, None)
                self.detail.set_text('USB đã kết nối lại. Có thể tiếp tục điều khiển.' if recovered else
                                     'USB vẫn kết nối; chưa xác nhận tắt gỡ lỗi. Có thể thử lại.')
        self.seen.intersection_update(ready)
        for serial, proc in list(self.mirrors.items()):
            if proc.poll() is not None:
                code = proc.returncode; del self.mirrors[serial]
                lease = self.mirror_leases.pop(serial, None)
                if lease: lease.close()
                if code and serial not in self.stopped and not (
                        self.paused_usb and self.paused_usb['serial'] == serial):
                    self.detail.set_text('Không mở được màn hình. Xem nhật ký kỹ thuật trong ~/.local/state/android-control/.')
                    # ADB authorization/transport may have changed while scrcpy started.
                    self.retry_after[serial] = time.monotonic() + 30
                    self.seen.discard(serial)
                self.stopped.discard(serial)
            elif serial not in ready:
                proc.terminate(); del self.mirrors[serial]
                lease = self.mirror_leases.pop(serial, None)
                if lease: lease.close()
        for serial in ready - self.seen:
            if self.paused_usb and self.paused_usb['serial'] == serial:
                continue
            if time.monotonic() < self.retry_after.get(serial, 0):
                continue
            if self.auto.get_active():
                self.start_mirror(serial)
            self.seen.add(serial)
        stage = 3 if self.mirrors else 2 if ready else 1 if found else 0
        messages = ['Chưa có điện thoại USB. Cắm cáp dữ liệu vào máy tính.',
                              'Mở khóa điện thoại → cho phép gỡ lỗi USB. Nếu bị chặn, kiểm tra Auto Blocker.',
                              'Đã kết nối. Chọn Mở màn hình để thao tác.',
                              'Đang điều khiển. Dùng chuột và bàn phím trong cửa sổ Android Control.',
                              'Đang yêu cầu tắt USB debugging…']
        if self.paused_usb:
            stage = 4
            if self.paused_usb.get('saw_disconnect'):
                messages[4] = ('Đã ngắt USB · ' + self.paused_usb['serial'] +
                               '. Kiểm tra Gỡ lỗi USB đã tắt trên điện thoại. Bật lại khi muốn điều khiển tiếp.')
        self.status.set_text(messages[stage])
        for index, card in enumerate(self.steps):
            style = card.get_style_context()
            (style.add_class if index == stage else style.remove_class)('active')
        self.update_buttons(); return False

    def start_mirror(self, serial):
        if self.paused_usb and self.paused_usb['serial'] == serial: return
        if serial in self.mirrors and self.mirrors[serial].poll() is None: return
        self.stopped.discard(serial)
        lease = None
        try:
            cmd = core.scrcpy_command(serial, self.off.get_active())
            lease = core.SessionLease(serial)
            env = os.environ.copy(); env['ADB'] = core.adb_binary()
            core.DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
            # Only scrcpy diagnostics: never video, clipboard text or UI XML.
            log = core.DATA / ('mirror-' + ''.join(c for c in serial if c.isalnum()) + '.log')
            fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'wb') as stream:
                self.mirrors[serial] = subprocess.Popen(cmd, stdout=stream, stderr=stream, env=env)
            self.mirror_leases[serial] = lease
            self.detail.set_text('Cửa sổ điện thoại đang mở. Alt+V để dán tiếng Việt; đóng cửa sổ để dừng phiên.')
        except (core.ControlError, OSError) as exc:
            if lease: lease.close()
            self.detail.set_text(str(exc))

    def open_selected(self, *_):
        try: self.start_mirror(self.selected())
        except core.ControlError as exc: self.detail.set_text(str(exc))
        self.update_buttons()

    def stop_selected(self, *_):
        try:
            proc = self.mirrors.get(self.selected())
            if proc:
                self.stopped.add(self.selected())
                proc.terminate()
        except core.ControlError: pass

    def open_app(self, package):
        try:
            serial = self.selected()
            if self.paused_usb and self.paused_usb['serial'] == serial:
                raise core.ControlError('Đang tạm tắt USB debugging. Bật lại trực tiếp trên điện thoại.')
            self.start_mirror(serial)
            future = self.worker.submit(core.launch, serial, package)
            future.add_done_callback(lambda f: GLib.idle_add(self.app_opened, f))
        except core.ControlError as exc: self.detail.set_text(str(exc))

    def app_opened(self, future):
        try: self.detail.set_text('Đã mở ' + future.result() + '. Kiểm tra đúng màn hình trước khi nhập.')
        except Exception as exc: self.detail.set_text(str(exc))
        return False

    def show_resume_help(self, *_):
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                                   message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.OK,
                                   text='Bật lại kết nối trên điện thoại')
        dialog.format_secondary_text('1. Mở khóa điện thoại.\n'
            '2. Cài đặt → Tùy chọn nhà phát triển → bật Gỡ lỗi USB.\n'
            '3. Chọn Cho phép nếu điện thoại hỏi, giữ cáp USB kết nối.\n\n'
            'Android Control sẽ nhận lại máy. Nếu tắt tự mở, bấm Mở màn hình điện thoại.\n'
            'Máy tính không thể tự bật lại khi gỡ lỗi USB đã tắt. '
            'Một số ứng dụng còn kiểm tra Tùy chọn nhà phát triển hoặc điều kiện khác.')
        dialog.run(); dialog.destroy()

    def confirm_pause_usb(self, *_):
        try: serial = self.selected()
        except core.ControlError as exc:
            self.detail.set_text(str(exc)); return
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                                   message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.CANCEL,
                                   text='Tạm tắt USB debugging cho ' + serial + '?')
        dialog.format_secondary_text('Cửa sổ điều khiển sẽ đóng. Điện thoại sẽ mở Tùy chọn nhà phát triển '
            'trước khi tắt gỡ lỗi. Sau đó bạn dùng ứng dụng trực tiếp trên điện thoại.\n\n'
            'Để kết nối lại, bạn phải tự bật Gỡ lỗi USB trên điện thoại. '
            'Không tự bật lại theo hẹn giờ và không chuyển sang điều khiển Wi-Fi.')
        dialog.add_button('Tắt và ngắt điều khiển', Gtk.ResponseType.OK)
        response = dialog.run(); dialog.destroy()
        if response == Gtk.ResponseType.OK: self.begin_pause_usb(serial)

    def begin_pause_usb(self, serial):
        if self.pause_pending or self.paused_usb: return
        self.pause_pending = True
        self.paused_usb = {'serial': serial, 'requested_at': time.time(), 'saw_disconnect': False}
        try: self.save_preferences()
        except OSError as exc:
            self.pause_pending = False; self.paused_usb = None
            self.detail.set_text('Không lưu được trạng thái chờ, chưa tắt USB debugging: ' + str(exc))
            return
        proc = self.mirrors.pop(serial, None)
        lease = self.mirror_leases.pop(serial, None)
        self.stopped.add(serial)
        self.retry_after.pop(serial, None)
        self.detail.set_text('Đang ngắt điều khiển. Chuẩn bị bật lại Gỡ lỗi USB bằng tay trên điện thoại khi cần.')
        self.update_buttons()

        def work():
            # Let scrcpy restore the physical display before ending the transport.
            if proc and proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill(); proc.wait(timeout=2)
            try: core.pause_usb_debugging(serial)
            finally:
                if lease: lease.close()

        future = self.worker.submit(work)
        future.add_done_callback(lambda f: GLib.idle_add(self.pause_usb_done, f))

    def pause_usb_done(self, future):
        if self.closing: return False
        self.pause_pending = False
        try:
            future.result()
            self.detail.set_text('Đã gửi lệnh tắt Gỡ lỗi USB. Khi cần, bật lại trực tiếp trên điện thoại.')
        except Exception as exc:
            self.detail.set_text('Chưa xác nhận hoàn tất lệnh: ' + str(exc) +
                '. Nếu kết nối đã ngắt, kiểm tra Gỡ lỗi USB trên điện thoại; nếu vẫn kết nối, có thể thử lại sau ít giây.')
        self.update_buttons(); self.poll()
        return False

    def show_help(self, *_):
        Gio.AppInfo.launch_default_for_uri((core.BASE / 'README.md').as_uri(), None)

    def release_for_browser(self):
        for serial, proc in list(self.mirrors.items()):
            self.stopped.add(serial)
            if proc.poll() is None: proc.terminate()
        self.poll()

    def open_chrome(self, *_):
        self.release_for_browser()
        self.detail.set_text('Đang mở Chrome. Nếu phiên riêng chưa đóng xong, đợi vài giây rồi bấm Mở màn hình trong Chrome.')
        subprocess.Popen(['/usr/bin/python3', str(core.BASE / 'web_launch.py')],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open_dashboard(self, *_):
        self.release_for_browser()
        subprocess.Popen(['/usr/bin/python3', str(core.BASE/'web_launch.py'), '--app'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open_quick_settings(self, *_):
        self.release_for_browser()
        subprocess.Popen(['/usr/bin/python3',str(core.BASE/'web_launch.py'),'--settings'],
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

    def quit_all(self, *_):
        if self.closing: return False
        self.closing = True
        for proc in self.mirrors.values():
            if proc.poll() is None: proc.terminate()
        for lease in self.mirror_leases.values(): lease.close()
        self.worker.shutdown(wait=False, cancel_futures=True)
        if self.held: self.release(); self.held = False
        if hasattr(self, 'window'): self.window.destroy()
        self.quit()
        return False


if __name__ == '__main__':
    app = App()
    signal.signal(signal.SIGTERM, lambda *_: GLib.idle_add(app.quit_all))
    # GTK application options are handled here to keep --background out of GApplication parsing.
    sys.exit(app.run([sys.argv[0]]))
