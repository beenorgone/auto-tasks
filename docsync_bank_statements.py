"""Multiple explicit local folder sources feeding the single ERP bank-statement intake."""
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

ROUTE = '/wp-json/ivar/v1/intake/bank-statements'
INTERVAL = 900
MAX_FILES = 2000
MAX_BYTES = 10 * 1024 * 1024
STATES = {'pending': 'Chờ nạp', 'sending': 'Đang gửi', 'imported': 'Đã nạp', 'duplicate': 'Đã có',
          'manual': 'Cần kế toán kiểm tra', 'error': 'Lỗi — cần xử lý'}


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
            columns = {row[1] for row in db.execute('PRAGMA table_info(sources)')}
            for column, definition in [('erp_source_id', 'TEXT NOT NULL DEFAULT ""'), ('remote_enabled', 'INTEGER NOT NULL DEFAULT 0')]:
                if column not in columns:
                    db.execute(f'ALTER TABLE sources ADD COLUMN {column} {definition}')
            db.execute('CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL)')
        yield db
    finally:
        db.close()


def save_source(root, data):
    """Require an explicit local directory; Source definitions belong to Accounting; this machine only approves folder access."""
    kind, path = data.get('kind'), str(data.get('path', '')).strip()
    label = str(data.get('label', '')).strip()
    if kind != 'local' or not label or len(label) > 100 or len(path) > 2048:
        raise ValueError('Chọn loại nguồn, tên và đường dẫn hợp lệ.')
    if type(data.get('enabled', False)) is not bool:
        raise ValueError('Trạng thái nguồn không hợp lệ.')
    if kind == 'local':
        folder = Path(path).expanduser()
        if not folder.is_absolute() or not folder.is_dir() or folder.is_symlink() or folder.resolve() == Path('/'):
            raise ValueError('Chọn thư mục thật, có thể đọc; không chọn toàn bộ máy.')
        path = str(folder.resolve())
    source_id = str(data.get('id') or uuid4().hex)
    if not re.fullmatch(r'[a-f0-9]{32}', source_id):
        raise ValueError('Mã nguồn không hợp lệ.')
    with database(root) as db, db:
        old = db.execute('SELECT * FROM sources WHERE id=?', (source_id,)).fetchone()
        if not old or not old['erp_source_id']:
            raise ValueError('Tạo nguồn ở Kế toán rồi đồng bộ nguồn; máy chỉ cấp quyền đọc thư mục.')
        label = old['label']
        if old and (old['path'] != path or old['kind'] != kind):
            raise ValueError('Tạo nguồn mới khi đổi vị trí để giữ đúng lịch sử nguồn cũ.')
        if not old and db.execute('SELECT COUNT(*) FROM sources').fetchone()[0] >= 20:
            raise ValueError('Tối đa 20 nguồn trên máy.')
        db.execute('INSERT INTO sources(id,label,kind,path,enabled) VALUES(?,?,?,?,?) '
                   'ON CONFLICT(id) DO UPDATE SET label=excluded.label,enabled=excluded.enabled,next_scan=0',
                   (source_id, label, kind, path, int(data.get('enabled', False))))
    return source_id


