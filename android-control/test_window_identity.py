import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import window_identity


class WindowIdentityTests(unittest.TestCase):
    def test_profile_identity_is_stable_and_separate_from_browser(self):
        self.assertEqual(window_identity.desktop_id(),'chrome-127.0.0.1__android-control_-Default')
        self.assertEqual(window_identity.desktop_id('Profile 1'),'chrome-127.0.0.1__android-control_-Profile_1')
        for invalid in ('../other','bad\nExec=reboot','/tmp/x'):
            with self.assertRaises(ValueError):window_identity.desktop_id(invalid)

    def test_aliases_use_our_icon_without_changing_browser_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp);apps=home/'.local/share/applications';apps.mkdir(parents=True)
            primary=apps/'android-control.desktop'
            primary.write_text('[Desktop Entry]\nName=Android Control\nExec=python web_launch.py --app\nIcon=android-control\n')
            config=home/'.config/google-chrome';config.mkdir(parents=True)
            data=json.dumps({'profile':{'info_cache':{'Default':{},'Profile 1':{},'../bad':{}}}})
            state=config/'Local State';state.write_text(data)
            with patch('window_identity.Path.home',return_value=home):window_identity.register()
            self.assertEqual(state.read_text(),data)
            aliases=list(apps.glob('chrome-*.desktop'));self.assertEqual(len(aliases),2)
            for alias in aliases:
                text=alias.read_text();self.assertIn('Icon=android-control',text);self.assertIn('NoDisplay=true',text)
                self.assertIn('StartupWMClass=127.0.0.1__android-control',text)
                self.assertNotIn('token',text)
