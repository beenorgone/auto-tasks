"""Local browser acquisition ledger; session isolation and verified file handoff.

The existing workflows remain responsible for all downstream business actions.
"""
from contextlib import contextmanager
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sqlite3
import stat
import tempfile
import time
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from docsync_paths import workspace_paths
from docsync_workflows import PICKUP_NAME, validate_pickup_workbook
from docsync_carrier import PAYMENT_NAME, validate_payment_statement
from docsync_shopee import ORDER_NAME, validate_order_export

KINDS = {'ghtk_pickup': 'GHTK · Đối soát lấy hàng', 'ghtk_carrier': 'GHTK · Thanh toán vận chuyển',
         'shopee_orders': 'Shopee · Xuất đơn tháng hiện tại'}
DEFAULT_URLS = {'ghtk_pickup': 'https://khachhang.giaohangtietkiem.vn/web/chat-order/t/8907446466677520402_31',
                'ghtk_carrier': 'https://khachhang.giaohangtietkiem.vn/web/dong-tien/lich-su-doi-soat',
                'shopee_orders': 'https://banhang.shopee.vn/portal/sale/order'}
MAX_BYTES = 32 * 1024 * 1024
LEASE = 900
EIM_URL = 'https://ivarvietnam.com/vanhanh/?eim_view=eim-carrier&eim_step=files'
BACKFILL_PACING = {'page_seconds': 3, 'file_seconds': 20, 'batch_size': 10, 'batch_seconds': 180}


class Conflict(ValueError):
    pass


def today():
    return datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date()


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d\d-\d\d', value):
        raise ValueError('Chọn ngày hợp lệ.')
    return date.fromisoformat(value)


def text(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 and c != '\n' for c in value):
        raise ValueError('Nội dung không hợp lệ hoặc quá dài.')
    value = value.strip()
    if required and not value:
        raise ValueError('Nhập đủ thông tin nguồn tải.')
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{32}', value):
        raise ValueError('Định danh nguồn/profile/lượt tải không hợp lệ.')
    return value


def source_url(value, kind):
    value = text(value, 2048, True)
    url = urlsplit(value)
    host = 'banhang.shopee.vn' if kind == 'shopee_orders' else 'khachhang.giaohangtietkiem.vn'
    valid_path = (url.path.rstrip('/') == '/portal/sale/order' if kind == 'shopee_orders' else
                  url.path.rstrip('/') == '/web/dong-tien/lich-su-doi-soat' if kind == 'ghtk_carrier' else
                  bool(re.fullmatch(r'/web/chat-order/t/[0-9_]+/?', url.path)))
    if url.scheme != 'https' or url.hostname != host or url.port or url.username or url.password or url.query or url.fragment or not valid_path:
        raise ValueError('Chọn đúng link trang nguồn; không kèm token/mật khẩu/tham số.')
    return value


@contextmanager
def database(root):
    folder = Path(root) / '.docsync'
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / 'sources.sqlite3'
    with sqlite3.connect(path, timeout=5) as db:
        os.chmod(path, 0o600)
        db.row_factory = sqlite3.Row
        db.executescript('''
            CREATE TABLE IF NOT EXISTS browser_profiles(id TEXT PRIMARY KEY, label TEXT NOT NULL, seen REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS sources (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, shop TEXT NOT NULL, account TEXT NOT NULL,
                browser_id TEXT NOT NULL, url TEXT NOT NULL, first_day TEXT NOT NULL,
                cursor TEXT, notes TEXT NOT NULL, handoff TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS source_runs (
                id TEXT PRIMARY KEY, source_id TEXT NOT NULL, state TEXT NOT NULL,
                started REAL NOT NULL, updated REAL NOT NULL, manifest TEXT,
                saved INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '');
            CREATE UNIQUE INDEX IF NOT EXISTS source_active ON source_runs((1)) WHERE state='running';
            CREATE TABLE IF NOT EXISTS source_files (
                source_id TEXT NOT NULL, remote_key TEXT NOT NULL, day TEXT NOT NULL, name TEXT NOT NULL,
                sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, run_id TEXT NOT NULL, saved_at REAL NOT NULL,
                PRIMARY KEY(source_id, remote_key));
            CREATE INDEX IF NOT EXISTS source_history ON source_runs(started DESC);
            CREATE INDEX IF NOT EXISTS source_hash ON source_files(source_id,sha256);
            CREATE INDEX IF NOT EXISTS source_recent_files ON source_files(saved_at DESC);
            CREATE TABLE IF NOT EXISTS source_backfills (
                id TEXT PRIMARY KEY, source_id TEXT NOT NULL, first_day TEXT NOT NULL,
                last_day TEXT NOT NULL, run_id TEXT, completed INTEGER NOT NULL DEFAULT 0,
                UNIQUE(source_id, first_day, last_day));
            CREATE TABLE IF NOT EXISTS source_eim_inventory (
                run_id TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(run_id,name));
            CREATE TABLE IF NOT EXISTS source_eim_skips (
                source_id TEXT NOT NULL, remote_key TEXT NOT NULL, name TEXT NOT NULL,
                run_id TEXT NOT NULL, PRIMARY KEY(source_id,remote_key));
            CREATE TABLE IF NOT EXISTS source_backfill_months (
                backfill_id TEXT NOT NULL, month TEXT NOT NULL, run_id TEXT NOT NULL,
                completed_at REAL NOT NULL, PRIMARY KEY(backfill_id,month));
            CREATE TABLE IF NOT EXISTS source_run_months (run_id TEXT PRIMARY KEY, month TEXT NOT NULL);
        ''')
        yield db


