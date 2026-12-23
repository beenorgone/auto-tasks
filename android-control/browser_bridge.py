"""scrcpy 5.1 video/control transport for the local browser client."""
import asyncio
import os
import secrets
import shlex
import struct
import core


def control_packet(message):
    """Build only the control messages explicitly exposed by the web UI."""
    kind = message.get('type')
    if kind == 'key':
        keys = {'home': 3, 'back': 4, 'recents': 187, 'wake': 224, 'enter': 66, 'backspace': 67,
                'left': 21, 'right': 22, 'up': 19, 'down': 20, 'tab': 61,
                'delete':112, 'select_all':29, 'volume_up':24, 'volume_down':25, 'media_play_pause':85}
        key = keys.get(message.get('key'))
        if key is None: raise ValueError('Phím không được hỗ trợ.')
        meta = 4096 if message.get('key') == 'select_all' else 0
        return b''.join(struct.pack('>BBIII', 0, action, key, 0, meta) for action in (0, 1))
    if kind == 'text':
        text = message.get('text')
        if not isinstance(text,str) or not 1 <= len(text) <= 300 or any(not 32 <= ord(c) <= 126 for c in text):
            raise ValueError('Gõ trực tiếp nhận tối đa 300 ký tự ASCII; dùng paste cho Unicode.')
        raw = text.encode('ascii')
        return struct.pack('>BI',1,len(raw)) + raw
    if kind == 'paste':
        text = message.get('text')
        if not isinstance(text, str) or not text or len(text.encode()) > 16000:
            raise ValueError('Văn bản cần có 1–16000 byte UTF-8.')
        raw = text.encode('utf-8')
        # Explicit clipboard paste, no Enter and no auto-send.
        return struct.pack('>BQBI', 9, 0, 1, len(raw)) + raw
    if kind == 'screen':
        if not isinstance(message.get('on'), bool): raise ValueError('Trạng thái màn hình không hợp lệ.')
        return bytes([10, int(message['on'])])
    # scrcpy v5.1 app/src/control_msg.h: SC_CONTROL_MSG_TYPE_ROTATE_DEVICE.
    if kind == 'rotate': return bytes([11])
    if kind == 'reset': return bytes([17])
    if kind not in ('touch', 'scroll'): raise ValueError('Lệnh không được hỗ trợ.')
    values = [message.get(k) for k in ('x', 'y', 'width', 'height')]
    if any(type(v) is not int for v in values): raise ValueError('Tọa độ không hợp lệ.')
    x, y, width, height = values
    if not (1 <= width <= 1280 and 1 <= height <= 1280 and 0 <= x < width and 0 <= y < height):
        raise ValueError('Tọa độ ngoài khung hình.')
    position = struct.pack('>iiHH', x, y, width, height)
    if kind == 'touch':
        action = message.get('action')
        if type(action) is not int or action not in (0, 1, 2): raise ValueError('Thao tác chạm không hợp lệ.')
        return struct.pack('>BBQ', 2, action, 0) + position + struct.pack('>HII', 0 if action == 1 else 65535, 0, 0)
    dx, dy = message.get('dx', 0), message.get('dy', 0)
    if any(type(v) not in (int, float) or not -16 <= v <= 16 for v in (dx, dy)):
        raise ValueError('Cuộn không hợp lệ.')
    return b'\x03' + position + struct.pack('>hhI', max(-32768, min(32767, int(dx * 2048))),
                                             max(-32768, min(32767, int(dy * 2048))), 0)


