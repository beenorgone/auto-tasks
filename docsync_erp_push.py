#!/usr/bin/env python3
"""Push files / folders from this machine straight into the Drive folder ERP confirmed for a PO or supplier.

Right-click in Nautilus → Scripts → "Đẩy lên Drive ERP" (install: `python3 docsync_erp_push.py --install`).
ERP is asked for the folder (GET /ivar/v1/intake/drive-target, saved DocSync ERP account), then each item is
`rclone copy`-ed to Drive. ERP zones on the machine are pull-only mirrors (docsync_erp_zones.py): files dropped
into them locally are moved to the pull backup on the next sync, so the push must go to Drive itself. The next
zone pull brings the files down. A different file with the same name on Drive is replaced, and the old version
is kept in `_DocSync backup/erp-push/<time>/` on Drive.

  docsync_erp_push.py PATH...                  read the PO / supplier from names, folders and PDFs (asks only
                                               when unsure), then pick the subfolder
  docsync_erp_push.py --code PO300475 --subdir "customs dossier" PATH...
                                               no dialogs for code / subfolder (--subdir "" = the record folder;
                                               still confirms unless --yes)
  docsync_erp_push.py --link [PATH...]         copy the Drive link of the selection ("Lấy link Drive ERP"): an item in
                                               the local gDriveProjects copy → the same item on Drive; anything
                                               else → the Drive folder of its PO / supplier. Sharing is not changed
                                               unless --public (or the dialog button) is confirmed
  docsync_erp_push.py --install                add the Nautilus scripts
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import unicodedata

from docsync_paths import DRIVE_OFF, drive_settings

_DRIVE = drive_settings()
REMOTE = _DRIVE['DOCSYNC_RCLONE_REMOTE'] or DRIVE_OFF
# Gốc kho Drive của ERP (Storage Link) tính từ gốc remote — ERP trả đường dẫn tương đối từ đây.
ERP_DRIVE_ROOT = os.environ.get('DOCSYNC_ERP_DRIVE_ROOT', 'Working/Projects/IVAR')
BACKUP_ROOT = '_DocSync backup/erp-push'
TARGET_API = '/wp-json/ivar/v1/intake/drive-target'
SKIP = ('.DS_Store', 'Thumbs.db', 'desktop.ini', '~$*', '.~lock.*#', '*.drivedownload', '*.crdownload', '*.part')
# Bản sao của remote trên máy (gốc gDriveProjects) — vùng ERP trong đó là bản kéo về từ Drive.
LOCAL_ROOT = Path(_DRIVE['DOCSYNC_GDRIVE_LOCAL'])
SCRIPT_NAME = 'Đẩy lên Drive ERP'
LINK_SCRIPT_NAME = 'Lấy link Drive ERP'
TITLE = SCRIPT_NAME


class PushError(ValueError):
    """Something the user has to fix; shown in a dialog."""


def parse_code(text):
    """'PO300475', '300475', '#300475', 'NCC 812', 'seller 812' → ('po'|'seller', id)."""
    match = re.fullmatch(r'\s*(po|ncc|seller)?\s*[-#:]?\s*(\d{1,12})\s*', text or '', re.IGNORECASE)
    if not match or int(match.group(2)) <= 0:
        raise PushError('Nhập mã PO (vd PO300475) hoặc NCC kèm số (vd NCC 812).')
    kind = (match.group(1) or 'po').lower()
    return ('po' if kind == 'po' else 'seller'), int(match.group(2))


# ── tự nhận PO / NCC từ file đang chọn ────────────────────────────────────────
PO_PATTERN = re.compile(r'(?<![A-Za-z0-9])PO[\s._#:-]*(\d{3,12})(?!\d)', re.IGNORECASE)
# Tên thư mục không phải tên NCC: bộ khung Drive ERP, thư mục con chuẩn, thư mục hệ thống.
GENERIC_FOLDERS = {
    'orders', 'docs', 'contract', 'invoice', 'bl', 'packing list', 'organic tc', 'customs dossier', 'payment dossier',
    'other', 'certifications', 'specs', 'sources', 'nguyen lieu bao bi', 'nong san tho', 'san pham', 'ncc', 'agencies',
    'agency', 'service orders', 'downloads', 'documents', 'desktop', 'tai xuong', 'wip', 'sample', 'drafts', 'draft',
    'signed', 'ket qua', 'de nghi tt', 'hop dong', 'tcb', 'old', 'tkhq', 'ivar', 'projects', 'working',
}
SCAN_FILES = 300
SCAN_PDFS = 5


def fold(text):
    """'Nguyên liệu - Bao bì' → 'nguyen lieu bao bi' (compare names without accents / punctuation)."""
    text = unicodedata.normalize('NFKD', text.replace('đ', 'd').replace('Đ', 'D'))
    text = ''.join(c for c in text if not unicodedata.combining(c)).lower()
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text).split())


def po_codes(texts):
    """PO ids in the texts, most frequent first (ties: first seen)."""
    counts, first = {}, {}
    for index, text in enumerate(texts):
        for match in PO_PATTERN.finditer(text):
            code = int(match.group(1))
            counts[code] = counts.get(code, 0) + 1
            first.setdefault(code, index)
    return sorted(counts, key=lambda code: (-counts[code], first[code]))


def name_texts(items):
    """Names to read codes from: the selection, files inside selected folders, then the folders above."""
    texts = [item.name for item in items]
    for item in items:
        if item.is_dir():
            for _, dirs, files in os.walk(item):
                texts += dirs + files
                if len(texts) > SCAN_FILES:
                    break
    for item in items:
        texts += [parent.name for parent in list(item.parents)[:6]]
    return texts


def pdf_texts(items):
    """First two pages of a few PDFs in the selection (pdftotext), for codes printed inside the document."""
    pdfs = []
    for item in items:
        if item.is_file():
            pdfs.append(item)
        else:
            pdfs += [Path(root, name) for root, _, files in os.walk(item) for name in files]
    texts = []
    for pdf in [p for p in pdfs if p.suffix.lower() == '.pdf'][:SCAN_PDFS]:
        try:
            result = subprocess.run(['pdftotext', '-l', '2', '-q', str(pdf), '-'], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            continue
        texts.append(result.stdout[:20000])
    return texts


def supplier_hints(items):
    """Folder names above the selection that may be a supplier, nearest first."""
    hints = []
    for item in items:
        for folder in [item] * item.is_dir() + list(item.parents)[:5]:
            name = folder.name.strip()
            key = fold(name)
            if (len(key) >= 3 and key not in GENERIC_FOLDERS and not PO_PATTERN.search(name)
                    and not re.fullmatch(r'[\d ]+', key) and name not in hints):
                hints.append(name)
    return hints[:4]


def candidates(client, items):
    """[(kind, id, label, rel_path, subdirs)] for bound records the files point at; reads names, then PDFs, then
    supplier folders. Records that are not bound or not editable are skipped."""
    found, seen = [], set()

    def add(kind, record_id):
        if (kind, record_id) in seen or len(found) >= 8:
            return
        seen.add((kind, record_id))
        try:
            label, rel_path, subdirs = ask_target(client, kind, record_id)
        except PushError:
            return
        found.append((kind, record_id, label, rel_path, subdirs))

    for code in (po_codes(name_texts(items)) or po_codes(pdf_texts(items)))[:5]:
        add('po', code)
    if found:
        return found
    import docsync_intake as intake
    for hint in supplier_hints(items):
        for kind in ('seller', 'po'):
            try:
                _, body = client.request('/wp-json/ivar/v1/intake/targets', query={'type': kind, 'q': hint})
            except intake.IntakeError:
                continue
            for row in (body.get('records') or [])[:5]:
                label = fold(str(row.get('label', '')))
                if kind == 'po' or fold(hint) in label or label in fold(hint):
                    add(kind, int(row.get('id') or 0))
        if found:
            break
    return found


def choose(found, question='Đẩy vào bản ghi nào?'):
    """One candidate → use it. Several → list with the first picked. None → None (ask for the code)."""
    if len(found) <= 1 or not gui():
        return found[0] if found else None
    command = ['zenity', '--list', '--radiolist', '--title', TITLE, '--width', '640', '--height', '380',
               '--text', question + ' (đã tự nhận từ tên file / thư mục / PDF)',
               '--column', '', '--column', 'n', '--column', 'Bản ghi', '--column', 'Thư mục Drive',
               '--hide-column', '2', '--print-column', '2']
    for index, (kind, record_id, label, rel_path, _) in enumerate(found):
        command += ['TRUE' if index == 0 else 'FALSE', str(index), label or f'{kind.upper()} {record_id}', rel_path]
    command += ['FALSE', 'other', '✏️ Mã khác…', '']
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(1)
    value = result.stdout.strip().split('|')[0]
    return found[int(value)] if value.isdigit() else None


def mirror_folder(item, zones, local_root=None):
    """Drive folder of an item that already sits in the local copy of an ERP zone (same path as on Drive), else None.
    Such files were saved into the pull-only mirror and must go up to the same place before the next pull."""
    root = Path(local_root or LOCAL_ROOT).resolve()
    try:
        parent = item.parent.relative_to(root).as_posix()
    except ValueError:
        return None
    return parent if any(parent == zone or parent.startswith(zone + '/') for zone in zones) else None


def erp_zones():
    import docsync_erp_zones as zones
    try:
        return zones.load_zones(zones.zones_file().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []


def safe_rel_path(rel_path):
    """The Drive path ERP returned, refused when it could escape the ERP root."""
    parts = rel_path.split('/') if isinstance(rel_path, str) else []
    if not parts or any(p in ('', '.', '..') or p != p.strip() or any(ord(c) < 32 for c in p) for p in parts):
        raise PushError('ERP trả đường dẫn Drive không hợp lệ.')
    return '/'.join(parts)


def safe_subdir(subdir):
    """Subfolder typed or picked by the user, relative to the record folder ('' = the record folder itself)."""
    parts = [p.strip() for p in (subdir or '').replace('\\', '/').split('/') if p.strip()]
    if any(p in ('.', '..') or any(ord(c) < 32 for c in p) for p in parts):
        raise PushError('Tên thư mục con không hợp lệ.')
    return '/'.join(parts)


def destination(rel_path, item, subdir=''):
    """Remote folder for one selected item: a folder keeps its own name, a file goes straight in."""
    base = f'{REMOTE}{ERP_DRIVE_ROOT.strip("/")}/{safe_rel_path(rel_path)}'
    sub = safe_subdir(subdir)
    base = f'{base}/{sub}' if sub else base
    return f'{base}/{item.name}' if item.is_dir() else base


def subfolder_choices(existing, standard):
    """(value, label) rows: the record folder, folders already on Drive, standard field folders not there yet."""
    rows = [('', '📁 Thư mục của bản ghi')]
    seen = set()
    for name in sorted(existing, key=str.casefold):
        rows.append((name, '📁 ' + name))
        seen.add(name.casefold())
    for name in standard:
        if name.casefold() not in seen:
            rows.append((name, f'📁 {name} (tạo mới)'))
            seen.add(name.casefold())
    return rows


def rclone_command(item, dest, stamp):
    command = ['rclone', 'copy', str(item), dest, '--skip-links', '--checksum',
               '--backup-dir', f'{REMOTE}{BACKUP_ROOT}/{stamp}', '--stats=0', '--log-level', 'ERROR']
    for pattern in SKIP:
        command += ['--exclude', pattern]
    return command


def selected_items(paths):
    items = []
    for raw in paths:
        path = Path(raw).expanduser()
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise PushError(f'Không đẩy được (không phải file/thư mục thường): {path}')
        items.append(path.resolve())
    if not items:
        raise PushError('Chọn ít nhất một file hoặc thư mục.')
    return items


def count_files(items):
    return sum(1 if item.is_file() else sum(len(files) for _, _, files in os.walk(item)) for item in items)


def ask_target(client, kind, record_id):
    import docsync_intake as intake
    try:
        _, body = client.request(TARGET_API, query={'type': kind, 'id': record_id})
    except intake.IntakeError as error:
        if error.status == 409:
            raise PushError('Bản ghi chưa chốt nơi lưu Drive. Mở tab 🗂 File của bản ghi trên ERP để chốt trước.') from None
        if error.status == 403:
            raise PushError('Không tìm thấy bản ghi hoặc tài khoản DocSync không có quyền sửa bản ghi này.') from None
        raise PushError(str(error)) from None
    subdirs = [d for d in body.get('subdirs') or [] if isinstance(d, str)]
    return body.get('record', {}).get('label', ''), safe_rel_path(body.get('rel_path')), subdirs


def drive_subfolders(rel_path):
    """Folders already inside the record folder on Drive, two levels deep ('' list when rclone cannot read)."""
    base = f'{REMOTE}{ERP_DRIVE_ROOT.strip("/")}/{safe_rel_path(rel_path)}'
    result = subprocess.run(['rclone', 'lsf', base, '--dirs-only', '-R', '--max-depth', '2'],
                            capture_output=True, text=True, timeout=120)
    return [line.rstrip('/') for line in result.stdout.splitlines() if line.strip()] if result.returncode == 0 else []


def saved_client():
    import docsync_workflows as workflows
    try:
        return workflows.saved_client(for_erp=True)
    except ValueError as error:
        raise PushError(f'{error} (DocSync → Cài đặt → tài khoản gắn file ERP).') from None


# ── hộp thoại (zenity); chạy trong terminal thì hỏi thẳng ──────────────────────
def gui():
    return not sys.stdin.isatty() and bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))


def ask_code():
    if gui():
        result = subprocess.run(['zenity', '--entry', '--title', TITLE, '--text', 'Mã PO (vd PO300475) hoặc NCC kèm số (vd NCC 812):'],
                                capture_output=True, text=True)
        if result.returncode != 0:
            raise SystemExit(1)
        return result.stdout.strip()
    return input('Mã PO / NCC: ').strip()


def ask_subdir(rel_path, standard):
    rows = subfolder_choices(drive_subfolders(rel_path), standard)
    new = '\x00new'
    if gui():
        command = ['zenity', '--list', '--title', TITLE, '--width', '560', '--height', '460',
                   '--text', f'Đẩy vào thư mục con nào?\n{rel_path}', '--column', 'value', '--column', 'Thư mục',
                   '--hide-column', '1', '--print-column', '1']
        for value, label in rows + [(new, '✏️ Thư mục mới…')]:
            command += [value or '.', label]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            raise SystemExit(1)
        value = result.stdout.strip().split('|')[0]
        if value == new:
            typed = subprocess.run(['zenity', '--entry', '--title', TITLE, '--text', 'Tên thư mục con (vd Ho so goc/2026.12):'],
                                   capture_output=True, text=True)
            if typed.returncode != 0 or not typed.stdout.strip():
                raise SystemExit(1)
            return safe_subdir(typed.stdout)
        return safe_subdir('' if value == '.' else value)
    for index, (_, label) in enumerate(rows):
        print(f'{index}. {label}')
    answer = input('Số thứ tự, hoặc gõ tên thư mục mới: ').strip()
    return safe_subdir(rows[int(answer)][0] if answer.isdigit() and int(answer) < len(rows) else answer)


def confirm(text):
    if gui():
        return subprocess.run(['zenity', '--question', '--title', TITLE, '--width', '520', '--no-markup', '--text', text]).returncode == 0
    return input(text + ' [y/N] ').strip().lower() in ('y', 'yes', 'c', 'co', 'có')


def report(text, error=False):
    if gui():
        subprocess.run(['zenity', '--error' if error else '--info', '--title', TITLE, '--width', '520', '--no-markup', '--text', text])
    else:
        print(text, file=sys.stderr if error else sys.stdout)


# ── link Drive ─────────────────────────────────────────────────────────────────
def local_drive_path(item, local_root=None):
    """Drive path of an item inside the local gDriveProjects copy (any folder, not only ERP zones), else None."""
    try:
        path = item.relative_to(Path(local_root or LOCAL_ROOT).resolve()).as_posix()
    except ValueError:
        return None
    return None if path == '.' else path


def drive_link(path):
    """Web link of a Drive path, read from its id. Does not touch sharing (`rclone link` would open it to anyone)."""
    parent, _, name = path.rpartition('/')
    try:
        result = subprocess.run(['rclone', 'lsjson', REMOTE + parent, '--no-modtime'], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        raise PushError('Không đọc được Drive (rclone lỗi hoặc quá lâu).') from None
    if result.returncode not in (0, 3):  # 3 = thư mục cha chưa có trên Drive
        raise PushError(f'Không đọc được Drive: {(result.stderr.strip().splitlines() or ["rclone lỗi"])[-1]}')
    rows = json.loads(result.stdout) if result.returncode == 0 else []
    row = next((row for row in rows if row.get('Name') == name and row.get('ID')), None)
    if row is None:
        raise PushError(f'Chưa có trên Drive: {path}')
    drive_id = row['ID'].split('\t')[0]  # lối tắt: rclone trả "id đích<TAB>id lối tắt"
    return (f'https://drive.google.com/drive/folders/{drive_id}' if row.get('IsDir')
            else f'https://drive.google.com/file/d/{drive_id}/view')


def make_public(path):
    """Anyone with the link can view; undone only in Drive's own sharing dialog."""
    result = subprocess.run(['rclone', 'link', REMOTE + path], capture_output=True, text=True)
    if result.returncode != 0:
        raise PushError(f'Chưa mở được quyền: {(result.stderr.strip().splitlines() or ["rclone lỗi"])[-1]}')