def expire(db):
    db.execute("UPDATE source_runs SET state='interrupted', message=?, updated=? WHERE state='running' AND updated<?",
               ('Phiên tải gián đoạn. File đã nhận vẫn giữ trong log; kiểm tra Chrome rồi chạy lại.', time.time(), time.time() - LEASE))


def snapshot(root):
    with database(root) as db:
        expire(db)
        return {'sources': [dict(r) for r in db.execute('SELECT * FROM sources ORDER BY archived, account, kind')],
                'backfills': [{**dict(r), 'months': remaining_months(db, r)} for r in db.execute('SELECT * FROM source_backfills ORDER BY last_day DESC LIMIT 60')],
                'runs': [dict(r) for r in db.execute('SELECT id,source_id,state,started,updated,saved,message FROM source_runs ORDER BY started DESC LIMIT 60')],
                'files': [dict(r) for r in db.execute('SELECT * FROM source_files ORDER BY saved_at DESC LIMIT 60')],
                'profiles': [dict(r) for r in db.execute('SELECT * FROM browser_profiles ORDER BY label')],
                'today': today().isoformat(), 'kinds': KINDS, 'urls': DEFAULT_URLS}


def save(root, p):
    kind = p.get('kind')
    if kind not in KINDS:
        raise ValueError('Chọn loại nguồn tải.')
    shop = text(p.get('shop'), 100, True)
    if not re.fullmatch(r'[\w.\-]{1,100}', shop, re.ASCII) or (kind != 'shopee_orders' and not re.fullmatch(r'S\d+', shop)):
        raise ValueError('Shop GHTK dùng mã S…; Shopee dùng tên đăng nhập/shop chính xác ở góc trang.')
    account = text(p.get('account'), 100, True)
    url = source_url(p.get('url'), kind)
    first = day(p.get('first_day'))
    if first > today():
        raise ValueError('Ngày bắt đầu không được ở tương lai.')
    browser_id = identifier(p.get('browser_id'))
    notes = text(p.get('notes', ''), 4000)
    handoff = p.get('handoff')
    if handoff not in ('current', 'hold'):
        raise ValueError('Chọn đích: workflow DocSync hiện tại hoặc giữ riêng theo nguồn.')
    sid = identifier(p.get('id') or uuid4().hex)
    with database(root) as db:
        db.execute('BEGIN IMMEDIATE')
        expire(db)
        if not db.execute('SELECT 1 FROM browser_profiles WHERE id=?', (browser_id,)).fetchone():
            raise ValueError('Kết nối extension trong Chrome Profile của tài khoản trước.')
        old = db.execute('SELECT * FROM sources WHERE id=?', (sid,)).fetchone()
        if old:
            if any(old[k] != v for k, v in [('kind', kind), ('shop', shop), ('account', account), ('url', url),
                                           ('first_day', first.isoformat()), ('browser_id', browser_id), ('handoff', handoff)]):
                raise Conflict('Định danh nguồn cố định để tách lịch sử. Tạo nguồn mới khi đổi tài khoản/shop/profile/link.')
            db.execute('UPDATE sources SET notes=? WHERE id=?', (notes, sid))
        else:
            if db.execute('SELECT 1 FROM sources WHERE kind=? AND shop=? AND browser_id=? AND url=? AND archived=0',
                          (kind, shop, browser_id, url)).fetchone():
                raise Conflict('Đã có nguồn này trong profile. Dùng nguồn hiện tại để giữ chung nhật ký.')
            # One logged-in account per site per Chrome profile; the two GHTK sources can share one account.
            site_kinds = ('shopee_orders',) if kind == 'shopee_orders' else ('ghtk_pickup', 'ghtk_carrier')
            for row in db.execute('SELECT kind,shop,account FROM sources WHERE browser_id=? AND archived=0', (browser_id,)):
                if row['kind'] in site_kinds and (row['shop'] != shop or row['account'] != account):
                    raise Conflict('Profile này đã gắn tài khoản khác trên cùng site. Dùng Chrome Profile riêng.')
            db.execute('INSERT INTO sources(id,kind,shop,account,browser_id,url,first_day,notes,handoff) VALUES(?,?,?,?,?,?,?,?,?)',
                       (sid, kind, shop, account, browser_id, url, first.isoformat(), notes, handoff))
    return {'id': sid}


