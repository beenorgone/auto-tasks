"""Desktop-first Accounting intake: permission/period preflight before any bank-file read."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from uuid import uuid4

import docsync_intake as intake
import docsync_workflows as workflows
import docsync_statement_parser as parser

ROUTE = '/wp-json/ivar/v1/intake/bank-statements'
INTERVAL = 900
CONFIG_INTERVAL = 30
MAX_FILES = 2000
MAX_BYTES = 10 * 1024 * 1024
STATES = {'pending': 'Chờ kiểm tra trước khi đọc', 'sending': 'Đang xử lý trên desktop', 'imported': 'Đã nạp',
          'duplicate': 'Đã có cùng tài khoản/kỳ — không đọc lại', 'manual': 'Cần kế toán kiểm tra',
          'error': 'Lỗi — cần xử lý', 'held': 'Đã dừng lượt'}


@contextmanager
def database(root):
    folder = Path(root) / '.docsync'
    path = folder / 'bank-statements.sqlite3'
    if folder.is_symlink() or path.is_symlink():
        raise ValueError('Đường dẫn trạng thái sao kê không hợp lệ.')
    folder.mkdir(exist_ok=True, mode=0o700)
    db = sqlite3.connect(path, timeout=5)
    path.chmod(0o600)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, label TEXT NOT NULL, kind TEXT NOT NULL, '
                       'path TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, next_scan INTEGER NOT NULL DEFAULT 0, '
                       'last_scan INTEGER NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT "")')
            db.execute('CREATE TABLE IF NOT EXISTS files (source_id TEXT NOT NULL, path TEXT NOT NULL, signature TEXT NOT NULL, '
                       'sha256 TEXT NOT NULL DEFAULT "", state TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0, '
                       'next_at INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL, outcome TEXT NOT NULL DEFAULT "", '
                       'PRIMARY KEY(source_id,path))')
            db.execute('CREATE INDEX IF NOT EXISTS bank_file_queue ON files(state,next_at,updated_at)')
            additions = {'sources': [('erp_source_id', 'TEXT NOT NULL DEFAULT ""'), ('remote_enabled', 'INTEGER NOT NULL DEFAULT 0'),
                                     ('request_id', 'TEXT NOT NULL DEFAULT ""'), ('request_status', 'TEXT NOT NULL DEFAULT ""'),
                                     ('restart_scan', 'INTEGER NOT NULL DEFAULT 0'), ('force_scan', 'INTEGER NOT NULL DEFAULT 0')],
                         'files': [('force_read', 'INTEGER NOT NULL DEFAULT 0'), ('batch_id', 'INTEGER NOT NULL DEFAULT 0')]}
            for table, fields in additions.items():
                columns = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
                for column, definition in fields:
                    if column not in columns:
                        db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
            db.execute('CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        yield db
    finally:
        db.close()


def client():
    credential = workflows.load_credential(for_erp=True)
    return intake.IntakeClient(os.getenv('DOCSYNC_ERP_URL', intake.DEFAULT_ORIGIN), credential['user'], credential['password'])


def check_access(api):
    """Diagnose the live MU policy before sending files or opening a bank document."""
    _, policy = api.request('/wp-json/ivar/v1/intake/flows')
    flow = next((f for f in policy.get('flows', []) if f.get('flow') == 'erp_bank_statements'), None)
    if flow is None:
        raise ValueError('Site chưa có luồng erp_bank_statements: cập nhật cặp MU App Password Guard, rồi duyệt Nạp sao kê ngân hàng cho đúng tài khoản DocSync.')
    if not flow.get('allowed'):
        raise ValueError('Chưa duyệt luồng Nạp sao kê ngân hàng cho tài khoản DocSync tại Cài đặt ERP → Integrations → Ứng dụng kết nối.')
    _, access = api.request(ROUTE + '/access')
    if not access.get('allowed'):
        raise ValueError(str(access.get('message') or 'Thiếu quyền nhập sao kê ngân hàng.')[:500])
    if access.get('parser_version') != parser.version():
        raise ValueError('Parser desktop khác Kế toán; cập nhật bundle DocSync trước khi đọc file.')
    return access


def save_source(root, data):
    """Central Accounting owns definitions; local changes only approve reading an existing folder on this machine."""
    if data.get('kind') != 'local' or type(data.get('enabled', False)) is not bool:
        raise ValueError('Nguồn hoặc quyền đọc không hợp lệ.')
    source_id = str(data.get('id', ''))
    with database(root) as db, db:
        old = db.execute('SELECT * FROM sources WHERE id=?', (source_id,)).fetchone()
        if not old or not old['erp_source_id']:
            raise ValueError('Tạo nguồn ở Kế toán rồi đồng bộ nguồn; máy chỉ cấp quyền đọc thư mục.')
        folder = Path(old['path'])
        if data.get('path') != old['path'] or not folder.is_absolute() or not folder.is_dir() or folder.is_symlink() or folder.resolve() == Path('/') or str(folder.resolve()) != old['path']:
            raise ValueError('Thư mục máy không khớp cấu hình Kế toán hoặc chưa đọc được.')
        db.execute('UPDATE sources SET enabled=?,next_scan=0 WHERE id=?', (int(data.get('enabled', False)), source_id))


def snapshot(root):
    with database(root) as db:
        sources = [dict(row) for row in db.execute('SELECT * FROM sources ORDER BY label LIMIT 20')]
        files = [dict(row) for row in db.execute('SELECT f.*,s.label AS source_label FROM files f JOIN sources s ON s.id=f.source_id '
                                               'ORDER BY f.updated_at DESC,f.path LIMIT 100')]
        counts = dict(db.execute('SELECT state,COUNT(*) FROM files GROUP BY state LIMIT 20').fetchall())
    return {'sources': sources, 'files': files, 'counts': counts, 'states': STATES,
            'interval_minutes': INTERVAL // 60, 'recent_limit': 100}


def act(root, data):
    action = data.get('action')
    if action in ('sync', 'check_access'):
        sync_sources(root, force=True)
    elif action == 'save':
        save_source(root, data)
    elif action in ('run', 'retry'):
        with database(root) as db:
            source = db.execute('SELECT * FROM sources WHERE id=?', (str(data.get('id', '')),)).fetchone()
        if not source or not source['enabled'] or not source['remote_enabled']:
            raise ValueError('Bật nguồn ở Kế toán và cấp quyền đọc trên máy trước.')
        api = client()
        check_access(api)
        sync_sources(root, force=True, api=api)
        with database(root) as db:
            source = db.execute('SELECT * FROM sources WHERE id=?', (source['id'],)).fetchone()
        if not source or not source['enabled'] or not source['remote_enabled']:
            raise ValueError('Nguồn đã tắt ở Kế toán; chưa đọc file.')
        if source['request_status'] != 'running':
            api.request(ROUTE + '/run', json_body={'source_id': source['erp_source_id'], 'force': False})
            sync_sources(root, force=True, api=api)
        process_one(root, source_id=source['id'])
    elif action == 'force_file':
        if data.get('confirmed') is not True:
            raise ValueError('Cần xác nhận Force đọc lại file cụ thể.')
        with database(root) as db, db:
            source = db.execute('SELECT * FROM sources WHERE id=?', (str(data.get('id', '')),)).fetchone()
            path = str(data.get('path', ''))
            if not source or not source['enabled'] or not source['remote_enabled'] or Path(path).suffix.lower() not in ('.xlsx', '.csv'):
                raise ValueError('Nguồn chưa bật hoặc file không hỗ trợ Force.')
            # Refresh stat metadata before Force; this scan never opens bank-file contents.
        scan(root, dict(source))
        with database(root) as db, db:
            changed = db.execute('UPDATE files SET state="pending",force_read=1,tries=0,next_at=0 WHERE source_id=? AND path=? AND state<>"sending"', (source['id'], path)).rowcount
            if not changed:
                raise ValueError('File đang xử lý hoặc không còn trong chỉ mục.')
        process_one(root, source_id=source['id'], file_path=path)
    else:
        raise ValueError('Thao tác không hợp lệ.')
    return snapshot(root)


def sync_sources(root, force=False, api=None):
    """Read only owner-scoped source metadata. A new run request is consumed once after local read consent."""
    now = int(time.time())
    with database(root) as db:
        checked = db.execute('SELECT value FROM settings WHERE name="sources_checked"').fetchone()
        if not force and checked and 0 <= now - int(checked[0]) < CONFIG_INTERVAL:
            return
    api = api or client()
    check_access(api)
    _, response = api.request(ROUTE + '/sources')
    sources = response.get('sources')
    if not isinstance(sources, list) or len(sources) > 20:
        raise ValueError('Không đọc đủ cấu hình nguồn Kế toán.')
    seen_ids, seen_paths = set(), set()
    for source in sources:
        if (not isinstance(source, dict) or not re.fullmatch(r'[a-z0-9_-]{1,40}', str(source.get('id', '')))
                or type(source.get('enabled')) is not bool or not isinstance(source.get('label'), str)
                or not isinstance(source.get('path'), str) or not source['path'].startswith('/')
                or len(source['path']) > 2048 or '\x00' in source['path']
                or source['id'] in seen_ids or source['path'] in seen_paths):
            raise ValueError('Cấu hình nguồn Kế toán không hợp lệ hoặc trùng thư mục.')
        seen_ids.add(source['id']); seen_paths.add(source['path'])
    with database(root) as db, db:
        db.execute('UPDATE sources SET remote_enabled=0')
        for source in sources:
            old = db.execute('SELECT * FROM sources WHERE erp_source_id=? OR path=? ORDER BY id LIMIT 2', (source['id'], source['path'])).fetchall()
            if len(old) > 1 or (old and old[0]['path'] != source['path']):
                raise ValueError('Nguồn máy xung đột thư mục; kiểm trước khi cấp quyền đọc.')
            local_id = old[0]['id'] if old else uuid4().hex
            if old:
                db.execute('UPDATE sources SET label=?,erp_source_id=?,remote_enabled=? WHERE id=?', (source['label'], source['id'], int(source['enabled']), local_id))
            else:
                db.execute('INSERT INTO sources(id,label,kind,path,enabled,erp_source_id,remote_enabled) VALUES(?,?,?,?,0,?,?)',
                           (local_id, source['label'], 'local', source['path'], source['id'], int(source['enabled'])))
            request = source.get('request') or {}
            if not isinstance(request, dict): raise ValueError('Yêu cầu nguồn không hợp lệ.')
            if old and old[0]['enabled'] and source['enabled'] and request.get('status') in ('queued', 'running') and request.get('id') != old[0]['request_id']:
                if not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}', str(request.get('id', ''))) or type(request.get('force')) is not bool:
                    raise ValueError('Mã yêu cầu nguồn không hợp lệ.')
                db.execute('UPDATE sources SET request_id=?,request_status="running",restart_scan=1,force_scan=?,next_scan=0,error="" WHERE id=?',
                           (request['id'], int(request['force']), local_id))
            elif old and request.get('id') == old[0]['request_id'] and request.get('status') == 'stopped' and old[0]['request_status'] != 'stopped':
                db.execute('UPDATE files SET state="held",force_read=0 WHERE source_id=? AND state="pending"', (local_id,))
                db.execute('UPDATE sources SET request_status="stopped",next_scan=? WHERE id=?', (now + INTERVAL, local_id))
        db.execute('INSERT INTO settings(name,value) VALUES("sources_checked",?) ON CONFLICT(name) DO UPDATE SET value=excluded.value', (str(now),))


def local_files(source):
    base = Path(source['path'])
    if not base.is_dir() or base.is_symlink(): raise ValueError('Không đọc được thư mục nguồn.')
    result = []
    for directory, folders, names in os.walk(base, followlinks=False):
        folders[:] = [n for n in folders if not n.startswith('.') and not (Path(directory) / n).is_symlink()]
        for name in names:
            file = Path(directory) / name
            if name.startswith(('.', '~$')) or file.is_symlink() or file.suffix.lower() not in ('.xlsx', '.csv', '.pdf', '.jpg', '.jpeg', '.png', '.zip', '.xls'): continue
            info = file.stat()
            if time.time() - info.st_mtime < 20: continue
            result.append((file.relative_to(base).as_posix(), f'{info.st_size}:{info.st_mtime_ns}', file.suffix.lower()))
            if len(result) > MAX_FILES: raise ValueError('Nguồn vượt 2.000 file; chọn thư mục hẹp hơn.')
    return result


def scan(root, source):
    """Index paths/stat only. Even PDFs are preflighted before being classified for manual processing."""
    now = int(time.time())
    try:
        files = local_files(source)
        with database(root) as db, db:
            for path, signature, suffix in files:
                state = 'pending' if int(signature.split(':')[0]) <= MAX_BYTES else 'manual'
                db.execute('INSERT INTO files(source_id,path,signature,state,updated_at,outcome) VALUES(?,?,?,?,?,?) '
                           'ON CONFLICT(source_id,path) DO UPDATE SET signature=excluded.signature,state=excluded.state,tries=0,next_at=0,'
                           'updated_at=excluded.updated_at,outcome=excluded.outcome,sha256="",force_read=0,batch_id=0 WHERE files.signature<>excluded.signature',
                           (source['id'], path, signature, state, now, '' if state == 'pending' else 'File vượt 10 MB; cần kế toán kiểm tra.'))
            if source['restart_scan']:
                db.execute('UPDATE files SET state="pending",force_read=?,tries=0,next_at=0 WHERE source_id=? AND (lower(path) LIKE "%.xlsx" OR lower(path) LIKE "%.csv") AND state<>"sending"', (source['force_scan'], source['id']))
            db.execute('UPDATE files SET state="pending" WHERE source_id=? AND state="held"', (source['id'],))
            db.execute('UPDATE sources SET last_scan=?,next_scan=?,restart_scan=0,force_scan=0,error="" WHERE id=?', (now, now + INTERVAL, source['id']))
    except (OSError, ValueError) as error:
        with database(root) as db, db:
            db.execute('UPDATE sources SET next_scan=?,error=? WHERE id=?', (now + INTERVAL, str(error)[:500], source['id']))


def report_progress(root, api, source_id):
    with database(root) as db:
        source = db.execute('SELECT * FROM sources WHERE id=?', (source_id,)).fetchone()
        if not source or not source['request_id'] or source['request_status'] != 'running': return
        counts = dict(db.execute('SELECT state,COUNT(*) FROM files WHERE source_id=? GROUP BY state', (source_id,)).fetchall())
    status = 'running' if counts.get('pending', 0) + counts.get('sending', 0) else 'error' if counts.get('error', 0) or source['error'] else 'done'
    api.request(ROUTE + '/progress', json_body={'source_id': source['erp_source_id'], 'request_id': source['request_id'], 'state': status, 'counts': counts, 'error': source['error']})
    if status != 'running':
        with database(root) as db, db: db.execute('UPDATE sources SET request_status=? WHERE id=? AND request_id=?', (status, source_id, source['request_id']))


def process_one(root, source_id=None, file_path=None):
    """Permission and period checks precede every read, then a private snapshot is parsed locally and delivered once."""
    now = int(time.time())
    try: sync_sources(root)
    except (intake.IntakeError, OSError, ValueError, KeyError) as error:
        with database(root) as db, db:
            db.execute('UPDATE sources SET error=? WHERE enabled=1', (str(error)[:500],))
        return
    with database(root) as db:
        sources = [dict(r) for r in db.execute('SELECT * FROM sources WHERE enabled=1 AND remote_enabled=1 AND next_scan<=? AND (? IS NULL OR id=?) ORDER BY next_scan LIMIT 1', (now, source_id, source_id))]
    for source in sources: scan(root, source)
    with database(root) as db, db:
        db.execute('UPDATE files SET state="pending" WHERE state="sending" AND updated_at<?', (now - 300,))
        row = db.execute('SELECT f.*,s.path AS base,s.erp_source_id FROM files f JOIN sources s ON s.id=f.source_id '
                         'WHERE s.enabled=1 AND s.remote_enabled=1 AND s.erp_source_id<>"" AND f.state="pending" AND f.next_at<=? AND (? IS NULL OR s.id=?) AND (? IS NULL OR f.path=?) ORDER BY f.updated_at,f.path LIMIT 1', (now, source_id, source_id, file_path, file_path)).fetchone()
        if row is None:
            active = [r['id'] for r in db.execute('SELECT id FROM sources WHERE enabled=1 AND remote_enabled=1 AND request_status="running"')]
        else:
            row = dict(row); active = []
            if not db.execute('UPDATE files SET state="sending",updated_at=? WHERE source_id=? AND path=? AND state="pending"', (now, row['source_id'], row['path'])).rowcount: return
    try: api = client()
    except (OSError, ValueError, intake.IntakeError) as error:
        with database(root) as db, db:
            db.execute('UPDATE sources SET error=? WHERE enabled=1', (str(error)[:500],))
            if row: db.execute('UPDATE files SET state="pending" WHERE source_id=? AND path=?', (row['source_id'], row['path']))
        return
    if row is None:
        for id in active:
            try: report_progress(root, api, id)
            except (intake.IntakeError, ValueError) as error:
                with database(root) as db, db: db.execute('UPDATE sources SET error=? WHERE id=?', ('Chưa gửi được tiến độ: ' + str(error)[:450], id))
        return
    state, note, sha, batch_id = 'error', '', '', 0
    tries = row['tries'] + 1
    try:
        _, before = api.request(ROUTE + '/preflight', query={'source_id': row['erp_source_id'], 'file_id': row['path'], 'force': '1' if row['force_read'] else '0'})
        if before.get('status') == 'exists' and not row['force_read']:
            state, batch_id = 'duplicate', int(before['batch_id'])
            note = 'Đã có cùng tài khoản/kỳ — chưa mở/đọc lại file. Lượt nạp #' + str(batch_id)
        elif Path(row['path']).suffix.lower() not in ('.xlsx', '.csv'):
            state, note = 'manual', 'PDF/ảnh/ZIP/XLS chưa nạp tự động. Nếu có XLSX/CSV cùng tài khoản/kỳ, ưu tiên bản đó.'
        elif before.get('status') == 'needs_identity':
            state, note = 'manual', 'Tên file chưa đủ tài khoản/kỳ. Chỉ Force mới đọc nhận diện; không tự đoán từ thư mục quý/năm.'
        elif before.get('status') not in ('new', 'force_allowed'):
            raise ValueError('API chưa xác nhận được kiểm tra trước khi đọc; chưa mở file.')
        else:
            path = Path(row['base']) / row['path']; base = Path(row['base']).resolve()
            if not path.resolve().is_relative_to(base) or any(part.is_symlink() for part in [path, *path.parents] if part != base): raise ValueError('File nguồn không hợp lệ.')
            info = path.stat()
            if f'{info.st_size}:{info.st_mtime_ns}' != row['signature']: raise ValueError('File đã đổi; chờ quét lại.')
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
                info = os.fstat(stream.fileno())
                if info.st_size > MAX_BYTES: raise ValueError('File vượt 10 MB.')
                content = stream.read(MAX_BYTES + 1)
            sha = hashlib.sha256(content).hexdigest()
            with tempfile.TemporaryDirectory(prefix='docsync-statement-') as folder:
                snapshot_path = Path(folder) / ('original' + path.suffix.lower())
                with os.fdopen(os.open(snapshot_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as stream: stream.write(content)
                payload = parser.extract(snapshot_path, path.name)
                if payload.get('sha256') != sha: raise ValueError('Dữ liệu desktop không khớp bản sao riêng tư.')
                with snapshot_path.open('rb') as stream:
                    _, result = api.request(ROUTE, upload=(path.name, stream, len(content), {'sha256': sha, 'source_id': row['erp_source_id'], 'file_id': row['path'],
                        'revision': row['signature'], 'force': '1' if row['force_read'] else '0', 'desktop_payload': json.dumps(payload, ensure_ascii=False)}))
            if result.get('status') not in ('imported', 'duplicate') or (type(result.get('batch_id')) is not int or result['batch_id'] <= 0): raise ValueError('API chưa xác nhận lượt nhập.')
            state, batch_id = result['status'], result['batch_id']; note = 'Lượt nạp Kế toán #' + str(batch_id)
    except intake.IntakeError as error:
        state = 'manual' if error.status == 422 else 'pending' if tries < 4 and error.status in (0, 409, 429, 500, 502, 503) else 'error'
        note = str(error)
        if error.status in (401, 403):
            with database(root) as db, db:
                db.execute('UPDATE sources SET error=? WHERE id=?', ('API chặn quyền; kiểm MU Guard, luồng sao kê và quyền ngân hàng.', row['source_id']))
                db.execute('DELETE FROM settings WHERE name="sources_checked"')
    except (OSError, ValueError) as error:
        state, note = 'manual', str(error)[:500]
    with database(root) as db, db:
        db.execute('UPDATE files SET state=?,tries=?,next_at=?,updated_at=?,outcome=?,sha256=?,batch_id=?,force_read=? WHERE source_id=? AND path=? AND signature=?',
                   (state, tries, now + min(3600, 60 * 2 ** tries), int(time.time()), note, sha, batch_id, row['force_read'] if state == 'pending' else 0, row['source_id'], row['path'], row['signature']))
    try: report_progress(root, api, row['source_id'])
    except (intake.IntakeError, ValueError) as error:
        with database(root) as db, db: db.execute('UPDATE sources SET error=? WHERE id=?', ('Chưa gửi được tiến độ: ' + str(error)[:450], row['source_id']))
