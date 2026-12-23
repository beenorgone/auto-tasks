#!/usr/bin/env python3
"""Register the existing local dashboard in Ubuntu's application menu."""
from pathlib import Path
import shutil
import subprocess

BASE = Path(__file__).resolve().parent
applications = Path.home() / '.local/share/applications'
icons = Path.home() / '.local/share/icons/hicolor/scalable/apps'
applications.mkdir(parents=True, exist_ok=True)
icons.mkdir(parents=True, exist_ok=True)
shutil.copyfile(BASE / 'icon.svg', icons / 'automation-dashboard.svg')


def quote(value):
    # Desktop Exec quoting; percent introduces desktop field codes.
    value = str(value).replace('%', '%%')
    for char in ('\\', '"', '`', '$'):
        value = value.replace(char, '\\' + char)
    return '"' + value + '"'


entry = applications / 'automation-dashboard.desktop'
entry.write_text('\n'.join([
    '[Desktop Entry]', 'Type=Application', 'Version=1.0',
    'Name=Automation Dashboard', 'Name[vi]=Tự động hóa trên máy',
    'Comment=Monitor and control local automation services',
    'Comment[vi]=Theo dõi trạng thái, lịch chạy và điều khiển tác vụ tự động',
    'Exec=/usr/bin/python3 ' + quote(BASE / 'launch.py'),
    'Icon=automation-dashboard', 'Terminal=false', 'Categories=Utility;',
    'Keywords=automation;dashboard;systemd;tasks;',
    'StartupWMClass=automation-dashboard', 'StartupNotify=false', '',
]), encoding='utf-8')
if shutil.which('update-desktop-database'):
    subprocess.run(['update-desktop-database', str(applications)], check=True)
print(entry)
