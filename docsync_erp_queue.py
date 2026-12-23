"""Company-only, locally reviewed ERP attachment queue; never uploads from watcher."""
from contextlib import contextmanager, closing
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
from xml.etree import ElementTree
from pathlib import Path
import sqlite3
import subprocess
from tempfile import NamedTemporaryFile
import time
from types import SimpleNamespace
import unicodedata
from urllib.parse import urlsplit

import docsync_daily as daily
import docsync_intake as intake
import docsync_workflows as workflows
from docsync_paths import workspace_paths, state_directory

COMPANY_TAX = '0109555754'
COMPANY_SENDERS = {'CONG TY TNHH TM VA DV IVAR VIET NAM',
                   'CONG TY TNHH THUONG MAI VA DICH VU IVAR VIET NAM'}
MAX_BATCH = 30


def normalize(value):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD', value.upper().replace('Đ', 'D'))
                           if not unicodedata.combining(c)).split())


@contextmanager
def database(root):
    with workflows.database(root, write=True) as db:
        db.execute('CREATE TABLE IF NOT EXISTS erp_queue_meta (key TEXT PRIMARY KEY, value INTEGER NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS erp_queue ('
                   'sha256 TEXT PRIMARY KEY, path TEXT NOT NULL, kind TEXT NOT NULL, evidence TEXT NOT NULL, '
                   "state TEXT NOT NULL DEFAULT 'pending', target INTEGER, field TEXT, outcome TEXT NOT NULL DEFAULT '', "
                   'updated_at INTEGER NOT NULL)')
        columns = {row[1] for row in db.execute('PRAGMA table_info(erp_queue)')}
        if 'storage' not in columns:
            db.execute("ALTER TABLE erp_queue ADD COLUMN storage TEXT NOT NULL DEFAULT 'accounting'")
        if 'review_url' not in columns:
            db.execute("ALTER TABLE erp_queue ADD COLUMN review_url TEXT NOT NULL DEFAULT ''")
        db.execute('CREATE TABLE IF NOT EXISTS erp_queue_seen (path TEXT PRIMARY KEY, signature TEXT NOT NULL)')
        db.execute('CREATE INDEX IF NOT EXISTS erp_queue_state ON erp_queue(state, updated_at)')
        yield db