def copy_text(text):
    """Put text on the clipboard. xclip stays in the background to serve it, so its output must not be captured."""
    for command in (['wl-copy'], ['xclip', '-selection', 'clipboard']):
        try:
            if subprocess.run(command, input=text, text=True, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=10).returncode == 0:
                return True
        except (OSError, subprocess.TimeoutExpired):
            continue
    return False


def share_links(paths, public=False, yes=False):
    """Copy the links of Drive paths, then offer (GUI) or do (--public) opening them to anyone with the link."""
    links = '\n'.join(drive_link(path) for path in paths)
    where = '\n'.join(paths)
    warning = (f'Bất kỳ ai có link sẽ xem được toàn bộ nội dung, không cần đăng nhập:\n{where}\n\n'
               'Muốn tắt lại thì vào phần Chia sẻ trên Drive. Mở quyền?')
    copied = 'Đã sao chép link' if copy_text(links) else 'Link (chưa sao chép được, hãy chép tay)'
    if gui() and not public:
        button = 'Mở cho ai có link…'
        result = subprocess.run(['zenity', '--info', '--title', TITLE, '--width', '560', '--no-markup', '--extra-button', button,
                                 '--text', f'{copied}:\n{links}\n\n{where}\n\nQuyền xem giữ nguyên: chỉ người đã được chia sẻ mới mở được.'],
                                capture_output=True, text=True)
        public = result.stdout.strip() == button
        if not public:
            return
    if public:
        if not yes and not confirm(warning):
            return
        for path in paths:
            make_public(path)
        report(f'✅ Ai có link đều xem được. {copied}:\n{links}')
    else:
        print(links)


