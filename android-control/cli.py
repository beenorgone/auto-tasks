#!/usr/bin/python3
"""Reusable command-line entry point for AI and scripts."""
import argparse
import json
import os
from pathlib import Path
import sys
import core


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--serial', help='USB device serial; required if several phones are connected')
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('devices')
    sub.add_parser('snapshot')
    launch = sub.add_parser('open'); launch.add_argument('app', help='zalo, lark, telegram, settings or package')
    mirror = sub.add_parser('mirror'); mirror.add_argument('--screen-off', action='store_true')
    tap = sub.add_parser('tap'); tap.add_argument('--token', required=True); tap.add_argument('--node', type=int, required=True)
    text = sub.add_parser('text'); text.add_argument('--token', required=True); text.add_argument('value')
    key = sub.add_parser('key'); key.add_argument('--token', required=True); key.add_argument('key', choices=['back', 'home', 'recents'])
    swipe = sub.add_parser('scroll'); swipe.add_argument('--token', required=True); swipe.add_argument('direction', choices=['up', 'down'])
    shot = sub.add_parser('screenshot'); shot.add_argument('output', type=Path)
    args = p.parse_args()
    try:
        if args.command == 'devices':
            print(json.dumps(core.devices(), ensure_ascii=False, indent=2)); return
        serial = core.select(args.serial)
        if args.command == 'snapshot':
            screen = core.ui(serial); screen['token'] = core.remember(screen)
            print(json.dumps(screen, ensure_ascii=False, indent=2))
        elif args.command == 'open':
            print(core.launch(serial, args.app))
        elif args.command == 'mirror':
            os.environ['ADB'] = core.adb_binary()
            cmd = core.scrcpy_command(serial, args.screen_off)
            lease = core.SessionLease(serial)
            os.set_inheritable(lease.fd, True)
            os.execv(cmd[0], cmd)
        elif args.command == 'tap':
            core.tap(serial, args.token, args.node); print('OK')
        elif args.command == 'text':
            core.type_ascii(serial, args.token, args.value); print('OK: composed, no Enter sent')
        elif args.command == 'key':
            core.guarded_screen(serial, args.token)
            core.shell(serial, 'input', 'keyevent', {'back': 4, 'home': 3, 'recents': 187}[args.key]); print('OK')
        elif args.command == 'scroll':
            screen = core.guarded_screen(serial, args.token)
            bounds = [core.center(n) for n in screen['nodes'] if n['bounds']]
            if not bounds: raise core.ControlError('Không có vùng hiển thị để cuộn.')
            x = max(v[0] for v in bounds) // 2
            y = max(v[1] for v in bounds)
            start, end = int(y * .75), int(y * .3)
            if args.direction == 'down': start, end = end, start
            core.shell(serial, 'input', 'swipe', x, start, x, end, 400); print('OK')
        elif args.command == 'screenshot':
            data = core.run([core.adb_binary(), '-s', serial, 'exec-out', 'screencap', '-p'])
            fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as f: f.write(data)
            print(str(args.output.resolve()))
    except (core.ControlError, OSError) as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
