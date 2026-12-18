#!/usr/bin/python3
"""Install the per-user launcher, login watcher and verified official scrcpy runtime."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request
import sys
import core

# Pin release and checksum. Upgrading is a deliberate source change.
VERSION = '5.1'
SHA256 = '2baf9aa7ce484f23fea9acde48dc9d339a271c04ba36df301a6741ffa96e769e'
URL = f'https://github.com/Genymobile/scrcpy/releases/download/v{VERSION}/scrcpy-linux-x86_64-v{VERSION}.tar.gz'


def desktop_quote(path):
    value = str(path).replace('%', '%%')
    for char in ('\\', '"', '`', '$'): value = value.replace(char, '\\' + char)
    return '"' + value + '"'


def main():
    core.DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    runtime = core.DATA / 'runtime'
    if not (runtime / 'scrcpy').is_file():
        print('Downloading official scrcpy', VERSION, flush=True)
        raw = urllib.request.urlopen(URL, timeout=120).read()
        if hashlib.sha256(raw).hexdigest() != SHA256:
            raise RuntimeError('Checksum mismatch; installation stopped.')
        stage = core.DATA / 'runtime-staging'
        stage.mkdir(exist_ok=True, mode=0o700)
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as archive:
            for member in archive.getmembers():
                if member.isdir(): continue
                # Official archive has one top-level folder; accept regular files only.
                if not member.isfile() or len(Path(member.name).parts) != 2:
                    raise RuntimeError('Unexpected archive layout.')
                name = Path(member.name).name
                if name in ('.', '..'): raise RuntimeError('Invalid archive path.')
                source = archive.extractfile(member)
                target = stage / name
                with source, target.open('wb') as f: shutil.copyfileobj(source, f)
                target.chmod(0o700 if member.mode & 0o111 else 0o600)
        stage.rename(runtime)
    applications = Path.home() / '.local/share/applications'
    autostart = Path.home() / '.config/autostart'
    icons = Path.home() / '.local/share/icons/hicolor/scalable/apps'
    for directory in (applications, autostart, icons): directory.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(core.BASE / 'icon.svg', icons / 'android-control.svg')
    entry = '\n'.join(['[Desktop Entry]', 'Type=Application', 'Version=1.0',
                       'Name=Android Control', 'Comment=Điều khiển Android qua USB',
                       'Exec=/usr/bin/python3 ' + desktop_quote(core.BASE / 'app.py'),
                       'Icon=android-control', 'Terminal=false', 'Categories=Utility;',
                       'Keywords=Android;USB;Zalo;Lark;phone;', 'StartupNotify=false', ''])
    (applications / 'android-control.desktop').write_text(entry)
    (autostart / 'android-control.desktop').write_text(entry.replace('\nIcon=', ' --background\nIcon='))
    web_entry = entry.replace('Name=Android Control\n', 'Name=Android Control — Chrome\n').replace(
        desktop_quote(core.BASE / 'app.py'), desktop_quote(core.BASE / 'web_launch.py'))
    (applications / 'android-control-chrome.desktop').write_text(web_entry)
    app_entry = web_entry.replace('Name=Android Control — Chrome\n','Name=Android Control\n').replace(
        desktop_quote(core.BASE / 'web_launch.py'),desktop_quote(core.BASE / 'web_launch.py')+' --app')
    (applications / 'android-control.desktop').write_text(app_entry)
    (applications / 'android-control-usb.desktop').write_text(entry.replace('Name=Android Control\n','Name=Android Control — USB Manager\n'))

    import window_identity
    window_identity.register()
    if '--web' in sys.argv:
        venv = core.BASE / '.venv'
        uv = shutil.which('uv')
        if uv:
            if not (venv / 'bin/python').exists():
                subprocess.run([uv, 'venv', '--python', '/usr/bin/python3', str(venv)], check=True)
            subprocess.run([uv, 'pip', 'install', '--python', str(venv / 'bin/python'),
                            '-r', str(core.BASE / 'requirements-web.txt')], check=True)
        else:
            subprocess.run(['/usr/bin/python3', '-m', 'venv', str(venv)], check=True)
            subprocess.run([str(venv / 'bin/python'), '-m', 'pip', 'install', '-r',
                            str(core.BASE / 'requirements-web.txt')], check=True)
    if shutil.which('update-desktop-database'):
        subprocess.run(['update-desktop-database', str(applications)], check=True)
    print('Installed desktop launcher and login USB watcher.')
    print('Runtime:', runtime)


if __name__ == '__main__': main()
