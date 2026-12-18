"""Match Chromium app windows to our icon on Wayland and X11.

Chromium derives URL app identity from host + path (not port/query/fragment).
See chrome/browser/web_applications/{web_app_helpers.cc,
os_integration/web_app_shortcut_linux.cc} and shell_integration_linux.cc.
"""
import json
import re
from pathlib import Path
import core

APP_PATH='/android-control/'
APP_NAME='127.0.0.1__android-control_'
WM_CLASS=APP_NAME.strip('_')


def desktop_id(profile='Default'):
    if not isinstance(profile,str) or not re.fullmatch(r'[A-Za-z0-9 _-]{1,80}',profile):
        raise ValueError('Invalid Chrome profile directory.')
    return 'chrome-'+APP_NAME+'-'+profile.replace(' ','_')


def register():
    """Register hidden identity aliases; never change Chrome profiles or preferences."""
    applications=Path.home()/'.local/share/applications'
    primary=applications/'android-control.desktop'
    if not primary.exists(): return
    text=primary.read_text()
    if 'web_launch.py' not in text or '--app' not in text: return
    profiles={'Default'}
    for directory in ('google-chrome','chromium'):
        try:
            state=json.loads((Path.home()/'.config'/directory/'Local State').read_text())
            profiles.update(state.get('profile',{}).get('info_cache',{}).keys())
        except (OSError,ValueError,TypeError,AttributeError): pass
    text=re.sub(r'^StartupWMClass=.*\n?','',text,flags=re.MULTILINE)
    text=re.sub(r'^NoDisplay=.*\n?','',text,flags=re.MULTILINE)
    text=text.rstrip()+'\nStartupWMClass='+WM_CLASS+'\n'
    primary.write_text(text)
    for profile in profiles:
        try: identity=desktop_id(profile)
        except ValueError: continue
        alias=applications/(identity+'.desktop')
        alias.write_text(text+'NoDisplay=true\n')
