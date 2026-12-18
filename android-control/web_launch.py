#!/usr/bin/python3
"""Start the local web dashboard if needed, then open it in Chrome."""
import json
import os
import shutil
import subprocess
import time
import sys
import urllib.request
import core
import window_identity


def ensure_server():
    session = core.DATA / 'web-session.json'
    def read():
        try:
            value = json.loads(session.read_text())
            with urllib.request.urlopen(f'http://127.0.0.1:{value["port"]}/health', timeout=1) as response:
                if json.load(response).get('service') == 'android-control-web': return value
        except (OSError, ValueError, KeyError): pass
        return None
    current = read()
    if current: return current
    python = core.BASE / '.venv/bin/python'
    if not python.is_file(): raise core.ControlError('Chưa cài phần web. Chạy install.py --web.')
    core.DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(core.DATA / 'web-server.log', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as log:
        proc = subprocess.Popen([str(python), str(core.BASE / 'web_server.py')], stdout=log, stderr=log, start_new_session=True)
    for _ in range(50):
        current = read()
        if current: return current
        if proc.poll() is not None: break
        time.sleep(.1)
    raise core.ControlError('Không khởi động được giao diện Chrome. Xem ~/.local/state/android-control/web-server.log.')


def browser_command(value, mode='chrome', settings=False, serial='', resume=False):
    from urllib.parse import urlencode
    if mode not in ('app', 'chrome'): raise core.ControlError('Chế độ cửa sổ không hợp lệ.')
    browser = shutil.which('google-chrome') or shutil.which('chromium') or shutil.which('chromium-browser')
    if not browser: raise core.ControlError('Cần Chrome hoặc Chromium để mở giao diện điều khiển.')
    query = {'mode': mode}
    if settings: query['panel']='settings'
    if serial: query['serial']=serial
    if resume: query['resume']='1'
    path=window_identity.APP_PATH if mode=='app' else '/'
    url = f'http://127.0.0.1:{value["port"]}{path}?{urlencode(query)}#{value["token"]}'
    return [browser, '--app='+url, '--start-maximized'] if mode == 'app' else [browser, url]


def open_dashboard(value, mode='chrome', settings=False, serial='', resume=False):
    command = browser_command(value, mode, settings, serial, resume)
    if mode=='app': window_identity.register()
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc: raise core.ControlError('Không mở được Chrome: '+str(exc)) from exc


def main():
    value = ensure_server()
    if shutil.which('gapplication'):
        subprocess.run(['gapplication', 'action', 'local.androidcontrol.USB', 'release-control'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    open_dashboard(value, 'app' if '--app' in sys.argv else 'chrome', '--settings' in sys.argv)


if __name__ == '__main__': main()
