import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import core


def screen(text='Tin nhắn', focused=False):
    return {'serial': 'USB123', 'package': 'com.example.app', 'rotation': '0',
            'nodes': [{'id': 0, 'text': text, 'description': '', 'resource': 'app:id/input',
                       'bounds': '[10,20][110,120]', 'class': 'android.widget.EditText',
                       'clickable': True, 'enabled': True, 'focused': focused, 'password': False}]}


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = patch.object(core, 'DATA', Path(self.tmp.name)); self.data.start()
        self.addCleanup(self.tmp.cleanup); self.addCleanup(self.data.stop)

    def test_snapshot_cleanup_preserves_session_and_preferences(self):
        for name in ('web-session.json','preferences.json','a'*32+'.json'):
            path=core.DATA/name;path.write_text('{}');os.utime(path,(time.time()-600,time.time()-600))
        core.remember(screen())
        self.assertTrue((core.DATA/'web-session.json').exists())
        self.assertTrue((core.DATA/'preferences.json').exists())
        self.assertFalse((core.DATA/('a'*32+'.json')).exists())

    def test_audio_only_never_enables_video_control_microphone_or_recording(self):
        with patch.object(core,'scrcpy_command',return_value=['/runtime/scrcpy']):
            command=core.audio_command('USB123')
        self.assertEqual(command[:3],['/runtime/scrcpy','--serial','USB123'])
        for option in ('--no-video','--no-control','--no-window','--audio-source=output','--require-audio'):
            self.assertIn(option,command)
        self.assertFalse(any('mic' in value or 'record' in value for value in command))

    def test_usb_only_and_ambiguity(self):
        output = b'List of devices attached\nUSB123 device usb:1-2 model:Phone\n192.168.1.2:5555 device product:x\nUSB456 unauthorized usb:1-3\n'
        with patch.object(core, 'run', return_value=output):
            self.assertEqual(len(core.devices()), 2)
            self.assertEqual(core.select(), 'USB123')
        with patch.object(core, 'devices', return_value=[{'serial': 'a', 'state': 'device'}, {'serial': 'b', 'state': 'device'}]):
            with self.assertRaises(core.ControlError): core.select()

    def test_changed_screen_blocks_tap_and_consumes_token(self):
        token = core.remember(screen())
        with patch.object(core, 'ui', return_value=screen('Khác')), patch.object(core, 'shell') as shell:
            with self.assertRaisesRegex(core.ControlError, 'thay đổi'): core.tap('USB123', token, 0)
            shell.assert_not_called()
            with self.assertRaises(core.ControlError): core.tap('USB123', token, 0)

    def test_wrong_device_and_expired_tokens(self):
        token = core.remember(screen())
        with self.assertRaises(core.ControlError): core.guarded_screen('OTHER', token)
        token = core.remember(screen())
        path = core.DATA / (token + '.json'); saved = json.loads(path.read_text()); saved['created'] = time.time() - 61
        path.write_text(json.dumps(saved))
        with self.assertRaises(core.ControlError): core.guarded_screen('USB123', token)

    def test_valid_tap_uses_current_node_and_no_saved_content(self):
        current = screen(); token = core.remember(current)
        saved = (core.DATA / (token + '.json')).read_text()
        self.assertNotIn('Tin nhắn', saved)
        with patch.object(core, 'ui', return_value=current), patch.object(core, 'shell') as shell:
            core.tap('USB123', token, 0)
            shell.assert_called_once_with('USB123', 'input', 'tap', 60, 70)

    def test_text_never_sends_enter(self):
        current = screen(focused=True); token = core.remember(current)
        with patch.object(core, 'ui', return_value=current), patch.object(core, 'shell') as shell:
            core.type_ascii('USB123', token, 'hello world')
            shell.assert_called_once_with('USB123', 'input', 'text', 'hello%sworld')

    def test_password_and_unicode_refused(self):
        for current, text in [(screen(focused=False), 'hello'), (screen(focused=True), 'Tiếng Việt')]:
            token = core.remember(current)
            with patch.object(core, 'ui', return_value=current), patch.object(core, 'shell') as shell:
                with self.assertRaises(core.ControlError): core.type_ascii('USB123', token, text)
                shell.assert_not_called()
        current = screen(focused=True); current['nodes'][0]['password'] = True
        token = core.remember(current)
        with patch.object(core, 'ui', return_value=current), patch.object(core, 'shell') as shell:
            with self.assertRaises(core.ControlError): core.type_ascii('USB123', token, 'secret')
            shell.assert_not_called()

    def test_remote_shell_arguments_are_quoted(self):
        with patch.object(core, 'run') as run:
            core.shell('USB123', 'input', 'text', '$(touch /tmp/unsafe); hello')
            command = run.call_args.args[0][-1]
            self.assertIn("'$(touch /tmp/unsafe); hello'", command)

    def test_launch_dual_profile_resolves_and_starts_same_user(self):
        with patch.object(core, 'shell', side_effect=[b'Users:\n UserInfo{0:Owner:13}\n UserInfo{95:DUAL_APP:30}', b'com.zing.zalo/.MainActivity', b'Starting']) as shell:
            core.launch('USB123', 'com.zing.zalo', 'dual')
            self.assertIn('95', shell.call_args_list[1].args)
            self.assertEqual(shell.call_args_list[2].args, ('USB123', 'am', 'start', '--user', '95', '-n', 'com.zing.zalo/.MainActivity'))

    def test_dual_profile_missing_does_not_launch_owner(self):
        with patch.object(core, 'shell', return_value=b'UserInfo{0:Owner:13}') as shell:
            with self.assertRaisesRegex(core.ControlError, 'profile'):
                core.launch('USB123', 'zalo', 'dual')
            self.assertEqual(shell.call_count, 1)

    def test_launch_rejects_invalid_profile_before_shell(self):
        for user in (True, -1, '0;reboot', 100000):
            with patch.object(core, 'shell') as shell:
                with self.assertRaises(core.ControlError): core.launch('USB123', 'zalo', user)
                shell.assert_not_called()

    def test_package_injection_refused(self):
        with patch.object(core, 'shell') as shell:
            with self.assertRaises(core.ControlError): core.launch('USB123', 'com.app;reboot')
            shell.assert_not_called()

    def test_pause_debugging_checks_usb_and_disables_last(self):
        with patch.object(core, 'select') as select, patch.object(core, 'shell') as shell:
            core.pause_usb_debugging('USB123')
            select.assert_called_once_with('USB123')
            self.assertEqual(shell.call_args_list[-1].args,
                             ('USB123', 'settings', 'put', 'global', 'adb_enabled', '0'))
            self.assertEqual(shell.call_count, 3)
            self.assertIn('android.settings.APPLICATION_DEVELOPMENT_SETTINGS', shell.call_args_list[1].args)

    def test_pause_debugging_does_not_toggle_if_preparation_fails(self):
        with patch.object(core, 'select'), patch.object(core, 'shell', side_effect=core.ControlError('blocked')) as shell:
            with self.assertRaises(core.ControlError): core.pause_usb_debugging('USB123')
            self.assertEqual(shell.call_count, 1)

    def test_only_one_session_owner_per_phone(self):
        first=core.SessionLease('USB123')
        try:
            with self.assertRaises(core.ControlError):core.SessionLease('USB123')
            other=core.SessionLease('OTHER');other.close()
        finally:first.close()
        next_owner=core.SessionLease('USB123');next_owner.close()

    def test_preference_updates_preserve_other_controller_settings(self):
        core.update_preferences({'auto_open':True, 'screen_off':False})
        core.update_preferences({'paused_usb':{'serial':'USB123'}})
        self.assertEqual(core.read_preferences(),{'auto_open':True,'screen_off':False,'paused_usb':{'serial':'USB123'}})


if __name__ == '__main__': unittest.main()
