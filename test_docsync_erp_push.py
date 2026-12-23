"""ERP push: code parsing, destination folders and the rclone command never leave the ERP folder."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import docsync_erp_push as push


class ParseCodeTests(unittest.TestCase):
    def test_po_forms(self):
        for text in ('PO300475', '300475', ' po 300475 ', '#300475', 'PO-300475'):
            with self.subTest(text=text):
                self.assertEqual(push.parse_code(text), ('po', 300475))

    def test_supplier_forms(self):
        self.assertEqual(push.parse_code('NCC 812'), ('seller', 812))
        self.assertEqual(push.parse_code('seller:812'), ('seller', 812))

    def test_rejects_other_text(self):
        for text in ('', 'Angel Yeast', 'PO', 'MO123', '0', 'PO 12 34'):
            with self.subTest(text=text), self.assertRaises(push.PushError):
                push.parse_code(text)


class DestinationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = self.root / 'Ho so goc'
        self.folder.mkdir()
        self.file = self.root / 'BL.pdf'
        self.file.write_bytes(b'x')
        self.rel = 'Sourcing - Nhap hang/Sources/Nguyen lieu - Bao bi/Angel Yeast/orders/2026.11 PO300475'

    def tearDown(self):
        self.tmp.cleanup()

    def test_file_goes_into_the_record_folder(self):
        self.assertEqual(push.destination(self.rel, self.file), f'{push.REMOTE}{push.ERP_DRIVE_ROOT}/{self.rel}')

    def test_folder_keeps_its_name(self):
        self.assertEqual(push.destination(self.rel, self.folder), f'{push.REMOTE}{push.ERP_DRIVE_ROOT}/{self.rel}/Ho so goc')

    def test_subfolder_is_inside_the_record_folder(self):
        base = f'{push.REMOTE}{push.ERP_DRIVE_ROOT}/{self.rel}'
        self.assertEqual(push.destination(self.rel, self.file, 'customs dossier'), base + '/customs dossier')
        self.assertEqual(push.destination(self.rel, self.folder, ' Contract \\ Ban ky '), base + '/Contract/Ban ky/Ho so goc')
        for sub in ('../x', 'a/../../b', 'a\x01'):
            with self.subTest(sub=sub), self.assertRaises(push.PushError):
                push.destination(self.rel, self.file, sub)

    def test_subfolder_choices_merge_drive_and_standard_folders(self):
        rows = push.subfolder_choices(['customs dossier', 'Contract', 'Contract/Ban ky'], ['Contract', 'Invoice', 'customs dossier'])
        self.assertEqual(rows, [('', '📁 Thư mục của bản ghi'), ('Contract', '📁 Contract'), ('Contract/Ban ky', '📁 Contract/Ban ky'),
                                ('customs dossier', '📁 customs dossier'), ('Invoice', '📁 Invoice (tạo mới)')])

    def test_unsafe_paths_from_the_server_are_refused(self):
        for rel in ('', '../x', 'a//b', '/abs', 'a/./b', ' a', 'a\nb', None):
            with self.subTest(rel=rel), self.assertRaises(push.PushError):
                push.destination(rel, self.file)

    def test_rclone_copies_with_backup_and_skips_junk(self):
        command = push.rclone_command(self.folder, 'remote:dest', '20261217-101010')
        self.assertEqual(command[:4], ['rclone', 'copy', str(self.folder), 'remote:dest'])
        self.assertIn(f'{push.REMOTE}{push.BACKUP_ROOT}/20261217-101010', command)
        self.assertIn('--skip-links', command)
        self.assertNotIn('sync', command)
        self.assertIn('.DS_Store', command)

    def test_selection_refuses_links_and_missing_paths(self):
        link = self.root / 'link'
        link.symlink_to(self.file)
        for path in (link, self.root / 'missing'):
            with self.subTest(path=path), self.assertRaises(push.PushError):
                push.selected_items([str(path)])
        with self.assertRaises(push.PushError):
            push.selected_items([])
        self.assertEqual(push.count_files(push.selected_items([str(self.file), str(self.folder)])), 1)


class DetectTests(unittest.TestCase):
    def test_po_codes_most_frequent_first(self):
        texts = ['GBN thanh toan PO300475.pdf', '2026.12 sample PO300903', 'po 300475 CI.pdf', 'PO-300475']
        self.assertEqual(push.po_codes(texts), [300475, 300903])

    def test_po_codes_ignore_longer_words_and_short_numbers(self):
        self.assertEqual(push.po_codes(['REPO300475', 'PO12', 'TPO5527', 'PO5527x']), [5527])

    def test_codes_from_folder_names_and_inner_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, 'Angel Yeast', 'orders', '2026.11 PO300475', 'customs dossier')
            folder.mkdir(parents=True)
            Path(folder, 'TK 108903993920.pdf').write_bytes(b'x')
            self.assertEqual(push.po_codes(push.name_texts([folder])), [300475])
            loose = Path(tmp, 'Ho so')
            loose.mkdir()
            Path(loose, 'Invoice PO8341.pdf').write_bytes(b'x')
            self.assertEqual(push.po_codes(push.name_texts([loose])), [8341])

    def test_supplier_hints_skip_layout_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, 'Sources', 'Nguyên liệu - Bao bì', 'Angel Yeast', 'orders', '2026.06')
            folder.mkdir(parents=True)
            self.assertEqual(push.supplier_hints([folder])[:1], ['Angel Yeast'])

    def test_fold_removes_accents(self):
        self.assertEqual(push.fold('Kim Sơn Farm – Đồng'), 'kim son farm dong')


class MirrorTests(unittest.TestCase):
    def test_items_in_a_zone_keep_their_drive_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            zone = 'Working/Projects/IVAR/Sourcing - Nhap hang/Sources'
            folder = Path(tmp, zone, 'Angel Yeast/orders/2026.11 PO300475/customs dossier/Draft')
            folder.mkdir(parents=True)
            self.assertEqual(push.mirror_folder(folder, [zone], tmp), zone + '/Angel Yeast/orders/2026.11 PO300475/customs dossier')
            self.assertEqual(push.mirror_folder(Path(tmp, zone, 'Angel Yeast'), [zone], tmp), zone)

    def test_items_outside_zones_need_erp(self):
        with tempfile.TemporaryDirectory() as tmp:
            zone = 'Working/Projects/IVAR/Sourcing - Nhap hang/Sources'
            Path(tmp, 'Working/Projects/IVAR/Other').mkdir(parents=True)
            self.assertIsNone(push.mirror_folder(Path(tmp, 'Working/Projects/IVAR/Other/x.pdf'), [zone], tmp))
            self.assertIsNone(push.mirror_folder(Path(tmp, zone + 'X/a.pdf'), [zone], tmp))
            self.assertIsNone(push.mirror_folder(Path('/elsewhere/a.pdf'), [zone], tmp))
            # the zone folder itself is not inside a zone
            self.assertIsNone(push.mirror_folder(Path(tmp, zone), [zone], tmp))


class LinkTests(unittest.TestCase):
    def run_rclone(self, rows, code=0):
        return mock.patch.object(push.subprocess, 'run',
                                 return_value=subprocess.CompletedProcess([], code, json.dumps(rows), 'lỗi mạng'))

    def test_folder_and_file_links_come_from_the_id_without_sharing(self):
        rows = [{'Name': 'Angel Yeast', 'IsDir': True, 'ID': 'F1'}, {'Name': 'a.pdf', 'IsDir': False, 'ID': 'D2\tS3'}]
        with self.run_rclone(rows) as run:
            self.assertEqual(push.drive_link('Working/Sources/Angel Yeast'), 'https://drive.google.com/drive/folders/F1')
            self.assertEqual(run.call_args[0][0][:3], ['rclone', 'lsjson', push.REMOTE + 'Working/Sources'])
            self.assertEqual(push.drive_link('Working/Sources/a.pdf'), 'https://drive.google.com/file/d/D2/view')

    def test_missing_on_drive_or_rclone_error_is_reported(self):
        for rows, code, message in (([], 0, 'Chưa có trên Drive'), ([], 3, 'Chưa có trên Drive'), ([], 1, 'lỗi mạng')):
            with self.subTest(code=code), self.run_rclone(rows, code), self.assertRaisesRegex(push.PushError, message):
                push.drive_link('Working/x')

    def test_local_copy_maps_to_the_same_drive_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            self.assertEqual(push.local_drive_path(root / 'Working/Other/x.pdf', root), 'Working/Other/x.pdf')
            self.assertIsNone(push.local_drive_path(root, root))
            self.assertIsNone(push.local_drive_path(Path('/elsewhere/x'), root))

    def share(self, **options):
        with mock.patch.object(push, 'drive_link', return_value='L'), mock.patch.object(push, 'copy_text', return_value=True), \
                mock.patch.object(push, 'gui', return_value=False), mock.patch('builtins.print'), \
                mock.patch.object(push, 'confirm', return_value=options.pop('answer', False)), \
                mock.patch.object(push, 'make_public') as public:
            push.share_links(['A/b'], **options)
        return public.call_count

    def test_sharing_opens_only_when_asked_and_confirmed(self):
        self.assertEqual(self.share(), 0)
        self.assertEqual(self.share(public=True, answer=False), 0)
        self.assertEqual(self.share(public=True, answer=True), 1)


if __name__ == '__main__':
    unittest.main()
