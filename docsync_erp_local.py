"""ERP zones on this machine: find what was saved locally but is not on Drive yet, then push, trash or move-and-push.

ERP zones (erp-drive-zones.txt, after `docsync_erp_zones.py migrate --apply`) are pull-only mirrors: the next pull
(`rclone sync` Drive → machine) moves anything that exists only on the machine into the pull backup. This module
lists those items before that happens, grouped by the highest folder that is missing on Drive, and lets the user
  push     copy to the same place on Drive (a different file with the same name is replaced, old one kept in
           `_DocSync backup/erp-push/` on Drive),
  trash    move to ~/.local/share/docsync/erp-local-trash/<time>/… (never deleted outright),
  arrange  move into another folder of the same record (optionally rename), then push.
Actions only accept ids from the latest scan, so the browser can never name an arbitrary path.
"""
import datetime as dt
import fnmatch
import hashlib
import json
from urllib.parse import quote
import os
from pathlib import Path
import shutil
import subprocess
import threading
import unicodedata

import docsync_erp_push as push
import docsync_erp_zones as zones_mod

TRASH_ROOT = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'docsync/erp-local-trash'
# Thư mục con chuẩn của PO trên Drive — bản chép của ivar_storage_standard_dirs() (theme ivar, erp/domain/file-storage.php).
STANDARD_DIRS = ('Contract', 'Invoice', 'BL', 'Packing List', 'Organic TC', 'customs dossier', 'payment dossier', 'Other')
MAX_ITEMS = 500

_LOCK = threading.Lock()
_LAST = {'items': {}, 'scanned_at': None}


def nfc(text):
    return unicodedata.normalize('NFC', text)


def skipped(name):
    return any(fnmatch.fnmatch(name, pattern) for pattern in push.SKIP)


def migrated_zones():
    """Zones that are pull-only now (listed in the zones file and migrated)."""
    try:
        listed = zones_mod.load_zones(zones_mod.zones_file().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    done = zones_mod.read_marker(zones_mod.marker_path())
    return [zone for zone in listed if zone in done]


def remote_listing(zone):
    """Read sizes, paths and Drive IDs with MD5 in one listing call."""
    result = subprocess.run(['rclone', 'lsjson', '-R', '--hash', '--hash-type', 'MD5', push.REMOTE + zone],
                            capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f'rclone lsjson lỗi: {result.stderr.strip()[-300:]}')
    files, dirs, hashes = {}, set(), {}
    for entry in json.loads(result.stdout):
        path = nfc(entry['Path'])
        if entry.get('IsDir'):
            dirs.add(path.rstrip('/'))
            continue
        files[path] = entry['Size']
        digest = next((value for name, value in entry.get('Hashes', {}).items() if name.lower() == 'md5'), '')
        if digest:
            file_id = entry.get('ID', '')
            hashes.setdefault(digest.lower(), []).append({
                'path': zone + '/' + path,
                'url': 'https://drive.google.com/file/d/' + quote(file_id, safe='') + '/view' if file_id else '',
            })
    return files, dirs, hashes


def md5(path):
    digest = hashlib.md5()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def mark_copies(items, root, remote_hashes):
    """Keep every content match so users can inspect the existing copies before trashing."""
    for item in items.values():
        if item['status'] != 'new' or not item['files']:
            continue
        matches = []
        for path in item['files']:
            copies = remote_hashes.get(md5(Path(root, path)), [])
            if not copies:
                break
            matches.append({'local_path': path, 'copies': copies})
        else:
            item['status'] = 'elsewhere'
            item['drive_matches'] = matches


def local_files(root):
    """{relative path: (size, mtime)} of regular files under root (no links, no junk / partial downloads)."""
    found = {}
    for parent, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(parent, d).is_symlink() or skipped(d))]
        for name in names:
            path = Path(parent, name)
            if skipped(name) or path.is_symlink() or not path.is_file():
                continue
            info = path.stat()
            found[nfc(path.relative_to(root).as_posix())] = (info.st_size, info.st_mtime)
    return found


