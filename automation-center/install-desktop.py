#!/usr/bin/env python3
"""Register Automation Center in Ubuntu's application menu, replacing the old launchers."""
from pathlib import Path
import shutil
import subprocess

BASE = Path(__file__).resolve().parent
applications = Path.home() / '.local/share/applications'
icons = Path.home() / '.local/share/icons/hicolor/scalable/apps'
applications.mkdir(parents=True, exist_ok=True)
icons.mkdir(parents=True, exist_ok=True)
shutil.copyfile(BASE / 'icon.svg', icons / 'automation-center.svg')


def quote(value):
    # Desktop Exec quoting; percent introduces desktop field codes.
    value = str(value).replace('%', '%%')
    for char in ('\\', '"', '`', '$'):
        value = value.replace(char, '\\' + char)
    return '"' + value + '"'


# The separate dashboard and DocSync launchers are merged into this one.
for old in ('automation-dashboard.desktop', 'DocSync.desktop'):
    (applications / old).unlink(missing_ok=True)
(icons / 'automation-dashboard.svg').unlink(missing_ok=True)
entry = applications / 'automation-center.desktop'
entry.write_text('\n'.join([
    '[Desktop Entry]', 'Type=Application', 'Version=1.0',
    'Name=Automation Center', 'Name[vi]=Automation Center',
    'Comment=Local automations, DocSync documents and workflows in one place',
    'Comment[vi]=Tự động hóa trên máy, DocSync và workflows ở một nơi',
    'Exec=/usr/bin/python3 ' + quote(BASE / 'launch.py'),
    'Icon=automation-center', 'Terminal=false', 'Categories=Utility;',
    'Keywords=automation;dashboard;systemd;tasks;docsync;documents;',
    'StartupWMClass=automation-center', 'StartupNotify=false', '',
]), encoding='utf-8')
if shutil.which('update-desktop-database'):
    subprocess.run(['update-desktop-database', str(applications)], check=True)
print(entry)
