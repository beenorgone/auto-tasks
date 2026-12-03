#!/usr/bin/env python3
"""Build fresh-machine Ubuntu .deb and Windows NSIS installer from the same explicit payload."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
VERSION = '0.2.0'


def run(args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


def build(output, makensis):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='docsync-warehouse-build-') as temporary:
        stage = Path(temporary)
        archive = stage / 'DocSync-Ubuntu.tar.gz'
        run([ROOT / 'packaging/docsync-ubuntu/build.sh', archive])
        with tarfile.open(archive) as bundle:
            # The archive is generated just above from our explicit local file list.
            bundle.extractall(stage / 'unpacked', filter='data')
        ubuntu_bundle = stage / 'unpacked/DocSync-Ubuntu'
        package = stage / 'deb'
        installed_bundle = package / 'usr/lib/docsync-warehouse/bundle'
        installed_bundle.parent.mkdir(parents=True)
        shutil.copytree(ubuntu_bundle, installed_bundle)
        binaries = package / 'usr/bin'
        binaries.mkdir(parents=True)
        shutil.copy2(ROOT / 'packaging/docsync-desktop/ubuntu/launch', binaries / 'docsync-warehouse')
        applications = package / 'usr/share/applications'
        applications.mkdir(parents=True)
        shutil.copy2(ROOT / 'packaging/docsync-desktop/ubuntu/DocSyncWarehouse.desktop', applications / 'DocSync.desktop')
        docs = package / 'usr/share/doc/docsync-warehouse'
        docs.mkdir(parents=True)
        shutil.copy2(ROOT / 'packaging/docsync-desktop/README.md', docs / 'README.md')
        control = package / 'DEBIAN'
        control.mkdir()
        (control / 'control').write_text(f'''Package: docsync-warehouse
Version: {VERSION}
Section: utils
Priority: optional
Architecture: all
Maintainer: DocSync Operations <operations@localhost>
Depends: python3 (>= 3.10), systemd, dbus-user-session, coreutils, findutils, util-linux, xdg-utils, zenity
Recommends: poppler-utils, tesseract-ocr, tesseract-ocr-eng, tesseract-ocr-vie
Description: DocSync warehouse document and browser acquisition app
 Account-isolated Chrome acquisition for GHTK and Shopee, local document
 routing, receipt logs and the existing DocSync reconciliation workflows.
''')
        # Package contents are world-readable; credentials/state are created later per user with umask 077.
        for path in package.rglob('*'):
            if path.is_dir():
                path.chmod(0o755)
            elif path.suffix == '.sh' or path.name in ('docsync-warehouse', 'docsync', 'ubuntu-launch'):
                path.chmod(0o755)
            else:
                path.chmod(0o644)
        deb = output / f'DocSync-Kho-{VERSION}-Ubuntu.deb'
        run(['dpkg-deb', '--root-owner-group', '--build', package, deb])
        windows = stage / 'windows'
        windows.mkdir()
        for name in ('DocSync.ps1', 'bootstrap-wsl.sh'):
            target = windows / name
            shutil.copy2(ROOT / 'packaging/docsync-desktop/windows' / name, target)
            if name.endswith('.ps1'):
                target.write_text(target.read_text(), encoding='utf-8-sig')
        shutil.copy2(archive, windows / archive.name)
        shutil.copytree(ROOT / 'chrome-extension/docsync-sources', windows / 'chrome-extension/docsync-sources')
        shutil.copy2(ROOT / 'packaging/docsync-desktop/README.md', windows / 'README.md')
        exe = output / f'DocSync-Kho-{VERSION}-Windows-x64-Setup.exe'
        run([makensis, '-WX', '-V2', '-DPAYLOAD=' + str(windows), '-DOUTPUT=' + str(exe),
             ROOT / 'packaging/docsync-desktop/windows/installer.nsi'])
        artifacts = [deb, exe]
        manifest = {'version': VERSION, 'targets': ['Ubuntu 22.04+ desktop', 'Windows 10/11 x64 with WSL 2'],
                    'validation': {'windows_runtime': 'Requires first installation test on actual Windows/WSL; not validated on the Linux build host.'},
                    'artifacts': [{'name': p.name, 'bytes': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for p in artifacts]}
        (output / 'release.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
        (output / 'SHA256SUMS').write_text(''.join(f"{x['sha256']}  {x['name']}\n" for x in manifest['artifacts']))
        shutil.copy2(ROOT / 'packaging/docsync-desktop/README.md', output / 'HUONG-DAN-CAI-DAT.md')
        print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'output/docsync-kho-0.2.0')
    parser.add_argument('--makensis', default=shutil.which('makensis'))
    args = parser.parse_args()
    if not args.makensis:
        parser.error('Provide --makensis with a locally installed NSIS compiler.')
    build(args.output.resolve(), args.makensis)
