"""Bounded phone workflows and explicit file transfers; no arbitrary commands."""
import re
import secrets
import time
from pathlib import Path
import core

MAX_FILE = 100 * 1024 * 1024
KEYS = {'home':3, 'back':4, 'recents':187}


def validate_step(step):
    if not isinstance(step, dict) or set(step) != {'kind','value'}:
        raise ValueError('Bước không hợp lệ.')
    kind,value=step['kind'],step['value']
    if kind=='open' and isinstance(value,str) and value in core.APPS: return step
    if kind=='key' and isinstance(value,str) and value in KEYS: return step
    if kind=='inspect' and value=='screen': return step
    raise ValueError('Quy trình chỉ nhận mở app, điều hướng và đọc màn hình.')


def snapshot(serial):
    state=core.ui(serial)
    state['token']=core.remember(state)
    return state


def step(serial, instruction, token):
    validate_step(instruction)
    if instruction['kind']=='inspect': return snapshot(serial)
    # One-use token, <=60 seconds; package AND complete UI fingerprint must match.
    core.guarded_screen(serial,token)
    if instruction['kind']=='open': core.launch(serial,instruction['value'])
    else: core.shell(serial,'input','keyevent',KEYS[instruction['value']])
    time.sleep(.4)
    current=core.ui(serial)
    if instruction['kind']=='open' and current['package']!=core.APPS[instruction['value']]:
        raise core.ControlError('App đích chưa sẵn sàng. Đã dừng; kiểm tra điện thoại.')
    return {'ok':True,'package':current['package']}


def destination(filename):
    # Never interpolate user filenames into a shell command or accept a remote path.
    name=Path(str(filename).replace('\\','/')).name
    name=re.sub(r'[^\w. -]','_',name,flags=re.UNICODE).strip('. ')[:100]
    if not name: name='file'
    return '/sdcard/Download/Android-Control/'+secrets.token_hex(6)+'-'+name


def push(serial, local_path, remote):
    core.shell(serial,'mkdir','-p','/sdcard/Download/Android-Control')
    core.run([core.adb_binary(),'-s',serial,'push',str(local_path),remote],timeout=180)
    return remote.replace('/sdcard/','')