def start(root, p):
    with database(root) as db:
        db.execute('BEGIN IMMEDIATE')
        expire(db)
        if db.execute("SELECT 1 FROM source_runs WHERE state='running'").fetchone():
            raise Conflict('Một lượt tải đang chạy. Dừng hoặc đợi lượt đó hoàn tất.')
        row = db.execute('SELECT * FROM sources WHERE id=? AND archived=0', (p.get('source_id'),)).fetchone()
        if not row:
            raise ValueError('Không tìm thấy nguồn đang hoạt động.')
        if row['browser_id'] != p.get('browser_id'):
            raise Conflict('Mở DocSync trong Chrome Profile đã gắn với nguồn này.')
        task = None
        if p.get('backfill_id'):
            task = db.execute('SELECT * FROM source_backfills WHERE id=? AND source_id=?',
                              (identifier(p['backfill_id']), row['id'])).fetchone()
            if not task or row['kind'] != 'ghtk_carrier' or task['completed']:
                raise Conflict('Lượt bổ sung không tồn tại hoặc đã hoàn tất.')
        downloads = workspace_paths()['DOCSYNC_DOWNLOADS_SCAN']
        if not downloads or not Path(downloads).is_dir():
            raise ValueError('Cấu hình thư mục Downloads đang tồn tại trong Cài đặt trước.')
        rid, now = uuid4().hex, time.time()
        db.execute("INSERT INTO source_runs(id,source_id,state,started,updated) VALUES(?,?,'running',?,?)", (rid, row['id'], now, now))
        job = {**dict(row), 'source_id': row['id'], 'id': rid, 'today': today().isoformat()}
        if task:
            db.execute('UPDATE source_backfills SET run_id=? WHERE id=?', (rid, task['id']))
            job.update(backfill_id=task['id'], first_day=task['first_day'],
                       today=min(today().isoformat(), task['last_day']),
                       eim_url=EIM_URL, pacing=BACKFILL_PACING, months=remaining_months(db, task))
        return {'job': job}


def remaining_months(db, task):
    """Return incomplete calendar months in order, bounded by the execution day."""
    first, last = day(task['first_day']), min(today(), day(task['last_day']))
    completed = {r[0] for r in db.execute('SELECT month FROM source_backfill_months WHERE backfill_id=?', (task['id'],))}
    result = []
    while first <= last:
        month = first.strftime('%Y-%m')
        if month not in completed:
            result.append(month)
        first = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    return result


