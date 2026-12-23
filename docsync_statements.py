"""Decide which archive and quarter a bank statement belongs to. Reads headers only; never moves files."""
from datetime import datetime
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

COMPANY_ACCOUNTS = ('51364767',)
# Personal accounts that collect money for the company. Unlisted accounts are never filed automatically.
PRIVATE_ACCOUNTS = (
    '11090087', '212658699', '222989888', '22298988888', '8700507',  # ACB
    '19073007554018', '10978724111',  # Techcombank
    '107887962276',  # VietinBank
)
PRIVATE_ARCHIVE = 'Private/ngan hang/sao ke'
STATEMENT_NAME = re.compile(r'saoketk_|sao[ _-]?ke|lich-su-giao-dich|\d+_saoke_tk_|(?:\w+_)?account_statement')
MAX_BYTES = 10 * 1024 * 1024
HEADER_ROWS = 40


def plain(value):
    text = unicodedata.normalize('NFD', str(value).casefold().replace('đ', 'd'))
    return re.sub(r'\s+', ' ', ''.join(c for c in text if not unicodedata.combining(c))).strip()


def xlsx_rows(path):
    with zipfile.ZipFile(path) as archive:
        names = [n for n in ('xl/sharedStrings.xml', 'xl/worksheets/sheet1.xml') if n in archive.namelist()]
        if sum(archive.getinfo(n).file_size for n in names) > 4 * MAX_BYTES:
            raise ValueError('expanded workbook too large')
        parts = {n: archive.read(n) for n in names}
    if any(b'<!DOCTYPE' in data or b'<!ENTITY' in data for data in parts.values()):
        raise ValueError('unsafe XML')
    space = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    shared = [''.join(t.text or '' for t in item.iter(space + 't'))
              for item in ET.fromstring(parts.get('xl/sharedStrings.xml', b'<x/>'))]
    for row in list(ET.fromstring(parts['xl/worksheets/sheet1.xml']).iter(space + 'row'))[:HEADER_ROWS]:
        cells = []
        for cell in row.iter(space + 'c'):
            value = cell.find(space + 'v')
            if cell.get('t') == 's':
                cells.append(shared[int(value.text)] if value is not None else '')
            else:
                cells.append(value.text if value is not None else ''.join(t.text or '' for t in cell.iter(space + 't')))
        yield cells


def xls_rows(path):
    import xlrd
    sheet = xlrd.open_workbook(str(path)).sheet_by_index(0)
    for row in range(min(sheet.nrows, HEADER_ROWS)):
        yield [str(value) for value in sheet.row_values(row)]


def header(path):
    """Normalized header lines, one per row."""
    path = Path(path)
    if path.is_symlink() or path.stat().st_size > MAX_BYTES:
        raise ValueError('symlink or file over 10 MB')
    suffix = path.suffix.lower()
    if suffix == '.pdf':
        result = subprocess.run(['pdftotext', '-layout', '-l', '1', str(path), '-'], capture_output=True, timeout=30, check=True)
        rows = [[line] for line in result.stdout.decode('utf-8', 'replace').splitlines()[:80]]
    elif suffix == '.csv':
        rows = [[line] for line in path.read_text('utf-8-sig', 'replace').splitlines()[:HEADER_ROWS]]
    else:
        rows = xls_rows(path) if suffix == '.xls' else xlsx_rows(path)
    return [line for line in (plain(' '.join(str(c) for c in row if c)) for row in rows) if line]


def day(text):
    for pattern in ('%Y%m%d', '%d%m%Y') if text.isdigit() else ('%d.%m.%Y', '%d/%m/%Y', '%d-%m-%Y', '%Y-%m-%d'):
        try:
            value = datetime.strptime(text, pattern)
        except ValueError:
            continue
        if 2000 <= value.year < 2100:
            return value
    raise ValueError('invalid period')


def from_name(name):
    """(account, start, end); account is '' when the bank leaves it out of the file name."""
    if match := re.match(r'(\d+)_saoke_tk_(\d{6})(?:(\d{2})-(\d{8}))?(?!\d)', name):
        start = day(match[2] + (match[3] or '01'))
        return match[1], start, day(match[4]) if match[4] else start
    if match := re.match(r'saokenhanh-(\d\d\.\d\d\.\d{4})-(\d\d\.\d\d\.\d{4})-(\d+)', name):
        return match[3], day(match[1]), day(match[2])
    return '', None, None


def from_header(lines):
    account = next((m[1] for line in lines if (m := re.search(r'(?:so tai khoan|account n(?:o|umber))[^\d]{0,40}(\d{6,20})\b', line))), '')
    date = r'(\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})'
    for line in lines:
        if match := re.search(r'(?:tu ngay|from)\D{0,30}' + date + r'\D{0,30}' + date, line):
            return account, day(match[1]), day(match[2])
    return account, None, None


def destination(path, accounting):
    """(archive, '<year>/<quarter>', 'YYYYMM') or None when the shared statement rule should decide."""
    path, accounting = Path(path), Path(accounting)
    name = plain(path.name)
    if not STATEMENT_NAME.match(name) or path.suffix.lower() not in ('.xlsx', '.xls', '.csv', '.pdf'):
        return None
    account, start, end = from_name(name)
    lines = None
    if not account:
        lines = header(path)
        account, start, end = from_header(lines)
    if not start or not end or account not in COMPANY_ACCOUNTS + PRIVATE_ACCOUNTS:
        return None
    quarter = (start.month - 1) // 3 + 1
    if end < start or (end.year, (end.month - 1) // 3 + 1) != (start.year, quarter):
        return None
    if account in COMPANY_ACCOUNTS:
        archive = accounting / 'ngan hang/sao ke'
    else:
        lines = header(path) if lines is None else lines
        if any(re.search(r'(?:chu tai khoan|ten khach hang|ten tai khoan|kinh gui|company name).*cong ty', line) for line in lines):
            raise ValueError('company holder on an account listed as personal')
        archive = accounting.parent / PRIVATE_ARCHIVE
    # Older years were filed as "quy N"; keep using that folder instead of opening a second one.
    old, new = f'{start.year}/quy {quarter}', f'{start.year}/Q{quarter}'
    folder = old if (archive / old).is_dir() and not (archive / new).is_dir() else new
    return archive, folder, start.strftime('%Y%m')


if __name__ == '__main__':
    try:
        found = destination(sys.argv[1], sys.argv[2])
    except Exception as error:  # Unreadable input stays with the shared rule and is reported, never guessed.
        print(f'Statement not filed by quarter ({type(error).__name__}: {error}): {sys.argv[1]}', file=sys.stderr)
        found = None
    if found:
        print(f'{found[0]}/{found[1]}\t{found[2]}')
