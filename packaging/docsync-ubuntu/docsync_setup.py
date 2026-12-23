#!/usr/bin/env python3
"""Hỏi và lưu các đường dẫn DocSync cần trên máy này.

Tham số là giá trị gợi ý. Có terminal thì hỏi từng mục, --gui hỏi bằng cửa sổ, --yes dùng luôn không hỏi.
"""
import argparse
import glob
import os
from pathlib import Path
import subprocess
import sys

from docsync_paths import (clean_drive_settings, drive_config, drive_settings, save_drive_settings,
                           save_workspace_paths, workspace_config, workspace_defaults, workspace_paths)

REMOTE, LOCAL = 'DOCSYNC_RCLONE_REMOTE', 'DOCSYNC_GDRIVE_LOCAL'
# key, option, required, label, hint
FOLDERS = (
    ('DOCSYNC_ROOT', 'wip', True, 'Thư mục làm việc (WIP)', 'Nơi nhận và phân loại tài liệu. Dùng thư mục riêng: file .log ở gốc sẽ bị xóa.'),
    ('IVAR_DATA', 'accounting', True, 'Thư mục đích kế toán',
     'Nơi lưu hóa đơn, sao kê, UNC, hồ sơ mua vào. Phải tách riêng với thư mục làm việc.'),
    ('DOCSYNC_DOCUMENTS_SCAN', 'scan', False, 'Thư mục quét bổ sung', 'Mọi file nằm ngay trong đây sẽ được chuyển vào kho kế toán hoặc WIP.'),
    ('DOCSYNC_DOWNLOADS_SCAN', 'downloads', False, 'Thư mục tải về (Downloads)',
     'Cần có nếu tải file qua Chrome. Mọi file nằm ngay trong đây sẽ được chuyển vào kho kế toán hoặc WIP.'),
)


class Cancelled(Exception):
    pass


class Terminal:
    clear_hint = 'Enter để giữ, "-" để bỏ trống'

    def __init__(self):
        try:
            import readline
        except ImportError:
            return
        readline.set_completer_delims('\n')
        readline.set_completer(self.complete)
        readline.parse_and_bind('tab: complete')

    @staticmethod
    def complete(text, state):
        found = [path + '/' for path in sorted(glob.glob(glob.escape(os.path.expanduser(text)) + '*')) if os.path.isdir(path)]
        return found[state] if state < len(found) else None

    def ask(self, label, hint, current, required):
        print(f'\n{label}\n  {hint}')
        answer = input(f'  [{current or "bỏ trống"}] ({"Enter để giữ" if required else self.clear_hint}): ').strip()
        return '' if answer == '-' and not required else answer or current

    def confirm(self, text):
        return input(f'{text} [C/k]: ').strip().lower() in ('', 'c', 'co', 'có', 'y', 'yes')

    def error(self, text):
        print(f'  ! {text}', file=sys.stderr)


class Windows:
    @staticmethod
    def zenity(*arguments):
        return subprocess.run(['zenity', '--title=Cài đặt DocSync', '--width=620', *arguments],
                              stdout=subprocess.PIPE, text=True, check=False)

    def ask(self, label, hint, current, required):
        note = '' if required else '\nXóa trắng để bỏ qua.'
        result = self.zenity('--entry', f'--text={label}\n{hint}{note}', f'--entry-text={current}')
        if result.returncode:
            raise Cancelled
        return result.stdout.strip()

    def confirm(self, text):
        return self.zenity('--question', '--no-markup', f'--text={text}').returncode == 0

    def error(self, text):
        self.zenity('--error', '--no-markup', f'--text={text}')


def folder(raw, required, create):
    """Return the absolute folder ('' = skipped). create(path) decides whether a missing one may be made."""
    if not raw.strip():
        if required:
            raise ValueError('Mục này bắt buộc phải có.')
        return ''
    try:
        path = Path(raw.strip()).expanduser()
    except RuntimeError as error:
        raise ValueError('Không đọc được đường dẫn.') from error
    if not path.is_absolute():
        raise ValueError(f'Cần đường dẫn đầy đủ, bắt đầu bằng / hoặc ~: {raw}')
    if not path.is_dir():
        if path.exists() or not create(path):
            raise ValueError(f'Không có thư mục: {path}')
        try:
            path.mkdir(parents=True)
        except OSError as error:
            raise ValueError(f'Không tạo được {path}: {error.strerror}') from error
    return str(path)


