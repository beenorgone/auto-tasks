"""Keep multiple local sources independent, scope scans, and verify idempotent upload/retry acknowledgement."""
import hashlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import docsync_bank_statements as bank


class BankStatementTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'bank'
        self.source.mkdir()
        self.id = bank.save_source(self.root, {'kind': 'local', 'label': 'Bank A', 'path': str(self.source), 'enabled': True})

    def file(self, name='statement.xlsx', content=b'xlsx-test'):
        path = self.source / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
        os.utime(path, (time.time() - 60, time.time() - 60))
        return path

    def run_upload(self, result=None, error=None):
        client = Mock()
        client.request.side_effect = error
        client.request.return_value = (201, result or {'status': 'imported', 'batch_id': 21})
        with patch.object(bank.workflows, 'load_credential', return_value={'user': 'accountant', 'password': 'private'}), \
             patch.object(bank.intake, 'IntakeClient', return_value=client):
            bank.process_one(self.root)
        return client

    def test_scan_scopes_files_and_keeps_unsupported_visible(self):
        self.file('month/statement.xlsx')
        self.file('scan.pdf')
        self.file('private.xlsx').unlink()
        (self.source / 'symlink.xlsx').symlink_to(self.root / 'outside.xlsx')
        with bank.database(self.root) as db:
            source = dict(db.execute('SELECT * FROM sources').fetchone())
        bank.scan(self.root, source)
        rows = bank.snapshot(self.root)['files']
        self.assertEqual({r['path']: r['state'] for r in rows}, {'month/statement.xlsx': 'pending', 'scan.pdf': 'manual'})

    def test_upload_ack_and_hash(self):
        self.file()
        client = self.run_upload()
        route = client.request.call_args.args[0]
        self.assertEqual(route, bank.ROUTE)
        self.assertEqual(client.request.call_args.kwargs['upload'][3]['sha256'], hashlib.sha256(b'xlsx-test').hexdigest())
        self.assertEqual(bank.snapshot(self.root)['files'][0]['state'], 'imported')
        client = self.run_upload()
        client.request.assert_not_called()

    def test_duplicate_across_local_sources_is_server_acknowledged(self):
        self.file()
        self.run_upload()
        bank.save_source(self.root, {'kind': 'local', 'label': 'Second source', 'path': str(self.source), 'enabled': True})
        self.run_upload({'status': 'duplicate', 'batch_id': 21})
        self.assertEqual(bank.snapshot(self.root)['counts'], {'duplicate': 1, 'imported': 1})

    def test_disabled_source_never_uploads(self):
        self.file()
        bank.save_source(self.root, {'id': self.id, 'kind': 'local', 'label': 'A', 'path': str(self.source), 'enabled': False})
        self.run_upload().request.assert_not_called()

    def test_permission_denial_stays_visible_without_automatic_replay(self):
        self.file()
        self.run_upload(error=bank.intake.IntakeError('Denied', status=403))
        self.assertEqual(bank.snapshot(self.root)['files'][0]['state'], 'error')
        self.run_upload().request.assert_not_called()

    def test_network_timeout_is_retryable(self):
        self.file()
        self.run_upload(error=bank.intake.IntakeError('Timeout', status=0))
        row = bank.snapshot(self.root)['files'][0]
        self.assertEqual(row['state'], 'pending')
        self.assertGreater(row['next_at'], time.time())

    def test_unknown_response_never_marks_imported(self):
        self.file()
        self.run_upload({'status': 'ok'})
        self.assertEqual(bank.snapshot(self.root)['files'][0]['state'], 'error')

    def test_drive_cannot_be_configured_as_desktop_proxy(self):
        with self.assertRaises(ValueError):
            bank.save_source(self.root, {'kind': 'google_drive', 'label': 'Drive', 'path': 'remote:bank'})

    def test_source_identity_cannot_be_repointed(self):
        folder = self.root / 'second'
        folder.mkdir()
        with self.assertRaises(ValueError):
            bank.save_source(self.root, {'id': self.id, 'kind': 'local', 'label': 'A', 'path': str(folder)})


if __name__ == '__main__':
    unittest.main()
