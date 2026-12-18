"""Lifecycle checks use fake USB events and do not touch the phone."""
from concurrent.futures import Future
import time
import unittest
from unittest.mock import Mock, patch
from app import App


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.app = App()
        self.addCleanup(lambda: self.app.worker.shutdown(wait=False))
        for name in ('device_combo', 'status', 'detail', 'auto', 'off', 'open_button', 'stop_button', 'pause_button'):
            setattr(self.app, name, Mock())
        self.app.device_combo.get_active_id.return_value = 'USB123'
        self.app.auto.get_active.return_value = True
        self.app.off.get_active.return_value = False
        self.app.steps = []; self.app.app_buttons = []
        self.app.start_mirror = Mock()
        self.app.paused_usb = None
        self.app.save_preferences = Mock()
        prefs = patch('app.core.read_preferences', side_effect=lambda: {'paused_usb':self.app.paused_usb})
        prefs.start(); self.addCleanup(prefs.stop)

    def receive(self, found):
        future = Future(); future.set_result(found)
        self.app.received_devices(future)

    def test_autostart_once_per_connection_then_reconnect(self):
        ready = [{'serial': 'USB123', 'state': 'device', 'model': 'Phone'}]
        self.receive(ready); self.receive(ready)
        self.app.start_mirror.assert_called_once_with('USB123')
        self.receive([]); self.receive(ready)
        self.assertEqual(self.app.start_mirror.call_count, 2)

    def test_unauthorized_never_opens_control(self):
        self.receive([{'serial': 'USB123', 'state': 'unauthorized', 'model': 'Phone'}])
        self.app.start_mirror.assert_not_called()

    def test_manual_stop_does_not_reopen(self):
        ready = [{'serial': 'USB123', 'state': 'device', 'model': 'Phone'}]
        proc = Mock(); proc.poll.return_value = None; proc.returncode = -15
        self.app.mirrors['USB123'] = proc; self.app.seen.add('USB123')
        self.app.stop_selected()
        proc.terminate.assert_called_once()
        proc.poll.return_value = -15
        self.receive(ready); self.receive(ready)
        self.app.start_mirror.assert_not_called()

    def test_failed_start_waits_before_retry(self):
        ready = [{'serial': 'USB123', 'state': 'device', 'model': 'Phone'}]
        proc = Mock(); proc.poll.return_value = 1; proc.returncode = 1
        self.app.mirrors['USB123'] = proc; self.app.seen.add('USB123')
        self.receive(ready); self.receive(ready)
        self.app.start_mirror.assert_not_called()
        self.app.retry_after['USB123'] = time.monotonic() - 1
        self.receive(ready)
        self.app.start_mirror.assert_called_once_with('USB123')

    def test_shutdown_stops_future_polling(self):
        self.app.closing = True
        self.assertFalse(self.app.poll())

    def test_requested_pause_blocks_restart_until_disconnect_and_return(self):
        ready = [{'serial': 'USB123', 'state': 'device', 'model': 'Phone'}]
        self.app.paused_usb = {'serial': 'USB123', 'requested_at': time.time(), 'saw_disconnect': False}
        self.receive(ready)
        self.app.start_mirror.assert_not_called()
        self.app.open_button.set_sensitive.assert_called_with(False)
        self.receive([])
        self.assertTrue(self.app.paused_usb['saw_disconnect'])
        self.assertIn('Đã ngắt USB', self.app.status.set_text.call_args.args[0])
        self.receive(ready)
        self.assertIsNone(self.app.paused_usb)
        self.app.start_mirror.assert_called_once_with('USB123')

    def test_pause_does_not_claim_disconnected_while_still_connected(self):
        ready = [{'serial': 'USB123', 'state': 'device', 'model': 'Phone'}]
        self.app.paused_usb = {'serial': 'USB123', 'requested_at': time.time(), 'saw_disconnect': False}
        self.receive(ready)
        self.assertIn('Đang yêu cầu', self.app.status.set_text.call_args.args[0])
        self.app.paused_usb['requested_at'] = time.time() - 21
        self.receive(ready)
        self.assertIsNone(self.app.paused_usb)
        self.assertIn('chưa xác nhận', self.app.detail.set_text.call_args.args[0])

    def test_pause_command_terminates_mirror_before_changing_setting(self):
        proc = Mock(); proc.poll.return_value = None
        self.app.mirrors['USB123'] = proc
        worker = Mock(); self.app.worker.shutdown(wait=False); self.app.worker = worker
        self.app.begin_pause_usb('USB123')
        self.assertTrue(self.app.pause_pending)
        self.assertNotIn('USB123', self.app.mirrors)
        self.app.save_preferences.assert_called_once()
        work = worker.submit.call_args.args[0]
        with patch('app.core.pause_usb_debugging') as pause:
            def verify(serial):
                proc.terminate.assert_called_once()
                proc.wait.assert_called_once_with(timeout=4)
            pause.side_effect = verify
            work()
            pause.assert_called_once_with('USB123')

    def test_persistence_failure_does_not_submit_disconnect(self):
        self.app.save_preferences.side_effect = OSError('disk full')
        worker = Mock(); self.app.worker.shutdown(wait=False); self.app.worker = worker
        self.app.begin_pause_usb('USB123')
        worker.submit.assert_not_called()
        self.assertFalse(self.app.pause_pending)
        self.assertIsNone(self.app.paused_usb)

    def test_failed_pause_return_does_not_claim_success(self):
        self.app.paused_usb = {'serial': 'USB123', 'requested_at': time.time(), 'saw_disconnect': False}
        self.app.poll = Mock()
        future = Future(); future.set_exception(RuntimeError('connection closed'))
        self.app.pause_usb_done(future)
        self.assertIn('Chưa xác nhận', self.app.detail.set_text.call_args.args[0])
        self.assertIsNotNone(self.app.paused_usb)

    def test_resume_keeps_manual_open_preference(self):
        self.app.auto.get_active.return_value = False
        self.app.paused_usb = {'serial': 'USB123', 'requested_at': time.time(), 'saw_disconnect': True}
        self.receive([{'serial': 'USB123', 'state': 'device', 'model': 'Phone'}])
        self.assertIsNone(self.app.paused_usb)
        self.app.start_mirror.assert_not_called()


if __name__ == '__main__': unittest.main()
