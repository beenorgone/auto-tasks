import http.client
import importlib.util
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import automation_center as C

SPEC = importlib.util.spec_from_file_location("doc_sync_app_center", Path(__file__).with_name("doc-sync-app.py"))
APP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(APP)


class StatusTests(unittest.TestCase):
    def test_missing_target_needs_attention(self):
        timer = {'Id': 'old.timer', 'ActiveState': 'active', 'Triggers': 'old.service'}
        self.assertEqual(C.classify(timer, {'old.service': {'LoadState': 'not-found'}})[0], 'attention')

    def test_inactive_success_is_waiting_when_timer_is_active(self):
        service = {'Id': 'work.service', 'ActiveState': 'inactive', 'Result': 'success'}
        rows = {'work.timer': {'ActiveState': 'active', 'Triggers': 'work.service'}}
        self.assertEqual(C.classify(service, rows)[0], 'scheduled')
        service['Result'] = 'exit-code'
        self.assertEqual(C.classify(service, rows)[0], 'attention')

    def test_monotonic_next_run(self):
        with patch.object(C.time, 'monotonic', return_value=3600), patch.object(C.time, 'time', return_value=100000):
            result = C.next_run({'ActiveState': 'active', 'NextElapseUSecMonotonic': '1h 1min'})
        self.assertEqual(result, C.time.strftime('%Y-%m-%d %H:%M:%S %z', C.time.localtime(100060)))

    def test_jobs_tagged_with_docsync_and_self_not_controllable(self):
        flows = [{'name': 'Watcher', 'units': ['ivar-watcher.service']}]
        show = ('Id=ivar-watcher.service\nLoadState=loaded\nActiveState=active\n\n'
                'Id=ivar-document-sync-app.service\nLoadState=loaded\nActiveState=active\n')
        with patch.object(C, 'CACHE', None), patch.object(C, 'discover', return_value=['ivar-watcher.service', 'ivar-document-sync-app.service']), \
                patch.object(C, 'command', return_value=show), patch.object(C, 'docsync_flows', return_value=flows):
            data = C.snapshot()
        jobs = {job['Id']: job for job in data['jobs']}
        self.assertEqual(jobs['ivar-watcher.service']['docsync'], ['Watcher'])
        self.assertEqual(jobs['ivar-document-sync-app.service']['actions'], [])
        self.assertNotIn('token', data)

    def test_catalog_failure_keeps_board(self):
        with patch.object(C.docsync_automations, 'snapshot', side_effect=RuntimeError):
            self.assertEqual(C.docsync_flows(), [])


class ActionTests(unittest.TestCase):
    def test_rejects_unknown_self_and_bad_actions_without_dispatch(self):
        with patch.object(C, 'discover', return_value=['safe.service', 'safe.timer', 'ivar-document-sync-app.service']), \
                patch.object(C, 'command') as command:
            for unit, action in (('dbus.service', 'stop'), ('safe.service', 'enable'), ('--help', 'start'),
                                 ('safe.timer', 'restart'), ('ivar-document-sync-app.service', 'stop'), (['x'], 'stop')):
                with self.assertRaises(ValueError):
                    C.perform_action(unit, action)
            command.assert_not_called()

    def test_allowed_action_is_audited_then_dispatched(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(C, 'AUDIT', Path(directory) / 'a.jsonl'), \
                patch.object(C, 'discover', return_value=['safe.service']), patch.object(C, 'command') as command:
            C.perform_action('safe.service', 'stop')
            command.assert_called_once_with(['systemctl', '--user', '--no-block', 'stop', 'safe.service'])
            self.assertEqual(json.loads(C.AUDIT.read_text())['unit'], 'safe.service')


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = APP.ThreadingHTTPServer(('127.0.0.1', 0), APP.AppHandler)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.http.server_port, timeout=5)
        connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers or {})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data

    def test_page_is_a_tab_with_token(self):
        status, page = self.request('GET', '/automation')
        self.assertEqual(status, 200)
        self.assertIn(b'Automation Center', page)
        self.assertIn(json.dumps(APP.APP_STATE.csrf_token).encode(), page)
        self.assertIn(b'aria-current="page">T\xe1\xbb\xb1 \xc4\x91\xe1\xbb\x99ng h\xc3\xb3a', page)
        self.assertEqual(self.request('GET', '/assets/automation.js')[0], 200)

    def test_action_requires_token_and_local_origin(self):
        with patch.object(APP.automation_center, 'perform_action') as perform:
            body = {'unit': 'safe.service', 'action': 'stop'}
            self.assertEqual(self.request('POST', '/api/automation/action', body)[0], 403)
            foreign = {'X-CSRF-Token': APP.APP_STATE.csrf_token, 'Origin': 'https://attacker.invalid'}
            self.assertEqual(self.request('POST', '/api/automation/action', body, foreign)[0], 403)
            perform.assert_not_called()
            ok = {'X-CSRF-Token': APP.APP_STATE.csrf_token}
            self.assertEqual(self.request('POST', '/api/automation/action', body, ok)[0], 202)
            perform.assert_called_once_with('safe.service', 'stop')
            perform.side_effect = ValueError
            self.assertEqual(self.request('POST', '/api/automation/action', body, ok)[0], 400)


if __name__ == '__main__':
    unittest.main()
