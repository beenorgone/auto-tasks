import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import docsync_sources as sources


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'WIP'
        self.root.mkdir()
        self.downloads = Path(self.temp.name) / 'Downloads'
        self.downloads.mkdir()
        self.env = patch.dict(os.environ, {'DOCSYNC_DOWNLOADS_SCAN': str(self.downloads)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.clock = patch.object(sources, 'today', return_value=sources.date(2026, 12, 3))
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.browser = 'a' * 32
        self.act(action='profile', browser_id=self.browser, label='Chrome Test')

    def act(self, **p):
        return sources.act(self.root, p)

    def save(self, kind='ghtk_pickup', **extra):
        values = dict(action='save', kind=kind, account='IVAR', shop='S12734516',
                      url=sources.DEFAULT_URLS[kind], first_day='2026-11-30', browser_id=self.browser, handoff='current')
        values.update(extra)
        return self.act(**values)['id']

    def start(self, sid):
        return self.act(action='start', source_id=sid, browser_id=self.browser)['job']

    def plan(self, job, items):
        return self.act(action='plan', run_id=job['id'], browser_id=self.browser, items=items)['items']

    def record(self, day='2026-11-30', key='P:1577098138597433344'):
        stamp = sources.day(day)
        return {'key': key, 'day': day, 'name': f'GHTK_bao_cao_van_hanh_va_dong_tien_{stamp:%d_%m}_S12734516.xlsx'}

    def file(self, job, record, data=None):
        folder = self.downloads / '.docsync-browser' / job['id']
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / record['name']
        if data is None:
            stream = io.BytesIO()
            with ZipFile(stream, 'w') as z:
                z.writestr('xl/workbook.xml', '<workbook><sheets><sheet name="BC Dòng tiền"/></sheets></workbook>')
                z.writestr('date.txt', record['day'])
            data = stream.getvalue()
        path.write_bytes(data)
        return path

    def receipt(self, job, record, path):
        return self.act(action='receipt', run_id=job['id'], browser_id=self.browser, key=record['key'], path=str(path))

    def test_account_isolation_and_shared_ghtk_account(self):
        self.save()
        self.save('ghtk_carrier')
        with self.assertRaises(sources.Conflict):
            self.save('ghtk_carrier', account='Different', shop='S999')
        second = 'b' * 32
        self.act(action='profile', browser_id=second, label='Other Chrome')
        self.save('ghtk_carrier', account='Different', shop='S999', browser_id=second)
        self.assertEqual(3, len(sources.snapshot(self.root)['sources']))

    def test_wrong_profile_and_concurrent_start_rejected(self):
        sid = self.save()
        with self.assertRaises(sources.Conflict):
            self.act(action='start', source_id=sid, browser_id='b' * 32)
        job = self.start(sid)
        with self.assertRaises(sources.Conflict):
            self.start(sid)
        with self.assertRaises(sources.Conflict):
            self.act(action='plan', run_id=job['id'], browser_id='b' * 32, items=[])

    def test_verified_file_handoff_replay_and_incremental_plan(self):
        sid = self.save()
        job = self.start(sid)
        record = self.record()
        self.assertEqual([record], self.plan(job, [record]))
        path = self.file(job, record)
        self.assertEqual('saved', self.receipt(job, record, path)['state'])
        self.assertTrue((self.root / record['name']).is_file())
        path.unlink()
        self.assertEqual('saved', self.receipt(job, record, path)['state'])
        self.act(action='done', run_id=job['id'], browser_id=self.browser)
        self.assertEqual([], self.plan(self.start(sid), [record]))

    def test_partial_run_retries_missing_older_file_despite_new_cursor(self):
        sid = self.save()
        job = self.start(sid)
        older = self.record()
        newer = self.record('2026-12-01', 'P:1577460828931014656')
        self.plan(job, [newer, older])
        self.receipt(job, newer, self.file(job, newer))
        with self.assertRaises(sources.Conflict):
            self.act(action='done', run_id=job['id'], browser_id=self.browser)
        self.act(action='failed', run_id=job['id'], browser_id=self.browser)
        self.assertEqual([older], self.plan(self.start(sid), [newer, older]))

    def test_payment_sessions_on_same_day_are_not_collapsed(self):
        sid = self.save('ghtk_carrier')
        records = [{'key': f'BC{n}.S12734516.021226', 'day': '2026-12-02', 'name': ''} for n in [2200353909, 2200353910]]
        self.assertEqual(2, len(self.plan(self.start(sid), records)))

    def test_hold_source_never_enters_existing_automatic_workflows(self):
        sid = self.save(handoff='hold')
        job = self.start(sid)
        r = self.record()
        self.plan(job, [r])
        self.receipt(job, r, self.file(job, r))
        self.assertFalse((self.root / r['name']).exists())
        self.assertTrue((self.root / '.docsync/source-inbox' / sid / r['name']).is_file())

    def test_invalid_file_never_advances_or_publishes(self):
        sid = self.save()
        job = self.start(sid)
        r = self.record()
        self.plan(job, [r])
        path = self.file(job, r, b'<html>login</html>')
        with self.assertRaises(Exception):
            self.receipt(job, r, path)
        self.assertIsNone(sources.snapshot(self.root)['sources'][0]['cursor'])
        self.assertFalse((self.root / r['name']).exists())

    def test_paths_symlinks_wrong_shop_and_unplanned_files_rejected(self):
        sid = self.save()
        job = self.start(sid)
        r = self.record()
        self.plan(job, [r])
        path = self.file(job, r)
        outside = self.root / r['name']
        outside.write_bytes(path.read_bytes())
        with self.assertRaises(ValueError):
            self.receipt(job, r, outside)
        path.unlink()
        path.symlink_to(outside)
        with self.assertRaises((ValueError, OSError)):
            self.receipt(job, r, path)
        with self.assertRaises(ValueError):
            self.receipt(job, self.record(key='P:9999999999999'), path)

    def test_expired_run_and_cancellation_keep_cursor(self):
        sid = self.save()
        job = self.start(sid)
        with sources.database(self.root) as db:
            db.execute('UPDATE source_runs SET updated=0')
        self.assertEqual('interrupted', sources.snapshot(self.root)['runs'][0]['state'])
        self.assertIsNone(sources.snapshot(self.root)['sources'][0]['cursor'])
        next_job = self.start(sid)
        self.act(action='cancel', run_id=next_job['id'], browser_id=self.browser)
        with self.assertRaises(sources.Conflict):
            self.plan(next_job, [])

    def test_source_identity_immutable_and_host_allowlist(self):
        sid = self.save()
        with self.assertRaises(sources.Conflict):
            self.save(id=sid, shop='S999')
        for url in ['http://khachhang.giaohangtietkiem.vn/web/', 'https://khachhang.giaohangtietkiem.vn.evil.test/web/',
                    sources.DEFAULT_URLS['ghtk_pickup'] + '?token=secret', 'https://user:pass@khachhang.giaohangtietkiem.vn/web/']:
            with self.assertRaises(ValueError):
                self.save(url=url)

    def test_shopee_month_refresh_hash_dedup_and_idempotent_receipt(self):
        sid = self.save('shopee_orders', shop='theanorganics')
        r = {'key': 'M:2026-12', 'day': '2026-12-03', 'name': 'Order.all.20261201_20261203.xlsx'}
        data = b'Ma don hang,Trang thai don hang,Ma van don,Ngay dat hang\nA,Done,SPX,2026-12-01'
        # Use a real supported CSV snapshot for content validation; period rules still require the XLSX browser export.
        with patch.object(sources, 'validate_order_export'):
            for expected in ['saved', 'duplicate']:
                job = self.start(sid)
                self.assertEqual([r], self.plan(job, [r]))
                path = self.file(job, r, data)
                self.assertEqual(expected, self.receipt(job, r, path)['state'])
                self.assertEqual('saved', self.receipt(job, r, path)['state'])
                self.act(action='done', run_id=job['id'], browser_id=self.browser)
        self.assertEqual(2, len(sources.snapshot(self.root)['files']))
        self.assertEqual(1, len(list(self.root.glob('Order.all.*'))))
        wrong = {**r, 'name': 'Order.all.20261101_20261203.xlsx'}
        with self.assertRaises(ValueError):
            self.plan(self.start(sid), [wrong])


if __name__ == '__main__':
    unittest.main()
