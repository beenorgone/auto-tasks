#!/usr/bin/env python3
"""Loopback-only control panel for locally installed user systemd jobs."""
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = Path(__file__).resolve().parent
UNITS = Path.home() / '.config/systemd/user'
TOKEN = secrets.token_urlsafe(32)
PORT = int(os.environ.get('AUTOMATION_DASHBOARD_PORT', '8795'))
LOCK = threading.Lock()
CACHE = None
CACHED_AT = 0
AUDIT = Path.home() / '.local/state/automation-dashboard/actions.jsonl'
PROPS = 'Id,Description,LoadState,ActiveState,SubState,Result,ExecMainStatus,MainPID,UnitFileState,ActiveEnterTimestamp,InactiveEnterTimestamp,LastTriggerUSec,NextElapseUSecRealtime,NextElapseUSecMonotonic,Triggers,FragmentPath'


def command(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=12,
                            env={**os.environ, 'LC_ALL': 'C', 'SYSTEMD_COLORS': '0'})
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[:400] or 'Không đọc được trạng thái systemd')
    return result.stdout


def discover():
    # Only actual files owned by this user; never expose OS services or arbitrary units.
    return sorted(p.name for p in UNITS.iterdir()
                  if p.suffix in ('.service', '.timer') and p.is_file()
                  and not p.is_symlink() and p.stat().st_uid == os.getuid()
                  and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.@-]*', p.name)
                  and p.name != 'automation-dashboard.service')


def parse_show(output):
    return [dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
            for block in output.strip().split('\n\n') if block.strip()]


def next_run(row):
    realtime = row.get('NextElapseUSecRealtime', '')
    if realtime and realtime not in ('n/a', 'infinity'):
        return realtime
    value = row.get('NextElapseUSecMonotonic', '')
    parts = re.findall(r'([0-9.]+)(d|h|min|ms|us|s)', value)
    if not parts or row.get('ActiveState') != 'active':
        return ''
    factors = {'d': 86400, 'h': 3600, 'min': 60, 's': 1, 'ms': .001, 'us': .000001}
    seconds = sum(float(n) * factors[u] for n, u in parts)
    # CLOCK_MONOTONIC matches systemd monotonic timers and excludes suspend time.
    due = time.time() + seconds - time.monotonic()
    return time.strftime('%Y-%m-%d %H:%M:%S %z', time.localtime(due))


def classify(row, rows):
    if row.get('LoadState') in ('not-found', 'error', 'bad-setting'):
        return 'attention', 'Thiếu hoặc lỗi cấu hình'
    if row.get('ActiveState') == 'failed' or row.get('Result', 'success') not in ('', 'success'):
        return 'attention', 'Lượt gần nhất có lỗi'
    targets = row.get('Triggers', '').split()
    if row['Id'].endswith('.timer') and any(rows.get(t, {}).get('LoadState') == 'not-found' for t in targets):
        return 'attention', 'Lịch trỏ tới service không tồn tại'
    if row.get('ActiveState') in ('activating', 'deactivating', 'reloading'):
        return 'running', 'Đang chuyển trạng thái'
    if row.get('ActiveState') == 'active':
        return ('scheduled', 'Đang chờ lịch') if row['Id'].endswith('.timer') else ('running', 'Service đang hoạt động')
    timers = [r for r in rows.values() if row['Id'] in r.get('Triggers', '').split()
              and r.get('ActiveState') == 'active']
    if timers:
        return 'scheduled', 'Chờ timer kích hoạt'
    return 'stopped', 'Đang tắt / chưa chạy'