def snapshot(root):
    with database(root) as db:
        sources = [dict(row) for row in db.execute('SELECT * FROM sources ORDER BY label LIMIT 20')]
        files = [dict(row) for row in db.execute('SELECT f.*,s.label AS source_label FROM files f JOIN sources s ON s.id=f.source_id '
                                               'ORDER BY f.updated_at DESC,f.path LIMIT 100')]
        counts = dict(db.execute('SELECT state,COUNT(*) FROM files GROUP BY state LIMIT 20').fetchall())
    return {'sources': sources, 'files': files, 'counts': counts, 'states': STATES,
            'interval_minutes': INTERVAL // 60, 'recent_limit': 100}


def act(root, data):
    if data.get('action') == 'sync':
        try:
            sync_sources(root, force=True)
        except intake.IntakeError as error:
            raise ValueError('Không đồng bộ được nguồn Kế toán; kiểm tài khoản và kết nối.') from error
    elif data.get('action') == 'save':
        save_source(root, data)
    elif data.get('action') == 'retry':
        with database(root) as db, db:
            db.execute('UPDATE files SET state="pending",tries=0,next_at=0 WHERE source_id=? AND state="error"', (str(data.get('id', '')),))
    else:
        raise ValueError('Thao tác không hợp lệ.')
    return snapshot(root)


def sync_sources(root, force=False):
    """Mirror Accounting definitions, preserving local read consent; stale remote config never authorizes upload."""
    now = int(time.time())
    with database(root) as db:
        checked = db.execute('SELECT value FROM settings WHERE name="sources_checked"').fetchone()
        if not force and checked and now - int(checked[0]) < INTERVAL:
            return
    credential = workflows.load_credential(for_erp=True)
    client = intake.IntakeClient(os.getenv('DOCSYNC_ERP_URL', intake.DEFAULT_ORIGIN), credential['user'], credential['password'])
    _, response = client.request(ROUTE + '/sources')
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
        seen_ids.add(source['id'])
        seen_paths.add(source['path'])
    with database(root) as db, db:
        db.execute('UPDATE sources SET remote_enabled=0')
        for source in sources:
            old = db.execute('SELECT * FROM sources WHERE erp_source_id=? OR path=? ORDER BY id LIMIT 2', (source['id'], source['path'])).fetchall()
            if len(old) > 1 or (old and old[0]['path'] != source['path']):
                raise ValueError('Nguồn máy xung đột thư mục; kiểm lại trước khi cấp quyền đọc.')
            if old:
                db.execute('UPDATE sources SET label=?,erp_source_id=?,remote_enabled=? WHERE id=?',
                           (source['label'], source['id'], int(source['enabled']), old[0]['id']))
            else:
                db.execute('INSERT INTO sources(id,label,kind,path,enabled,erp_source_id,remote_enabled) VALUES(?,?,?,?,0,?,?)',
                           (uuid4().hex, source['label'], 'local', source['path'], source['id'], int(source['enabled'])))
        db.execute('INSERT INTO settings(name,value) VALUES("sources_checked",?) ON CONFLICT(name) DO UPDATE SET value=excluded.value', (str(now),))


def local_files(source):
    base = Path(source['path'])
    if not base.is_dir() or base.is_symlink():
        raise ValueError('Không đọc được thư mục nguồn.')
    result = []
    for directory, folders, names in os.walk(base, followlinks=False):
        folders[:] = [n for n in folders if not n.startswith('.') and not (Path(directory) / n).is_symlink()]
        for name in names:
            file = Path(directory) / name
            if name.startswith(('.', '~$')) or file.is_symlink() or file.suffix.lower() not in ('.xlsx', '.csv', '.pdf', '.jpg', '.png', '.zip', '.xls'):
                continue
            info = file.stat()
            if time.time() - info.st_mtime < 20:
                continue
            result.append((file.relative_to(base).as_posix(), f'{info.st_size}:{info.st_mtime_ns}', file.suffix.lower()))
            if len(result) > MAX_FILES:
                raise ValueError('Nguồn vượt 2.000 file; chọn thư mục hẹp hơn. Chưa công bố đã quét đủ.')
    return result


def scan(root, source):
    """One failed source remains visible without preventing other sources from scanning."""
    now = int(time.time())
    try:
        files = local_files(source)
        with database(root) as db, db:
            for path, signature, suffix in files:
                state = 'pending' if suffix in ('.xlsx', '.csv') and int(signature.split(':')[0]) <= MAX_BYTES else 'manual'
                note = '' if state == 'pending' else 'Cần XLSX/CSV ≤ 10 MB; PDF/ảnh/ZIP/XLS cần kế toán kiểm tra, chưa nạp tự động.'
                db.execute('INSERT INTO files(source_id,path,signature,state,updated_at,outcome) VALUES(?,?,?,?,?,?) '
                           'ON CONFLICT(source_id,path) DO UPDATE SET signature=excluded.signature,state=excluded.state,'
                           'tries=0,next_at=0,updated_at=excluded.updated_at,outcome=excluded.outcome,sha256="" '
                           'WHERE files.signature<>excluded.signature', (source['id'], path, signature, state, now, note))
            db.execute('UPDATE sources SET last_scan=?,next_scan=?,error="" WHERE id=?', (now, now + INTERVAL, source['id']))
    except (OSError, ValueError):
        with database(root) as db, db:
            db.execute('UPDATE sources SET next_scan=?,error=? WHERE id=?', (now + INTERVAL, 'Không quét đủ nguồn; kiểm thư mục/kết nối và giới hạn 2.000 file.', source['id']))


def process_one(root):
    """Claim one durable upload; bounded retries and no invoice or payment-confirmation actions."""
    now = int(time.time())
    try:
        sync_sources(root)
    except (intake.IntakeError, OSError, ValueError, KeyError):
        with database(root) as db, db:
            db.execute('UPDATE sources SET error=? WHERE enabled=1', ('Chưa đồng bộ được nguồn Kế toán; tạm dừng gửi, kiểm kết nối và đồng bộ lại.',))
        return
    with database(root) as db:
        sources = [dict(r) for r in db.execute('SELECT * FROM sources WHERE enabled=1 AND remote_enabled=1 AND next_scan<=? ORDER BY next_scan LIMIT 1', (now,))]
    for source in sources:
        scan(root, source)
    with database(root) as db, db:
        # A worker interruption may have lost the HTTP response; SHA idempotency makes replay safe.
        db.execute('UPDATE files SET state="pending" WHERE state="sending" AND updated_at<?', (now - 300,))
        row = db.execute('SELECT f.*,s.kind,s.path AS base,s.erp_source_id FROM files f JOIN sources s ON s.id=f.source_id '
                         'WHERE s.enabled=1 AND s.remote_enabled=1 AND s.erp_source_id<>"" AND f.state="pending" AND f.next_at<=? ORDER BY f.updated_at LIMIT 1', (now,)).fetchone()
        if row is None:
            return
        row = dict(row)
        claimed = db.execute('UPDATE files SET state="sending",updated_at=? WHERE source_id=? AND path=? AND state="pending"',
                             (now, row['source_id'], row['path'])).rowcount
    if not claimed:
        return
    state, note, sha = 'error', '', ''
    tries = row['tries'] + 1
    try:
        credential = workflows.load_credential(for_erp=True)
        client = intake.IntakeClient(os.getenv('DOCSYNC_ERP_URL', intake.DEFAULT_ORIGIN), credential['user'], credential['password'])
        path = Path(row['base']) / row['path']
        base = Path(row['base']).resolve()
        if not path.resolve().is_relative_to(base) or any(part.is_symlink() for part in [path, *path.parents] if part != base):
            raise ValueError('File nguồn không hợp lệ.')
        info = path.stat()
        if f'{info.st_size}:{info.st_mtime_ns}' != row['signature']:
            raise ValueError('File đã đổi sau khi quét; chờ lượt quét mới.')
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
            info = os.fstat(stream.fileno())
            if info.st_size > MAX_BYTES:
                raise ValueError('File vượt 10 MB.')
            content = stream.read(MAX_BYTES + 1)
        sha = hashlib.sha256(content).hexdigest()
        with tempfile.TemporaryFile() as stream:
            stream.write(content)
            stream.seek(0)
            _, result = client.request(ROUTE, upload=(Path(row['path']).name, stream, len(content), {'sha256': sha, 'source_id': row['erp_source_id'], 'file_id': row['path'], 'revision': row['signature']}))
        if result.get('status') not in ('imported', 'duplicate') or not isinstance(result.get('batch_id'), int):
            raise ValueError('API chưa xác nhận lượt nhập; cần kiểm tra ERP.')
        state, note = result['status'], 'Lượt nạp ERP #' + str(result['batch_id'])
    except intake.IntakeError as error:
        state = 'manual' if error.status == 422 else 'pending' if tries < 4 and error.status in (0, 409, 429, 500, 502, 503) else 'error'
        note = str(error)
    except (OSError, ValueError):
        note = 'Chưa gửi được file; kiểm kết nối DocSync, tài khoản hoặc file đã thay đổi.'
    with database(root) as db, db:
        db.execute('UPDATE files SET state=?,tries=?,next_at=?,updated_at=?,outcome=?,sha256=? WHERE source_id=? AND path=? AND signature=?',
                   (state, tries, now + min(3600, 60 * 2 ** tries), int(time.time()), note, sha, row['source_id'], row['path'], row['signature']))
