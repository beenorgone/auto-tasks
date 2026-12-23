"""ERP zones on this machine: grouping local-only files, arrange paths, and actions that never leave the zone."""

from pathlib import Path
import tempfile
import unittest
from unittest import mock

import docsync_erp_local as local
import docsync_erp_push as push

PO = 'Nguyen lieu - Bao bi/Angel Yeast/orders/2026.11 PO300475'


class PlanTests(unittest.TestCase):
    def test_new_folder_is_one_item_and_new_file_in_known_folder_is_its_own(self):
        local_files = {
            f'{PO}/customs dossier/Draft/a.pdf': (10, 1), f'{PO}/customs dossier/Draft/b.pdf': (20, 3),
            f'{PO}/customs dossier/AJ.zip': (5, 2), f'{PO}/Contract/hd.pdf': (7, 1),
        }
        remote_files = {f'{PO}/Contract/hd.pdf': 7}
        remote_dirs = {'Nguyen lieu - Bao bi', 'Nguyen lieu - Bao bi/Angel Yeast', 'Nguyen lieu - Bao bi/Angel Yeast/orders',
                       PO, f'{PO}/customs dossier', f'{PO}/Contract'}
        items = local.plan(local_files, remote_files, remote_dirs)
        self.assertEqual(set(items), {f'{PO}/customs dossier/Draft', f'{PO}/customs dossier/AJ.zip'})
        draft = items[f'{PO}/customs dossier/Draft']
        self.assertEqual((draft['kind'], draft['status'], len(draft['files']), draft['bytes'], draft['mtime']), ('dir', 'new', 2, 30, 3))
        self.assertEqual(items[f'{PO}/customs dossier/AJ.zip']['kind'], 'file')

    def test_changed_size_is_reported_and_google_docs_are_ignored(self):
        items = local.plan({'a/x.pdf': (9, 1), 'a/y.xlsx': (4, 1)}, {'a/x.pdf': 8, 'a/y.xlsx': -1}, {'a'})
        self.assertEqual(list(items), ['a/x.pdf'])
        self.assertEqual(items['a/x.pdf']['status'], 'changed')

    def test_whole_new_supplier_folder_groups_at_the_top(self):
        items = local.plan({'San pham/New Co/orders/x.pdf': (1, 1)}, {}, {'San pham'})
        self.assertEqual(list(items), ['San pham/New Co'])


class CopiesTests(unittest.TestCase):
    def test_listing_retains_all_drive_paths_and_ids_for_same_content(self):
        listing = '[{"Path":"Folder","IsDir":true},{"Path":"Folder/a.pdf","Size":4,"ID":"abc","Hashes":{"MD5":"AA"}},{"Path":"Other/a.pdf","Size":4,"ID":"def","Hashes":{"md5":"aa"}}]'
        with mock.patch.object(local.subprocess, 'run', return_value=mock.Mock(returncode=0, stdout=listing)):
            files, dirs, hashes = local.remote_listing('Zone')
        self.assertEqual(files['Folder/a.pdf'], 4)
        self.assertIn('Folder', dirs)
        self.assertEqual(len(hashes['aa']), 2)
        self.assertEqual(hashes['aa'][0], {'path': 'Zone/Folder/a.pdf', 'url': 'https://drive.google.com/file/d/abc/view'})

    def test_items_already_on_drive_elsewhere_are_marked(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'Coco Green/orders').mkdir(parents=True)
            Path(tmp, 'Coco Green/orders/a.pdf').write_bytes(b'same')
            Path(tmp, 'New/x.pdf').parent.mkdir()
            Path(tmp, 'New/x.pdf').write_bytes(b'only here')
            items = local.plan(local.local_files(tmp), {}, set())
            items['Changed'] = {'status': 'changed', 'files': ['Coco Green/orders/a.pdf']}
            local.mark_copies(items, tmp, {local.md5(Path(tmp, 'Coco Green/orders/a.pdf')): [{'path': 'Zone/New name/a.pdf', 'url': 'https://drive.google.com/file/d/abc/view'}]})
            self.assertEqual(items['Coco Green']['status'], 'elsewhere')
            self.assertEqual(items['Coco Green']['drive_matches'][0]['copies'][0]['path'], 'Zone/New name/a.pdf')
            self.assertEqual(items['New']['status'], 'new')
            self.assertEqual(items['Changed']['status'], 'changed')


