#!/usr/bin/python3
"""Install the phone-only button without changing either debugging flag."""
import argparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import core


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial')
    args=parser.parse_args()
    serial=core.select(args.serial)
    apk=Path(__file__).resolve().parent/'build/USB-Debug.apk'
    if not apk.is_file():raise core.ControlError('Build APK first with build.py.')
    core.run([core.adb_binary(),'-s',serial,'install','--user','0','-r',str(apk)],timeout=60)
    core.shell(serial,'pm','grant','--user','0','local.androidcontrol.debug','android.permission.WRITE_SECURE_SETTINGS')
    core.shell(serial,'cmd','statusbar','add-tile','local.androidcontrol.debug/.DebugTile')
    core.shell(serial,'am','start','-n','local.androidcontrol.debug/.MainActivity')
    print('Installed USB Debug app and quick-settings tile. No debugging flags changed.')


if __name__=='__main__':main()
