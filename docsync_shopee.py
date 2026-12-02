"""Recognize Shopee order exports (Order.all…) before the watcher sends them to Theanmarket reconciliation."""

import csv
import re
from xml.etree import ElementTree
from zipfile import BadZipFile

from docsync_carrier import csv_header_readers, first_sheet, has_header, xlsx_header_rows
from docsync_intake import IntakeError


# Seller Centre export name; the organizer appends a SHA-256 when preserving a filename collision.
ORDER_NAME = re.compile(
    r'Order\.all\.\d{8}_\d{8}(?:_[a-f0-9]{64})?\.(csv|xlsx)',
    re.IGNORECASE | re.ASCII,
)
# Theanmarket reconciles by order code / tracking / status and scopes by order date — all four must be present.
ORDER_COLUMNS = {'ma don hang', 'trang thai don hang', 'ma van don', 'ngay dat hang'}


def validate_order_export(stream, suffix):
    """Require the Shopee order-export header in the bytes being uploaded."""
    try:
        if suffix == '.xlsx':
            if has_header(xlsx_header_rows(stream, first_sheet), ORDER_COLUMNS):
                return
        elif any(has_header(reader, ORDER_COLUMNS) for reader in csv_header_readers(stream)):
            return
    except (BadZipFile, ElementTree.ParseError, KeyError, ValueError, IndexError, RuntimeError, NotImplementedError, csv.Error):
        pass
    raise IntakeError('Cần kiểm tra file. File xuất đơn Shopee phải có cột Mã đơn hàng, Trạng Thái Đơn Hàng, Mã vận đơn và Ngày đặt hàng.')
