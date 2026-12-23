"""Send explicitly selected files to the IVAR connected-app intake APIs."""

import base64
from contextlib import contextmanager, nullcontext
import getpass
import hashlib
from http.client import HTTPException
from itertools import chain
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryFile
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4


ERP = '/wp-json/ivar/v1/intake'
EIM = '/wp-json/eim/v1/intake/reconcile-report'
REPORT_TYPES = ('pickup_cashflow', 'carrier_delivery')
CHUNK_BYTES = 256 * 1024
DEFAULT_ORIGIN = 'https://ivarvietnam.com'
CARRIER_RECONCILE = 'reconcile_only'
CARRIER_DRAFT = 'draft_only'
# Theanmarket: file xuất đơn Shopee → đối soát bàn giao SPX (theme shopee-export/intake.php). Đổi site bằng DOCSYNC_THEAN_URL.
THEAN = '/wp-json/thean/v1/intake/shopee-reconcile'
THEAN_ORIGIN = 'https://theanmarket.com'


class IntakeError(ValueError):
    """A request or local preflight failed."""

    def __init__(self, message, *, status=None):
        super().__init__(message)
        self.status = status


class NoRedirect(HTTPRedirectHandler):
    """Keep App Passwords and file bytes on the explicitly configured origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class IntakeClient:
    def __init__(self, origin, username, password):
        url = urlsplit(origin)
        if (url.scheme != 'https' or not url.hostname or url.username is not None
                or url.path not in ('', '/') or url.query or url.fragment):
            raise IntakeError('DOCSYNC_ERP_URL phải là địa chỉ HTTPS của site, không kèm đường dẫn.')
        if not username or ':' in username or not password:
            raise IntakeError('Cần tên đăng nhập WordPress và Application Password hợp lệ.')
        self.origin = f'https://{url.netloc}'
        token = base64.b64encode(f'{username}:{password}'.encode()).decode('ascii')
        self.headers = {
            'Authorization': f'Basic {token}',
            'X-Intake-Client': 'DocSync/1',
            'Accept': 'application/json',
        }
        self.opener = build_opener(NoRedirect())

    def request(self, path, *, query=None, upload=None, json_body=None):
        url = self.origin + path
        if query:
            url += '?' + urlencode(query)
        headers = self.headers.copy()
        data = None
        if upload:
            multipart_headers, data = multipart(*upload)
            headers.update(multipart_headers)
        if json_body is not None:
            if upload is not None:
                raise IntakeError('Không gửi đồng thời JSON và file.')
            data = json.dumps(json_body, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        request = Request(url, data=data, headers=headers)
        try:
            with self.opener.open(request, timeout=45) as response:
                return response.status, response_json(response)
        except HTTPError as error:
            with error:
                try:
                    code = response_json(error).get('code', '')
                except IntakeError:
                    code = ''
                code = code if isinstance(code, str) and re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', code) else ''
            detail = f' ({code})' if code else ''
            raise IntakeError(f'{request.get_method()} {path}: HTTP {error.code}{detail}', status=error.code) from None
        except (OSError, HTTPException):
            advice = ' Kiểm tra trạng thái trước khi gửi lại.' if upload else ''
            raise IntakeError(f'Không nhận được phản hồi từ API {path}.{advice}', status=0) from None


def response_json(response):
    limit = 1024 * 1024
    try:
        payload = response.read(limit + 1)
        if len(payload) > limit:
            raise ValueError
        result = json.loads(payload)
    except (ValueError, HTTPException):
        raise IntakeError('API trả phản hồi không đọc được.') from None
    if not isinstance(result, dict):
        raise IntakeError('API trả phản hồi sai định dạng.')
    return result


def multipart(filename, stream, size, fields):
    boundary = uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    # Quotes, backslashes and control characters must stay out of the part headers.
    filename = re.sub(r'["\\\x00-\x1f\x7f]', '_', filename)
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        'Content-Type: application/octet-stream\r\n\r\n'.encode('utf-8')
    )
    prefix = b''.join(parts)
    suffix = f'\r\n--{boundary}--\r\n'.encode()
    headers = {
        'Content-Type': f'multipart/form-data; boundary={boundary}',
        'Content-Length': str(len(prefix) + size + len(suffix)),
    }
    return headers, chain((prefix,), iter(lambda: stream.read(CHUNK_BYTES), b''), (suffix,))


@contextmanager
def selected_file(path, limit, send, open_source=None):
    # Nonblocking open also handles a FIFO selected accidentally on the local filesystem.
    # Python 3.10's SpooledTemporaryFile lacks seekable(), which ZipFile requires.
    with (TemporaryFile() if send else nullcontext()) as snapshot:
        source = open_source(path) if open_source else os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), 'rb')
        with source as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise IntakeError('Chọn một file thông thường.')
            if not 0 < info.st_size <= limit:
                raise IntakeError(f'File rỗng hoặc vượt trần {limit} byte/file.')
            digest = hashlib.sha256()
            size = 0
            for chunk in iter(lambda: stream.read(CHUNK_BYTES), b''):
                size += len(chunk)
                if size > info.st_size:
                    break
                digest.update(chunk)
                if snapshot is not None:
                    snapshot.write(chunk)
            final = os.fstat(stream.fileno())
            if size != info.st_size or (final.st_mtime_ns, final.st_ctime_ns) != (info.st_mtime_ns, info.st_ctime_ns):
                raise IntakeError('File đang thay đổi. Chọn lại sau khi file được lưu xong.')
        if snapshot is not None:
            snapshot.seek(0)
        yield snapshot, size, digest.hexdigest()


def access_policy(client):
    _, policy = client.request(ERP + '/flows')
    if policy.get('policy') != 'guard' or not isinstance(policy.get('flows'), list):
        raise IntakeError('Site chưa trả về chính sách App Password Guard cho ứng dụng kết nối.')
    allowed = {row.get('flow') for row in policy['flows'] if isinstance(row, dict)
               and isinstance(row.get('flow'), str) and row.get('allowed') is True}
    quota = policy.get('quota')
    limit = quota.get('max_file_bytes') if isinstance(quota, dict) else None
    if type(limit) is not int or limit <= 0:
        raise IntakeError('Site chưa trả về giới hạn dung lượng một file.')
    return allowed, limit


def require_carrier_mode(client, allowed, mode):
    if mode not in (CARRIER_RECONCILE, CARRIER_DRAFT):
        raise IntakeError('Chế độ đối soát thanh toán không hợp lệ.')
    if 'eim_carrier_delivery' not in allowed:
        raise IntakeError('Tài khoản chưa được duyệt đối soát thanh toán GHTK trên IVAR.', status=403)
    if mode == CARRIER_DRAFT and 'eim_carrier_draft_batches' not in allowed:
        raise IntakeError('Tài khoản chưa được duyệt dựng lô hóa đơn nháp trên IVAR.', status=403)
    try:
        _, policy = client.request(EIM)
    except IntakeError as error:
        if error.status == 404:
            raise IntakeError('EIM chưa hỗ trợ gửi riêng theo chế độ đối soát hoặc dựng lô nháp.', status=403) from None
        raise
    modes = policy.get('carrier_modes')
    if not isinstance(modes, list) or mode not in modes:
        raise IntakeError('EIM chưa xác nhận hỗ trợ chế độ thanh toán đã chọn.', status=403)


def preflight(client, args):
    allowed, limit = access_policy(client)
    carrier_mode = getattr(args, 'carrier_mode', None)

    if args.action == 'attach':
        flow = 'erp_attach'
        fields = {'type': args.type, 'id': args.id, 'field': args.field}
        route = ERP + '/upload'
        ai_check = getattr(args, 'ai_check', None)
        if ai_check:
            args.ai_mode = 'analysis'
            fields['ai_check'] = ai_check
        if args.ai_mode:
            if 'erp_attach_ai' not in allowed:
                raise IntakeError('Luồng erp_attach_ai chưa được chủ sở hữu duyệt cho tài khoản này.', status=403)
            fields.update(ai=1, ai_mode=args.ai_mode)
    else:
        flow = 'eim_' + args.type
        fields = {'type': args.type, 'carrier': 'GHTK'}
        route = EIM
        limit = min(limit, 20 * 1024 * 1024)
        if args.type == 'carrier_delivery' and carrier_mode:
            require_carrier_mode(client, allowed, carrier_mode)
            fields['carrier_mode'] = carrier_mode
        if args.file.suffix.lower() not in ('.csv', '.xlsx'):
            raise IntakeError('Đối soát GHTK nhận file CSV hoặc XLSX.')
    if flow not in allowed:
        raise IntakeError(f'Luồng {flow} chưa được chủ sở hữu duyệt cho tài khoản này.')

    preview = {'status': 'preview', 'site': client.origin, 'destination': fields.copy()}
    if args.action == 'attach':
        _, target = client.request(ERP + '/record', query={'type': args.type, 'id': args.id})
        options = target.get('fields')
        record = target.get('record')
        if (not isinstance(record, dict) or record.get('id') != args.id or record.get('type') != args.type
                or not isinstance(options, list)
                or not any(isinstance(row, dict) and row.get('key') == args.field for row in options)):
            raise IntakeError('Bản ghi đích hoặc field file không khớp. Chạy docsync intake record để kiểm tra.')
        preview['record'] = record.get('label')
        if ai_check:
            selected = next(row for row in options if isinstance(row, dict) and row.get('key') == args.field)
            if selected.get('ai_check') != ai_check:
                raise IntakeError('ERP chưa hỗ trợ đối chiếu hóa đơn qua API tại trường đã chọn. Cần cập nhật ERP trước khi tải.', status=412)
        if args.ai_mode and target.get('ai_available') is not True:
            raise IntakeError('AI xử lý tài liệu hiện chưa khả dụng trên site.')
    if args.action == 'reconcile' and args.type == 'carrier_delivery':
        preview['draft_batches'] = carrier_mode != CARRIER_RECONCILE and 'eim_carrier_draft_batches' in allowed
        preview['auto_complete_orders'] = not carrier_mode and 'eim_carrier_auto_complete' in allowed
        if preview['auto_complete_orders'] and args.send and not args.allow_order_completion:
            raise IntakeError('Tài khoản có luồng tự hoàn thành đơn. Xem kết quả preview trước khi dùng --allow-order-completion.')
    return route, fields, limit, preview


def run(args, client, *, validate_snapshot=None, open_source=None):
    if args.action == 'flows':
        return client.request(ERP + '/flows')[1]
    if args.action == 'targets':
        return client.request(ERP + '/targets', query={'type': args.type, 'q': args.query})[1]
    if args.action == 'record':
        return client.request(ERP + '/record', query={'type': args.type, 'id': args.id})[1]
    if args.action == 'report':
        return client.request(EIM + '/' + args.sha256)[1]

    route, fields, limit, preview = preflight(client, args)
    with selected_file(args.file, limit, args.send, open_source) as (stream, size, sha256):
        if not args.send:
            return dict(preview, file=args.file.name, bytes=size, sha256=sha256)
        if validate_snapshot is not None:
            validate_snapshot(stream)
            stream.seek(0)
        fields['sha256'] = sha256
        try:
            status, result = client.request(route, upload=(args.file.name, stream, size, fields))
        except IntakeError as error:
            raise IntakeError(f'{error} SHA-256: {sha256}', status=error.status) from None
    if args.action == 'attach':
        valid = (status, result.get('status')) in ((200, 'duplicate'), (201, 'uploaded'))
    else:
        # EIM returns HTTP 200 for duplicates and can retain the original job status in the body.
        valid = (status == 200 or (status, result.get('status')) in ((201, 'reconciled'), (202, 'building')))
        valid = valid and type(result.get('report_id')) is int and result['report_id'] > 0
    if not valid:
        raise IntakeError(f'API trả trạng thái không rõ. Kiểm tra lịch sử với SHA-256 {sha256}.')
    if args.action == 'attach' and getattr(args, 'ai_check', None):
        check = result.get('ai')
        if (not isinstance(check, dict) or check.get('check') != args.ai_check or check.get('queued') is not True
                or not isinstance(check.get('note_uid'), str) or not check['note_uid']):
            raise IntakeError(f'File đã được ERP nhận nhưng chưa xác nhận xếp hàng đối chiếu hóa đơn. Kiểm tra PO trước khi gửi lại. SHA-256: {sha256}')
    return {'http_status': status, 'duplicate': status == 200, 'sha256': sha256, 'result': result}


def thean_origin():
    return os.getenv('DOCSYNC_THEAN_URL', THEAN_ORIGIN)


def shopee_policy(client):
    """Return the per-file byte limit when Theanmarket allows this account's Shopee reconcile flow."""
    try:
        _, policy = client.request(THEAN)
    except IntakeError as error:
        if error.status == 404:
            raise IntakeError('Theanmarket chưa có API đối soát Shopee.', status=403) from None
        raise
    if policy.get('allowed') is not True:
        raise IntakeError('Tài khoản chưa được duyệt luồng đối soát Shopee tự động trên Theanmarket.', status=403)
    limit = policy.get('max_file_bytes')
    if type(limit) is not int or limit <= 0:
        raise IntakeError('Theanmarket chưa trả về giới hạn dung lượng một file.')
    return limit


