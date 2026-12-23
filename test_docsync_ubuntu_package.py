"""Build the Ubuntu release and install it into throwaway homes. Never starts a systemd service."""
import json
import os
from pathlib import Path
import pty
import shlex
import socket
import subprocess
import tarfile
import tempfile
import time
import unittest
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


class UbuntuPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        release = tempfile.TemporaryDirectory()
        cls.addClassCleanup(release.cleanup)
        archive = Path(release.name, 'DocSync.tar.gz')
        subprocess.run(['sh', ROOT / 'packaging/docsync-ubuntu/build.sh', archive], check=True, capture_output=True)
        with tarfile.open(archive) as bundle:
            cls.names = bundle.getnames()
            bundle.extractall(release.name)
        cls.bundle = Path(release.name, 'DocSync-Ubuntu')

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.tools = self.home / 'tools'
        self.tools.mkdir()
        self.tool('rclone', 'echo kho:')
        self.env = {'HOME': str(self.home), 'PATH': f'{self.tools}:/usr/bin:/bin', 'LANG': 'C.UTF-8'}
        self.app = self.home / '.local/share/docsync/app'

    def tool(self, name, body):
        path = self.tools / name
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)

    def install(self, *options):
        return subprocess.run([self.bundle / 'install.sh', '--no-start', *options], env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)

    def saved(self):
        output = subprocess.check_output(['python3', self.app / 'docsync_paths.py'], env=self.env, text=True)
        return dict(line.split('=', 1) for line in shlex.split(output))

    def test_release_has_no_state_secrets_or_databases(self):
        for name in self.names:
            self.assertNotRegex(name, r'(\.db|\.env|\.log|\.jsonl|__pycache__|credentials[^/]*)$')
            self.assertNotIn('ivar-documents-organizer/', name)

    def test_unattended_install_uses_given_folders_and_app_starts(self):
        for name in ('Tải về', 'Kho Drive'):
            (self.home / name).mkdir()
        result = self.install('--yes', '--wip', '~/Hồ sơ & WIP', '--accounting', str(self.home / 'Kế toán'),
                              '--downloads', '~/Tải về', '--rclone-remote', 'kho', '--drive-local', '~/Kho Drive')
        self.assertEqual(0, result.returncode, result.stderr)
        saved = self.saved()
        self.assertEqual(str(self.home / 'Hồ sơ & WIP'), saved['DOCSYNC_ROOT'])
        self.assertEqual(str(self.home / 'Kế toán'), saved['IVAR_DATA'])
        self.assertEqual('', saved['DOCSYNC_DOCUMENTS_SCAN'])
        self.assertEqual(str(self.home / 'Tải về'), saved['DOCSYNC_DOWNLOADS_SCAN'])
        self.assertEqual(('kho:', str(self.home / 'Kho Drive')), (saved['DOCSYNC_RCLONE_REMOTE'], saved['DOCSYNC_GDRIVE_LOCAL']))

        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        server = subprocess.Popen([self.app / 'ubuntu-launch', 'app', '--port', str(port)], env=self.env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    socket.create_connection(('127.0.0.1', port), 1).close()
                    break
                except OSError:
                    time.sleep(0.1)
            for page in ('/settings', '/bank-statements', '/erp-local', '/erp-queue', '/assets/erp-local.js', '/assets/bank-statements.js'):
                with urlopen(f'http://127.0.0.1:{port}{page}', timeout=15) as response:
                    self.assertEqual(200, response.status, page)
            with urlopen(f'http://127.0.0.1:{port}/api/settings', timeout=15) as response:
                self.assertEqual(saved['DOCSYNC_ROOT'], json.load(response)['paths']['DOCSYNC_ROOT'])
        finally:
            server.terminate()
            server.wait(10)
        self.assertNotEqual(0, self.install('--yes').returncode, 'an existing install must not be overwritten')

    def test_defaults_leave_scanning_and_drive_off(self):
        self.assertEqual(0, self.install().returncode)  # no terminal: same as --yes
        saved = self.saved()
        self.assertEqual(('', '', ''), (saved['DOCSYNC_DOCUMENTS_SCAN'], saved['DOCSYNC_DOWNLOADS_SCAN'], saved['DOCSYNC_RCLONE_REMOTE']))
        remote = subprocess.check_output(['python3', '-c', 'import docsync_erp_push as p, docsync_erp_zones as z; print(p.REMOTE, z.REMOTE)'],
                                         env={**self.env, 'PYTHONPATH': str(self.app)}, text=True)
        self.assertEqual(['docsync-drive-chua-cau-hinh:'] * 2, remote.split())

    def test_bad_folders_stop_before_anything_is_installed(self):
        for options in (['--downloads', '/khong/co'], ['--wip', 'tuong/doi'], ['--accounting', '~/Documents/WIP & Reference/x'],
                        ['--rclone-remote', '--config=/tmp/x'], ['--rclone-remote', 'kho', '--drive-local', '/khong/co'], ['--sai']):
            with self.subTest(options=options):
                self.assertNotEqual(0, self.install('--yes', *options).returncode)
                self.assertFalse(self.app.exists())
                self.assertEqual([], list(self.app.parent.glob('install.*')))
                self.assertFalse((self.home / '.local/bin/docsync').exists())

    def test_terminal_questions(self):
        (self.home / 'Downloads').mkdir()
        # WIP (asked to create), accounting: first inside WIP is refused at the end, so everything is asked twice.
        first = ['~/viec', 'c', '~/viec/ke-toan', 'c', '', '~/Downloads', '', 'c']
        second = ['', '~/ke-toan', 'c', '', '-', 'kho', '~/drive', 'c', 'c']
        master, slave = pty.openpty()
        process = subprocess.Popen([self.bundle / 'install.sh', '--no-start'], env={**self.env, 'TERM': 'dumb'},
                                   stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        output, answers = b'', first + second
        try:
            while True:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    break
                output += chunk
                if answers and output.endswith((b']: ', b'): ')):
                    os.write(master, answers.pop(0).encode() + b'\n')
        finally:
            os.close(master)
        text = output.decode(errors='replace')
        self.assertEqual(0, process.wait(30), text)
        self.assertEqual([], answers, text)
        self.assertIn('phải tách riêng', text)
        saved = self.saved()
        self.assertEqual([str(self.home / 'viec'), str(self.home / 'ke-toan'), '', '', 'kho:', str(self.home / 'drive')],
                         [saved[key] for key in ('DOCSYNC_ROOT', 'IVAR_DATA', 'DOCSYNC_DOCUMENTS_SCAN', 'DOCSYNC_DOWNLOADS_SCAN',
                                                 'DOCSYNC_RCLONE_REMOTE', 'DOCSYNC_GDRIVE_LOCAL')])

    def test_window_questions_prefill_and_cancel(self):
        downloads = self.home / 'Downloads'
        downloads.mkdir()
        self.tool('zenity', 'exit 1')
        self.assertNotEqual(0, self.install('--gui').returncode)
        self.assertFalse(self.app.exists())
        self.tool('zenity', 'for a in "$@"; do case "$a" in --entry-text=*) printf "%s\\n" "${a#--entry-text=}";; esac; done')
        result = self.install('--gui', '--downloads', str(downloads))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(str(downloads), self.saved()['DOCSYNC_DOWNLOADS_SCAN'])

    def test_configure_changes_only_what_is_given(self):
        self.assertEqual(0, self.install('--yes', '--rclone-remote', '').returncode)
        self.tool('systemctl', f'echo "$@" >> "{self.home}/calls"')
        before = self.saved()
        (self.home / 'kho moi').mkdir()
        subprocess.run([self.home / '.local/bin/docsync-ubuntu', 'configure', '--yes', '--scan', '~/kho moi'],
                       env=self.env, check=True, capture_output=True, stdin=subprocess.DEVNULL)
        self.assertEqual({**before, 'DOCSYNC_DOCUMENTS_SCAN': str(self.home / 'kho moi')}, self.saved())
        self.assertIn('try-restart', (self.home / 'calls').read_text())


if __name__ == '__main__':
    unittest.main()
