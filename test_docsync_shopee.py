"""Shopee order exports go to Theanmarket once, only from the Shopee folder, only with the right header and account."""

import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import docsync_workflows as workflows

HEADER = ['Mã đơn hàng', 'Ngày đặt hàng', 'Trạng Thái Đơn Hàng', 'Mã vận đơn', 'Tên sản phẩm']


MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def order_xlsx(header=HEADER):
    # Shape of real Seller Centre exports: the only worksheet is sheet2.xml (lỗi giữ chặt: đọc cứng sheet1.xml → từ chối file thật).
    cells = ''.join(f'<c t="inlineStr"><is><t>{value}</t></is></c>' for value in header)
    file = io.BytesIO()
    with ZipFile(file, 'w') as archive:
        archive.writestr('xl/workbook.xml', f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>'
                                            '<sheet name="orders" sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                                      '<Relationship Id="rId1" Target="worksheets/sheet2.xml"/></Relationships>')
        archive.writestr('xl/worksheets/sheet2.xml', f'<worksheet xmlns="{MAIN}"><sheetData><row>{cells}</row></sheetData></worksheet>')
    return file.getvalue()


class ShopeeWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        self.root = folder / 'WIP'
        self.shopee = self.root / workflows.SHOPEE_FOLDERS[0]
        self.shopee.mkdir(parents=True)
        config = patch.dict(os.environ, {'XDG_CONFIG_HOME': str(folder / 'private')})
        config.start()
        self.addCleanup(config.stop)
        self.allowed = True
        self.reply = (201, {'status': 'reconciled', 'run_id': 41, 'doc_count': 30, 'issues': 2, 'manual': 1})
        self.uploaded = []
        self.origins = []
        self.client = Mock()
        self.client.request.side_effect = self.request

        def client_for(origin, user, password):
            self.origins.append(origin)
            return self.client
        transport = patch.object(workflows.intake, 'IntakeClient', side_effect=client_for)
        transport.start()
        self.addCleanup(transport.stop)
        settle = patch.object(workflows, 'SETTLE_NS', 0)
        settle.start()
        self.addCleanup(settle.stop)

    def request(self, route, *, upload=None, **kwargs):
        self.assertEqual(route, workflows.intake.THEAN)
        if upload is None:
            return 200, {'flow': 'thean_spx_reconcile', 'allowed': self.allowed, 'max_file_bytes': 8388608}
        filename, stream, size, fields = upload
        data = stream.read()
        self.assertEqual(len(data), size)
        self.assertRegex(fields['sha256'], r'^[a-f0-9]{64}$')
        self.uploaded.append((filename, data))
        return self.reply

    def enable(self):
        workflows.save_credential(self.root, 'kho', 'fixture-password', thean=True)
        workflows.set_enabled(self.root, workflows.SHOPEE, True)

    def export(self, name='Order.all.20261125_20261202.xlsx', data=None, folder=None):
        file = (folder or self.shopee) / name
        file.write_bytes(order_xlsx() if data is None else data)
        return file

    def test_off_by_default_and_needs_theanmarket_account(self):
        self.export()
        workflows.process_one(self.root)
        self.client.request.assert_not_called()
        with self.assertRaisesRegex(ValueError, 'Theanmarket'):
            workflows.set_enabled(self.root, workflows.SHOPEE, True)
        # An IVAR account alone does not unlock the Shopee flow.
        self.assertFalse(workflows.overview(self.root)['configured_thean'])

    def test_unapproved_account_is_refused_at_save(self):
        self.allowed = False
        with self.assertRaisesRegex(workflows.intake.IntakeError, 'chưa được duyệt'):
            workflows.save_credential(self.root, 'kho', 'fixture-password', thean=True)
        self.assertFalse(workflows.credential_configured(thean=True))

    def test_fresh_export_sent_once_to_theanmarket(self):
        self.enable()
        file = self.export()
        for _ in range(3):
            workflows.process_one(self.root)
        self.assertEqual(self.uploaded, [(file.name, file.read_bytes())])
        self.assertTrue(all(origin == workflows.intake.thean_origin() for origin in self.origins))
        row = workflows.overview(self.root)['activity'][0]
        self.assertEqual(row['state'], 'done')
        self.assertIn('#41', row['outcome'])
        self.assertIn('2 vấn đề', row['outcome'])

    def test_wrong_header_goes_to_review_without_upload(self):
        self.enable()
        self.export(data=order_xlsx(['Mã đơn hàng', 'Tên sản phẩm']))
        workflows.process_one(self.root)
        self.assertEqual(self.uploaded, [])
        self.assertEqual(workflows.overview(self.root)['activity'][0]['state'], 'review')

    def test_exports_outside_shopee_folder_are_ignored(self):
        self.enable()
        ghtk = self.root / workflows.GHTK_WORKFLOW_FOLDER
        ghtk.mkdir(parents=True)
        self.export(folder=ghtk)
        self.export(name='Order.completed.20261125_20261202.xlsx')
        workflows.process_one(self.root)
        self.assertEqual(self.uploaded, [])

    def test_duplicate_is_done_not_retried(self):
        self.enable()
        self.reply = (200, {'status': 'duplicate', 'run_id': 9})
        self.export()
        workflows.process_one(self.root)
        workflows.process_one(self.root)
        self.assertEqual(len(self.uploaded), 1)
        self.assertIn('lượt #9', workflows.overview(self.root)['activity'][0]['outcome'])

    def test_revoked_flow_pauses_the_workflow(self):
        self.enable()
        self.export()

        def forbidden(route, *, upload=None, **kwargs):
            if upload is not None:
                raise workflows.intake.IntakeError('HTTP 403 (intake_flow_disabled)', status=403)
            return self.request(route, **kwargs)
        self.client.request.side_effect = forbidden
        workflows.process_one(self.root)
        self.assertEqual(workflows.overview(self.root)['activity'][0]['state'], 'review')
        self.assertFalse(workflows.settings(self.root)[workflows.SHOPEE][0])


if __name__ == '__main__':
    unittest.main()
