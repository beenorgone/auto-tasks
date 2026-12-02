"""Recognize GHTK payment statements before the watcher sends them to EIM."""

import csv
import io
from itertools import islice
import re
import unicodedata
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from docsync_intake import IntakeError


# The organizer appends a SHA-256 when preserving a filename collision.
PAYMENT_NAME = re.compile(
    r'bien_ban_doi_soat_s\d+_[a-z0-9-]+_\d{9,11}_\d+(?:_[a-f0-9]{64})?\.(csv|xlsx)',
    re.IGNORECASE | re.ASCII,
)
PAYMENT_COLUMNS = {'ma don hang', 'ma don hang shop', 'trang thai don hang', 'ngay hoan thanh', 'tien cod'}
MAX_HEADER_ROWS = 96


def normalized(value):
    value = unicodedata.normalize('NFKD', value.casefold().replace('đ', 'd'))
    return ' '.join(''.join(c for c in value if not unicodedata.combining(c)).split())


def has_header(rows, columns, first=None):
    """True when one of the first rows holds every required column (accent/case-insensitive)."""
    for row in islice(rows, MAX_HEADER_ROWS):
        if row and (first is None or normalized(row[0]) == first) and columns.issubset(map(normalized, row)):
            return True
    return False


def has_payment_header(rows):
    return has_header(rows, PAYMENT_COLUMNS, 'stt')


def read_xml(archive, name, limit):
    member = archive.getinfo(name)
    if member.file_size > limit:
        raise ValueError('Workbook XML exceeds the review limit.')
    data = archive.read(member)
    if b'<!DOCTYPE' in data or b'<!ENTITY' in data:
        raise ValueError('Workbook declares external entities.')
    return ElementTree.fromstring(data)


def first_sheet(archive):
    """Path of the workbook's first worksheet. Shopee exports ship only sheet2.xml, so sheet1.xml cannot be assumed."""
    names = archive.namelist()
    if 'xl/workbook.xml' in names and 'xl/_rels/workbook.xml.rels' in names:
        workbook = read_xml(archive, 'xl/workbook.xml', 256 * 1024)
        rels = read_xml(archive, 'xl/_rels/workbook.xml.rels', 256 * 1024)
        targets = {rel.get('Id'): rel.get('Target', '') for rel in rels.findall('{*}Relationship')}
        for sheet in workbook.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheet'):
            rid = next((value for key, value in sheet.attrib.items() if key.endswith('}id')), '')
            target = targets.get(rid, '').lstrip('/')
            path = target if target.startswith('xl/') else 'xl/' + target
            if target and '..' not in target and path in names:
                return path
    sheets = sorted(name for name in names if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', name))
    if not sheets:
        raise KeyError('Workbook has no worksheet.')
    return sheets[0]


def xlsx_header_rows(stream, sheet_path=None):
    """First rows of a worksheet as text (shared + inline strings), for header checks only.

    sheet_path=None keeps the GHTK behaviour (sheet1.xml); pass first_sheet for other exports.
    """
    with ZipFile(stream) as archive:
        strings = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            shared = read_xml(archive, 'xl/sharedStrings.xml', 12 * 1024 * 1024)
            strings = [''.join(node.text or '' for node in item.findall('.//{*}t')) for item in shared.findall('{*}si')]
        name = 'xl/worksheets/sheet1.xml' if sheet_path is None else sheet_path(archive)
        sheet = read_xml(archive, name, 16 * 1024 * 1024)
        rows = []
        for row in islice(sheet.iterfind('.//{*}row'), MAX_HEADER_ROWS):
            values = []
            for cell in row.findall('{*}c'):
                value = cell.findtext('{*}v') or ''
                if cell.get('t') == 's':
                    value = strings[int(value)]
                if cell.get('t') == 'inlineStr':
                    value = ''.join(node.text or '' for node in cell.findall('.//{*}t'))
                values.append(value)
            rows.append(values)
        return rows


def csv_header_readers(stream):
    """CSV readers over the first 512 KiB, one per common delimiter."""
    prefix = stream.read(512 * 1024)
    encoding = 'utf-16' if prefix.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    text = prefix.decode(encoding, errors='replace')
    return [csv.reader(io.StringIO(text), delimiter=delimiter) for delimiter in (',', ';', '\t')]


def xlsx_has_payment_header(stream):
    return has_payment_header(xlsx_header_rows(stream))


def csv_has_payment_header(stream):
    return any(has_payment_header(reader) for reader in csv_header_readers(stream))


def validate_payment_statement(stream, suffix):
    """Require the GHTK settlement header in the bytes being uploaded."""
    try:
        checker = xlsx_has_payment_header if suffix == '.xlsx' else csv_has_payment_header
        if checker(stream):
            return
    except (BadZipFile, ElementTree.ParseError, KeyError, ValueError, IndexError, RuntimeError, NotImplementedError, csv.Error):
        pass
    raise IntakeError('Cần kiểm tra file. Biên bản thanh toán GHTK phải có tiêu đề Mã đơn hàng shop, Ngày hoàn thành và Tiền CoD.')
