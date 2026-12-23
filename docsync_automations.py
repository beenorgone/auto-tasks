#!/usr/bin/env python3
"""Catalog of automated flows attached to DocSync, with live systemd state.

Shared by the Workflows tab (/api/automations) and the Automation Center tab (/automation).
Standard library only. Read-only: never starts, stops or enables anything.
"""
from __future__ import annotations

import os
import subprocess

# Each flow: what triggers it, what it reads, what it produces, and its units.
# `optional` units may be legitimately off (paused features) without needing attention.
FLOWS = (
    {
        'id': 'telegram_inbox', 'role': 'input', 'name': 'Telegram → WIP & Reference',
        'trigger': 'Mỗi phút khi máy bật',
        'input': 'Cuộc trò chuyện Telegram đã chọn (tài khoản riêng)',
        'output': 'File đã duyệt vào gốc WIP & Reference → watcher nhận tiếp',
        'units': ('telegram-file-inbox.timer', 'telegram-file-inbox.service', 'telegram-file-review.service'),
        'control': 'Telegram Inbox (tab Telegram) · bảng duyệt file Telegram',
    },
    {
        'id': 'phone_inbox', 'role': 'input', 'name': 'Điện thoại → 00_INBOX (Syncthing)',
        'trigger': 'Khi MacroDroid chép file vào DocSync-Outbox trên điện thoại',
        'input': 'Documents/DocSync-Outbox trên Samsung 22',
        'output': 'WIP & Reference/00_INBOX',
        'units': ('syncthing.service',), 'optional': ('syncthing.service',),
        'control': 'Syncthing (127.0.0.1:8384), thư mục docsync-phone-inbox — đang tạm dừng theo yêu cầu',
    },
    {
        'id': 'chrome_sources', 'role': 'input', 'name': 'Nguồn tải Chrome: GHTK & Shopee',
        'trigger': 'Bấm chạy trong tab Nguồn tải (extension trong từng Chrome Profile)',
        'input': 'Phiên Chrome đã đăng nhập GHTK/Shopee',
        'output': 'Báo cáo đối soát / đơn Shopee vào Giao vận/… → workflows bên dưới',
        'units': (), 'external': 'Chrome extension — không phải systemd, không tự chạy theo lịch',
        'control': 'DocSync › Nguồn tải',
    },
    {
        'id': 'watcher', 'role': 'process', 'name': 'Watcher tiếp nhận & workflows gửi EIM/ERP',
        'trigger': 'Liên tục: quét 5 giây/lần, file phải yên 20 giây',
        'input': 'Gốc WIP, 00_INBOX, Kế toán - tài chính/Hóa đơn (không đệ quy)',
        'output': 'Đối soát GHTK/Shopee gửi EIM, hồ sơ PO ZIP, hàng chờ tải ERP',
        'units': ('ivar-watcher.service',),
        'control': 'DocSync › Workflows (công tắc từng luồng)',
    },
    {
        'id': 'organizer', 'role': 'process', 'name': 'Documents Organizer định kỳ',
        'trigger': 'Khi đăng nhập và 6 giờ/lần',
        'input': 'File rời trong WIP & Reference',
        'output': 'Áp dụng managed rules, hóa đơn/UNC/PO, xử lý trùng; đồng bộ rclone dự án và kéo vùng ERP từ Drive',
        'units': ('ivar-documents-organizer.timer', 'ivar-documents-organizer.service'),
        'control': 'DocSync › Tổng quan (Xem trước / Áp dụng chạy tay)',
    },
    {
        'id': 'telegram_decisions', 'role': 'process', 'name': 'Quyết định qua bot ERP Telegram',
        'trigger': '45 giây sau khởi động, sau đó 1 phút sau mỗi lượt',
        'input': 'Hồ sơ mua vào chưa rõ nhóm, chủ đề chưa xác định, yêu cầu xóa file',
        'output': 'Gửi câu hỏi qua bot ERP (SSH + WP-CLI); áp dụng lựa chọn đã chốt',
        'units': ('docsync-telegram.timer', 'docsync-telegram.service'),
        'control': 'Bot Telegram ERP · DocSync › Telegram',
    },
    {
        'id': 'app', 'role': 'ui', 'name': 'Bảng điều khiển DocSync',
        'trigger': 'Chạy nền khi đăng nhập',
        'input': '—', 'output': 'Giao diện 127.0.0.1:8787',
        'units': ('ivar-document-sync-app.service',),
        'control': 'Automation Center › Tự động hóa',
    },
    {
        'id': 'unc', 'role': 'ui', 'name': 'Tra cứu UNC',
        'trigger': 'Chạy nền khi đăng nhập',
        'input': 'Chỉ mục UNC do DocSync/organizer ghi', 'output': 'Giao diện 127.0.0.1:8788',
        'units': ('ivar-unc.service',),
        'control': 'Automation Center › Tự động hóa',
    },
)

ROLES = {'input': 'Đầu vào', 'process': 'Xử lý', 'ui': 'Giao diện'}
PROPS = 'Id,LoadState,ActiveState,SubState,Result,UnitFileState'


def units():
    return sorted({unit for flow in FLOWS for unit in flow['units']})


def systemd_rows(names):
    if not names:
        return {}
    try:
        result = subprocess.run(['systemctl', '--user', 'show', *names, '--property=' + PROPS],
                                capture_output=True, text=True, timeout=5,
                                env={**os.environ, 'LC_ALL': 'C', 'SYSTEMD_COLORS': '0'})
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if result.returncode:
        return {}
    rows = [dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
            for block in result.stdout.strip().split('\n\n') if block.strip()]
    return {row['Id']: row for row in rows if 'Id' in row}


def unit_state(row):
    if not row:
        return 'unknown'
    if row.get('LoadState') != 'loaded':
        return 'missing'
    if row.get('ActiveState') == 'failed' or row.get('Result', 'success') not in ('', 'success'):
        return 'failed'
    if row.get('ActiveState') in ('active', 'activating', 'reloading'):
        return 'active'
    return 'inactive'


def flow_state(flow, rows):
    """attention > running > paused/stopped; timers make idle services 'scheduled'."""
    if not flow['units']:
        return 'external'
    states = {unit: unit_state(rows.get(unit)) for unit in flow['units']}
    optional = set(flow.get('optional', ()))
    required = {u: s for u, s in states.items() if u not in optional}
    if any(s in ('failed', 'missing', 'unknown') for s in required.values()):
        return 'attention'
    if not required:
        return 'running' if any(s == 'active' for s in states.values()) else 'paused'
    if all(s == 'active' or (u.endswith('.service') and any(
            t.endswith('.timer') and states.get(t) == 'active' for t in states)) for u, s in required.items()):
        return 'running'
    return 'stopped'


def build(rows):
    flows = []
    for flow in FLOWS:
        item = {key: (list(value) if isinstance(value, tuple) else value) for key, value in flow.items()}
        item['roleLabel'] = ROLES[flow['role']]
        item['state'] = flow_state(flow, rows)
        item['unitStates'] = [{'unit': unit, 'state': unit_state(rows.get(unit)),
                               'active': rows.get(unit, {}).get('ActiveState', 'unknown'),
                               'enabled': rows.get(unit, {}).get('UnitFileState', '')}
                              for unit in flow['units']]
        flows.append(item)
    return flows


def snapshot():
    return {'flows': build(systemd_rows(units())), 'units': units()}


if __name__ == '__main__':
    import json
    print(json.dumps(snapshot(), ensure_ascii=False, indent=2))
