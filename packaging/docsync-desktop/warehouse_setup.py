#!/usr/bin/env python3
"""First-run folder setup; never copies operator credentials or accounting state."""
import argparse
from pathlib import Path

from docsync_paths import save_workspace_paths, workspace_config, workspace_defaults, workspace_paths


def configure(downloads):
    downloads = Path(downloads).expanduser()
    if not downloads.is_absolute() or not downloads.is_dir():
        raise ValueError('Downloads must be an existing absolute directory.')
    if workspace_config().is_file():
        values = workspace_paths()
        if values['DOCSYNC_DOWNLOADS_SCAN'] and Path(values['DOCSYNC_DOWNLOADS_SCAN']) != downloads:
            raise ValueError('Existing Downloads setting differs. Change it in DocSync Settings explicitly.')
    else:
        defaults = workspace_defaults()
        accounting = Path.home() / 'Documents/DocSync Accounting'
        for directory in (Path(defaults['DOCSYNC_ROOT']), accounting):
            directory.mkdir(parents=True, exist_ok=True)
        values = {**defaults, 'IVAR_DATA': str(accounting), 'DOCSYNC_DOCUMENTS_SCAN': ''}
    values['DOCSYNC_DOWNLOADS_SCAN'] = str(downloads)
    save_workspace_paths(values)
    return values


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--downloads', required=True)
    args = parser.parse_args()
    configure(args.downloads)
    print('DocSync warehouse folders configured. Open Sources to bind browser profiles.')