def plan(local, remote_files, remote_dirs):
    """Group local-only / changed files into items. Pure.

    A new file is shown under the highest folder that does not exist on Drive (a whole new folder is one item);
    a file whose folder exists on Drive is its own item. A file that exists on Drive with another size is `changed`.
    Returns {item path: {'kind': 'dir'|'file', 'status': 'new'|'changed', 'files': [paths], 'bytes': n, 'mtime': t}}.
    """
    items = {}
    for path, (size, mtime) in sorted(local.items()):
        if path in remote_files:
            remote_size = remote_files[path]
            if remote_size < 0 or remote_size == size:
                continue
            key, kind, status = path, 'file', 'changed'
        else:
            parts = path.split('/')
            key, kind = path, 'file'
            for depth in range(1, len(parts)):
                folder = '/'.join(parts[:depth])
                if folder not in remote_dirs:
                    key, kind = folder, 'dir'
                    break
            status = 'new'
        item = items.setdefault(key, {'kind': kind, 'status': status, 'files': [], 'bytes': 0, 'mtime': 0})
        item['files'].append(path)
        item['bytes'] += size
        item['mtime'] = max(item['mtime'], mtime)
    return items


def record_folder(path):
    """Folder (relative to the zone) the item belongs to, for "arrange": the PO folder in its path, else the folder
    just under `orders`, else the supplier folder (first two levels). Pure."""
    parts = path.split('/')[:-1]
    for index in range(len(parts) - 1, -1, -1):
        if push.PO_PATTERN.search(parts[index]):
            return '/'.join(parts[:index + 1])
    if 'orders' in parts and parts.index('orders') + 1 < len(parts):
        return '/'.join(parts[:parts.index('orders') + 2])
    return '/'.join(parts[:2]) if len(parts) >= 2 else '/'.join(parts)


def item_id(zone, path):
    return hashlib.sha1(f'{zone}\n{path}'.encode()).hexdigest()[:16]


def scan(base=None):
    base = Path(base or push.LOCAL_ROOT)
    items, errors = {}, []
    for zone in migrated_zones():
        root = base / zone
        if not root.is_dir():
            continue
        try:
            remote_files, remote_dirs, remote_hashes = remote_listing(zone)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
            errors.append(f'{zone}: {error}')
            continue
        found = plan(local_files(root), remote_files, remote_dirs)
        mark_copies(found, root, remote_hashes)
        for path, item in found.items():
            items[item_id(zone, path)] = {**item, 'zone': zone, 'path': path}
    with _LOCK:
        _LAST['items'] = items
        _LAST['scanned_at'] = dt.datetime.now().astimezone().isoformat(timespec='seconds')
    return snapshot(errors)


def folders_for(base, zone, path):
    """Folders offered by "arrange": existing ones in the record folder (2 levels) + the standard PO folders."""
    anchor = record_folder(path)
    root = Path(base) / zone / anchor
    found = []
    if root.is_dir():
        for parent, dirs, _ in os.walk(root):
            depth = Path(parent).relative_to(root).parts
            if len(depth) >= 2:
                dirs[:] = []
            for name in sorted(dirs):
                rel = Path(parent, name).relative_to(root).as_posix()
                if (anchor + '/' + rel) != path and not (anchor + '/' + rel).startswith(path + '/'):
                    found.append(nfc(rel))
    if push.PO_PATTERN.search(anchor.rpartition('/')[2]):  # thư mục chuẩn chỉ có nghĩa trong thư mục của một PO
        have = {name.casefold() for name in found}
        found += [name for name in STANDARD_DIRS if name.casefold() not in have]  # đã có 'contract' thì không thêm 'Contract'
    return anchor, found


def snapshot(errors=()):
    with _LOCK:
        items = dict(_LAST['items'])
        scanned_at = _LAST['scanned_at']
    rows = []
    for key, item in sorted(items.items(), key=lambda kv: -kv[1]['mtime'])[:MAX_ITEMS]:
        anchor, folders = folders_for(push.LOCAL_ROOT, item['zone'], item['path'])
        codes = push.po_codes([item['path']])
        rows.append({
            'id': key, 'zone': item['zone'], 'path': item['path'], 'kind': item['kind'], 'status': item['status'],
            'count': len(item['files']), 'bytes': item['bytes'],
            'mtime': dt.datetime.fromtimestamp(item['mtime']).astimezone().isoformat(timespec='minutes'),
            'sample': [Path(f).name for f in item['files'][:5]], 'po': f'PO{codes[0]}' if codes else '',
            'anchor': anchor, 'folders': folders, 'drive_matches': item.get('drive_matches', []),
        })
    return {'scanned_at': scanned_at, 'items': rows, 'total': len(items), 'errors': list(errors),
            'zones': migrated_zones(), 'trash': str(TRASH_ROOT)}


