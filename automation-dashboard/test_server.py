import json
import threading
import tempfile
from pathlib import Path
import unittest
from http.client import HTTPConnection
from unittest.mock import patch
import server


class StatusTests(unittest.TestCase):
    def test_missing_target_needs_attention(self):
        timer = {'Id': 'old.timer', 'ActiveState': 'active', 'Triggers': 'old.service'}
        self.assertEqual(server.classify(timer, {'old.service': {'LoadState': 'not-found'}})[0], 'attention')

    def test_inactive_success_is_waiting_when_timer_is_active(self):
        service = {'Id': 'work.service', 'ActiveState': 'inactive', 'Result': 'success'}
        rows = {'work.timer': {'ActiveState': 'active', 'Triggers': 'work.service'}}
        self.assertEqual(server.classify(service, rows)[0], 'scheduled')
        service['Result'] = 'exit-code'
        self.assertEqual(server.classify(service, rows)[0], 'attention')

    def test_monotonic_next_run(self):
        with patch.object(server.time, 'monotonic', return_value=3600), patch.object(server.time, 'time', return_value=100000):
            result = server.next_run({'ActiveState': 'active', 'NextElapseUSecMonotonic': '1h 1min'})
            self.assertEqual(result, server.time.strftime('%Y-%m-%d %H:%M:%S %z', server.time.localtime(100060)))


class SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.http.server_address[1]
        cls.thread = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def request(self, method, path, data=None, headers=None):
        conn = HTTPConnection('127.0.0.1', self.port)
        conn.request(method, path, body=json.dumps(data) if data is not None else None,
                     headers=headers or {})
        response = conn.getresponse()
        status = response.status
        response.read()
        conn.close()
        return status

    def test_dns_rebinding_host_rejected(self):
        self.assertEqual(self.request('GET', '/api/status', headers={'Host': 'attacker.invalid'}), 403)

    def test_foreign_origin_rejected(self):
        self.assertEqual(self.request('POST', '/api/action', {}, {'Host': f'127.0.0.1:{server.PORT}', 'Origin': 'https://attacker.invalid'}), 403)

    def test_missing_csrf_rejected(self):
        self.assertEqual(self.request('POST', '/api/action', {}, {'Host': f'127.0.0.1:{server.PORT}', 'Origin': f'http://127.0.0.1:{server.PORT}'}), 403)

    def test_arbitrary_unit_and_command_rejected(self):
        headers = {'Host': f'127.0.0.1:{server.PORT}', 'Origin': f'http://127.0.0.1:{server.PORT}', 'X-CSRF-Token': server.TOKEN}
        with patch.object(server, 'discover', return_value=['safe.service']), patch.object(server, 'command') as command:
            for data in ({'unit': 'dbus.service', 'action': 'stop'}, {'unit': 'safe.service', 'action': 'enable'}, {'unit': '--help', 'action': 'start'}, []):
                self.assertEqual(self.request('POST', '/api/action', data, headers), 400)
            command.assert_not_called()

    def test_allowed_action_is_audited_and_dispatched_without_shell(self):
        headers = {'Host': f'127.0.0.1:{server.PORT}', 'Origin': f'http://127.0.0.1:{server.PORT}', 'X-CSRF-Token': server.TOKEN}
        with tempfile.TemporaryDirectory() as directory, patch.object(server, 'AUDIT', Path(directory) / 'actions.jsonl'), patch.object(server, 'discover', return_value=['safe.service']), patch.object(server, 'command') as command:
            self.assertEqual(self.request('POST', '/api/action', {'unit': 'safe.service', 'action': 'stop'}, headers), 202)
            command.assert_called_once_with(['systemctl', '--user', '--no-block', 'stop', 'safe.service'])
            record = json.loads(server.AUDIT.read_text())
            self.assertEqual(record['unit'], 'safe.service')
            self.assertEqual(record['action'], 'stop')


if __name__ == '__main__':
    unittest.main()