class ArrangeTests(unittest.TestCase):
    def test_record_folder(self):
        self.assertEqual(local.record_folder(f'{PO}/customs dossier/Draft'), PO)
        self.assertEqual(local.record_folder('San pham/BBF/orders/2023-10/custom dossier/x.pdf'), 'San pham/BBF/orders/2023-10')
        self.assertEqual(local.record_folder('San pham/BBF/docs/x.pdf'), 'San pham/BBF')

    def test_arranged_path_stays_in_the_record_folder(self):
        item = {'path': f'{PO}/customs dossier/Draft'}
        self.assertEqual(local.arranged_path(item, 'Invoice', ''), f'{PO}/Invoice/Draft')
        self.assertEqual(local.arranged_path(item, '', 'Ho so goc'), f'{PO}/Ho so goc')
        self.assertEqual(local.arranged_path(item, 'customs dossier/2026.12', 'Ban nhap'), f'{PO}/customs dossier/2026.12/Ban nhap')
        for folder, name in (('../..', ''), ('a/../../b', ''), ('Invoice', '../x'), ('Invoice', 'a/b'), ('customs dossier', '')):
            with self.subTest(folder=folder, name=name), self.assertRaises(ValueError):
                local.arranged_path(item, folder, name)

    def test_folder_choices(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'Z', PO, 'contract').mkdir(parents=True)
            Path(tmp, 'Z', PO, 'customs dossier', 'Draft').mkdir(parents=True)
            anchor, folders = local.folders_for(tmp, 'Z', f'{PO}/customs dossier/Draft')
            self.assertEqual(anchor, PO)
            self.assertIn('contract', folders)
            self.assertNotIn('Contract', folders)
            self.assertNotIn('customs dossier/Draft', folders)
            self.assertIn('Invoice', folders)
            _, folders = local.folders_for(tmp, 'Z', 'Nguyen lieu - Bao bi/Coco Green')
            self.assertNotIn('Invoice', folders)

    def test_drive_destination_mirrors_the_local_path(self):
        zone = 'Working/Projects/IVAR/Sourcing - Nhap hang/Sources'
        self.assertEqual(local.drive_dest(zone, f'{PO}/customs dossier/Draft', 'dir'), f'{push.REMOTE}{zone}/{PO}/customs dossier/Draft')
        self.assertEqual(local.drive_dest(zone, f'{PO}/AJ.zip', 'file'), f'{push.REMOTE}{zone}/{PO}')


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name, 'gdrive')
        self.zone = 'Working/Projects/IVAR/Sources'
        self.folder = self.base / self.zone / PO / 'customs dossier' / 'Draft'
        self.folder.mkdir(parents=True)
        (self.folder / 'a.pdf').write_bytes(b'x')
        self.item = {'zone': self.zone, 'path': f'{PO}/customs dossier/Draft', 'kind': 'dir', 'status': 'new',
                     'files': [], 'bytes': 1, 'mtime': 1}
        local._LAST['items'] = {local.item_id(self.zone, self.item['path']): self.item}

    def tearDown(self):
        self.tmp.cleanup()
        local._LAST['items'] = {}

    def test_trash_moves_into_the_docsync_trash(self):
        with mock.patch.object(local, 'TRASH_ROOT', Path(self.tmp.name, 'trash')):
            local.do_trash([self.item], self.base)
        self.assertFalse(self.folder.exists())
        self.assertEqual(len(list(Path(self.tmp.name, 'trash').rglob('a.pdf'))), 1)
        self.assertEqual(local._LAST['items'], {})

    def test_arrange_moves_then_pushes_the_new_place(self):
        calls = []
        with mock.patch.object(local.subprocess, 'run', side_effect=lambda cmd, **kw: calls.append(cmd) or mock.Mock(returncode=0, stderr='')):
            messages = local.do_arrange(self.item, 'Invoice', 'Ban nhap', self.base)
        self.assertTrue((self.base / self.zone / PO / 'Invoice' / 'Ban nhap' / 'a.pdf').is_file())
        self.assertEqual(calls[0][3], f'{push.REMOTE}{self.zone}/{PO}/Invoice/Ban nhap')
        self.assertTrue(any(m.startswith('⬆️') for m in messages))

    def test_arrange_never_overwrites(self):
        (self.base / self.zone / PO / 'Invoice' / 'Draft').mkdir(parents=True)
        with self.assertRaises(ValueError):
            local.do_arrange(self.item, 'Invoice', '', self.base)
        self.assertTrue(self.folder.exists())

    def test_stale_ids_are_refused(self):
        with self.assertRaises(ValueError):
            local.picked(['deadbeef'])
        with self.assertRaises(ValueError):
            local.picked([])


if __name__ == '__main__':
    unittest.main()
