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

    def plan(self, job, items, month=None):
        extra = {'month': month or job['months'][0]} if job.get('backfill_id') else {}
        return self.act(action='plan', run_id=job['id'], browser_id=self.browser, items=items, **extra)['items']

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

    def backfill(self):
        sid = self.save('ghtk_carrier', first_day='2026-12-01')
        task = self.act(action='backfill_create', source_id=sid)['backfill']
        self.assertEqual(task, self.act(action='backfill_create', source_id=sid)['backfill'])
        self.assertEqual([], sources.snapshot(self.root)['runs'])
        job = self.act(action='start', source_id=sid, browser_id=self.browser, backfill_id=task['id'])['job']
        return sid, task, job

    def test_backfill_requires_eim_coverage_and_does_not_truncate_or_change_source_dates(self):
        sid, task, job = self.backfill()
        self.assertEqual('2025-12-01', job['first_day'])
        self.assertEqual('2026-12-03', job['today'])
        records = [{'key': f'BC{1000+i}.S12734516.301125', 'day': '2025-11-30', 'name': ''} for i in range(32)]
        with self.assertRaises(sources.Conflict):
            self.plan(job, [])
        self.act(action='eim_inventory', run_id=job['id'], browser_id=self.browser, names=[], complete=True)
        with self.assertRaises(ValueError):
            self.plan(job, records)
        records = [{'key': f'BC{1000+i}.S12734516.011225', 'day': '2025-12-01', 'name': ''} for i in range(32)]
        self.assertEqual(32, len(self.plan(job, records)))
        self.assertEqual('2026-12-01', sources.snapshot(self.root)['sources'][0]['first_day'])
        with self.assertRaises(sources.Conflict):
            self.act(action='done', run_id=job['id'], browser_id=self.browser)

    def test_backfill_skip_needs_exact_eim_name_and_completed_task_cannot_restart(self):
        sid, task, job = self.backfill()
        name = 'bien_ban_doi_soat_S12734516_TA_1793555058_897.xlsx'
        record = {'key': 'BC1000.S12734516.011225', 'day': '2025-12-01', 'name': ''}
        self.act(action='eim_inventory', run_id=job['id'], browser_id=self.browser, names=[name], complete=True)
        self.plan(job, [record])
        for key, candidate in [('BC9999.S12734516.011225', name), (record['key'], name.replace('_897.', '_898.'))]:
            with self.assertRaises(sources.Conflict):
                self.act(action='eim_skip', run_id=job['id'], browser_id=self.browser, key=key, name=candidate)
        self.act(action='eim_skip', run_id=job['id'], browser_id=self.browser, key=record['key'], name=name)
        self.assertFalse((self.root / name).exists())
        with self.assertRaises(sources.Conflict):
            self.act(action='done', run_id=job['id'], browser_id=self.browser)
        self.act(action='month_done', run_id=job['id'], browser_id=self.browser, month=job['months'][0])
        for month in job['months'][1:]:
            self.plan(job, [], month)
            self.act(action='month_done', run_id=job['id'], browser_id=self.browser, month=month)
        self.act(action='done', run_id=job['id'], browser_id=self.browser)
        self.assertEqual(1, sources.snapshot(self.root)['backfills'][0]['completed'])
        with self.assertRaises(sources.Conflict):
            self.act(action='start', source_id=sid, browser_id=self.browser, backfill_id=task['id'])

    def test_backfill_resume_rechecks_eim_and_preserves_missing_items(self):
        sid, task, job = self.backfill()
        name = 'bien_ban_doi_soat_S12734516_TA_1793555058_897.xlsx'
        records = [{'key': f'BC{i}.S12734516.011225', 'day': '2025-12-01', 'name': ''} for i in (1000, 1001)]
        self.act(action='eim_inventory', run_id=job['id'], browser_id=self.browser, names=[name], complete=True)
        self.plan(job, records)
        self.act(action='eim_skip', run_id=job['id'], browser_id=self.browser, key=records[0]['key'], name=name)
        self.act(action='cancel', run_id=job['id'], browser_id=self.browser)
        resumed = self.act(action='start', source_id=sid, browser_id=self.browser, backfill_id=task['id'])['job']
        self.act(action='eim_inventory', run_id=resumed['id'], browser_id=self.browser, names=[name], complete=True)
        self.assertEqual([records[1]], self.plan(resumed, records))

    def test_months_cannot_be_skipped_or_mixed_and_empty_months_are_resumable(self):
        sid, task, job = self.backfill()
        self.act(action='eim_inventory', run_id=job['id'], browser_id=self.browser, names=[], complete=True)
        self.assertEqual(['2025-12', '2026-01'], job['months'][:2])
        with self.assertRaises(sources.Conflict):
            self.plan(job, [], '2026-01')
        with self.assertRaises(ValueError):
            self.plan(job, [{'key': 'BC1000.S12734516.010126', 'day': '2026-01-01', 'name': ''}])
        self.plan(job, [])
        with self.assertRaises(sources.Conflict):
            self.act(action='month_done', run_id=job['id'], browser_id=self.browser, month='2026-01')
        self.act(action='month_done', run_id=job['id'], browser_id=self.browser, month='2025-12')
        self.act(action='cancel', run_id=job['id'], browser_id=self.browser)
        resumed = self.act(action='start', source_id=sid, browser_id=self.browser, backfill_id=task['id'])['job']
        self.assertEqual('2026-01', resumed['months'][0])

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
