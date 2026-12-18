"""Security and protocol checks; no real device is contacted."""
import asyncio
import struct
import unittest
from unittest.mock import patch, AsyncMock
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import core
from browser_bridge import control_packet, BrowserBridge
from web_server import Dashboard, ORIGIN, PORT


class ProtocolTests(unittest.TestCase):
    def test_toolbar_rotation_and_volume_protocol(self):
        self.assertEqual(control_packet({'type':'rotate'}),bytes([11]))
        for name,code in [('volume_up',24),('volume_down',25)]:
            data=control_packet({'type':'key','key':name})
            self.assertEqual(struct.unpack('>I',data[2:6])[0],code)

    def test_direct_ascii_does_not_change_clipboard(self):
        data=control_packet({'type':'text','text':'hello world'})
        self.assertEqual(data,struct.pack('>BI',1,11)+b'hello world')
        for text in ('','a'*301,'Tiếng Việt','line\n'):
            with self.assertRaises(ValueError):control_packet({'type':'text','text':text})

    def test_select_all_uses_android_ctrl_modifier(self):
        data=control_packet({'type':'key','key':'select_all'})
        self.assertEqual(struct.unpack('>BBIII',data[:14]),(0,0,29,0,4096))

    def test_unicode_paste_has_utf8_length_and_no_enter(self):
        text = 'Xin chào Việt Nam'
        data = control_packet({'type': 'paste', 'text': text})
        self.assertEqual(data[:10], struct.pack('>BQB', 9, 0, 1))
        self.assertEqual(struct.unpack('>I', data[10:14])[0], len(text.encode()))
        self.assertEqual(data[14:].decode(), text)

    def test_invalid_controls_are_rejected(self):
        for msg in [{'type': 'shell', 'command': 'reboot'}, {'type': 'key', 'key': 'reboot'},
                    {'type': 'paste', 'text': 'a'*16001}, {'type': 'touch', 'x': -1, 'y': 0, 'width': 100, 'height': 100},
                    {'type': 'touch', 'x': 0, 'y': 0, 'width': True, 'height': 100},
                    {'type': 'screen', 'on': 'true'}]:
            with self.subTest(msg=msg.get('type')):
                with self.assertRaises(ValueError): control_packet(msg)

    def test_touch_and_key_binary_layout(self):
        data = control_packet({'type': 'touch', 'action': 0, 'x': 45, 'y': 60, 'width': 596, 'height': 1280})
        self.assertEqual(len(data), 32)
        self.assertEqual(struct.unpack('>iiHH', data[10:22]), (45,60,596,1280))
        data = control_packet({'type': 'key', 'key': 'home'})
        self.assertEqual(len(data), 28)
        self.assertEqual(data[1], 0); self.assertEqual(data[15], 1)


class HttpSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.d = Dashboard()
        app = web.Application(middlewares=[self.d.security], client_max_size=20000)
        app.router.add_get('/', self.d.asset)
        app.router.add_post('/auth', self.d.auth)
        app.router.add_get('/api/status', self.d.status)
        app.router.add_get('/api/settings', self.d.quick_settings)
        app.router.add_post('/api/window', self.d.window)
        app.router.add_post('/api/productivity/{operation:snapshot|step}', self.d.productivity_action)
        app.router.add_post('/api/upload', self.d.upload)
        app.router.add_post('/api/{action}', self.d.action)
        app.router.add_get('/stream', self.d.stream_socket)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.headers = {'Host':f'127.0.0.1:{PORT}', 'Origin':ORIGIN,
                        'Cookie':'android_control='+self.d.cookie}
        prefs=patch('web_server.core.read_preferences',return_value={})
        prefs.start();self.addCleanup(prefs.stop)

    async def asyncTearDown(self): await self.client.close()

    async def test_status_requires_auth(self):
        with patch('web_server.core.devices') as devices:
            r = await self.client.get('/api/status', headers={'Host':f'127.0.0.1:{PORT}'})
            self.assertEqual(r.status,401); devices.assert_not_called()

    async def test_host_and_cross_origin_actions_are_blocked(self):
        for extra in [{'Origin':'https://evil.example'}, {'Host':'evil.example'}]:
            headers = {**self.headers, **extra}
            with patch('web_server.core.select') as select:
                r = await self.client.post('/api/pause', headers=headers, json={'confirm':True})
                self.assertEqual(r.status,403); select.assert_not_called()

    async def test_websocket_rejects_cross_origin_before_device_access(self):
        with patch('web_server.core.select') as select:
            r = await self.client.get('/stream', headers={**self.headers,'Origin':'https://evil.example'})
            self.assertEqual(r.status,403); select.assert_not_called()

    async def test_launch_token_sets_strict_httponly_cookie(self):
        r = await self.client.post('/auth', headers={**self.headers,'X-Launch-Token':self.d.token})
        self.assertEqual(r.status,200)
        cookie=r.headers['Set-Cookie']
        self.assertIn('HttpOnly',cookie); self.assertIn('SameSite=Strict',cookie)
        r = await self.client.post('/auth', headers={**self.headers,'X-Launch-Token':'wrong'})
        self.assertEqual(r.status,403)

    async def test_pause_requires_explicit_confirmation(self):
        with patch('web_server.core.select', return_value='USB123'), patch('web_server.core.pause_usb_debugging') as pause:
            r = await self.client.post('/api/pause', headers=self.headers, json={'serial':'USB123'})
            self.assertEqual(r.status,400);pause.assert_not_called()

    async def test_app_launch_whitelist(self):
        with patch('web_server.core.select',return_value='USB123'),patch('web_server.core.launch') as launch:
            r=await self.client.post('/api/open',headers=self.headers,json={'serial':'USB123','app':'com.app; reboot'})
            self.assertEqual(r.status,400);launch.assert_not_called()

    async def test_authenticated_status_and_private_cache_policy(self):
        with patch('web_server.core.devices',return_value=[]):
            r=await self.client.get('/api/status',headers=self.headers)
            self.assertEqual(r.status,200);self.assertEqual((await r.json())['devices'],[])
            self.assertEqual(r.headers['Cache-Control'],'no-store')
        r=await self.client.get('/',headers=self.headers)
        self.assertIn("frame-ancestors 'none'",r.headers['Content-Security-Policy'])

    async def test_window_auth_and_mode_allowlist(self):
        with patch('web_server.web_launch.open_dashboard') as launch:
            r=await self.client.post('/api/window',headers={'Host':f'127.0.0.1:{PORT}','Origin':ORIGIN},json={'mode':'app'})
            self.assertEqual(r.status,401)
            r=await self.client.post('/api/window',headers=self.headers,json={'mode':'file:///etc/passwd'})
            self.assertEqual(r.status,400);launch.assert_not_called()

    async def test_window_without_phone_does_not_select_or_stop(self):
        with patch('web_server.web_launch.browser_command'),patch('web_server.web_launch.open_dashboard') as launch,patch('web_server.core.select') as select:
            r=await self.client.post('/api/window',headers=self.headers,json={'mode':'app'})
            self.assertEqual(r.status,200);select.assert_not_called()
            launch.assert_called_once_with({'port':PORT,'token':self.d.token},'app',False,'',False)

    async def test_window_transfers_active_stream_after_stopping_it(self):
        class Stream: serial='USB123'
        self.d.stream=Stream()
        async def stop(): self.d.stream=None
        with patch('web_server.web_launch.browser_command'),patch('web_server.web_launch.open_dashboard') as launch,patch('web_server.core.select',return_value='USB123'),patch.object(self.d,'stop_stream',side_effect=stop) as stop_stream:
            r=await self.client.post('/api/window',headers=self.headers,json={'mode':'chrome','serial':'USB123'})
            self.assertEqual(r.status,200);stop_stream.assert_awaited_once()
            self.assertIsNone(self.d.stream)
            self.assertEqual(launch.call_args.args[-2:],('USB123',True))

    async def test_productivity_rejects_cross_origin_before_snapshot(self):
        with patch('web_server.productivity.snapshot') as snapshot:
            r=await self.client.post('/api/productivity/snapshot',headers={**self.headers,'Origin':'https://evil.example'},json={'serial':'USB123'})
            self.assertEqual(r.status,403);snapshot.assert_not_called()

    async def test_workflow_invalid_step_cannot_execute_shell(self):
        with patch('web_server.core.select',return_value='USB123'),patch('web_server.core.shell') as shell:
            r=await self.client.post('/api/productivity/step',headers=self.headers,json={'serial':'USB123','step':{'kind':'key','value':'enter'},'token':'x'})
            self.assertEqual(r.status,400);shell.assert_not_called()

    async def test_upload_auth_and_missing_device(self):
        with patch('web_server.productivity.push') as push:
            r=await self.client.post('/api/upload',headers={'Host':f'127.0.0.1:{PORT}','Origin':ORIGIN})
            self.assertEqual(r.status,401)
            r=await self.client.post('/api/upload',headers=self.headers)
            self.assertEqual(r.status,400);push.assert_not_called()

    async def test_upload_cleans_temp_and_uses_fixed_destination(self):
        from aiohttp import FormData
        from pathlib import Path
        form=FormData();form.add_field('file',b'hello',filename='../../example.txt')
        def push(serial,path,remote):
            self.assertEqual(serial,'USB123');self.assertEqual(path.read_bytes(),b'hello')
            self.assertTrue(remote.startswith('/sdcard/Download/Android-Control/'))
            self.upload_temp=path
            return remote
        with patch('web_server.core.select',return_value='USB123'),patch('web_server.productivity.push',side_effect=push):
            r=await self.client.post('/api/upload?serial=USB123',headers=self.headers,data=form)
            self.assertEqual(r.status,200);self.assertEqual((await r.json())['bytes'],5)
            self.assertFalse(self.upload_temp.exists())

    async def test_upload_rejects_multiple_files_before_phone_write(self):
        from aiohttp import FormData
        form=FormData();form.add_field('file',b'a',filename='a');form.add_field('file',b'b',filename='b')
        with patch('web_server.core.select',return_value='USB123'),patch('web_server.productivity.push') as push:
            r=await self.client.post('/api/upload?serial=USB123',headers=self.headers,data=form)
            self.assertEqual(r.status,400);push.assert_not_called()

    async def test_request_body_limit(self):
        r=await self.client.post('/api/open',headers=self.headers,data='a'*21000)
        self.assertEqual(r.status,413)

    async def test_settings_reads_are_cached_without_writes(self):
        with patch('web_server.core.select',return_value='USB123'),patch('web_server.phone_settings.read',return_value={'brightness':100}) as read:
            for _ in range(2):
                r=await self.client.get('/api/settings?serial=USB123',headers=self.headers)
                self.assertEqual(r.status,200)
                self.assertEqual((await r.json())['settings']['brightness'],100)
            self.assertEqual(read.call_count,1)

    async def test_settings_changes_reject_cross_origin(self):
        with patch('web_server.phone_settings.apply') as apply:
            r=await self.client.post('/api/settings',headers={**self.headers,'Origin':'https://evil.example'},json={'serial':'USB123','changes':{'brightness':100}})
            self.assertEqual(r.status,403);apply.assert_not_called()

    async def test_failed_stream_start_releases_ownership(self):
        class FailedBridge:
            def __init__(self,serial):self.serial=serial;self.closed=False
            async def start(self):raise core.ControlError('startup failed')
            async def close(self):self.closed=True
        with patch('web_server.core.select',return_value='USB123'),patch('web_server.BrowserBridge',FailedBridge):
            ws=await self.client.ws_connect('/stream',headers=self.headers)
            self.assertEqual((await ws.receive_json())['type'],'error')
            await ws.close()
            for _ in range(20):
                if self.d.stream is None:break
                await asyncio.sleep(.01)
            self.assertIsNone(self.d.stream)


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_session_packet_does_not_consume_payload(self):
        reader=asyncio.StreamReader()
        session=struct.pack('>III',0x80000000,1280,596)
        frame=struct.pack('>QI',1<<62,3)+b'abc'
        reader.feed_data(session+frame);reader.feed_eof()
        b=BrowserBridge('USB123');b.video=(reader,None)
        class Sink:
            def __init__(self):self.frames=[]
            async def send_bytes(self,data):self.frames.append(data)
        sink=Sink()
        with self.assertRaises(asyncio.IncompleteReadError):await b.frames(sink)
        self.assertEqual(sink.frames,[session,frame])


if __name__=='__main__':unittest.main()
