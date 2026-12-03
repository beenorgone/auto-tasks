#!/usr/bin/env python3
"""Verify installer contents and a fresh per-user installation without touching live services."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.request
from uuid import uuid4


def verify(release):
    manifest = json.loads((release / 'release.json').read_text())
    for artifact in manifest['artifacts']:
        path = release / artifact['name']
        assert path.stat().st_size == artifact['bytes'], path.name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact['sha256'], path.name
    with tempfile.TemporaryDirectory(prefix='docsync-release-check-') as temporary:
        base = Path(temporary)
        package = base / 'package'
        subprocess.run(['dpkg-deb', '-x', str(next(release.glob('*.deb'))), str(package)], check=True)
        bundle = package / 'usr/lib/docsync-warehouse/bundle'
        windows = base / 'windows'
        subprocess.run(['7z', 'x', '-y', '-o' + str(windows), str(next(release.glob('*.exe')))], check=True, stdout=subprocess.DEVNULL)
        assert (windows / 'DocSync.ps1').read_bytes().startswith(b'\xef\xbb\xbf')
        for root in (bundle, windows):
            assert not list(root.rglob('*.sqlite3'))
            assert not list(root.rglob('processed.db'))
            assert not list(root.rglob('vendors.db'))
            assert (root / ('app/' if root == bundle else '') / 'chrome-extension/docsync-sources/manifest.json').is_file()
        if os.getuid() == 0:
            raise RuntimeError('Run as a normal user to verify the real per-user installer.')
        home = base / 'warehouse-user'
        home.mkdir()
        env = {k: v for k, v in os.environ.items() if k not in ('DOCSYNC_ROOT', 'IVAR_DATA', 'DOCSYNC_DOCUMENTS_SCAN',
                                                            'DOCSYNC_DOWNLOADS_SCAN', 'STATE_DIR', 'PYTHONPATH')}
        env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'), XDG_DATA_HOME=str(home / '.local/share'))
        subprocess.run([str(bundle / 'install.sh'), '--no-start'], env=env, check=True, capture_output=True)
        app = home / '.local/share/docsync/app'
        downloads = home / 'Downloads'
        downloads.mkdir()
        subprocess.run(['/usr/bin/python3', str(app / 'warehouse_setup.py'), '--downloads', str(downloads)],
                       env={**env, 'PYTHONPATH': str(app)}, check=True, capture_output=True)
        settings = home / '.config/docsync/folders.json'
        before = settings.read_bytes()
        repeated = subprocess.run([str(bundle / 'install.sh'), '--no-start'], env=env, capture_output=True)
        assert repeated.returncode != 0 and settings.read_bytes() == before
        subprocess.run([str(app / 'ubuntu-launch'), 'app', '--help'], env=env, check=True, capture_output=True)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        identity = uuid4().hex
        process = subprocess.Popen([str(app / 'ubuntu-launch'), 'app', '--port', str(port)],
                                   env={**env, 'DOCSYNC_INSTANCE_ID': identity}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for _ in range(50):
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/status', timeout=1) as response:
                        data = json.load(response)
                    break
                except OSError:
                    if process.poll() is not None:
                        raise RuntimeError(process.stderr.read().decode())
                    time.sleep(.1)
            else:
                raise RuntimeError('Installed app did not start.')
            assert data['instanceId'] == identity
            assert Path(data['yearRoot']).is_relative_to(home)
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/sources', timeout=2) as response:
                sources = json.load(response)
            assert not sources['sources'] and not sources['profiles'] and not sources['runs']
        finally:
            process.terminate()
            process.wait(timeout=5)
    print('PASS: hashes, both installer payloads, no runtime databases, fresh-user Ubuntu install, folder setup,')
    print('      refusal to overwrite existing install, installed app/API, instance identity and empty source ledger.')
    print('Windows UAC/reboot/WSL and real Chrome downloads were NOT executed by this check.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path)
    args = parser.parse_args()
    verify(args.release.resolve())
