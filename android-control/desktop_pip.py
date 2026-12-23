"""Read GNOME's PiP pinning support; only explicit setup requests installation."""
import os
import re
import shutil
import subprocess
import time

UUID='pip-on-top@rafostar.github.com'
EXTENSION_URL='https://extensions.gnome.org/extension/4691/pip-on-top/'
_cache=None
_cache_at=0


def required():
    return os.environ.get('XDG_SESSION_TYPE')=='wayland' and 'gnome' in os.environ.get('XDG_CURRENT_DESKTOP','').lower()


def status(fresh=False):
    global _cache,_cache_at
    if not required():return {'required':False,'ready':True}
    if not fresh and _cache is not None and time.monotonic()-_cache_at<10:return dict(_cache)
    ready=False
    if shutil.which('gdbus'):
        try:
            result=subprocess.run(['gdbus','call','--session','--dest','org.gnome.Shell.Extensions',
                '--object-path','/org/gnome/Shell/Extensions','--method',
                'org.gnome.Shell.Extensions.GetExtensionInfo',UUID],capture_output=True,text=True,timeout=3)
            # GNOME Shell ExtensionState.ENABLED == 1. Disabled/error is never ready.
            ready=result.returncode==0 and bool(re.search(r"'state': <(?:uint32 )?1(?:\.0)?>",result.stdout))
        except (OSError,subprocess.TimeoutExpired):pass
    _cache={'required':True,'ready':ready,'extension_url':EXTENSION_URL}
    _cache_at=time.monotonic()
    return dict(_cache)


def install():
    if not required():raise RuntimeError('Chỉ cần tiện ích này trên GNOME/Wayland.')
    if status(fresh=True)['ready']:print('PiP pinning is already enabled.');return
    # GNOME downloads the compatible reviewed version and presents its own Install dialog.
    result=subprocess.run(['gdbus','call','--session','--timeout','120','--dest','org.gnome.Shell.Extensions',
        '--object-path','/org/gnome/Shell/Extensions','--method',
        'org.gnome.Shell.Extensions.InstallRemoteExtension',UUID],capture_output=True,text=True)
    for _ in range(20):
        if status(fresh=True)['ready']:
            print('GNOME PiP pinning enabled.');return
        time.sleep(.15)
    if not status(fresh=True)['ready']:
        raise RuntimeError('Chưa bật được PiP on top. Xác nhận Cài đặt trong hộp thoại GNOME, hoặc mở '+EXTENSION_URL)
    print('GNOME PiP pinning enabled.')


if __name__=='__main__':
    import argparse,json
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--install',action='store_true');a=p.parse_args()
    if a.install:install()
    else:print(json.dumps(status(fresh=True),ensure_ascii=False))