class BrowserBridge:
    def __init__(self, serial):
        self.serial = serial
        self.scid = secrets.randbelow(0x7ffffffe) + 1
        self.port = None
        self.proc = None
        self.video = self.control = None
        self.lease = None
        self.close_lock = asyncio.Lock()
        self.remote = f'/data/local/tmp/android-control-{self.scid:08x}.jar'
        self.deployed = False

    async def adb(self, *args):
        return await asyncio.to_thread(core.run, [core.adb_binary(), '-s', self.serial, *args])

    async def start(self):
        await asyncio.to_thread(core.select, self.serial)
        self.lease = core.SessionLease(self.serial)
        jar = core.DATA / 'runtime/scrcpy-server'
        if not jar.is_file(): raise core.ControlError('Thiếu runtime scrcpy 5.1. Chạy install.py.')
        await self.adb('push', str(jar), self.remote)
        self.deployed = True
        raw = await self.adb('forward', 'tcp:0', f'localabstract:scrcpy_{self.scid:08x}')
        self.port = int(raw.strip())
        options = ['5.1', f'scid={self.scid:08x}', 'tunnel_forward=true', 'audio=false',
                   'control=true', 'max_size=1280', 'max_fps=30', 'video_bit_rate=4000000',
                   'video_codec=h264', 'clipboard_autosync=false', 'log_level=error']
        command = 'CLASSPATH=' + shlex.quote(self.remote) + ' ' + shlex.join(
            ['app_process', '/', 'com.genymobile.scrcpy.Server', *options])
        self.proc = await asyncio.create_subprocess_exec(core.adb_binary(), '-s', self.serial, 'shell', command,
                                                        stdout=asyncio.subprocess.DEVNULL,
                                                        stderr=asyncio.subprocess.DEVNULL)
        deadline = asyncio.get_running_loop().time() + 12
        while True:
            try:
                reader, writer = await asyncio.open_connection('127.0.0.1', self.port)
                await asyncio.wait_for(reader.readexactly(1), 1)
                self.video = (reader, writer)
                break
            except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError):
                if 'writer' in locals(): writer.close()
                if self.proc.returncode is not None or asyncio.get_running_loop().time() > deadline:
                    raise core.ControlError('Không mở được luồng video. Kiểm tra Gỡ lỗi USB và mở khóa máy.')
                await asyncio.sleep(.15)
        self.control = await asyncio.open_connection('127.0.0.1', self.port)
        await asyncio.wait_for(reader.readexactly(64), 10)  # Device name, not persisted.
        codec = struct.unpack('>I', await asyncio.wait_for(reader.readexactly(4), 10))[0]
        flags, width, height = struct.unpack('>III', await asyncio.wait_for(reader.readexactly(12), 10))
        if codec != 0x68323634 or not flags & 0x80000000 or not 0 < width <= 1280 or not 0 < height <= 1280:
            raise core.ControlError('Định dạng video không được hỗ trợ.')
        return {'type': 'ready', 'width': width, 'height': height, 'codec': 'h264'}

    async def frames(self, ws):
        reader = self.video[0]
        while True:
            header = await reader.readexactly(12)
            if header[0] & 0x80:
                await asyncio.wait_for(ws.send_bytes(header), 3)
                continue
            size = struct.unpack('>I', header[8:])[0]
            if not 0 < size <= 8 * 1024 * 1024: raise core.ControlError('Gói video không hợp lệ.')
            frame = await reader.readexactly(size)
            await asyncio.wait_for(ws.send_bytes(header + frame), 3)

    async def write(self, message):
        data = control_packet(message)
        if not self.control: raise core.ControlError('Chưa có phiên điều khiển.')
        self.control[1].write(data)
        await asyncio.wait_for(self.control[1].drain(), 3)

    async def drain_device_events(self):
        # Clipboard autosync is disabled; drain ACKs without exposing clipboard data.
        while await self.control[0].read(4096): pass

    async def close(self):
        async with self.close_lock:
            await self._close()

    async def _close(self):
        for stream in (self.video, self.control):
            if stream:
                stream[1].close()
                try: await asyncio.wait_for(stream[1].wait_closed(), 1)
                except (OSError, ConnectionError, asyncio.TimeoutError): pass
        self.video = self.control = None
        if self.proc and self.proc.returncode is None:
            try: await asyncio.wait_for(self.proc.wait(), 2)
            except asyncio.TimeoutError:
                self.proc.terminate()
                try: await asyncio.wait_for(self.proc.wait(), 2)
                except asyncio.TimeoutError: self.proc.kill(); await self.proc.wait()
        if self.port:
            try: await self.adb('forward', '--remove', f'tcp:{self.port}')
            except core.ControlError: pass
            self.port = None
        if self.deployed:
            try: await asyncio.to_thread(core.shell, self.serial, 'rm', self.remote)
            except core.ControlError: pass
            self.deployed = False
        if self.lease: self.lease.close(); self.lease = None
