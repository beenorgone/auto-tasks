#!/usr/bin/env python3
"""Open Automation Center (DocSync app, tab Tự động hóa) as an Ubuntu application window."""
import shutil
import subprocess
import time
import urllib.request

URL = 'http://127.0.0.1:8787/automation'


def fail(message):
    if shutil.which('zenity'):
        subprocess.run(['zenity', '--error', '--title=Automation Center', '--text=' + message], check=False)
    else:
        print(message)
    raise SystemExit(1)


def main():
    try:
        subprocess.run(['systemctl', '--user', 'start', 'ivar-document-sync-app.service'],
                       check=True, capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        fail('Không khởi động được Automation Center. Kiểm tra service ivar-document-sync-app.service.')
    # Wait for the local server to accept requests, without starting another server.
    for attempt in range(30):
        try:
            with urllib.request.urlopen(URL, timeout=1) as response:
                if response.status == 200:
                    break
        except OSError:
            time.sleep(.2)
    else:
        fail('Automation Center chưa sẵn sàng tại ' + URL)
    browser = next((shutil.which(name) for name in ('google-chrome', 'chromium', 'chromium-browser')
                    if shutil.which(name)), None)
    if browser:
        args = [browser, '--app=' + URL, '--class=automation-center', '--window-size=1280,900']
    else:
        args = ['xdg-open', URL]
    with open('/dev/null', 'w') as sink:
        subprocess.Popen(args, stdout=sink, stderr=sink, start_new_session=True)


if __name__ == '__main__':
    main()