def picked(ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        raise ValueError('Chọn từ 1 đến 100 mục.')
    with _LOCK:
        items = _LAST['items']
        missing = [i for i in ids if i not in items]
        if missing:
            raise ValueError('Danh sách đã cũ. Bấm Quét lại rồi chọn lại.')
        return [items[i] for i in ids]


def local_path(item, base=None):
    path = Path(base or push.LOCAL_ROOT) / item['zone'] / item['path']
    if path.is_symlink() or not path.exists():
        raise ValueError(f'Không còn trên máy (đã bị dời?): {item["path"]}')
    return path


def drive_dest(zone, path, kind):
    """Remote folder rclone copies into: the item's own folder for a dir, its parent for a file."""
    folder = path if kind == 'dir' else path.rpartition('/')[0]
    return push.REMOTE + zone + (f'/{folder}' if folder else '')


def forget(items):
    with _LOCK:
        for item in items:
            _LAST['items'].pop(item_id(item['zone'], item['path']), None)


def do_push(items, base=None):
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    done, failed = [], []
    for item in items:
        source = local_path(item, base)
        result = subprocess.run(push.rclone_command(source, drive_dest(item['zone'], item['path'], item['kind']), stamp),
                                capture_output=True, text=True)
        if result.returncode == 0:
            done.append(item)
        else:
            failed.append(f'{item["path"]}: {(result.stderr.strip().splitlines() or ["rclone lỗi"])[-1]}')
    forget(done)
    return [f'⬆️ Đã đẩy lên Drive: {item["path"]}' for item in done] + [f'⚠️ {line}' for line in failed]


def do_trash(items, base=None):
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    messages = []
    for item in items:
        source = local_path(item, base)
        target = TRASH_ROOT / stamp / item['zone'] / item['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        messages.append(f'🗑 Đã dời vào thùng rác DocSync: {item["path"]} → {target}')
    forget(items)
    return messages


def arranged_path(item, folder, name):
    """New zone-relative path for "arrange": `folder` inside the record folder, optional new name. Pure."""
    anchor = record_folder(item['path'])
    sub = push.safe_subdir(folder)
    name = (name or '').strip() or item['path'].rpartition('/')[2]
    if name in ('.', '..') or '/' in name or '\\' in name or any(ord(c) < 32 for c in name):
        raise ValueError('Tên mới không hợp lệ.')
    new = '/'.join(p for p in (anchor, sub, name) if p)
    if new == item['path'] or new.startswith(item['path'] + '/'):
        raise ValueError('Chọn thư mục khác chỗ hiện tại.')
    return new


def do_arrange(item, folder, name, base=None):
    source = local_path(item, base)
    new = arranged_path(item, folder, name)
    target = Path(base or push.LOCAL_ROOT) / item['zone'] / new
    if target.exists() or target.is_symlink():
        raise ValueError(f'Đã có mục cùng tên ở đó: {new}. Đổi tên để tránh ghi đè.')
    target.parent.mkdir(parents=True, exist_ok=True)
    os.rename(source, target)
    moved = {**item, 'path': new}
    forget([item])
    return [f'📂 Đã chuyển trên máy: {item["path"]} → {new}'] + do_push([moved], base)


def act(payload):
    action = payload.get('action')
    if action == 'scan':
        return scan()
    if action == 'push':
        messages = do_push(picked(payload.get('ids')))
    elif action == 'trash':
        messages = do_trash(picked(payload.get('ids')))
    elif action == 'arrange':
        folder, name = payload.get('folder', ''), payload.get('name', '')
        if not isinstance(folder, str) or not isinstance(name, str):
            raise ValueError('Thư mục / tên không hợp lệ.')
        messages = do_arrange(picked([payload.get('id')])[0], folder, name)
    else:
        raise ValueError('Thao tác không hợp lệ.')
    return {**snapshot(), 'messages': messages}