def send_shopee(client, file, *, validate_snapshot=None, open_source=None):
    """Send one Shopee order export; Theanmarket reconciles it exactly like the manual button."""
    if file.suffix.lower() not in ('.csv', '.xlsx'):
        raise IntakeError('Đối soát Shopee nhận file CSV hoặc XLSX.')
    limit = shopee_policy(client)
    with selected_file(file, limit, True, open_source) as (stream, size, sha256):
        if validate_snapshot is not None:
            validate_snapshot(stream)
            stream.seek(0)
        try:
            status, result = client.request(THEAN, upload=(file.name, stream, size, {'sha256': sha256}))
        except IntakeError as error:
            raise IntakeError(f'{error} SHA-256: {sha256}', status=error.status) from None
    valid = (status, result.get('status')) in ((201, 'reconciled'), (200, 'duplicate'))
    if not valid or type(result.get('run_id')) is not int or result['run_id'] <= 0:
        raise IntakeError(f'API trả trạng thái không rõ. Kiểm tra lịch sử đối soát với SHA-256 {sha256}.')
    return {'http_status': status, 'duplicate': status == 200, 'sha256': sha256, 'result': result}


def register(parser):
    group = parser.add_subparsers(dest='action', required=True)
    group.add_parser('flows', help='xem quyền luồng và hạn mức')
    targets = group.add_parser('targets', help='tra bản ghi ERP được phép sửa')
    targets.add_argument('--type', required=True)
    targets.add_argument('--query', default='')
    record = group.add_parser('record', help='xem field file của bản ghi ERP')
    attach = group.add_parser('attach', help='xem trước hoặc gắn file vào bản ghi ERP')
    for command in (record, attach):
        command.add_argument('--type', required=True)
        command.add_argument('--id', type=int, required=True)
    attach.add_argument('--field', required=True)
    attach.add_argument('--ai-check', choices=('po_invoice',), help='đối chiếu hóa đơn và đề xuất ngày trên PO, chờ người xác nhận')
    attach.add_argument('--ai-mode', choices=('summary', 'analysis'),
                        help='gửi nội dung cho nhà cung cấp AI đã cấu hình để tạo Ghi chú AI')
    reconcile = group.add_parser('reconcile', help='xem trước hoặc gửi báo cáo đối soát GHTK')
    reconcile.add_argument('--type', required=True, choices=REPORT_TYPES)
    reconcile.add_argument('--allow-order-completion', action='store_true',
                           help='chấp nhận EIM tự hoàn thành đơn nếu tài khoản đã được duyệt luồng này')
    for command in (attach, reconcile):
        command.add_argument('file', type=Path)
        command.add_argument('--send', action='store_true', help='gửi file lên site')
    report = group.add_parser('report', help='tra trạng thái xử lý theo SHA-256')
    report.add_argument('sha256')


def execute(args):
    if args.action in ('attach', 'record') and args.id <= 0:
        raise IntakeError('ID bản ghi phải là số dương.')
    if args.action == 'report':
        if not re.fullmatch(r'[a-fA-F0-9]{64}', args.sha256):
            raise IntakeError('SHA-256 phải có 64 ký tự hex.')
        args.sha256 = args.sha256.lower()
    if not sys.stdin.isatty():
        raise IntakeError('Chạy lệnh intake trong terminal tương tác để nhập Application Password.')
    username = os.getenv('DOCSYNC_ERP_USER') or input('Tên đăng nhập WordPress: ').strip()
    password = getpass.getpass('WordPress Application Password: ')
    origin = os.getenv('DOCSYNC_ERP_URL', DEFAULT_ORIGIN)
    output = run(args, IntakeClient(origin, username, password))
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0