def link_paths(items, code=None, subdir=None):
    """Drive paths to link: the same place for items in the local copy, else the folder of their PO / supplier."""
    if code is None:
        paths = [local_drive_path(item) for item in items]
        if paths and all(paths):
            return paths
    client = saved_client()
    picked = None if code is not None else choose(candidates(client, items), 'Lấy link thư mục của bản ghi nào?')
    rel_path = picked[3] if picked else ask_target(client, *parse_code(code if code is not None else ask_code()))[1]
    sub = safe_subdir(subdir)
    return [f'{ERP_DRIVE_ROOT.strip("/")}/{rel_path}' + (f'/{sub}' if sub else '')]


def report_pushed(text, folders):
    """Push finished: same message as before plus a button that copies the link of the Drive folder."""
    if not gui():
        report(text)
        return
    button = 'Lấy link Drive'
    result = subprocess.run(['zenity', '--info', '--title', TITLE, '--width', '520', '--no-markup', '--extra-button', button,
                             '--text', text], capture_output=True, text=True)
    if result.stdout.strip() == button:
        share_links(folders)


def push(jobs):
    """jobs: [(item, remote destination)]."""
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    failed = []
    progress = subprocess.Popen(['zenity', '--progress', '--pulsate', '--auto-close', '--no-cancel', '--title', TITLE,
                                 '--text', 'Đang đẩy lên Drive…'], stdin=subprocess.PIPE, text=True) if gui() else None
    try:
        for item, dest in jobs:
            result = subprocess.run(rclone_command(item, dest, stamp), capture_output=True, text=True)
            if result.returncode != 0:
                failed.append(f'{item.name}: {(result.stderr.strip().splitlines() or ["rclone lỗi"])[-1]}')
    finally:
        if progress:
            progress.stdin.write('100\n')
            progress.stdin.close()
            progress.wait()
    return failed


