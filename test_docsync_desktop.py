import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import docsync_sources as sources
from docsync_paths import workspace_config

ROOT = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location('warehouse_setup', ROOT / 'packaging/docsync-desktop/warehouse_setup.py')
SETUP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SETUP)


class DesktopPackageTests(unittest.TestCase):
    def test_first_run_is_local_and_downloads_are_explicit(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            downloads = home / 'Windows Downloads'
            downloads.mkdir()
            environment = {key: value for key, value in os.environ.items()
                           if key not in ('DOCSYNC_ROOT','IVAR_DATA','DOCSYNC_DOCUMENTS_SCAN','DOCSYNC_DOWNLOADS_SCAN','STATE_DIR')}
            environment.update(HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'))
            with patch.dict(os.environ, environment, clear=True):
                settings = SETUP.configure(downloads)
                self.assertEqual(str(downloads), settings['DOCSYNC_DOWNLOADS_SCAN'])
                self.assertEqual('', settings['DOCSYNC_DOCUMENTS_SCAN'])
                self.assertTrue(Path(settings['DOCSYNC_ROOT']).is_relative_to(home))
                self.assertTrue(Path(settings['IVAR_DATA']).is_relative_to(home))
                self.assertTrue(workspace_config().is_file())
                original = workspace_config().read_bytes()
                other = home / 'Other Downloads'
                other.mkdir()
                with self.assertRaises(ValueError):
                    SETUP.configure(other)
                self.assertEqual(original, workspace_config().read_bytes())
                self.assertEqual(settings, SETUP.configure(downloads))

    def test_windows_native_download_receipt_maps_only_to_configured_wsl_stage(self):
        run = {'id': 'a'*32, 'kind': 'ghtk_pickup'}
        record = {'name': 'GHTK_bao_cao_van_hanh_va_dong_tien_30_11_S12734516.xlsx'}
        native = 'C:\\Users\\Warehouse Operator\\Downloads\\.docsync-browser\\' + run['id'] + '\\' + record['name']
        downloads = '/mnt/c/Users/Warehouse Operator/Downloads'
        # Reaching os.open proves both independent staging boundary checks passed.
        with patch.object(sources.os, 'open', side_effect=RuntimeError('expected-stage-open')) as opening:
            with self.assertRaisesRegex(RuntimeError, 'expected-stage-open'):
                sources.read_export(native, run, record, downloads)
            self.assertEqual(Path(downloads) / '.docsync-browser' / run['id'] / record['name'], opening.call_args.args[0])
        for invalid in [native.replace('C:', 'D:'), native.replace('Warehouse Operator', 'Other User'),
                        '\\\\server\\share\\Downloads\\' + record['name'], native.replace(run['id'], 'b'*32)]:
            with self.assertRaises(ValueError):
                sources.read_export(invalid, run, record, downloads)

    def test_installer_source_never_deletes_wsl_data_or_changes_default_distro(self):
        script = (ROOT / 'packaging/docsync-desktop/windows/DocSync.ps1').read_text()
        installer = (ROOT / 'packaging/docsync-desktop/windows/installer.nsi').read_text()
        self.assertNotIn('--unregister', script)
        self.assertNotIn('--set-default', script)
        self.assertIn('Get-FileHash', script)
        self.assertIn('instanceId -eq $owned.installationId', script)
        # The uninstall section has no distro command; only the app's installation directory is removed.
        uninstall = installer.split('Section "Uninstall"')[1]
        self.assertNotIn('wsl.exe', uninstall)
        self.assertNotIn('RMDir /r "$INSTDIR"', uninstall)
        self.assertIn('RMDir "$INSTDIR"', uninstall)


if __name__ == '__main__':
    unittest.main()
