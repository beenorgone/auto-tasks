import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import desktop_pip


class DesktopPinTests(unittest.TestCase):
    def test_non_gnome_does_not_require_extension_or_run_commands(self):
        with patch.dict('os.environ',{'XDG_SESSION_TYPE':'wayland','XDG_CURRENT_DESKTOP':'KDE'}),patch('desktop_pip.subprocess.run') as run:
            self.assertEqual(desktop_pip.status(fresh=True),{'required':False,'ready':True});run.assert_not_called()

    def test_only_enabled_extension_reports_ready(self):
        with patch.dict('os.environ',{'XDG_SESSION_TYPE':'wayland','XDG_CURRENT_DESKTOP':'ubuntu:GNOME'}),patch('desktop_pip.shutil.which',return_value='/usr/bin/gdbus'):
            for state,ready in [(1,True),(2,False),(3,False),(10,False)]:
                with patch('desktop_pip.subprocess.run',return_value=SimpleNamespace(returncode=0,stdout="({'state': <"+str(state)+">},)")):
                    self.assertEqual(desktop_pip.status(fresh=True)['ready'],ready)

    def test_missing_or_timed_out_desktop_support_is_not_success(self):
        with patch.dict('os.environ',{'XDG_SESSION_TYPE':'wayland','XDG_CURRENT_DESKTOP':'GNOME'}),patch('desktop_pip.shutil.which',return_value='/usr/bin/gdbus'),patch('desktop_pip.subprocess.run',side_effect=subprocess.TimeoutExpired('gdbus',3)):
            self.assertFalse(desktop_pip.status(fresh=True)['ready'])
