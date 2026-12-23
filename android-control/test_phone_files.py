import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import core
import phone_files


class PhoneFilesTests(unittest.TestCase):
    def test_rejects_private_and_traversal_paths_before_adb(self):
        with patch.object(core, 'shell') as shell:
            for path in ('/data/data/app', 'Download/../Android/data', 'Download//file', 'DCIM/./a', 'Android/data', 'Download/a\x00b', None):
                with self.assertRaises(ValueError): phone_files.resolve('USB', path)
            shell.assert_not_called()

    def test_symlink_escape_blocked(self):
        with patch.object(core, 'shell', side_effect=[b'/storage/emulated/0', b'/data/private']):
            with self.assertRaises(ValueError): phone_files.resolve('USB', 'Download/link')

    def test_listing_preserves_unicode_and_sorts_directories(self):
        with patch.object(phone_files, 'resolve', return_value='/storage/emulated/0/DCIM'), patch.object(core, 'shell', return_value=b'f\x0012\x00'+ 'ảnh.png'.encode()+b'\x00d\x000\x00Camera\x00more\x00'):
            result=phone_files.listing('USB', 'DCIM')
        self.assertEqual(result['entries'][0]['name'], 'Camera')
        self.assertEqual(result['entries'][1]['name'], 'ảnh.png')
        self.assertTrue(result['truncated']);self.assertEqual(result['next_offset'],2)

    def test_invalid_page_rejected(self):
        with patch.object(phone_files, 'resolve') as resolve:
            with self.assertRaises(ValueError): phone_files.listing('USB','DCIM',-1)
            resolve.assert_not_called()

    def test_export_is_bounded_quoted_and_binary_safe(self):
        payload=b'\x00\r\n\xffcontent'
        def run(args, **kwargs):
            self.assertIn('head -c 104857601',args[-1])
            self.assertIn("'",args[-1])
            kwargs['stdout'].write(payload)
            return type('Result',(),{'returncode':0})()
        with tempfile.TemporaryDirectory() as directory, patch.object(phone_files,'resolve',return_value='/storage/emulated/0/Download/ảnh $(x).png'), patch.object(core,'shell',return_value=str(len(payload)).encode()), patch('phone_files.subprocess.run',side_effect=run):
            output=Path(directory)/'file'
            name,size=phone_files.export('USB','Download/ảnh $(x).png',output)
            self.assertEqual(name,'ảnh $(x).png');self.assertEqual(output.read_bytes(),payload)
            self.assertEqual(size,len(payload))

    def test_oversize_rejected_before_transfer(self):
        with patch.object(phone_files,'resolve',return_value='/sdcard/Download/a'),patch.object(core,'shell',return_value=b'104857601'),patch('phone_files.subprocess.run') as run:
            with self.assertRaises(ValueError):phone_files.export('USB','Download/a','unused')
            run.assert_not_called()

    def test_screenshot_rejects_non_png(self):
        def run(args, **kwargs):
            kwargs['stdout'].write(b'error')
            return type('Result',(),{'returncode':0})()
        with tempfile.TemporaryDirectory() as directory,patch('phone_files.subprocess.run',side_effect=run):
            with self.assertRaises(core.ControlError):phone_files.export('USB',None,Path(directory)/'a',True)

    def test_delete_shared_roots_is_blocked_before_adb(self):
        with patch.object(core,'shell') as shell:
            for root in phone_files.ROOTS:
                with self.assertRaises(ValueError):phone_files.deletion_snapshot('USB',root)
            shell.assert_not_called()

    def test_delete_rejects_changed_identity(self):
        original={'path':'Download/a','fingerprint':'old'}
        with patch.object(phone_files,'deletion_snapshot',return_value={'path':'Download/a','fingerprint':'changed'}),patch.object(core,'shell') as shell:
            with self.assertRaises(core.ControlError):phone_files.delete('USB','Download/a',original)
            shell.assert_not_called()

    def test_nested_directory_delete_only_in_temporary_fixture(self):
        import subprocess
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);target=base/'Download'/'folder with spaces'
            target.mkdir(parents=True);(target/'nested').mkdir();(target/'nested'/'ảnh.txt').write_text('sample')
            keep=base/'Download'/'keep.txt';keep.write_text('keep')
            def shell(serial,*args,**kwargs):
                if args==('readlink','-f','/sdcard'):return str(base).encode()
                if args[:2]==('readlink','-f'):
                    return str((base/args[2].removeprefix('/sdcard/')).resolve()).encode()
                return subprocess.run(args,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout
            with patch.object(core,'shell',side_effect=shell):
                expected=phone_files.deletion_snapshot('FIXTURE','Download/folder with spaces')
                self.assertTrue(expected['directory'])
                phone_files.delete('FIXTURE','Download/folder with spaces',expected)
            self.assertFalse(target.exists());self.assertTrue(keep.exists())

    def test_delete_rejects_symlink_even_inside_allowed_root(self):
        with patch.object(phone_files,'resolve',return_value='/storage/emulated/0/Download/real'),patch.object(core,'shell',return_value=b'/storage/emulated/0') as shell:
            with self.assertRaises(ValueError):phone_files.deletion_snapshot('USB','Download/link')
            self.assertEqual(shell.call_count,1)

    def test_preview_text_is_plain_text_and_html_svg_are_unsupported(self):
        def export(serial,path,output,**kwargs):
            self.assertEqual(kwargs['max_bytes'],1024*1024)
            output.write_text('<script>alert(1)</script>')
            return 'notes.txt',output.stat().st_size
        with tempfile.TemporaryDirectory() as directory,patch.object(phone_files,'export',side_effect=export):
            result=phone_files.preview('USB','Download/notes.txt',Path(directory)/'preview')
            self.assertEqual(result[2],'text/plain; charset=utf-8')
        with patch.object(phone_files,'export') as export:
            for path in ('Download/a.html','Download/a.svg','Download/a.docx'):
                with self.assertRaises(ValueError):phone_files.preview('USB',path,'unused')
            export.assert_not_called()

    def test_preview_pdf_checks_signature(self):
        def export(serial,path,output,**kwargs):
            output.write_bytes(b'<html>not pdf</html>')
            return 'a.pdf',output.stat().st_size
        with tempfile.TemporaryDirectory() as directory,patch.object(phone_files,'export',side_effect=export):
            with self.assertRaises(ValueError):phone_files.preview('USB','Download/a.pdf',Path(directory)/'preview')

    def test_preview_limit_rejects_large_file_before_transfer(self):
        with patch.object(phone_files,'resolve',return_value='/sdcard/DCIM/a.png'),patch.object(core,'shell',return_value=b'20971521'),patch('phone_files.subprocess.run') as run:
            with self.assertRaisesRegex(ValueError,'20 MB'):phone_files.preview('USB','DCIM/a.png','unused')
            run.assert_not_called()
