"""Bounded shared-storage exports, previews and confirmed deletions."""
from pathlib import PurePosixPath, Path
import shlex
import subprocess
import core

MAX_FILE = 100 * 1024 * 1024
ROOTS = ('Download', 'DCIM', 'Pictures', 'Documents', 'Movies', 'Music')
MAX_ENTRIES = 200


def validate_path(path):
    if not isinstance(path, str) or not path or len(path) > 1200 or any(c in path for c in ('\x00', '\n', '\r', '\\')):
        raise ValueError('Đường dẫn không hợp lệ.')
    parts = path.split('/')
    if parts[0] not in ROOTS or any(p in ('', '.', '..') for p in parts):
        raise ValueError('Chỉ chọn tệp trong thư mục dùng chung được hỗ trợ.')
    return path


def resolve(serial, path):
    validate_path(path)
    base = core.shell(serial, 'readlink', '-f', '/sdcard').decode().strip()
    target = core.shell(serial, 'readlink', '-f', '/sdcard/' + path).decode().strip()
    allowed = base + '/' + path.split('/')[0]
    if not base.startswith('/') or not (target == allowed or target.startswith(allowed + '/')):
        raise ValueError('Không truy cập liên kết ra ngoài thư mục được chọn.')
    return target


def listing(serial, path, offset=0):
    if type(offset) is not int or not 0 <= offset <= 100000:
        raise ValueError('Trang tệp không hợp lệ.')
    target = resolve(serial, path)
    script = '''[ -d "$1" ] && [ -r "$1" ] || exit 1
n=0
skip=0
for f in "$1"/* "$1"/.[!.]* "$1"/..?*; do
 [ -e "$f" ] || continue
 [ -L "$f" ] && continue
 if [ "$skip" -lt "$2" ]; then skip=$((skip+1)); continue; fi
 [ "$n" -lt 200 ] || { printf 'more\\000'; break; }
 if [ -d "$f" ]; then kind=d; size=0
 elif [ -f "$f" ]; then kind=f; size=$(stat -c %s "$f") || continue
 else continue; fi
 printf '%s\\000%s\\000%s\\000' "$kind" "$size" "${f##*/}"
 n=$((n+1))
done'''
    raw = core.shell(serial, 'sh', '-c', script, 'files', target, str(offset), timeout=30)
    values = raw.split(b'\x00')
    entries = []
    more = False
    while values and values[0]:
        if values[0] == b'more': more = True; break
        if len(values) < 3: raise ValueError('Không đọc được danh sách tệp.')
        kind, size, name = values[:3]; values = values[3:]
        name = name.decode('utf-8', errors='replace')
        if any(c in name for c in ('\n', '\r', '\\')): continue
        entries.append({'name': name, 'path': path + '/' + name, 'directory': kind == b'd', 'size': int(size)})
    entries.sort(key=lambda entry: (not entry['directory'], entry['name'].casefold()))
    return {'path': path, 'entries': entries, 'truncated': more, 'next_offset': offset + len(entries) if more else None}


