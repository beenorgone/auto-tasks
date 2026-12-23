#!/usr/bin/env python3
"""Automation Center core: user systemd jobs plus the DocSync flow catalog.

Served by the DocSync app (doc-sync-app.py) under /automation. Standard library only.
Controls are limited to start/stop/restart of unit files owned by this user in
~/.config/systemd/user; the app's own service is shown but never controllable.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time

import docsync_automations

UNITS = Path.home() / '.config/systemd/user'
LOCK = threading.Lock()
CACHE = None
CACHED_AT = 0
AUDIT = Path.home() / '.local/state/automation-dashboard/actions.jsonl'
PROPS = 'Id,Description,LoadState,ActiveState,SubState,Result,ExecMainStatus,MainPID,UnitFileState,ActiveEnterTimestamp,InactiveEnterTimestamp,LastTriggerUSec,NextElapseUSecRealtime,NextElapseUSecMonotonic,Triggers,FragmentPath'
SELF = {'ivar-document-sync-app.service'}  # Stopping it would take this page down.
RETIRED = {'automation-dashboard.service'}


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
                  and p.name not in RETIRED)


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
            if row.get('LoadState') != 'loaded' or name in SELF:
                row['actions'] = []
            elif hint == 'Lịch trỏ tới service không tồn tại':
                row['actions'] = ['stop']
            jobs.append(row)
        flows = docsync_flows()
        owners = {}
        for flow in flows:
            for unit in flow['units']:
                owners.setdefault(unit, []).append(flow['name'])
        for job in jobs:
            job['docsync'] = owners.get(job['Id'], [])
        CACHE = {'jobs': jobs, 'docsync_flows': flows, 'updated_at': time.strftime('%Y-%m-%d %H:%M:%S %z'),
                 'scope': 'User systemd • ' + str(UNITS)}
        CACHED_AT = time.monotonic()
        return CACHE


def docsync_flows():
    try:
        return docsync_automations.snapshot()['flows']
    except Exception:  # Catalog problems must not take the board down.
        return []


def perform_action(unit, action):
    """Validate, audit, then dispatch. Raises ValueError for anything not allowed."""
    global CACHE
    if not isinstance(unit, str) or unit not in discover() or unit in SELF or action not in ('start', 'stop', 'restart'):
        raise ValueError('Tác vụ hoặc thao tác không được phép')
    if unit.endswith('.timer') and action == 'restart':
        raise ValueError('Thao tác không được phép')
    if not LOCK.acquire(blocking=False):
        raise BlockingIOError('Đang cập nhật, hãy thử lại')
    try:
        AUDIT.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with open(AUDIT, 'a', opener=lambda p, f: os.open(p, f, 0o600)) as log:
            log.write(json.dumps({'time': time.time(), 'unit': unit, 'action': action}) + '\n')
        command(['systemctl', '--user', '--no-block', action, unit])
        CACHE = None
    finally:
        LOCK.release()