@contextmanager
def readonly(path):
    if not path.is_file() or path.is_symlink():
        yield None
        return
    with closing(sqlite3.connect(path.absolute().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        yield db


def scan(root, *, state=None, paths=None):
    """Incrementally consume organizer receipts without holding SQLite locks during parsing."""
    with database(root):
        pass
    with (root / '.docsync' / 'erp-queue-scan.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        configured = paths or workspace_paths()
        _scan(root, state or state_directory(), configured)
        scan_intake(root, configured)


def _scan(root, state, paths):
    with readonly(state / 'processed.db') as source, readonly(state / 'unc.db') as unc:
        if source is None:
            with database(root) as db:
                db.execute("INSERT OR IGNORE INTO erp_queue_meta VALUES ('since', ?)", (int(time.time()),))
            return
        with database(root) as db:
            db.execute("INSERT OR IGNORE INTO erp_queue_meta VALUES ('since', ?)", (int(time.time()),))
            since = db.execute("SELECT value FROM erp_queue_meta WHERE key='since'").fetchone()[0]
            previous = db.execute("SELECT value FROM erp_queue_meta WHERE key='cursor'").fetchone()
            if previous is None:
                maximum = source.execute('SELECT COALESCE(MAX(id),0) FROM processed_files').fetchone()[0]
                db.execute("INSERT INTO erp_queue_meta VALUES ('cursor', ?)", (maximum,))
                return
            cursor = previous[0]
        rows = source.execute('SELECT * FROM processed_files WHERE id>? ORDER BY id LIMIT 30', (cursor,)).fetchall()
        additions = []
        for row in rows:
            evidence, kind = None, None
            if str(row['processed_at']) >= time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(since)):
                if row['status'] in ('invoice', 'invoice-xml'):
                    cached = source.execute('SELECT * FROM invoice_metadata_cache WHERE sha256=?', (row['sha256'],)).fetchone()
                    if (cached and cached['is_invoice'] == '1' and cached['buyer_is_ivar'] == '1'
                            and cached['seller_is_ivar'] != '1' and cached['parse_source'] in ('xml', 'pdf-text')):
                        if company_invoice(row, paths):
                            kind, evidence = 'invoice', f'Bên mua IVAR · MST {COMPANY_TAX} · {cached["parse_source"]}'
                elif row['status'] == 'unc':
                    cached = unc.execute('SELECT d.* FROM unc_documents d JOIN unc_files f ON f.document_id=d.id '
                                         "WHERE f.file_sha256=? AND d.doc_type='UNC' LIMIT 1",
                                         (row['sha256'],)).fetchone() if unc is not None else None
                    if cached is None:
                        cached = parse_new_unc(row, paths)
                    if cached and cached['parse_status'] == 'PARSED' and normalize(cached['sender_name'] or '') in COMPANY_SENDERS:
                        kind, evidence = 'unc', 'Bên chuyển tiền: ' + cached['sender_name']
            if evidence:
                file = Path(row['final_path'] or '')
                accounting = Path(paths['IVAR_DATA']).absolute()
                if file.is_absolute() and file.is_relative_to(accounting) and file.suffix.lower() in ('.pdf', '.xml'):
                    relative = file.relative_to(accounting).as_posix()
                    daily.file_parts(relative)
                    additions.append((row['sha256'], relative, kind, evidence, int(time.time())))
            cursor = row['id']
        with database(root) as db:
            db.executemany('INSERT INTO erp_queue(sha256,path,kind,evidence,updated_at) VALUES (?,?,?,?,?) '
                           "ON CONFLICT(sha256) DO UPDATE SET path=excluded.path WHERE erp_queue.storage='accounting'", additions)
            db.execute("UPDATE erp_queue_meta SET value=? WHERE key='cursor'", (cursor,))


def scan_intake(root, paths):
    """Review settled new files directly; preserve originals and queue a hash-bound local snapshot."""
    with database(root) as db:
        since = db.execute("SELECT value FROM erp_queue_meta WHERE key='since'").fetchone()[0]
    folders = {Path(value).absolute() for value in (paths.get('DOCSYNC_DOWNLOADS_SCAN'),
               paths.get('DOCSYNC_DOCUMENTS_SCAN'), paths.get('DOCSYNC_ROOT')) if value}
    processed = 0
    for folder in sorted(folders):
        if not folder.is_dir() or folder.is_symlink():
            continue
        for file in folder.iterdir():
            if file.suffix.lower() not in ('.pdf', '.xml') or file.name.startswith('.'):
                continue
            try:
                info = file.lstat()
            except FileNotFoundError:
                continue
            if (not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 25 * 1024 * 1024
                    or max(info.st_mtime, info.st_ctime) < since
                    or time.time() - max(info.st_mtime, info.st_ctime) < 20):
                continue
            signature = workflows.file_signature(info)
            with database(root) as db:
                previous = db.execute('SELECT signature FROM erp_queue_seen WHERE path=?', (str(file),)).fetchone()
            if previous and previous[0] == signature:
                continue
            ingested = ingest_file(root, file, info)
            with database(root) as db:
                if ingested:
                    db.execute('INSERT INTO erp_queue_seen VALUES (?,?) ON CONFLICT(path) DO UPDATE SET signature=excluded.signature',
                           (str(file), signature))
            processed += 1
            if processed >= 30:
                return


def ingest_file(root, file, info):
    spool = root / '.docsync' / 'erp-queue-files'
    if spool.is_symlink() or spool.parent.is_symlink():
        raise OSError('Thư mục bản sao hàng chờ không hợp lệ.')
    spool.mkdir(mode=0o700, exist_ok=True)
    key = b'DocSync direct intake snapshot'
    token = daily.file_token(key, file.name, info)
    temporary = None
    try:
        with daily.selected_source(file.parent, key, file.name, token) as source:
            with intake.selected_file(file, 25 * 1024 * 1024, True, open_source=lambda _: source) as (snapshot, size, sha):
                with NamedTemporaryFile(dir=spool, prefix='intake-', suffix=file.suffix.lower(), delete=False) as output:
                    temporary = Path(output.name)
                    shutil.copyfileobj(snapshot, output, 256 * 1024)
        receipt = {'final_path': str(temporary), 'sha256': sha}
        spool_paths = {'IVAR_DATA': str(spool)}
        kind = evidence = None
        if temporary.suffix == '.xml':
            if buyer_tax_matches(temporary.read_bytes()):
                kind, evidence = 'invoice', f'Bên mua IVAR · MST {COMPANY_TAX} · XML'
        else:
            result = subprocess.run(['pdftotext', '-layout', str(temporary), '-'], capture_output=True, timeout=10, check=True)
            text = result.stdout.decode('utf-8', errors='replace')
            if ('HOA DON' in normalize(text) or 'INVOICE' in normalize(text)) and pdf_buyer_matches(text):
                kind, evidence = 'invoice', f'Bên mua IVAR · MST {COMPANY_TAX} · PDF'
            else:
                bank = parse_new_unc(receipt, spool_paths)
                if bank and bank['parse_status'] == 'PARSED' and normalize(bank['sender_name'] or '') in COMPANY_SENDERS:
                    kind, evidence = 'unc', 'Bên chuyển tiền: ' + bank['sender_name']
        if kind:
            # Keep the original filename for browser review, and use the hash as a private namespace.
            destination = spool / sha
            if destination.is_symlink():
                raise OSError('Đường dẫn bản sao không hợp lệ.')
            destination.mkdir(mode=0o700, exist_ok=True)
            target = destination / file.name
            try:
                os.link(temporary, target)
            except FileExistsError:
                with source_file({'path': f'{sha}/{file.name}', 'sha256': sha, 'storage': 'intake'}, root=root):
                    pass
            with database(root) as db:
                db.execute('INSERT INTO erp_queue(sha256,path,kind,evidence,updated_at,storage) VALUES (?,?,?,?,?,?) '
                           'ON CONFLICT(sha256) DO NOTHING',
                           (sha, f'{sha}/{file.name}', kind, evidence, int(time.time()), 'intake'))
        return True
    except (ValueError, FileNotFoundError, subprocess.SubprocessError):
        # Retry transient parsing/read failures without marking this version as seen.
        return False
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def buyer_tax_matches(data):
    """Require the exact buyer tax ID in structured invoice XML, never a name substring."""
    if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
        return False
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError:
        return False
    buyers = [node for node in root.iter() if node.tag.split('}')[-1] == 'NMua']
    taxes = [re.sub(r'\s', '', node.text or '') for buyer in buyers for node in buyer.iter()
             if node.tag.split('}')[-1] == 'MST']
    return bool(taxes) and all(tax == COMPANY_TAX for tax in taxes)


def pdf_buyer_matches(text):
    normalized = '\n'.join(normalize(line) for line in text.splitlines())
    section = re.search(r"(?:HO TEN NGUOI MUA HANG|CUSTOMER'?S NAME|NGUOI MUA HANG|BUYER)"
                        r"(.{0,2200}?)(?:HINH THUC THANH TOAN|METHOD OF PAYMENT|DONG TIEN THANH TOAN|\bSTT\b)",
                        normalized, re.S)
    if not section:
        return False
    taxes = re.findall(r'(?:MA SO THUE|TAX CODE|MST)\s*[:：]?\s*([0-9][0-9 \t-]{8,20})', section.group(1))
    return bool(taxes) and all(re.sub(r'\s', '', tax).strip() == COMPANY_TAX for tax in taxes)


def company_invoice(receipt, paths):
    file = Path(receipt['final_path'] or '')
    accounting = Path(paths['IVAR_DATA']).absolute()
    if not file.is_absolute() or not file.is_relative_to(accounting) or file.suffix.lower() not in ('.pdf', '.xml'):
        return False
    row = {'path': file.relative_to(accounting).as_posix(), 'sha256': receipt['sha256']}
    try:
        with source_file(row, paths=paths) as stream:
            data = stream.read(25 * 1024 * 1024 + 1)
        if len(data) > 25 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != row['sha256']:
            return False
        if file.suffix.lower() == '.xml':
            return buyer_tax_matches(data)
        with NamedTemporaryFile(suffix='.pdf') as snapshot:
            snapshot.write(data); snapshot.flush()
            result = subprocess.run(['pdftotext', '-layout', snapshot.name, '-'], capture_output=True, timeout=10, check=True)
            return pdf_buyer_matches(result.stdout.decode('utf-8', errors='replace'))
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def parse_new_unc(receipt, paths):
    """Reuse the bank parser on verified bytes with a wall-time bound; unknowns stay out."""
    file = Path(receipt['final_path'] or '')
    accounting = Path(paths['IVAR_DATA']).absolute()
    if not file.is_absolute() or not file.is_relative_to(accounting) or file.suffix.lower() != '.pdf':
        return None
    row = {'path': file.relative_to(accounting).as_posix(), 'sha256': receipt['sha256']}
    try:
        with source_file(row, paths=paths) as stream, NamedTemporaryFile(suffix='.pdf') as snapshot:
            size = 0
            for chunk in iter(lambda: stream.read(256 * 1024), b''):
                size += len(chunk)
                if size > 25 * 1024 * 1024:
                    return None
                snapshot.write(chunk)
            snapshot.flush()
            snapshot.seek(0)
            verify_snapshot(snapshot, receipt['sha256'])
            result = subprocess.run(
                [os.sys.executable, '-c', 'import json,sys; from pathlib import Path; '
                 'from unc_db import parse_unc_document; print(json.dumps(parse_unc_document(Path(sys.argv[1]))))', snapshot.name],
                cwd=Path(__file__).resolve().parent, capture_output=True, timeout=30, check=True)
            data = json.loads(result.stdout)
            return data if data.get('doc_type') == 'UNC' else None
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def snapshot(root):
    with database(root) as db:
        initialized = db.execute("SELECT 1 FROM erp_queue_meta WHERE key='since'").fetchone()
    if not initialized:
        scan(root)
    with database(root) as db:
        rows = [dict(row) for row in db.execute('SELECT * FROM erp_queue ORDER BY updated_at DESC LIMIT 300')]
        since = db.execute("SELECT value FROM erp_queue_meta WHERE key='since'").fetchone()[0]
        counts = dict(db.execute('SELECT state,COUNT(*) FROM erp_queue GROUP BY state').fetchall())
    return {'files': rows, 'counts': counts, 'since': since, 'company_tax': COMPANY_TAX,
            'configured': workflows.credential_configured(for_erp=True)}


def get_row(root, sha):
    if not isinstance(sha, str) or len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
        raise ValueError('Chọn file từ hàng chờ ERP.')
    with database(root) as db:
        row = db.execute('SELECT * FROM erp_queue WHERE sha256=?', (sha,)).fetchone()
    if row is None:
        raise ValueError('File không có trong hàng chờ công ty.')
    return dict(row)


def verify_snapshot(stream, expected):
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(256 * 1024), b''):
        digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError('Nội dung file đã đổi; cần nhận diện công ty lại.')
    stream.seek(0)


@contextmanager
def source_file(row, *, paths=None, root=None):
    if row.get('storage', 'accounting') == 'intake':
        accounting = (root or Path((paths or workspace_paths())['DOCSYNC_ROOT'])) / '.docsync' / 'erp-queue-files'
        if accounting.is_symlink() or accounting.parent.is_symlink():
            raise ValueError('Thư mục bản sao hàng chờ không hợp lệ.')
    else:
        accounting = Path((paths or workspace_paths())['IVAR_DATA'])
    # selected_source verifies each path component with O_NOFOLLOW and binds to this version.
    path = accounting / row['path']
    token_key = b'DocSync company queue file version'
    token = daily.file_token(token_key, row['path'], path.lstat())
    with daily.selected_source(accounting, token_key, row['path'], token) as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(256 * 1024), b''):
            digest.update(chunk)
        if digest.hexdigest() != row['sha256']:
            raise ValueError('Nội dung file đã đổi; cần nhận diện công ty lại.')
        stream.seek(0)
        yield stream


