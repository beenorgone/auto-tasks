"""Execute the generated Accounting parser locally. The caller must finish permission/period preflight first."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

BUNDLE = Path(__file__).resolve().parent / 'statement-parser'


def invoke(arguments):
    binary = shutil.which(os.getenv('DOCSYNC_PHP_BINARY', 'php'))
    if not binary:
        raise ValueError('Desktop cần PHP CLI với mbstring, zip và xml để đọc sao kê.')
    try:
        manifest = json.loads((BUNDLE / 'manifest.json').read_text())
        for name, expected in manifest['files'].items():
            path = BUNDLE / name
            if path.is_symlink() or not path.resolve().is_relative_to(BUNDLE.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError('Parser desktop sai phiên bản; cần cập nhật bundle từ Kế toán.')
        result = subprocess.run([binary, str(BUNDLE / 'tools/finance-statement-desktop.php'), *arguments],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=90, check=False)
    except (OSError, KeyError, json.JSONDecodeError, subprocess.TimeoutExpired) as error:
        raise ValueError('Không chạy được parser desktop; kiểm PHP/bundle và thử lại.') from error
    if result.returncode:
        try:
            reason = json.loads(result.stderr.decode()).get('error', '')
        except (UnicodeError, json.JSONDecodeError):
            reason = ''
        raise ValueError(str(reason)[:500] or 'Parser desktop chưa xác nhận file; cần kế toán kiểm tra.')
    if len(result.stdout) > 20 * 1024 * 1024:
        raise ValueError('Dữ liệu bóc tách vượt 20 MB.')
    try:
        value = json.loads(result.stdout)
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError('Parser desktop trả kết quả không hợp lệ.') from error
    if not isinstance(value, dict):
        raise ValueError('Parser desktop trả kết quả không hợp lệ.')
    return value


def version():
    """Read parser code fingerprints, never bank-file bytes."""
    return invoke(['--version'])['parser_version']


def extract(path, name):
    """Extract a private snapshot only after preflight explicitly permits reading it."""
    value = invoke(['--file', str(path), '--name', name])
    if value.get('protocol') != 'ivar_fin_statement_desktop/v1' or not isinstance(value.get('raw_rows'), list):
        raise ValueError('Dữ liệu parser không đúng giao thức Kế toán.')
    return value
