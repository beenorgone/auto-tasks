#!/usr/bin/env python3
"""Authenticated loopback dashboard and low-latency scrcpy WebSocket bridge."""
import asyncio
from collections import deque
import contextlib
import hmac
import json
import os
import secrets
import signal
import subprocess
import time
from aiohttp import web, WSMsgType
import core
import tempfile
from pathlib import Path
import productivity
import phone_settings
import web_launch
from browser_bridge import BrowserBridge

PORT = 17863
ORIGIN = f'http://127.0.0.1:{PORT}'
ASSETS = {'/': ('web/index.html', 'text/html'), '/android-control/': ('web/index.html', 'text/html'),
          '/icon-192.png': ('web/icon-192.png','image/png'), '/icon-512.png': ('web/icon-512.png','image/png'),
          '/manifest.webmanifest': ('web/manifest.webmanifest','application/manifest+json'), '/app.js': ('web/app.js', 'application/javascript'),
          '/style.css': ('web/style.css', 'text/css'), '/productivity.js': ('web/productivity.js', 'application/javascript'), '/icon.svg': ('icon.svg', 'image/svg+xml')}


class Dashboard:
    def __init__(self):
        self.token = secrets.token_urlsafe(32)
        self.cookie = secrets.token_urlsafe(32)
        self.stream = None
        self.ws = None
        self.native = {}
        self.lock = asyncio.Lock()
        self.pause = None
        self.pause_started = 0
        self.pause_seen_disconnect = False
        self.events = deque()
        self.settings_cache = {}
        self.settings_read_lock = asyncio.Lock()

    @web.middleware
    async def security(self, request, handler):
        if request.host != f'127.0.0.1:{PORT}': raise web.HTTPForbidden(text='Host không hợp lệ.')
        if request.path.startswith('/api/') or request.path == '/stream':
            if not hmac.compare_digest(request.cookies.get('android_control', ''), self.cookie):
                raise web.HTTPUnauthorized(text='Mở Android Control từ launcher trên máy tính.')
        if request.method != 'GET' or request.path == '/stream':
            if request.headers.get('Origin') != ORIGIN: raise web.HTTPForbidden(text='Origin không hợp lệ.')
        if request.method == 'POST':
            now = time.monotonic()
            while self.events and now - self.events[0] > 1: self.events.popleft()
            if len(self.events) >= 12: raise web.HTTPTooManyRequests(text='Thao tác quá nhanh, thử lại sau một giây.')
            self.events.append(now)
        try: response = await handler(request)
        except (core.ControlError, ValueError, KeyError) as exc:
            response = web.json_response({'error': str(exc)}, status=400)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = ("default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self' ws://127.0.0.1:17863; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        return response

    async def asset(self, request):
        if request.path not in ASSETS: raise web.HTTPNotFound()
        name, content_type = ASSETS[request.path]
        return web.Response(body=(core.BASE / name).read_bytes(), content_type=content_type)

    async def auth(self, request):
        if not hmac.compare_digest(request.headers.get('X-Launch-Token', ''), self.token):
            raise web.HTTPForbidden(text='Mã mở phiên không hợp lệ.')
        response = web.json_response({'ok': True})
        response.set_cookie('android_control', self.cookie, httponly=True, samesite='Strict', path='/')
        return response

    async def status(self, request):
        found = await asyncio.to_thread(core.devices)
        ready = {d['serial'] for d in found if d['state'] == 'device'}
        saved = core.read_preferences().get('paused_usb')
        if isinstance(saved, dict) and isinstance(saved.get('serial'), str) and isinstance(saved.get('requested_at'), (int,float)):
            self.pause = saved['serial']
            self.pause_started = saved['requested_at']
            self.pause_seen_disconnect = bool(saved.get('saw_disconnect'))
        else: self.pause = None
        if self.pause:
            if self.pause not in ready:
                if not self.pause_seen_disconnect:
                    self.pause_seen_disconnect = True
                    saved['saw_disconnect'] = True
                    core.update_preferences({'paused_usb':saved})
            elif self.pause_seen_disconnect or time.time() - self.pause_started > 25:
                self.pause = None
                core.update_preferences({'paused_usb':None})
        native = []
        for serial, (proc, lease) in list(self.native.items()):
            if proc.poll() is not None:
                lease.close(); del self.native[serial]
            else: native.append(serial)
        return web.json_response({'devices': found, 'native': native,
                                  'stream': self.stream.serial if self.stream else None,
                                  'paused': self.pause, 'disconnected': self.pause_seen_disconnect if self.pause else False})

    async def stop_stream(self):
        stream, self.stream = self.stream, None
        if self.ws and not self.ws.closed: await self.ws.close()
        if stream: await stream.close()

    async def quick_settings(self, request):
        serial=await asyncio.to_thread(core.select,request.query.get('serial'))
        async with self.settings_read_lock:
            cached=self.settings_cache.get(serial)
            ttl=1 if request.query.get('fresh')=='1' else 10
            if cached and time.monotonic()-cached[0]<ttl:
                return web.json_response({'settings':cached[1]})
            state=await asyncio.to_thread(phone_settings.read,serial)
            self.settings_cache[serial]=(time.monotonic(),state)
        return web.json_response({'settings':state})

    async def stop_native(self, serial):
        item = self.native.pop(serial, None)
        if item:
            proc, lease = item
            if proc.poll() is None:
                proc.terminate()
                try: await asyncio.to_thread(proc.wait, 4)
                except subprocess.TimeoutExpired: proc.kill(); await asyncio.to_thread(proc.wait)
            lease.close()

    async def productivity_action(self, request):
        body=await request.json()
        if not isinstance(body,dict): raise ValueError('Yêu cầu không hợp lệ.')
        if self.lock.locked(): raise web.HTTPConflict(text='Đang xử lý thao tác trước đó.')
        async with self.lock:
            serial=await asyncio.to_thread(core.select,body.get('serial'))
            if self.pause==serial: raise ValueError('Bật lại USB debugging trên điện thoại.')
            if request.match_info['operation']=='snapshot':
                result=await asyncio.to_thread(productivity.snapshot,serial)
            else:
                result=await asyncio.to_thread(productivity.step,serial,body.get('step'),body.get('token'))
        return web.json_response(result)

    async def upload(self, request):
        if not request.query.get('serial'): raise ValueError('Chọn điện thoại trước khi chuyển tệp.')
        if self.lock.locked(): raise web.HTTPConflict(text='Đang xử lý thao tác trước đó.')
        async with self.lock:
            serial=await asyncio.to_thread(core.select,request.query['serial'])
            if self.pause==serial: raise ValueError('Bật lại USB debugging trên điện thoại.')
            if request.content_type!='multipart/form-data': raise ValueError('Cần chọn một tệp.')
            if request.content_length and request.content_length>productivity.MAX_FILE+65536:
                raise web.HTTPRequestEntityTooLarge(max_size=productivity.MAX_FILE,actual_size=request.content_length)
            reader=await request.multipart()
            part=await reader.next()
            if part is None or part.name!='file' or not part.filename: raise ValueError('Cần chọn một tệp.')
            remote=productivity.destination(part.filename)
            total=0
            with tempfile.TemporaryDirectory(prefix='android-control-upload-') as temp:
                path=Path(temp)/'payload'
                with path.open('wb') as output:
                    while True:
                        chunk=await part.read_chunk(65536)
                        if not chunk: break
                        total+=len(chunk)
                        if total>productivity.MAX_FILE:
                            raise web.HTTPRequestEntityTooLarge(max_size=productivity.MAX_FILE,actual_size=total)
                        output.write(chunk)
                if not total: raise ValueError('Tệp rỗng.')
                if await reader.next() is not None: raise ValueError('Chỉ chuyển một tệp mỗi lần.')
                # Await completion before deleting the private temporary file, even on disconnect.
                task=asyncio.create_task(asyncio.to_thread(productivity.push,serial,path,remote))
                try: result=await asyncio.shield(task)
                except asyncio.CancelledError:
                    await task
                    raise
            return web.json_response({'ok':True,'path':result,'bytes':total})

    async def window(self, request):
        body = await request.json()
        if not isinstance(body, dict) or body.get('mode') not in ('app', 'chrome'):
            raise ValueError('Chế độ cửa sổ không hợp lệ.')
        # Resolve the fixed local launch command before releasing the current session.
        value = {'port':PORT, 'token':self.token}
        web_launch.browser_command(value, body['mode'])
        if self.lock.locked(): raise web.HTTPConflict(text='Đang xử lý thao tác trước đó.')
        async with self.lock:
            serial = body.get('serial') or ''
            if serial: serial = await asyncio.to_thread(core.select, serial)
            resume = bool(serial and self.stream and self.stream.serial == serial)
            if resume: await self.stop_stream()
            if serial: await self.stop_native(serial)
            await asyncio.to_thread(web_launch.open_dashboard, value, body['mode'], False, serial, resume)
        return web.json_response({'ok':True, 'message':'Đã mở cửa sổ đích. Phiên điều khiển được chuyển sang đó; bạn có thể đóng cửa sổ cũ.'})

    async def action(self, request):
        body = await request.json()
        if not isinstance(body, dict): raise ValueError('Yêu cầu không hợp lệ.')
        serial = await asyncio.to_thread(core.select, body.get('serial'))
        action = request.match_info['action']
        if self.lock.locked(): raise web.HTTPConflict(text='Đang xử lý thao tác trước đó.')
        async with self.lock:
            if self.pause == serial: raise ValueError('Đang tạm tắt USB debugging. Bật lại trực tiếp trên điện thoại.')
            if action == 'open':
                app = body.get('app')
                if app not in core.APPS: raise ValueError('Ứng dụng không nằm trong danh sách mở nhanh.')
                await asyncio.to_thread(core.launch, serial, app)
            elif action == 'settings':
                state=await asyncio.to_thread(phone_settings.apply,serial,body.get('changes'))
                self.settings_cache[serial]=(time.monotonic(),state)
                return web.json_response({'ok':True,'settings':state})
            elif action == 'native':
                if self.stream: await self.stop_stream()
                await self.stop_native(serial)
                lease = core.SessionLease(serial)
                try:
                    cmd = core.scrcpy_command(serial, bool(body.get('screen_off', False)))
                    env = os.environ.copy(); env['ADB'] = core.adb_binary()
                    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    self.native[serial] = (proc, lease)
                except Exception: lease.close(); raise
            elif action == 'stop':
                if self.stream and self.stream.serial == serial: await self.stop_stream()
                await self.stop_native(serial)
            elif action == 'pause':
                if body.get('confirm') is not True: raise ValueError('Cần xác nhận ngắt USB debugging.')
                if self.stream: await self.stop_stream()
                await self.stop_native(serial)
                # Respect another controller's ownership instead of killing it.
                lease = core.SessionLease(serial)
                self.pause, self.pause_started, self.pause_seen_disconnect = serial, time.time(), False
                try:
                    core.update_preferences({'paused_usb':{'serial':serial,'requested_at':self.pause_started,'saw_disconnect':False}})
                    await asyncio.to_thread(core.pause_usb_debugging, serial)
                except core.ControlError:
                    # A successful setting write may close ADB before it acknowledges.
                    return web.json_response({'ok': True, 'message': 'Kết nối có thể đã ngắt. Kiểm tra Gỡ lỗi USB trên điện thoại.'})
                finally: lease.close()
            else: raise web.HTTPNotFound()
        return web.json_response({'ok': True})

    async def stream_socket(self, request):
        serial = await asyncio.to_thread(core.select, request.query.get('serial'))
        if self.pause == serial: raise web.HTTPConflict(text='Đang tạm tắt USB debugging.')
        if self.lock.locked() or self.stream: raise web.HTTPConflict(text='Đã có tab đang điều khiển. Bấm Dừng trước khi chuyển tab.')
        async with self.lock:
            if self.stream: raise web.HTTPConflict()
            await self.stop_native(serial)
            bridge = BrowserBridge(serial)
            self.stream = bridge
            ws = web.WebSocketResponse(heartbeat=15, max_msg_size=20000, compress=False)
            self.ws = ws
        tasks = []
        try:
            await ws.prepare(request)
            meta = await asyncio.wait_for(bridge.start(), 25)
            await ws.send_json(meta)
            tasks = [asyncio.create_task(bridge.frames(ws)), asyncio.create_task(bridge.drain_device_events())]
            events = deque()

            async def controls():
                async for msg in ws:
                    if msg.type != WSMsgType.TEXT: continue
                    now = time.monotonic()
                    while events and now - events[0] > 1: events.popleft()
                    if len(events) > 180: raise ValueError('Thao tác quá nhanh.')
                    events.append(now)
                    value = json.loads(msg.data)
                    if not isinstance(value, dict): raise ValueError('Lệnh không hợp lệ.')
                    await bridge.write(value)

            tasks.append(asyncio.create_task(controls()))
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if not task.cancelled() and task.exception(): raise task.exception()
        except (Exception, asyncio.CancelledError) as exc:
            if not ws.closed:
                with contextlib.suppress(Exception):
                    await ws.send_json({'type': 'error', 'message': str(exc) or 'Phiên điều khiển đã ngắt.'})
        finally:
            for task in tasks:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception): await task
            try: await bridge.close()
            finally:
                if self.stream is bridge: self.stream = None
                if self.ws is ws: self.ws = None
                with contextlib.suppress(Exception): await ws.close()
        return ws

    async def shutdown(self, app):
        await self.stop_stream()
        for serial in list(self.native): await self.stop_native(serial)


async def serve():
    dashboard = Dashboard()
    app = web.Application(middlewares=[dashboard.security], client_max_size=20000)
    app.router.add_post('/auth', dashboard.auth)
    app.router.add_get('/health', lambda _: web.json_response({'service': 'android-control-web', 'version': 1}))
    app.router.add_get('/api/status', dashboard.status)
    app.router.add_get('/api/settings', dashboard.quick_settings)
    app.router.add_post('/api/window', dashboard.window)
    app.router.add_post('/api/productivity/{operation:snapshot|step}', dashboard.productivity_action)
    app.router.add_post('/api/upload', dashboard.upload)
    app.router.add_post('/api/{action}', dashboard.action)
    app.router.add_get('/stream', dashboard.stream_socket)
    for path in ASSETS: app.router.add_get(path, dashboard.asset)
    app.on_shutdown.append(dashboard.shutdown)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, '127.0.0.1', PORT).start()
    core.DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(core.DATA / 'web-session.json', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump({'port': PORT, 'token': dashboard.token, 'pid': os.getpid()}, f)
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    try: await stop.wait()
    finally: await runner.cleanup()


if __name__ == '__main__':
    try: asyncio.run(serve())
    except KeyboardInterrupt: pass
