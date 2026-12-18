"""Quick-setting validation and no-write guarantees."""
import unittest
from unittest.mock import patch
import core
import phone_settings as settings


class SettingsTests(unittest.TestCase):
    def state(self):
        return {'adaptive_brightness':True,'brightness':118,'screen_timeout':60000,
                'fast_charging':True,'super_fast_charging':True,'enhanced_processing':False,
                'vibrate_when_ringing':True,'media_volume':{'value':7,'min':0,'max':15},
                'ring_volume':{'value':2,'min':0,'max':15}}

    def test_read_does_not_write_settings(self):
        def shell(serial,*args):
            if args[:2]==('sh','-c'):return b'1\n118\n60000\n1\n1\n0\n1\n'
            return b'[V] volume is 2 in range [0..15]'
        with patch('phone_settings.core.shell',side_effect=shell) as call:
            state=settings.read('USB')
            self.assertTrue(state['adaptive_brightness'])
            self.assertEqual(state['ring_volume']['value'],2)
            self.assertFalse(any('put' in c.args or '--set' in c.args for c in call.call_args_list))

    def test_rejects_unknown_sensitive_settings_and_bad_values(self):
        for changes in ({'adb_enabled':0},{'wifi_on':False},{'brightness':True},
                        {'brightness':0},{'screen_timeout':1},{'fast_charging':1},
                        {'media_volume':-1},{'media_volume':999},{},None):
            with self.subTest(changes=changes),patch('phone_settings.core.shell') as shell:
                with self.assertRaises(ValueError):settings.apply('USB',changes)
                shell.assert_not_called()

    def test_unsupported_control_prevents_all_writes(self):
        before=self.state();before['super_fast_charging']=None
        with patch('phone_settings.read',return_value=before),patch('phone_settings.core.shell') as shell:
            with self.assertRaises(core.ControlError):settings.apply('USB',{'brightness':100,'super_fast_charging':False})
            shell.assert_not_called()

    def test_display_apply_is_verified(self):
        before=self.state();after={**before,'adaptive_brightness':False,'brightness':100}
        with patch('phone_settings.read',side_effect=[before,after]),patch('phone_settings.core.shell',return_value=b'') as shell:
            self.assertEqual(settings.apply('USB',{'adaptive_brightness':False,'brightness':100}),after)
            self.assertEqual(shell.call_args_list[0].args,('USB','settings','put','system','screen_brightness_mode',0))
            self.assertEqual(shell.call_args_list[1].args,('USB','settings','put','system','screen_brightness',100))

    def test_volume_range_and_dnd_failure_are_reported(self):
        with patch('phone_settings.read',return_value=self.state()),patch('phone_settings.core.shell') as shell:
            with self.assertRaises(ValueError):settings.apply('USB',{'ring_volume':16})
            shell.assert_not_called()
        with patch('phone_settings.read',return_value=self.state()),patch('phone_settings.core.shell',return_value=b'java.lang.SecurityException: DND'):
            with self.assertRaises(core.ControlError):settings.apply('USB',{'ring_volume':3})

    def test_unapplied_value_is_not_reported_as_success(self):
        with patch('phone_settings.read',return_value=self.state()),patch('phone_settings.core.shell',return_value=b''):
            with self.assertRaises(core.ControlError):settings.apply('USB',{'brightness':100})


if __name__=='__main__':unittest.main()
