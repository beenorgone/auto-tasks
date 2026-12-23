#!/usr/bin/env python3
"""Debounced non-recursive intake watcher with bounded polling and retry."""
from concurrent.futures import ThreadPoolExecutor
import docsync_purchase as PURCHASE
import os
import subprocess
import sqlite3
import time
from pathlib import Path
from docsync_paths import workspace_paths
import docsync_workflows as workflows
import docsync_erp_queue as erp_queue
import docsync_bank_statements as bank_statements

ROOT = Path(__file__).resolve().parent
POLL_SECONDS = 5
SETTLE_SECONDS = 20
COOLDOWN_SECONDS = 60

def snapshot(roots):
    result = {}
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.iterdir():
            if path.name.startswith('.') or path.suffix.lower() in ('.part', '.crdownload', '.tmp') or path.is_symlink():
                continue
            try:
                if path.is_file():
                    stat = path.stat()
                    result[str(path)] = (stat.st_size, stat.st_mtime_ns)
            except FileNotFoundError:
                pass
    return result

class Queue:
    def __init__(self, initial):
        self.previous = initial
        self.pending = False
        self.changed_at = 0
        self.next_run = 0

    def observe(self, current, now):
        if any(self.previous.get(path) != signature for path, signature in current.items()):
            self.pending = True
            self.changed_at = now
        self.previous = current
        return self.pending and now - self.changed_at >= SETTLE_SECONDS and now >= self.next_run

    def complete(self, code, now):
        self.pending = code != 0
        self.next_run = now + COOLDOWN_SECONDS


def main():
    def process_uploads(root, rules):
        if any(rules[key][0] for key in workflows.AUTO_FLOWS):
            workflows.process_one(root)
        bank_statements.process_one(root)
    def current(paths):
        return {**snapshot(PURCHASE.intake_paths(paths=paths)),
                **PURCHASE.snapshot(PURCHASE.purchase_root(paths=paths))}
    previous_paths = workspace_paths()
    queue = Queue(current(previous_paths))
    uploads = ThreadPoolExecutor(max_workers=1, thread_name_prefix='docsync-intake')
    upload = None
    queue_scans = ThreadPoolExecutor(max_workers=1, thread_name_prefix='docsync-company-queue')
    queue_scan = None
    last_error = None
    last_queue_scan = 0
    print('DocSync watcher ready: direct intake (GHTK, Shopee) + purchase dossiers; settle=20s; cooldown=60s', flush=True)
    while True:
        time.sleep(POLL_SECONDS)
        try:
            paths = workspace_paths()
            observed = current(paths)
            if paths != previous_paths:
                previous_paths = paths
                queue = Queue(observed)
            root = Path(paths['DOCSYNC_ROOT'])
            rules = workflows.settings(root)
            if queue_scan is not None and queue_scan.done():
                completed_scan, queue_scan = queue_scan, None
                completed_scan.result()
            if queue_scan is None and time.monotonic() - last_queue_scan >= 30:
                queue_scan = queue_scans.submit(erp_queue.scan, root)
                last_queue_scan = time.monotonic()
            if queue.observe(observed, time.monotonic()) and rules[workflows.LOCAL][0]:
                print('Stable intake change detected; running shared organizer', flush=True)
                code = subprocess.call(['/bin/sh', str(ROOT / 'ivar-documents-organizer.sh'), '--apply-managed-rules', '--no-sync'],
                                       env={**os.environ, **paths})
                queue.complete(code, time.monotonic())
                print(f'Organizer exit={code}; retry={queue.pending}', flush=True)
            if upload is not None and upload.done():
                completed, upload = upload, None
                completed.result()
            if upload is None:
                upload = uploads.submit(process_uploads, root, rules)
            last_error = None
        except (OSError, ValueError, sqlite3.Error) as error:
            if str(error) != last_error:
                print(f'Không đọc được trạng thái DocSync Workflows: {error}', flush=True)
                last_error = str(error)

if __name__ == '__main__':
    main()
