import unittest
from unittest.mock import patch
import core
import productivity
import web_launch


class ProductivityTests(unittest.TestCase):
    def test_workflow_cannot_send_type_or_execute_arbitrary_commands(self):
        for step in [{'kind':'key','value':'enter'},{'kind':'text','value':'hello'},{'kind':'open','value':'com.bad.app'},{'kind':'shell','value':'reboot'},None,{'kind':'key','value':[]},{'kind':'key','value':'home','command':'reboot'}]:
            with self.assertRaises(ValueError):productivity.validate_step(step)

    def test_changed_screen_prevents_action(self):
        with patch('productivity.core.guarded_screen',side_effect=core.ControlError('changed')),patch('productivity.core.shell') as shell:
            with self.assertRaises(core.ControlError):productivity.step('USB',{'kind':'key','value':'home'},'token')
            shell.assert_not_called()

    def test_guard_runs_before_navigation_and_observes_result(self):
        with patch('productivity.core.guarded_screen') as guard,patch('productivity.core.shell') as shell,patch('productivity.core.ui',return_value={'package':'launcher'}),patch('productivity.time.sleep'):
            self.assertEqual(productivity.step('USB',{'kind':'key','value':'home'},'token'),{'ok':True,'package':'launcher'})
            guard.assert_called_once_with('USB','token');shell.assert_called_once_with('USB','input','keyevent',3)

    def test_upload_name_stays_in_fixed_directory(self):
        for filename in ('../../foo.txt','..\\foo.txt','$(reboot).txt','/etc/passwd','', 'a'*300):
            name=productivity.destination(filename)
            self.assertTrue(name.startswith('/sdcard/Download/Android-Control/'))
            self.assertEqual(name.count('/'),4)
            self.assertNotIn('$',name);self.assertNotIn('(',name)
        self.assertNotEqual(productivity.destination('a'),productivity.destination('a'))

    def test_browser_modes_use_normal_profile_and_encoded_local_url(self):
        with patch('web_launch.shutil.which',return_value='/usr/bin/google-chrome'):
            app=web_launch.browser_command({'port':17863,'token':'test'},'app',serial='USB&evil=1',resume=True)
            self.assertEqual(app[0],'/usr/bin/google-chrome');self.assertTrue(app[1].startswith('--app=http://127.0.0.1:17863/'))
            self.assertIn('serial=USB%26evil%3D1',app[1]);self.assertNotIn('--user-data-dir',' '.join(app))
            chrome=web_launch.browser_command({'port':17863,'token':'test'},'chrome')
            self.assertTrue(chrome[1].startswith('http://127.0.0.1:17863/'))
            with self.assertRaises(core.ControlError):web_launch.browser_command({},'bad')

    def test_no_browser_fails_before_launch(self):
        with patch('web_launch.shutil.which',return_value=None),patch('web_launch.subprocess.Popen') as launch:
            with self.assertRaises(core.ControlError):web_launch.open_dashboard({'port':17863,'token':'test'},'app')
            launch.assert_not_called()