def install():
    folder = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'nautilus/scripts'
    folder.mkdir(parents=True, exist_ok=True)
    here = shlex.quote(str(Path(__file__).resolve()))
    for name, note, option in (
            (SCRIPT_NAME, 'đẩy file/thư mục đang chọn lên thư mục Drive ERP đã chốt của PO / NCC', ''),
            (LINK_SCRIPT_NAME, 'sao chép link Drive của mục đang chọn (không chọn gì = thư mục đang mở)', '--link ')):
        script = folder / name
        script.write_text(f'#!/bin/sh\n# DocSync: {note}.\nIFS=\'\n\'\nset -f\n'
                          f'exec python3 {here} {option}$NAUTILUS_SCRIPT_SELECTED_FILE_PATHS\n', encoding='utf-8')
        script.chmod(0o755)
        print(f'Đã thêm: {script}')
    print('Chuột phải vào file/thư mục → Scripts. (Mở lại Nautilus nếu chưa thấy.)')


def main(argv=None):
    global TITLE
    parser = argparse.ArgumentParser(description='Đẩy file/thư mục lên thư mục Drive ERP đã chốt của PO / NCC.')
    parser.add_argument('paths', nargs='*')
    parser.add_argument('--code', help='mã PO (PO300475) hoặc NCC (NCC 812); bỏ trống thì hỏi')
    parser.add_argument('--subdir', help='thư mục con trong thư mục của bản ghi ("" = chính thư mục đó); bỏ trống thì hỏi')
    parser.add_argument('--yes', action='store_true', help='không hỏi xác nhận')
    parser.add_argument('--link', action='store_true', help='chỉ lấy link Drive, không đẩy file (bỏ trống paths = thư mục hiện tại)')
    parser.add_argument('--public', action='store_true', help='cùng --link: mở quyền xem cho bất kỳ ai có link')
    parser.add_argument('--install', action='store_true', help='thêm vào menu chuột phải của Nautilus')
    args = parser.parse_args(argv)
    if args.public and not args.link:
        parser.error('--public chỉ dùng cùng --link')
    if args.install:
        install()
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        if args.link:
            TITLE = LINK_SCRIPT_NAME
            items = [] if args.code is not None else selected_items(args.paths or [os.getcwd()])
            share_links(link_paths(items, args.code, args.subdir), args.public, args.yes)
            return 0
        items = selected_items(args.paths)
        names = ', '.join(item.name + ('/' if item.is_dir() else '') for item in items[:5]) + (' …' if len(items) > 5 else '')
        zones = erp_zones() if args.code is None and args.subdir is None else []
        mirrored = [mirror_folder(item, zones) for item in items]
        if zones and all(mirrored):
            # Đã nằm đúng chỗ trong bản sao vùng ERP trên máy → đẩy lên đúng chỗ đó trên Drive, không cần hỏi mã.
            jobs = [(item, f'{REMOTE}{folder}' + (f'/{item.name}' if item.is_dir() else '')) for item, folder in zip(items, mirrored)]
            where = ' · '.join(sorted(set(mirrored)))
            text = (f'Đẩy {count_files(items)} file ({names}) lên đúng chỗ trên Drive:\n{where}\n\n'
                    f'Đang nằm trong vùng ERP trên máy (bản kéo về) — chưa đẩy thì lần đồng bộ sau sẽ dời vào backup.')
            if not args.yes and not confirm(text):
                return 1
            failed = push(jobs)
            if failed:
                report('Một số mục chưa lên Drive:\n' + '\n'.join(failed), error=True)
                return 3
            report_pushed(f'✅ Đã đẩy lên Drive: {where}', sorted(set(mirrored)))
            return 0
        client = saved_client()
        picked = None if args.code is not None else choose(candidates(client, items))
        if picked:
            kind, record_id, label, rel_path, standard = picked
        else:
            kind, record_id = parse_code(args.code if args.code is not None else ask_code())
            label, rel_path, standard = ask_target(client, kind, record_id)
        subdir = safe_subdir(args.subdir) if args.subdir is not None else ask_subdir(rel_path, standard)
        where = f'{ERP_DRIVE_ROOT}/{rel_path}' + (f'/{subdir}' if subdir else '')
        text = (f'{label or kind.upper() + str(record_id)}\n\nĐẩy {count_files(items)} file ({names})\nvào Drive: '
                f'{where}\n\nFile trùng tên khác nội dung sẽ được thay, bản cũ giữ ở '
                f'"{BACKUP_ROOT}" trên Drive.')
        if not args.yes and not confirm(text):
            return 1
        failed = push([(item, destination(rel_path, item, subdir)) for item in items])
    except PushError as error:
        report(str(error), error=True)
        return 2
    if failed:
        report('Một số mục chưa lên Drive:\n' + '\n'.join(failed), error=True)
        return 3
    try:
        report_pushed(f'✅ Đã đẩy lên Drive: {where}\nMáy sẽ nhận bản về ở lần đồng bộ vùng ERP tiếp theo.', [where])
    except PushError as error:
        report(str(error), error=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