def snapshot():
    global CACHE, CACHED_AT
    with LOCK:
        if CACHE is not None and time.monotonic() - CACHED_AT < 4:
            return CACHE
        names = discover()
        rows = parse_show(command(['systemctl', '--user', 'show', *names, '--property=' + PROPS])) if names else []
        by_id = {r['Id']: r for r in rows}
        missing = sorted({t for r in rows for t in r.get('Triggers', '').split() if t not in by_id})
        if missing:
            by_id.update({r['Id']: r for r in parse_show(command([
                'systemctl', '--user', 'show', *missing, '--property=' + PROPS]))})
        jobs = []
        for name in names:
            row = by_id.get(name, {'Id': name, 'LoadState': 'not-found'})
            state, hint = classify(row, by_id)
            timers = [r for r in rows if name in r.get('Triggers', '').split()]
            row = dict(row)
            row['NextRun'] = next_run(row)
            row.update(state=state, hint=hint, timers=[r['Id'] for r in timers])
            row['actions'] = ['start', 'stop', 'restart'] if name.endswith('.service') else ['start', 'stop']
            if row.get('LoadState') != 'loaded':
                row['actions'] = []
            elif hint == 'Lịch trỏ tới service không tồn tại':
                row['actions'] = ['stop']
            jobs.append(row)
        CACHE = {'jobs': jobs, 'updated_at': time.strftime('%Y-%m-%d %H:%M:%S %z'),
                 'scope': 'User systemd • ' + str(UNITS), 'token': TOKEN}
        CACHED_AT = time.monotonic()
        return CACHE


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, mime='application/json; charset=utf-8'):
        body = json.dumps(data, ensure_ascii=False).encode() if not isinstance(data, bytes) else data
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)

    def local_request(self):
        return self.headers.get('Host') in (f'127.0.0.1:{PORT}', f'localhost:{PORT}')

    def do_GET(self):
        if not self.local_request():
            return self.reply(403, {'error': 'Host không hợp lệ'})
        if self.path == '/favicon.ico':
            return self.reply(204, b'')
        assets = {'/': ('index.html', 'text/html; charset=utf-8'),
                  '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                  '/style.css': ('style.css', 'text/css; charset=utf-8')}
        if self.path in assets:
            filename, mime = assets[self.path]
            return self.reply(200, (BASE / filename).read_bytes(), mime)
        if self.path == '/api/status':
            try:
                return self.reply(200, snapshot())
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                return self.reply(503, {'error': str(exc)[:400]})
        self.reply(404, {'error': 'Không tìm thấy'})

    def do_POST(self):
        global CACHE
        if not self.local_request() or self.headers.get('Origin') not in (
                f'http://127.0.0.1:{PORT}', f'http://localhost:{PORT}'):
            return self.reply(403, {'error': 'Nguồn yêu cầu không hợp lệ'})
        if not secrets.compare_digest(self.headers.get('X-CSRF-Token', ''), TOKEN):
            return self.reply(403, {'error': 'Hãy tải lại dashboard'})
        if self.path != '/api/action':
            return self.reply(404, {'error': 'Không tìm thấy'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 1024:
                raise ValueError('Yêu cầu quá lớn hoặc rỗng')
            data = json.loads(self.rfile.read(length))
            unit, action = data.get('unit'), data.get('action')
            if unit not in discover() or action not in ('start', 'stop', 'restart'):
                raise ValueError('Tác vụ hoặc thao tác không được phép')
            if unit.endswith('.timer') and action == 'restart':
                raise ValueError('Thao tác không được phép')
        except (ValueError, TypeError, AttributeError):
            return self.reply(400, {'error': 'Yêu cầu không hợp lệ'})
        # Serialize controls and refreshes. Record intent before changing a service.
        if not LOCK.acquire(blocking=False):
            return self.reply(409, {'error': 'Đang cập nhật, hãy thử lại'})
        try:
            AUDIT.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with open(AUDIT, 'a', opener=lambda p, f: os.open(p, f, 0o600)) as log:
                log.write(json.dumps({'time': time.time(), 'unit': unit, 'action': action}) + '\n')
            command(['systemctl', '--user', '--no-block', action, unit])
            CACHE = None
            self.reply(202, {'message': 'Đã gửi lệnh. Kiểm tra trạng thái sau vài giây.'})
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            self.reply(503, {'error': str(exc)[:400]})
        finally:
            LOCK.release()


if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
