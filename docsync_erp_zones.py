#!/usr/bin/env python3
"""ERP Drive zones: folders where Google Drive is the master copy and the machine only mirrors it.

ERP (Storage Link) writes PO / supplier files straight into these folders on Drive. The organizer's
rclone step therefore stops pushing them up and pulls them down instead (see run_rup_prj in
ivar-documents-organizer.sh). A zone only switches after `migrate --apply` has cleaned it: the old
push-only sync left stale copies on Drive of every file later moved on the machine, and a pull would
bring all of them back.

  zones               print migrated zones, one per line (exit 3 when some zone still needs migrate)
  migrate [--apply]   per zone: push files only on the machine, move stale copies on Drive to a backup
                      folder on Drive, report Drive-only files (the first pull brings them down)
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from docsync_paths import DRIVE_OFF, drive_settings, state_directory

_DRIVE = drive_settings()
REMOTE = _DRIVE['DOCSYNC_RCLONE_REMOTE'] or DRIVE_OFF
BACKUP_ROOT = '_DocSync backup'
GLOB_CHARS = set('*?[]{}\\')
NOT_MIGRATED = 3


def load_zones(text):
    """Parse the zones file. Raises ValueError naming the bad line."""
    zones = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        zone = line.strip('/')
        parts = zone.split('/')
        if line.startswith('/') or '..' in parts or '' in parts or GLOB_CHARS & set(zone):
            raise ValueError(f'Dòng {number}: đường dẫn vùng không hợp lệ: {line}')
        if zone in zones:
            continue
        for other in zones:
            if zone.startswith(other + '/') or other.startswith(zone + '/'):
                raise ValueError(f'Dòng {number}: vùng lồng trong vùng khác: {zone} / {other}')
        zones.append(zone)
    return zones


def zones_file():
    return Path(os.environ.get('DOCSYNC_ERP_ZONES') or Path(__file__).with_name('erp-drive-zones.txt'))


def marker_path():
    return state_directory() / 'erp-zones-migrated.json'


def read_marker(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    return data if isinstance(data, dict) else {}


def plan_zone(remote, local):
    """Compare {relative path: md5} on Drive and on the machine.

    stale       on Drive only, same content as some file on the machine (left behind by a local move)
    drive_only  on Drive only, content not on the machine (the first pull brings it down)
    local_only  on the machine only (pushed once before the zone switches to pull)
    differ      same path, different content (the pull would overwrite the machine copy)
    """
    local_hashes = set(local.values())
    plan = {'stale': [], 'drive_only': [], 'local_only': [], 'differ': []}
    for path, digest in sorted(remote.items()):
        if path in local:
            if digest and digest != local[path]:
                plan['differ'].append(path)
        elif digest and digest in local_hashes:
            plan['stale'].append(path)
        else:
            plan['drive_only'].append(path)
    plan['local_only'] = sorted(p for p in local if p not in remote)
    return plan


def rclone(*args):
    result = subprocess.run(['rclone', *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f'rclone {args[0]} lỗi: {result.stderr.strip()[-500:]}')
    return result.stdout


def remote_hashes(zone):
    out = rclone('md5sum', REMOTE + zone, '--drive-skip-gdocs')
    hashes = {}
    for line in out.splitlines():
        digest, _, path = line.partition('  ')
        hashes[path] = digest.strip()
    return hashes


def local_hashes(root):
    hashes = {}
    for parent, dirs, files in os.walk(root, followlinks=False):
        for name in files:
            path = Path(parent) / name
            if path.is_symlink():
                continue
            digest = hashlib.md5()
            with open(path, 'rb') as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b''):
                    digest.update(chunk)
            hashes[str(path.relative_to(root))] = digest.hexdigest()
    return hashes


def files_from(paths):
    handle = tempfile.NamedTemporaryFile('w', delete=False, suffix='.txt', encoding='utf-8')
    handle.write('\n'.join(paths) + '\n')
    handle.close()
    return handle.name


def migrate(zones, base, apply, stamp):
    marker = marker_path()
    done = read_marker(marker)
    failed = False
    for zone in zones:
        if zone in done:
            print(f'= {zone}: đã chuyển ({done[zone]})')
            continue
        local_root = base / zone
        if not local_root.is_dir():
            print(f'! {zone}: không có thư mục trên máy, bỏ qua')
            failed = True
            continue
        try:
            plan = plan_zone(remote_hashes(zone), local_hashes(local_root))
        except RuntimeError as error:
            print(f'! {zone}: {error}')
            failed = True
            continue
        print(f'* {zone}: bản trùng cũ trên Drive {len(plan["stale"])}, chỉ có trên Drive {len(plan["drive_only"])}, '
              f'chỉ có trên máy {len(plan["local_only"])}, khác nội dung {len(plan["differ"])}')
        for key, label in (('drive_only', 'kéo về'), ('local_only', 'đẩy lên'), ('differ', 'khác')):
            for path in plan[key][:20]:
                print(f'    {label}: {path}')
        if plan['differ']:
            print(f'! {zone}: có file cùng tên khác nội dung; xử lý tay rồi chạy lại')
            failed = True
            continue
        if not apply:
            continue
        try:
            if plan['local_only']:
                listing = files_from(plan['local_only'])
                rclone('copy', str(local_root), REMOTE + zone, '--files-from', listing, '--drive-skip-gdocs')
                os.unlink(listing)
            if plan['stale']:
                listing = files_from(plan['stale'])
                rclone('move', REMOTE + zone, f'{REMOTE}{BACKUP_ROOT}/erp-zones-{stamp}/{zone}', '--files-from', listing)
                os.unlink(listing)
        except RuntimeError as error:
            print(f'! {zone}: {error}')
            failed = True
            continue
        done[zone] = dt.datetime.now().astimezone().isoformat(timespec='seconds')
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps(done, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'✓ {zone}: đã chuyển sang kéo về')
    if not apply:
        print('Xem trước, chưa đổi gì. Chạy lại với --apply để thực hiện.')
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('zones')
    run = sub.add_parser('migrate')
    run.add_argument('--apply', action='store_true')
    run.add_argument('--base', default=_DRIVE['DOCSYNC_GDRIVE_LOCAL'])
    args = parser.parse_args(argv)
    try:
        path = zones_file()
        zones = load_zones(path.read_text(encoding='utf-8')) if path.exists() else []
    except ValueError as error:
        print(f'{path.name}: {error}', file=sys.stderr)
        return 2
    if args.command == 'zones':
        done = read_marker(marker_path())
        for zone in zones:
            if zone in done:
                print(zone)
        return NOT_MIGRATED if any(zone not in done for zone in zones) else 0
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    return migrate(zones, Path(args.base), args.apply, stamp)


if __name__ == '__main__':
    sys.exit(main())
