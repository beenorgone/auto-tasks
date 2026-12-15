"""ERP Drive zones: parsing, the one-time migrate plan, and the zones gate the organizer reads."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from docsync_erp_zones import NOT_MIGRATED, load_zones, plan_zone

HERE = Path(__file__).resolve().parent


class LoadZonesTests(unittest.TestCase):
    def test_comments_slashes_and_duplicates(self):
        text = '# note\n\nWorking/A/Sources/\nWorking/A/Sources\nWorking/B - x/NCC\n'
        self.assertEqual(load_zones(text), ['Working/A/Sources', 'Working/B - x/NCC'])

    def test_rejects_unsafe_paths_and_globs(self):
        for line in ('/abs/path', 'Working/../etc', 'Working//A', 'Working/*', 'Working/[x]', 'Working/{a}'):
            with self.subTest(line=line), self.assertRaises(ValueError):
                load_zones(line)

    def test_rejects_nested_zones(self):
        with self.assertRaises(ValueError):
            load_zones('Working/A\nWorking/A/B\n')
        self.assertEqual(load_zones('Working/A\nWorking/AB\n'), ['Working/A', 'Working/AB'])


class PlanZoneTests(unittest.TestCase):
    def test_classifies_each_case(self):
        remote = {
            'same.pdf': 'h1',
            'old place/moved.pdf': 'h2',      # moved on the machine, copy left on Drive
            'from colleague.pdf': 'h9',       # only on Drive
            'edited.xlsx': 'h3',
            'native gdoc': '',                # no checksum: never treated as a duplicate
        }
        local = {'same.pdf': 'h1', 'new place/moved.pdf': 'h2', 'edited.xlsx': 'h4', 'fresh.zip': 'h5'}
        plan = plan_zone(remote, local)
        self.assertEqual(plan['stale'], ['old place/moved.pdf'])
        self.assertEqual(plan['drive_only'], ['from colleague.pdf', 'native gdoc'])
        self.assertEqual(plan['local_only'], ['fresh.zip', 'new place/moved.pdf'])
        self.assertEqual(plan['differ'], ['edited.xlsx'])


class ZonesCommandTests(unittest.TestCase):
    def run_zones(self, text, marker):
        with tempfile.TemporaryDirectory() as temporary:
            zones = Path(temporary) / 'zones.txt'
            zones.write_text(text, encoding='utf-8')
            if marker is not None:
                (Path(temporary) / 'erp-zones-migrated.json').write_text(json.dumps(marker), encoding='utf-8')
            env = {**os.environ, 'DOCSYNC_ERP_ZONES': str(zones), 'STATE_DIR': temporary}
            return subprocess.run(['python3', str(HERE / 'docsync_erp_zones.py'), 'zones'],
                                  capture_output=True, text=True, env=env)

    def test_only_migrated_zones_switch(self):
        result = self.run_zones('Working/A\nWorking/B\n', {'Working/B': '2026-12-15'})
        self.assertEqual(result.returncode, NOT_MIGRATED)
        self.assertEqual(result.stdout, 'Working/B\n')

    def test_nothing_migrated_keeps_old_behaviour(self):
        result = self.run_zones('Working/A\n', None)
        self.assertEqual((result.returncode, result.stdout), (NOT_MIGRATED, ''))

    def test_all_migrated(self):
        result = self.run_zones('Working/A\n', {'Working/A': 'x'})
        self.assertEqual((result.returncode, result.stdout), (0, 'Working/A\n'))

    def test_invalid_file_fails(self):
        self.assertEqual(self.run_zones('Working/*\n', None).returncode, 2)


if __name__ == '__main__':
    unittest.main()
