import unittest
from unittest.mock import patch

import docsync_automations as A


def row(unit, active='active', load='loaded', result='success'):
    return {'Id': unit, 'LoadState': load, 'ActiveState': active, 'Result': result}


class FlowStateTests(unittest.TestCase):
    flow = {'units': ('job.timer', 'job.service')}

    def test_idle_service_with_active_timer_is_running(self):
        rows = {'job.timer': row('job.timer'), 'job.service': row('job.service', 'inactive')}
        self.assertEqual(A.flow_state(self.flow, rows), 'running')

    def test_failed_or_missing_unit_needs_attention(self):
        rows = {'job.timer': row('job.timer'), 'job.service': row('job.service', 'failed', result='exit-code')}
        self.assertEqual(A.flow_state(self.flow, rows), 'attention')
        self.assertEqual(A.flow_state(self.flow, {'job.timer': row('job.timer')}), 'attention')

    def test_stopped_timer_is_stopped(self):
        rows = {'job.timer': row('job.timer', 'inactive'), 'job.service': row('job.service', 'inactive')}
        self.assertEqual(A.flow_state(self.flow, rows), 'stopped')

    def test_optional_only_flow_is_paused_not_attention(self):
        flow = {'units': ('sync.service',), 'optional': ('sync.service',)}
        self.assertEqual(A.flow_state(flow, {'sync.service': row('sync.service', 'inactive')}), 'paused')

    def test_flow_without_units_is_external(self):
        self.assertEqual(A.flow_state({'units': ()}, {}), 'external')


class CatalogTests(unittest.TestCase):
    def test_catalog_is_well_formed(self):
        ids = [f['id'] for f in A.FLOWS]
        self.assertEqual(len(ids), len(set(ids)))
        for flow in A.FLOWS:
            self.assertIn(flow['role'], A.ROLES)
            self.assertTrue(flow['units'] or flow.get('external'))
            self.assertTrue(set(flow.get('optional', ())) <= set(flow['units']))

    def test_snapshot_survives_systemctl_failure(self):
        with patch.object(A.subprocess, 'run', side_effect=OSError):
            flows = A.snapshot()['flows']
        self.assertTrue(all(f['state'] in ('attention', 'external', 'paused') for f in flows))


if __name__ == '__main__':
    unittest.main()