def act(root, key, payload):
    action = payload.get('action')
    if action in ('targets', 'record', 'types', 'credential'):
        return daily.dispatch(root, key, action, dict(payload, type='po'))
    selections = payload.get('files')
    if not isinstance(selections, list) or not 1 <= len(selections) <= MAX_BATCH or not all(isinstance(item, str) for item in selections) or len(set(selections)) != len(selections):
        raise ValueError('Chọn từ 1 đến 30 file khác nhau.')
    rows = [get_row(root, sha) for sha in selections]
    if action == 'assign':
        target = daily.record_id(payload)
        field = payload.get('field')
        result = daily.dispatch(root, key, 'record', {'type': 'po', 'id': target})
        if field not in [item['key'] for item in result['fields']]:
            raise ValueError('Chọn trường file thật của PO.')
        with database(root) as db:
            for row in rows:
                if row['state'] in ('uploading', 'uploaded', 'uncertain'):
                    raise ValueError('File đang tải, đã tải hoặc cần kiểm tra lịch sử ERP.')
                changed = db.execute("UPDATE erp_queue SET target=?,field=?,state='pending',outcome='',updated_at=? "
                                     "WHERE sha256=? AND state IN ('pending','approved','error')",
                                     (target, field, int(time.time()), row['sha256'])).rowcount
                if not changed:
                    raise ValueError('Trạng thái vừa đổi. Làm mới hàng chờ.')
    elif action == 'approve':
        with database(root) as db:
            for row in rows:
                if row['state'] not in ('pending', 'error') or not row['target'] or not row['field']:
                    raise ValueError('Gắn PO và trường nhận cho từng file trước khi duyệt.')
                with source_file(row, root=root):
                    pass
                changed = db.execute("UPDATE erp_queue SET state='approved',updated_at=? WHERE sha256=? AND state IN ('pending','error')",
                                     (int(time.time()), row['sha256'])).rowcount
                if not changed:
                    raise ValueError('Trạng thái vừa đổi. Làm mới hàng chờ.')
    elif action == 'verify':
        client = workflows.saved_client(for_erp=True)
        results = []
        for row in rows:
            if row['state'] not in ('uncertain', 'uploading'):
                raise ValueError('Chỉ kiểm tra file cần xác minh kết quả tải.')
            target = client.request(intake.ERP + '/record', query={'type': 'po', 'id': row['target']})[1]
            record = target.get('record', {})
            field = next((item for item in target.get('fields', []) if item.get('key') == row['field']), None)
            if record.get('id') != row['target'] or record.get('type') != 'po' or not field or not isinstance(field.get('sha256'), list):
                raise ValueError('ERP chưa trả đủ thông tin để xác minh file.')
            if row['sha256'] in field['sha256']:
                state, message = 'uploaded', 'Đã xác minh file có trên PO và trường đã chọn.'
            elif int(time.time()) - row['updated_at'] < 300:
                state, message = row['state'], 'Chưa thấy file; đợi ít nhất 5 phút sau lượt tải rồi kiểm tra lại.'
            else:
                state, message = 'error', 'ERP chưa có file trong trường đã chọn. Duyệt lại trước khi gửi lại.'
            with database(root) as db:
                db.execute('UPDATE erp_queue SET state=?,outcome=? WHERE sha256=? AND state=?',
                           (state, message, row['sha256'], row['state']))
            results.append({'sha256': row['sha256'], 'state': state, 'message': message})
        return {'results': results}
    elif action in ('upload', 'invoice_check'):
        client = workflows.saved_client(for_erp=True)
        results = []
        for row in rows:
            with database(root) as db:
                expected = 'uploaded' if action == 'invoice_check' else 'approved'
                if action == 'invoice_check' and row['field'] != 'invoices':
                    raise ValueError('Chỉ đối chiếu hóa đơn đã gắn vào trường Hóa đơn của PO.')
                claimed = db.execute("UPDATE erp_queue SET state='uploading',updated_at=? WHERE sha256=? AND state=?",
                                     (int(time.time()), row['sha256'], expected)).rowcount
            if not claimed:
                results.append({'sha256': row['sha256'], 'state': row['state'], 'message': 'Chỉ tải file đã duyệt.'})
                continue
            state, message, review_url = 'uploaded', 'Đã gắn vào PO.', row.get('review_url', '')
            try:
                args = SimpleNamespace(action='attach', type='po', id=row['target'], field=row['field'],
                                       ai_mode='analysis' if row['field'] == 'invoices' else None,
                                       ai_check='po_invoice' if row['field'] == 'invoices' else None,
                                       file=Path(row['path']), send=True)
                result = intake.run(args, client, open_source=lambda _: source_file(row, root=root),
                                    validate_snapshot=lambda stream: verify_snapshot(stream, row['sha256']))
                message = 'ERP đã có file này.' if result['duplicate'] else 'Đã gắn file vào PO.'
                data = result.get('result', {})
                url = data.get('record', {}).get('url', '')
                if isinstance(url, str) and urlsplit(url).scheme == 'https' and urlsplit(url).netloc == urlsplit(client.origin).netloc:
                    review_url = url
                if args.ai_check:
                    message += ' ERP đã ghi nhận lượt đối chiếu hóa đơn. Mở PO xem kết quả, xác nhận mới cập nhật ngày hóa đơn.'
            except intake.IntakeError as error:
                state = 'error' if error.status is not None and 400 <= error.status < 500 else 'uncertain'
                message = str(error)
                if action == 'invoice_check' and state == 'error':
                    state = 'uploaded'  # File đã có trên ERP; lỗi preflight không làm mất trạng thái đó.
            except (OSError, ValueError):
                state, message = ('uploaded' if action == 'invoice_check' else 'error'), 'File thay đổi hoặc không đọc được; kiểm tra lại.'
            except Exception:
                state, message = 'uncertain', 'Cần kiểm tra lịch sử ERP trước khi gửi lại.'
            with database(root) as db:
                db.execute('UPDATE erp_queue SET state=?,outcome=?,review_url=?,updated_at=? WHERE sha256=?',
                           (state, message, review_url, int(time.time()), row['sha256']))
            results.append({'sha256': row['sha256'], 'state': state, 'message': message})
        return {'results': results}
    else:
        raise ValueError('Thao tác hàng chờ không hợp lệ.')
    return {'ok': True}