def export(serial, path, output, screenshot=False, max_bytes=MAX_FILE):
    if screenshot:
        command = 'screencap -p'
        name = 'Android-Control-screenshot.png'
    else:
        target = resolve(serial, path)
        info = core.shell(serial, 'sh', '-c', '[ -f "$1" ] && [ ! -L "$1" ] && stat -c %s "$1"', 'file', target).decode().strip()
        if not info.isdigit() or int(info) > max_bytes:
            raise ValueError(f'Tệp vượt giới hạn {max_bytes // (1024 * 1024)} MB cho thao tác này.')
        command = 'head -c ' + str(max_bytes + 1) + ' ' + shlex.quote(target)
        name = PurePosixPath(path).name
    # Bound bytes even when the source grows during export. No unbounded adb pull.
    if screenshot: command += ' | head -c ' + str(MAX_FILE + 1)
    try:
        with Path(output).open('wb') as destination:
            result = subprocess.run([core.adb_binary(), '-s', serial, 'exec-out', command], stdout=destination, stderr=subprocess.PIPE, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise core.ControlError('Không tải được tệp. Kiểm tra kết nối USB rồi thử lại.') from exc
    size = Path(output).stat().st_size
    if result.returncode or size > max_bytes or (not screenshot and size != int(info)):
        raise core.ControlError('Tải chưa hoàn tất hoặc tệp đã thay đổi. Hãy đọc lại và thử lại.')
    if screenshot:
        with Path(output).open('rb') as image:
            if image.read(8) != b'\x89PNG\r\n\x1a\n': raise core.ControlError('Không chụp được màn hình. Kiểm tra quyền chụp của ứng dụng.')
    return name, size

PREVIEW_TYPES = {
    '.png': ('image/png', b'\x89PNG\r\n\x1a\n'), '.jpg': ('image/jpeg', b'\xff\xd8\xff'),
    '.jpeg': ('image/jpeg', b'\xff\xd8\xff'), '.gif': ('image/gif', b'GIF8'),
    '.webp': ('image/webp', None), '.bmp': ('image/bmp', b'BM'),
    '.pdf': ('application/pdf', b'%PDF-'), '.mp4': ('video/mp4', None),
    '.webm': ('video/webm', None), '.mp3': ('audio/mpeg', None),
    '.m4a': ('audio/mp4', None), '.wav': ('audio/wav', None), '.ogg': ('audio/ogg', None),
}
TEXT_TYPES = {'.txt', '.md', '.csv', '.json', '.log', '.xml', '.yaml', '.yml', '.py', '.js', '.css'}


def preview(serial, path, output):
    validate_path(path)
    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in PREVIEW_TYPES and suffix not in TEXT_TYPES:
        raise ValueError('Định dạng này chưa hỗ trợ xem trước. Hãy lưu về máy tính để mở.')
    limit = 1024 * 1024 if suffix in TEXT_TYPES else 20 * 1024 * 1024
    name, size = export(serial, path, output, max_bytes=limit)
    if suffix in TEXT_TYPES:
        # Text is displayed through textContent, never interpreted as HTML/SVG.
        raw = Path(output).read_bytes()
        try: raw.decode('utf-8-sig')
        except UnicodeDecodeError: raise ValueError('Văn bản không phải UTF-8. Lưu về máy tính để mở.')
        if b'\x00' in raw: raise ValueError('Tệp nhị phân không hỗ trợ xem dạng văn bản.')
        return name, size, 'text/plain; charset=utf-8'
    mime, magic = PREVIEW_TYPES[suffix]
    with Path(output).open('rb') as source: header = source.read(16)
    if magic and not header.startswith(magic): raise ValueError('Nội dung tệp không khớp định dạng xem trước.')
    if suffix == '.webp' and not (header.startswith(b'RIFF') and header[8:12] == b'WEBP'):
        raise ValueError('Tệp WebP không hợp lệ.')
    return name, size, mime


def deletion_snapshot(serial, path):
    validate_path(path)
    if '/' not in path: raise ValueError('Không xóa thư mục gốc dùng chung.')
    target = resolve(serial, path)
    base = core.shell(serial, 'readlink', '-f', '/sdcard').decode().strip()
    if target != base + '/' + path: raise ValueError('Không xóa qua đường dẫn liên kết.')
    raw = core.shell(serial, 'sh', '-c',
        '[ ! -L "$1" ] && { [ -f "$1" ] || [ -d "$1" ]; } && stat -c "%d:%i:%f:%s:%Y:%Z" "$1"', 'inspect', target).decode().strip()
    if not raw or not all(part.isdigit() if i != 2 else all(c in '0123456789abcdefABCDEF' for c in part) for i, part in enumerate(raw.split(':'))) or len(raw.split(':')) != 6:
        raise core.ControlError('Không xác định được tệp/thư mục để xóa.')
    directory = core.shell(serial, 'sh', '-c', '[ -d "$1" ] && printf directory || printf file', 'type', target).decode() == 'directory'
    return {'path': path, 'target': target, 'fingerprint': raw, 'directory': directory}


def delete(serial, path, expected):
    current = deletion_snapshot(serial, path)
    if current != expected:
        raise core.ControlError('Tệp/thư mục đã thay đổi. Đọc lại danh sách và xác nhận lại.')
    script = '''[ ! -L "$1" ] || exit 1
[ "$(readlink -f "$1")" = "$1" ] || exit 1
[ "$(stat -c '%d:%i:%f:%s:%Y:%Z' "$1")" = "$2" ] || exit 1
rm -r -- "$1" || exit 1
[ ! -e "$1" ] && [ ! -L "$1" ]'''
    core.shell(serial, 'sh', '-c', script, 'delete', current['target'], current['fingerprint'], timeout=120)
    return {'ok': True, 'path': path}
