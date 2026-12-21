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
        self.id = 'a' * 32
        with bank.database(self.root) as db, db:
            db.execute('INSERT INTO sources(id,label,kind,path,enabled,erp_source_id,remote_enabled) VALUES(?,?,?,?,1,?,1)',
                       (self.id, 'Bank A', 'local', str(self.source), 'source-a'))
            db.execute('INSERT INTO settings VALUES("sources_checked",?)', (str(int(time.time())),))

    def file(self, name='statement.xlsx', content=b'xlsx-test'):
        path = self.source / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
        os.utime(path, (time.time() - 60, time.time() - 60))
        return path

    def run_upload(self, result=None, error=None, preflight=None):
        client = Mock()
        def request(route, **kwargs):
            if error: raise error
            if route.endswith('/preflight'): return 200, preflight or {'status': 'new'}
            return 201, result or {'status': 'imported', 'batch_id': 21}
        client.request.side_effect = request
        payload = {'sha256': hashlib.sha256(b'xlsx-test').hexdigest(), 'raw_rows': [['synthetic']]}
        with patch.object(bank, 'client', return_value=client), patch.object(bank.parser, 'extract', return_value=payload):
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
        self.assertEqual({r['path']: r['state'] for r in rows}, {'month/statement.xlsx': 'pending', 'scan.pdf': 'pending'})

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
        second = self.source / 'second'
        second.mkdir()
        target = second / 'same.xlsx'
        target.write_bytes(b'xlsx-test')
        os.utime(target, (time.time() - 60, time.time() - 60))
        with bank.database(self.root) as db, db:
            db.execute('INSERT INTO sources(id,label,kind,path,enabled,erp_source_id,remote_enabled) VALUES(?,?,?,?,1,?,1)',
                       ('b' * 32, 'Second source', 'local', str(second), 'source-b'))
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
        with patch.object(bank, 'check_access', side_effect=ValueError('Guard missing')):
            self.run_upload()
        self.assertEqual(bank.snapshot(self.root)['files'][0]['state'], 'error')

    def test_network_timeout_is_retryable(self):
        self.file()
        self.run_upload(error=bank.intake.IntakeError('Timeout', status=0))
        row = bank.snapshot(self.root)['files'][0]
        self.assertEqual(row['state'], 'pending')
        self.assertGreater(row['next_at'], time.time())

    def test_unknown_response_never_marks_imported(self):
        self.file()
        self.run_upload({'status': 'ok'})
        self.assertEqual(bank.snapshot(self.root)['files'][0]['state'], 'manual')

    def test_remote_disabled_source_cannot_upload(self):
        self.file()
        with bank.database(self.root) as db, db:
            db.execute('UPDATE sources SET remote_enabled=0')
        self.run_upload().request.assert_not_called()

    def test_new_source_requires_accounting_configuration(self):
        with self.assertRaises(ValueError):
            bank.save_source(self.root, {'kind': 'local', 'label': 'Local only', 'path': str(self.source)})

    def test_source_sync_preserves_consent_and_import_history(self):
        self.file()
        self.run_upload()
        client = Mock()
        client.request.return_value = (200, {'sources': [
            {'id': 'source-a', 'label': 'Central name', 'path': str(self.source), 'enabled': False},
            {'id': 'source-new', 'label': 'New machine folder', 'path': str(self.root / 'new'), 'enabled': True}]})
        with patch.object(bank.workflows, 'load_credential', return_value={'user': 'accountant', 'password': 'private'}), \
             patch.object(bank.intake, 'IntakeClient', return_value=client), patch.object(bank, 'check_access'):
            bank.sync_sources(self.root, force=True)
        sources = {r['erp_source_id']: r for r in bank.snapshot(self.root)['sources']}
        self.assertEqual(sources['source-a']['enabled'], 1)
        self.assertEqual(sources['source-a']['remote_enabled'], 0)
        self.assertEqual(sources['source-new']['enabled'], 0)
        self.assertEqual(bank.snapshot(self.root)['counts'], {'imported': 1})

    def test_stale_config_network_error_stops_upload(self):
        self.file()
        with bank.database(self.root) as db, db:
            db.execute('DELETE FROM settings')
        self.run_upload(error=bank.intake.IntakeError('Timeout', status=0))
        self.assertEqual(bank.snapshot(self.root)['files'], [])
        self.assertIn('Timeout', bank.snapshot(self.root)['sources'][0]['error'])

    def test_drive_cannot_be_configured_as_desktop_proxy(self):
        with self.assertRaises(ValueError):
            bank.save_source(self.root, {'kind': 'google_drive', 'label': 'Drive', 'path': 'remote:bank'})

    def test_source_identity_cannot_be_repointed(self):
        folder = self.root / 'second'
        folder.mkdir()
        with self.assertRaises(ValueError):
            bank.save_source(self.root, {'id': self.id, 'kind': 'local', 'label': 'A', 'path': str(folder)})

    def test_existing_period_never_reads_bank_file_or_calls_parser(self):
        self.file()
        with patch.object(bank.parser, 'extract', side_effect=AssertionError('must not parse')), \
             patch.object(bank.os, 'open', side_effect=AssertionError('must not open statement')):
            client = self.run_upload(preflight={'status': 'exists', 'batch_id': 88})
        row = bank.snapshot(self.root)['files'][0]
        self.assertEqual((row['state'], row['batch_id'], row['sha256']), ('duplicate', 88, ''))
        self.assertEqual(len(client.request.call_args_list), 1)
        self.assertTrue(client.request.call_args.args[0].endswith('/preflight'))

    def test_unknown_identity_does_not_read(self):
        self.file()
        self.run_upload(preflight={'status': 'needs_identity'})
        self.assertEqual(bank.snapshot(self.root)['files'][0]['state'], 'manual')
        self.assertEqual(bank.snapshot(self.root)['files'][0]['sha256'], '')

    def test_missing_guard_flow_blocks_before_scan(self):
        self.file()
        with bank.database(self.root) as db, db: db.execute('DELETE FROM settings')
        api = Mock(); api.request.return_value = (200, {'flows': [{'flow': 'erp_attach', 'allowed': True}]})
        with patch.object(bank, 'client', return_value=api): bank.process_one(self.root)
        self.assertEqual(bank.snapshot(self.root)['files'], [])
        self.assertIn('MU App Password Guard', bank.snapshot(self.root)['sources'][0]['error'])

    def test_force_permission_is_sent_once_then_cleared(self):
        self.file()
        bank.scan(self.root, bank.snapshot(self.root)['sources'][0])
        with bank.database(self.root) as db, db: db.execute('UPDATE files SET force_read=1')
        api = self.run_upload(preflight={'status': 'force_allowed'})
        self.assertEqual(api.request.call_args_list[0].kwargs['query']['force'], '1')
        self.assertEqual(api.request.call_args.kwargs['upload'][3]['force'], '1')
        self.assertEqual(bank.snapshot(self.root)['files'][0]['force_read'], 0)

    def test_generated_bundle_version_matches_source(self):
        import json
        import subprocess
        parser = Path(bank.parser.__file__).parent / 'statement-parser'
        manifest = json.loads((parser / 'manifest.json').read_text())
        for name, expected in manifest['files'].items():
            self.assertEqual(hashlib.sha256((parser / name).read_bytes()).hexdigest(), expected)
        version = bank.parser.version()
        self.assertRegex(version, r'^[a-f0-9]{64}$')

    def test_force_requires_confirmation(self):
        self.file()
        with self.assertRaises(ValueError): bank.act(self.root, {'action': 'force_file', 'id': self.id, 'path': 'statement.xlsx'})

    def test_request_consumed_once_and_stop_clears_force(self):
        self.file()
        api = Mock(); source = {'id': 'source-a', 'label': 'Central', 'path': str(self.source), 'enabled': True,
                               'request': {'id': 'job-1', 'status': 'queued', 'force': True}}
        api.request.return_value = (200, {'sources': [source]})
        with patch.object(bank, 'check_access'):
            bank.sync_sources(self.root, force=True, api=api)
            bank.scan(self.root, bank.snapshot(self.root)['sources'][0])
            self.assertEqual(bank.snapshot(self.root)['files'][0]['force_read'], 1)
            bank.sync_sources(self.root, force=True, api=api)
            self.assertEqual(bank.snapshot(self.root)['sources'][0]['restart_scan'], 0)
            source['request']['status'] = 'stopped'
            bank.sync_sources(self.root, force=True, api=api)
            row = bank.snapshot(self.root)['files'][0]
            self.assertEqual((row['state'], row['force_read']), ('held', 0))


if __name__ == '__main__':
    unittest.main()