def remotes():
    """Names only; rclone never prints tokens here."""
    try:
        result = subprocess.run(['rclone', 'listremotes'], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return result.stdout.split('\n')[:-1] if result.returncode == 0 else []


def initial(args):
    if workspace_config().exists():
        values = workspace_paths()
    else:
        values = {**workspace_defaults(), 'IVAR_DATA': str(Path.home() / 'Documents/DocSync Accounting'),
                  'DOCSYNC_DOCUMENTS_SCAN': '', 'DOCSYNC_DOWNLOADS_SCAN': ''}
    drive = drive_settings()
    if not drive_config().exists():
        drive[REMOTE] = ''  # A new machine syncs nothing until someone names its remote.
    for key, option, *_ in FOLDERS:
        if getattr(args, option) is not None:
            values[key] = getattr(args, option)
    if args.rclone_remote is not None:
        drive[REMOTE] = args.rclone_remote
    if args.drive_local is not None:
        drive[LOCAL] = args.drive_local
    return values, drive


def collect(ui, values, drive):
    def until_valid(label, hint, current, required, check):
        while True:
            answer = ui.ask(label, hint, current, required)
            try:
                return check(answer)
            except ValueError as error:
                ui.error(str(error))

    may_create = lambda path: ui.confirm(f'Chưa có {path}. Tạo thư mục này?')
    chosen = {key: until_valid(label, hint, values[key], required, lambda raw, need=required: folder(raw, need, may_create))
              for key, _, required, label, hint in FOLDERS}
    known = remotes()
    hint = ('Đang có: ' + ', '.join(known)) if known else 'Chưa thấy remote nào. Tạo bằng: rclone config'
    drive = until_valid('Remote rclone của Google Drive', hint + '. Bỏ trống nếu không dùng Drive.', drive[REMOTE], False,
                        lambda raw: clean_drive_settings({**drive, REMOTE: raw}))
    if drive[REMOTE]:
        if drive[REMOTE] not in known:
            ui.error(f'rclone trên máy này chưa có remote {drive[REMOTE]} Các bước Drive sẽ báo lỗi đến khi bạn tạo nó.')
        drive[LOCAL] = until_valid('Bản sao Google Drive trên máy', 'Thư mục trên máy tương ứng với gốc của remote.',
                                   drive[LOCAL], True, lambda raw: folder(raw, True, may_create))
    return chosen, drive


def summary(values, drive):
    lines = [f'{label}: {values[key] or "(bỏ trống)"}' for key, _, _, label, _ in FOLDERS]
    lines.append('Google Drive: ' + (f'{drive[REMOTE]} ↔ {drive[LOCAL]}' if drive[REMOTE] else 'tắt'))
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for _, option, _, label, _ in FOLDERS:
        parser.add_argument(f'--{option}', metavar='THƯ_MỤC', help=label)
    parser.add_argument('--rclone-remote', metavar='TÊN', help='Remote rclone của Google Drive ("" để tắt)')
    parser.add_argument('--drive-local', metavar='THƯ_MỤC', help='Bản sao Google Drive trên máy')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--gui', action='store_true', help='hỏi bằng cửa sổ (cần zenity)')
    mode.add_argument('--yes', action='store_true', help='không hỏi, dùng tham số và giá trị mặc định')
    args = parser.parse_args(argv)
    try:
        values, drive = initial(args)
        ui = Windows() if args.gui else Terminal() if sys.stdin.isatty() and not args.yes else None
        while True:
            if ui:
                chosen, chosen_drive = collect(ui, values, drive)
                if not ui.confirm(summary(chosen, chosen_drive) + '\n\nLưu cấu hình này?'):
                    raise Cancelled
            else:
                # Unattended: only the two folders DocSync owns may be created; a typo elsewhere must stop the install.
                chosen = {key: folder(values[key], required, lambda path, own=required: own)
                          for key, _, required, _, _ in FOLDERS}
                chosen_drive = clean_drive_settings(drive)
                if chosen_drive[REMOTE]:
                    folder(chosen_drive[LOCAL], True, lambda path: False)
            try:
                save_workspace_paths(chosen)
                break
            except ValueError as error:
                if not ui:
                    raise
                ui.error(str(error))
                values, drive = chosen, chosen_drive
        save_drive_settings(chosen_drive)
    except (Cancelled, EOFError, KeyboardInterrupt):
        print('\nĐã dừng, chưa lưu cấu hình.', file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f'Chưa cấu hình được: {error}', file=sys.stderr)
        return 1
    print('Đã lưu cấu hình:\n' + summary(workspace_paths(), chosen_drive))
    return 0


if __name__ == '__main__':
    sys.exit(main())
