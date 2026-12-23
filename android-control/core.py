"""USB-only Android control. No HTTP server or persistent screen/message logs."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
import fcntl
import tempfile

BASE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'android-control'
APPS = {'zalo': 'com.zing.zalo', 'lark': 'com.larksuite.suite',
        'telegram': 'org.telegram.messenger', 'settings': 'com.android.settings'}


class ControlError(Exception):
    pass


class SessionLease:
    """One capture/controller owner per device across GUI, CLI and browser."""
    def __init__(self, serial):
        DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = hashlib.sha256(serial.encode()).hexdigest()[:24]
        self.fd = os.open(DATA / ('session-' + name + '.lock'), os.O_RDWR | os.O_CREAT, 0o600)
        try: fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self.fd); self.fd = None
            raise ControlError('Điện thoại đang có phiên điều khiển. Đóng cửa sổ đang mở hoặc bấm Dừng điều khiển trước khi chuyển chế độ.')

    def close(self):
        if self.fd is not None:
            os.close(self.fd); self.fd = None


def read_preferences():
    try:
        value = json.loads((DATA / 'preferences.json').read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError): return {}


def update_preferences(changes):
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(DATA / 'preferences.lock', os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, 'w') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        value = read_preferences(); value.update(changes)
        with tempfile.NamedTemporaryFile(mode='w', dir=DATA, prefix='preferences-', delete=False) as f:
            json.dump(value, f); temp = Path(f.name)
        temp.replace(DATA / 'preferences.json')
    return value


def run(args, timeout=15):
    try:
        result = subprocess.run(args, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ControlError(str(exc)) from exc
    if result.returncode:
        raise ControlError(result.stderr.decode(errors='replace').strip() or
                           result.stdout.decode(errors='replace').strip() or 'Lệnh thất bại')
    return result.stdout


def adb_binary():
    # A single ADB implementation avoids conflicting servers and authorization keys.
    bundled = DATA / 'runtime/adb'
    return str(bundled) if bundled.is_file() else (shutil.which('adb') or 'adb')


def devices():
    raw = run([adb_binary(), 'devices', '-l']).decode(errors='replace')
    result = []
    for line in raw.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or not any(p.startswith('usb:') for p in parts[2:]):
            continue
        info = dict(p.split(':', 1) for p in parts[2:] if ':' in p)
        result.append({'serial': parts[0], 'state': parts[1],
                       'model': info.get('model', 'Android').replace('_', ' ')})
    return result


def select(serial=None):
    ready = [d for d in devices() if d['state'] == 'device' and
             (serial is None or d['serial'] == serial)]
    if len(ready) != 1:
        raise ControlError('Cần đúng một điện thoại USB đã cho phép. Chọn --serial nếu có nhiều máy.')
    return ready[0]['serial']


def shell(serial, *args, timeout=15):
    # adb shell joins its arguments remotely: quote each remote argument explicitly.
    return run([adb_binary(), '-s', serial, 'shell', shlex.join(map(str, args))], timeout)


def foreground(serial):
    text = shell(serial, 'dumpsys', 'activity', 'activities').decode(errors='replace')
    match = re.search(r'(?:topResumedActivity|mResumedActivity)=.*?\bu\d+\s+([\w.]+)/', text)
    if not match:
        raise ControlError('Không xác định được ứng dụng đang ở phía trước; dừng thao tác.')
    return match[1]


def launch(serial, package, user=0):
    if not isinstance(package, str):
        raise ControlError('Tên gói ứng dụng không hợp lệ.')
    package = APPS.get(package, package)
    if not isinstance(package, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+', package):
        raise ControlError('Tên gói ứng dụng không hợp lệ.')
    if user == 'dual':
        users = shell(serial, 'pm', 'list', 'users').decode(errors='replace')
        matches = re.findall(r'UserInfo\{(\d+):([^:}]+):', users)
        candidates = [int(uid) for uid, name in matches if re.search(r'dual|dualmessenger', name, re.I)]
        if len(candidates) != 1:
            raise ControlError('Chưa xác định được profile Zalo số 2. Chọn Android user ID trong cài đặt nhóm app.')
        user = candidates[0]
    if type(user) is not int or not 0 <= user <= 99999:
        raise ControlError('Android user ID không hợp lệ.')
    raw = shell(serial, 'cmd', 'package', 'resolve-activity', '--brief', '--user', str(user),
                '-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.LAUNCHER',
                package).decode(errors='replace')
    component = next((s.strip() for s in reversed(raw.splitlines())
                      if re.fullmatch(r'[\w.]+/[\w.$]+', s.strip())), None)
    if component is None:
        raise ControlError('Không tìm thấy màn hình mở ứng dụng.')
    result = shell(serial, 'am', 'start', '--user', str(user), '-n', component).decode(errors='replace')
    if re.search(r'Error|Exception|Permission Denial', result, re.I):
        raise ControlError('Không mở được ứng dụng trong profile đã chọn: ' + result[:300])
    return package


def pause_usb_debugging(serial):
    """End USB debugging, leaving Developer options accessible on the phone.

    This must be the final ADB operation of the session. The transport may close
    before ADB returns, so the caller must observe disconnect/reconnect separately.
    There is deliberately no timer, wireless fallback or remote re-enable path.
    """
    select(serial)
    shell(serial, 'input', 'keyevent', '224')  # Wake the physical phone.
    shell(serial, 'am', 'start', '-a', 'android.settings.APPLICATION_DEVELOPMENT_SETTINGS')
    shell(serial, 'settings', 'put', 'global', 'adb_enabled', '0')


def ui(serial):
    before = foreground(serial)
    remote = '/data/local/tmp/android-control-ui.xml'
    # Never read a stale dump if uiautomator fails.
    shell(serial, 'rm', '-f', remote)
    result = shell(serial, 'uiautomator', 'dump', remote, timeout=30).decode(errors='replace')
    if 'dumped to:' not in result:
        raise ControlError('Không đọc được màn hình. Mở khóa rồi thử lại.')
    try:
        raw = run([adb_binary(), '-s', serial, 'exec-out', 'cat', remote])
    finally:
        shell(serial, 'rm', '-f', remote)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ControlError('Dữ liệu màn hình không hợp lệ.') from exc
    after = foreground(serial)
    if before != after:
        raise ControlError('Ứng dụng đã đổi trong lúc đọc; hãy chụp trạng thái mới.')
    nodes = []
    for n in root.iter('node'):
        if n.get('package') != after:
            continue
        if n.get('text') or n.get('content-desc') or n.get('clickable') == 'true' or n.get('focusable') == 'true':
            nodes.append({'id': len(nodes), 'text': '' if n.get('password') == 'true' else n.get('text', ''),
                          'description': '' if n.get('password') == 'true' else n.get('content-desc', ''), 'resource': n.get('resource-id', ''),
                          'bounds': n.get('bounds', ''), 'class': n.get('class', ''),
                          'clickable': n.get('clickable') == 'true', 'enabled': n.get('enabled') == 'true',
                          'focused': n.get('focused') == 'true', 'password': n.get('password') == 'true'})
    return {'serial': serial, 'package': after, 'rotation': root.get('rotation'), 'nodes': nodes}


def fingerprint(screen):
    return hashlib.sha256(json.dumps(screen, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def remember(screen):
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    token = os.urandom(16).hex()
    # Store a hash only, never message text, contacts, XML or passwords.
    content = {'serial': screen['serial'], 'package': screen['package'],
               'hash': fingerprint(screen), 'created': time.time()}
    fd = os.open(DATA / (token + '.json'), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(content, f)
    for p in DATA.glob('*.json'):
        if re.fullmatch(r'[0-9a-f]{32}', p.stem) and time.time() - p.stat().st_mtime > 300:
            p.unlink(missing_ok=True)
    return token


def guarded_screen(serial, token):
    if not re.fullmatch(r'[0-9a-f]{32}', token or ''):
        raise ControlError('Mã màn hình không hợp lệ.')
    path = DATA / (token + '.json')
    try:
        saved = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise ControlError('Mã màn hình đã dùng hoặc không tồn tại; đọc snapshot mới.') from exc
    # Tokens are one-use even on a failed action.
    path.unlink()
    if saved['serial'] != serial or time.time() - saved['created'] > 60:
        raise ControlError('Màn hình đã quá 60 giây hoặc sai điện thoại; đọc snapshot mới.')
    screen = ui(serial)
    if saved['hash'] != fingerprint(screen):
        raise ControlError('Màn hình đã thay đổi. Đã chặn thao tác; đọc snapshot mới.')
    return screen


def center(node):
    match = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', node['bounds'])
    if not match:
        raise ControlError('Không đọc được tọa độ.')
    x1, y1, x2, y2 = map(int, match.groups())
    if x2 <= x1 or y2 <= y1:
        raise ControlError('Vùng chạm không hợp lệ.')
    return (x1 + x2) // 2, (y1 + y2) // 2


def tap(serial, token, node_id):
    screen = guarded_screen(serial, token)
    try:
        if node_id < 0:
            raise IndexError
        node = screen['nodes'][node_id]
    except IndexError as exc:
        raise ControlError('Không tìm thấy phần tử.') from exc
    if not node['enabled'] or not node['clickable']:
        raise ControlError('Phần tử không phải nút có thể chạm. Chọn nút cha từ snapshot.')
    shell(serial, 'input', 'tap', *center(node))


def type_ascii(serial, token, text):
    screen = guarded_screen(serial, token)
    focused = [n for n in screen['nodes'] if n['focused'] and n['class'].endswith('EditText')]
    if len(focused) != 1 or focused[0]['password']:
        raise ControlError('Cần ô nhập văn bản được lấy nét; không nhập vào ô mật khẩu.')
    if not text or not text.isascii() or any(ord(c) < 32 for c in text) or '%s' in text:
        raise ControlError('ADB text chỉ hỗ trợ ASCII một dòng. Tiếng Việt: dùng cửa sổ điều khiển và Alt+V.')
    # No Enter: composing text never sends a message implicitly.
    shell(serial, 'input', 'text', text.replace(' ', '%s'))


def scrcpy_command(serial, screen_off=False):
    runtime = DATA / 'runtime/scrcpy'
    binary = str(runtime) if runtime.is_file() else shutil.which('scrcpy')
    if not binary:
        raise ControlError('Chưa có scrcpy. Chạy install.py.')
    if binary.startswith('/snap/'):
        raise ControlError('Bản Snap có thể dừng ADB khi đóng. Chạy install.py để dùng bản riêng ổn định.')
    cmd = [binary, '--serial', serial, '--window-title=Android Control · ' + serial,
           '--max-size=1280', '--max-fps=30', '--video-bit-rate=4M', '--no-audio',
           '--no-clipboard-autosync', '--window-width=460']
    if screen_off:
        cmd.append('--turn-screen-off')
    return cmd


def audio_command(serial):
    # Reuse runtime validation; output only, never capture the microphone or record.
    binary=scrcpy_command(serial)[0]
    return [binary,'--serial',serial,'--no-window','--no-video','--no-control',
            '--audio-source=output','--audio-codec=raw','--audio-buffer=120',
            '--require-audio','--verbosity=warn']