def create_backfill(root, p):
    """Queue one fixed-year Chrome backfill; creating it never starts a download."""
    year = today().year
    first, last = f'{year - 1}-12-01', f'{year}-12-31'
    with database(root) as db:
        db.execute('BEGIN IMMEDIATE')
        source = db.execute("SELECT * FROM sources WHERE id=? AND kind='ghtk_carrier' AND archived=0",
                            (p.get('source_id'),)).fetchone()
        if not source:
            raise ValueError('Chọn nguồn thanh toán GHTK đang hoạt động.')
        db.execute('INSERT OR IGNORE INTO source_backfills(id,source_id,first_day,last_day) VALUES(?,?,?,?)',
                   (uuid4().hex, source['id'], first, last))
        row = db.execute('SELECT * FROM source_backfills WHERE source_id=? AND first_day=? AND last_day=?',
                         (source['id'], first, last)).fetchone()
        return {'backfill': dict(row)}


def item(value, source):
    if not isinstance(value, dict):
        raise ValueError('Danh sách file không hợp lệ.')
    key = text(value.get('key'), 150, True)
    stamp = day(value.get('day'))
    name = text(value.get('name', ''), 240)
    kind, shop = source['kind'], source['shop']
    if stamp < day(source['first_day']) or stamp > today():
        raise ValueError('File nằm ngoài phạm vi nguồn.')
    if kind == 'ghtk_pickup':
        expected = f'GHTK_bao_cao_van_hanh_va_dong_tien_{stamp:%d_%m}_{shop}.xlsx'
        if not re.fullmatch(r'P:\d{10,25}', key) or name != expected:
            raise ValueError('Báo cáo chat không khớp ngày/mã shop/tên file.')
    elif kind == 'ghtk_carrier':
        if not re.fullmatch(r'BC\d+\.' + re.escape(shop) + r'\.' + stamp.strftime('%d%m%y'), key) or name:
            raise ValueError('Phiên đối soát không khớp mã shop/ngày.')
    else:
        expected = f'Order.all.{today().replace(day=1):%Y%m%d}_{today():%Y%m%d}.xlsx'
        if key != f'M:{today():%Y-%m}' or stamp != today() or name != expected:
            raise ValueError('Shopee phải xuất tất cả đơn từ đầu tháng hiện tại đến hôm nay.')
    return {'key': key, 'day': stamp.isoformat(), 'name': name}


def read_export(path, run, record, downloads, root=None):
    raw_path = text(path, 4096, True)
    # Windows Chrome reports a native path; the WSL backend sees the same file under /mnt/<drive>.
    windows = PureWindowsPath(raw_path)
    if os.name == 'posix' and re.fullmatch('[A-Za-z]:', windows.drive) and windows.is_absolute():
        path = Path('/mnt') / windows.drive[0].lower() / Path(*windows.parts[1:])
    else:
        path = Path(raw_path)
    stages = {Path(base) / folder / run['id'] for base in (downloads, root) if base
              for folder in ('DocSync-Staging', '.docsync-browser')}
    if not path.is_absolute() or path.parent not in stages or path.resolve().parent != path.parent:
        raise ValueError('File phải nằm trong thư mục tải riêng của lượt chạy.')
    pattern = {'ghtk_pickup': PICKUP_NAME, 'ghtk_carrier': PAYMENT_NAME, 'shopee_orders': ORDER_NAME}[run['kind']]
    if not pattern.fullmatch(path.name) or (record['name'] and path.name != record['name']):
        raise ValueError('Tên file không khớp bản xuất đã yêu cầu.')
    if run['kind'] == 'ghtk_carrier' and not path.name.lower().startswith(f"bien_ban_doi_soat_{run['shop']}_".lower()):
        raise ValueError('File biên bản thuộc shop khác.')
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, 'rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_BYTES:
            raise ValueError('File rỗng, chưa hoàn tất hoặc lớn hơn 32 MB.')
        data = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
        if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns) or len(data) != before.st_size:
            raise Conflict('File đang thay đổi hoặc chưa đọc đủ.')
        stream.seek(0)
        if run['kind'] == 'ghtk_pickup':
            validate_pickup_workbook(stream)
        elif run['kind'] == 'ghtk_carrier':
            validate_payment_statement(stream, path.suffix.lower())
        else:
            validate_order_export(stream, path.suffix.lower())
    return path.name, data, hashlib.sha256(data).hexdigest()


def publish(root, name, data, digest, kind):
    destination = Path(root) / name
    if destination.exists():
        if not destination.is_symlink() and destination.stat().st_size == len(data) and hashlib.sha256(destination.read_bytes()).hexdigest() == digest:
            return
        if kind == 'ghtk_pickup':
            raise Conflict('Đang có báo cáo lấy hàng khác cùng tên trong vùng nhận. Xử lý file đó trước.')
        destination = destination.with_stem(destination.stem + '_' + digest)
    with tempfile.NamedTemporaryFile(dir=Path(root) / '.docsync', delete=False) as temp:
        temporary = Path(temp.name)
        try:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            try:
                os.link(temporary, destination)
            except FileExistsError:
                if destination.is_symlink() or destination.stat().st_size != len(data) or hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
                    raise Conflict('File đích đã thay đổi. Giữ nguyên mốc để kiểm tra.')
        finally:
            temporary.unlink(missing_ok=True)


def run_action(root, p):
    rid = identifier(p.get('run_id'))
    action = p.get('action')
    with database(root) as db:
        db.execute('BEGIN IMMEDIATE')
        expire(db)
        row = db.execute('''SELECT r.*, s.kind,s.shop,s.first_day,s.browser_id,s.handoff FROM source_runs r
                            JOIN sources s ON s.id=r.source_id WHERE r.id=?''', (rid,)).fetchone()
        if not row or row['browser_id'] != p.get('browser_id'):
            raise Conflict('Lượt tải không thuộc Chrome Profile này.')
        run = dict(row)
        task = db.execute('SELECT * FROM source_backfills WHERE run_id=?', (rid,)).fetchone()
        if task:
            run['first_day'] = task['first_day']
        if run['state'] != 'running':
            if run['state'] == 'saved' and action == 'done':
                return {'state': 'saved'}
            raise Conflict('Lượt tải đã kết thúc/gián đoạn. File đã nhận vẫn giữ trong log.')
        if action == 'heartbeat':
            stage = text(p.get('stage', run['message']), 500)
            db.execute('UPDATE source_runs SET updated=?,message=? WHERE id=?', (time.time(), stage, rid))
            return {'state': 'running'}
        if action == 'eim_inventory':
            if not task or run['manifest'] is not None:
                raise Conflict('Chỉ đọc danh sách EIM trước khi chốt lượt bổ sung.')
            names = p.get('names')
            if not isinstance(names, list) or len(names) > 20000 or p.get('complete') is not True:
                raise ValueError('Cần đọc đủ các trang file EIM trước khi tải.')
            names = [text(name, 240, True) for name in names]
            db.execute('DELETE FROM source_eim_inventory WHERE run_id=?', (rid,))
            db.executemany('INSERT OR IGNORE INTO source_eim_inventory VALUES(?,?)', ((rid, n) for n in names))
            # Empty inventories also need an explicit, verified coverage marker.
            db.execute('INSERT OR IGNORE INTO source_eim_inventory VALUES(?,?)', (rid, ''))
            return {'count': len(set(names))}
        if action in ('failed', 'cancel'):
            code = p.get('reason')
            messages = {'login': 'Cần đăng nhập/OTP/CAPTCHA trên trình duyệt rồi chạy lại.',
                        'account': 'Sai tài khoản/shop. Kiểm tra Chrome Profile trước khi chạy lại.',
                        'coverage': 'Chưa đọc đủ lịch sử trong phạm vi. Chưa đánh dấu những file chưa tải.',
                        'download': 'Tải/kiểm tra file chưa hoàn tất. Xem cửa sổ chạy và Chrome Downloads.',
                        'rate_limit': 'Trang nguồn yêu cầu giảm truy cập/CAPTCHA. Đã dừng; bấm Tiếp tục sau khi kiểm tra Chrome.',
                        'source_file': 'GHTK trả link xuất file /undefined. Đã dừng tại tháng đang xử lý; chưa nhận file, không tự thử lại.',
                        'cancel': 'Đã dừng. File đã nhận được giữ lại; lượt sau tiếp tục phần còn thiếu.'}
            detail = p.get('detail')
            if code in ('download', 'coverage') and isinstance(detail, str) and detail not in (code, ''):
                messages[code] += ' ' + ' '.join(detail.split())[:220]
            state = 'cancelled' if action == 'cancel' else 'failed'
            db.execute('UPDATE source_runs SET state=?,message=?,updated=? WHERE id=?',
                       (state, messages.get(code, messages['download']), time.time(), rid))
            return {'state': state}
        if action == 'plan':
            if task:
                months = remaining_months(db, task)
                if not months or p.get('month') != months[0]:
                    raise Conflict('Cần xử lý lần lượt từng tháng còn thiếu.')
            if run['manifest'] is not None:
                return {'items': json.loads(run['manifest'])}
            raw = p.get('items')
            if not isinstance(raw, list) or len(raw) > 2000:
                raise ValueError('Tối đa 2.000 file trong một lần quét.')
            records = [item(v, run) for v in raw]
            if task:
                if not db.execute('SELECT 1 FROM source_eim_inventory WHERE run_id=?', (rid,)).fetchone():
                    raise Conflict('Chưa kiểm tra đủ danh sách EIM.')
                if any(r['day'] > task['last_day'] for r in records):
                    raise ValueError('File nằm ngoài phạm vi lượt bổ sung.')
                if any(r['day'][:7] != p['month'] for r in records):
                    raise ValueError('Bộ lọc GHTK trả file ngoài tháng đang xử lý.')
            if len({r['key'] for r in records}) != len(records):
                raise ValueError('Danh sách file có định danh trùng.')
            saved = {r[0] for r in db.execute('SELECT remote_key FROM source_files WHERE source_id=?', (run['source_id'],))}
            if task:
                saved.update(r[0] for r in db.execute('''SELECT s.remote_key FROM source_eim_skips s
                    JOIN source_eim_inventory i ON i.name=s.name AND i.run_id=? WHERE s.source_id=?''',
                    (rid, run['source_id'])))
            # Shopee is a mutable monthly snapshot; content hashing deduplicates after export.
            records = sorted((r for r in records if r['key'] not in saved or run['kind'] == 'shopee_orders'), key=lambda r: (r['day'], r['key']))
            if not task:
                records = records[:31]
            db.execute('UPDATE source_runs SET manifest=?,updated=? WHERE id=?', (json.dumps(records), time.time(), rid))
            if task:
                db.execute('INSERT OR REPLACE INTO source_run_months VALUES(?,?)', (rid, p['month']))
            return {'items': records}
        if run['manifest'] is None and not (task and action == 'done'):
            raise Conflict('Cần quét danh sách trước khi tải.')
        manifest = json.loads(run['manifest'] or '[]')
        if action == 'month_done':
            current = db.execute('SELECT month FROM source_run_months WHERE run_id=?', (rid,)).fetchone()
            if not task or not current or current['month'] != p.get('month'):
                raise Conflict('Tháng hoàn tất không khớp danh sách đang tải.')
            received = {r[0] for r in db.execute('SELECT remote_key FROM source_files WHERE run_id=? UNION SELECT remote_key FROM source_eim_skips WHERE run_id=?', (rid, rid))}
            if not {r['key'] for r in manifest}.issubset(received):
                raise Conflict('Chưa nhận đủ file của tháng; chưa chuyển tháng tiếp theo.')
            db.execute('INSERT OR IGNORE INTO source_backfill_months VALUES(?,?,?,?)', (task['id'], current['month'], rid, time.time()))
            db.execute('UPDATE source_runs SET manifest=NULL,message=?,updated=? WHERE id=?',
                       ('Đã xong tháng ' + current['month'], time.time(), rid))
            return {'state': 'month_saved', 'months': remaining_months(db, task)}
        if action == 'eim_skip':
            record = next((r for r in manifest if r['key'] == p.get('key')), None)
            name = text(p.get('name'), 240, True)
            if (not task or not record or not PAYMENT_NAME.fullmatch(name)
                    or not name.lower().startswith(f"bien_ban_doi_soat_{run['shop']}_".lower())
                    or not db.execute('SELECT 1 FROM source_eim_inventory WHERE run_id=? AND name=?', (rid, name)).fetchone()):
                raise Conflict('Chưa chứng minh tên file có trong danh sách EIM đã đọc.')
            db.execute('INSERT OR REPLACE INTO source_eim_skips VALUES(?,?,?,?)', (run['source_id'], record['key'], name, rid))
            db.execute('UPDATE source_runs SET updated=? WHERE id=?', (time.time(), rid))
            return {'state': 'eim_skipped', 'name': name}
        if action == 'receipt':
            key = p.get('key')
            record = next((r for r in manifest if r['key'] == key), None)
            if record is None:
                raise ValueError('File không nằm trong danh sách đã chốt của lượt chạy.')
            receipt_key = key + ':' + rid if run['kind'] == 'shopee_orders' else key
            existing = db.execute('SELECT * FROM source_files WHERE source_id=? AND remote_key=?', (run['source_id'], receipt_key)).fetchone()
            if existing and existing['run_id'] == rid:
                return {'state': 'saved', 'name': existing['name']}
            name, data, digest = read_export(p.get('path'), run, record, workspace_paths()['DOCSYNC_DOWNLOADS_SCAN'], root)
            duplicate = db.execute('SELECT 1 FROM source_files WHERE source_id=? AND sha256=?', (run['source_id'], digest)).fetchone() is not None
            if not duplicate:
                target_root = Path(root)
                if run['handoff'] == 'hold':
                    target_root = target_root / '.docsync' / 'source-inbox' / run['source_id']
                    (target_root / '.docsync').mkdir(parents=True, exist_ok=True, mode=0o700)
                publish(target_root, name, data, digest, run['kind'])
            # Preserve every Shopee snapshot in the ledger, plus a stable latest-month marker.
            db.execute('INSERT OR REPLACE INTO source_files VALUES(?,?,?,?,?,?,?,?)',
                       (run['source_id'], receipt_key, record['day'], name, digest, len(data), rid, time.time()))
            db.execute('UPDATE source_runs SET saved=saved+1,updated=? WHERE id=?', (time.time(), rid))
            db.execute('UPDATE sources SET cursor=MAX(COALESCE(cursor,\'\'),?) WHERE id=?', (record['day'], run['source_id']))
            return {'state': 'duplicate' if duplicate else 'saved', 'name': name}
        if action == 'done':
            if task and (remaining_months(db, task) or run['manifest'] is not None):
                raise Conflict('Chưa xử lý hết từng tháng trong phạm vi lượt bổ sung.')
            received = {r[0] for r in db.execute('SELECT remote_key FROM source_files WHERE run_id=?', (rid,))}
            skipped = {r[0] for r in db.execute('SELECT remote_key FROM source_eim_skips WHERE run_id=?', (rid,))}
            received.update(skipped)
            expected = {r['key'] + ':' + rid if run['kind'] == 'shopee_orders' else r['key'] for r in manifest}
            if not expected.issubset(received):
                raise Conflict('Chưa nhận đủ các file đã chốt. Mốc của file thiếu giữ nguyên.')
            message = ('Đã giao file cho DocSync.' if run['handoff'] == 'current' else 'Đã nhận file; đang giữ riêng theo nguồn, chưa gửi workflow.') if manifest else 'Không có file mới trong phạm vi đã quét.'
            if task:
                message += f' Lượt bổ sung hoàn tất; bỏ qua {len(skipped)} file trùng tên trên EIM.'
                db.execute('UPDATE source_backfills SET completed=1 WHERE id=?', (task['id'],))
            db.execute("UPDATE source_runs SET state='saved',message=?,updated=? WHERE id=?", (message, time.time(), rid))
            return {'state': 'saved'}
        raise ValueError('Thao tác nguồn tải không hợp lệ.')


def act(root, p):
    action = p.get('action')
    if action == 'backfill_create':
        return create_backfill(root, p)
    if action == 'profile':
        bid, label = identifier(p.get('browser_id')), text(p.get('label'), 100, True)
        with database(root) as db:
            db.execute('INSERT INTO browser_profiles VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET label=excluded.label,seen=excluded.seen', (bid, label, time.time()))
        return {'ok': True}
    if action == 'save':
        return save(root, p)
    if action == 'start':
        return start(root, p)
    if action == 'archive':
        if not isinstance(p.get('archived'), bool):
            raise ValueError('Chọn trạng thái nguồn.')
        with database(root) as db:
            db.execute('BEGIN IMMEDIATE')
            expire(db)
            if db.execute("SELECT 1 FROM source_runs WHERE source_id=? AND state='running'", (p.get('source_id'),)).fetchone():
                raise Conflict('Dừng lượt tải trước khi lưu trữ nguồn.')
            db.execute('UPDATE sources SET archived=? WHERE id=?', (p['archived'], p.get('source_id')))
        return {'ok': True}
    return run_action(root, p)
