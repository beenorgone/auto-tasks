# GHTK payment backfill in Chrome

Plan and implementation: reuse Sources, its profile binding, run lease and verified
file receipts. Add a fixed date task to that ledger, read EIM through the same
Chrome session, process the complete manifest sequentially, and verify interruption,
deduplication and completion with focused tests. No scheduler or separate agent.

## Use

In DocSync → Nguồn tải, the payment source has a one-time backfill card for
December of the preceding year through December of the current year. The saved
dates stay fixed. Only files already issued on the day of execution are eligible.
Creating the card does not launch Chrome or download anything. Click **Bắt đầu**
in the bound Chrome profile, signed into both GHTK and EIM. Keep DocSync and its
runner window open. Interrupted tasks offer **Tiếp tục phần còn thiếu**; a completed
task cannot start again. Existing source dates and ordinary 31-file runs stay intact.

Requires DocSync Sources extension 0.2.5. Reload it at chrome://extensions and
reload the Sources page after upgrading. The added host permission reads the
carrier file table on ivarvietnam.com; it never clicks EIM business actions.

## File checks and traffic

- Read all EIM carrier table pages once per attempt; assert actual page numbers,
  reject active filters, repeated pages, changing page counts and login pages.
  Cache exact original filenames for that attempt. Never infer missing files from
  incomplete EIM coverage.
- Select the largest page size offered by EIM and GHTK before scanning. Preserve
  EIM's selected page-size query during all pagination; when GHTK offers no size
  selector, keep its fixed page size. If the optional GHTK size control is disabled,
  ambiguous or cannot be verified, report its precise warning and continue at the
  current size, still scanning every page. Login, throttling and coverage failures
  in the actual monthly scan remain fatal. Support native selects and numeric
  custom dropdown options revealed by the page-size control.
  EIM page-size links may omit `eim_step`; normalize that same-page carrier URL
  to `files`. Invalid size links retain the current URL and emit a warning; never
  follow them. EIM authentication and full-inventory checks still fail closed.
  Only visible login forms/password fields or an actual login URL indicate an
  authentication stop. Hidden theme login widgets do not invalidate a signed-in
  table. Unexpected routes produce a separate route error; diagnostics include
  only origin, pathname and the known EIM view, never arbitrary query parameters.
- Filter GHTK by one calendar month at a time, from December of the previous year
  to the current month. Use the visible “Tùy chọn khoảng thời gian” day-grid modal:
  read its month heading, move its previous/next arrows, select day 1 and the last
  eligible day, verify the selection changes and click “Xác nhận”. There are no
  date inputs in this modal. Verify both calendar endpoints before applying
  the filter; reject sessions outside that month. Scan all its pages, export in
  ascending date order, and confirm every receipt/skip before marking that month
  complete. Only then advance to the next month. An empty month requires the
  visible empty state. Keep a three-second pause between page changes. Unlike
  ordinary source runs, do not truncate at 31 files.
- GHTK exposes the authoritative export filename when the browser receives the
  download. Cancel an attributed download immediately if its exact filename was
  seen on EIM; record a filename match, not proof of identical content. The export
  request still occurs, and some bytes may already have arrived. No such file is
  handed to DocSync. Failed cancellation stops the run rather than assuming a skip.
- Wait at least 20 seconds between exports and three minutes after every ten
  exports. These are load limits, not a guarantee of acceptance by GHTK. Stop on
  visible CAPTCHA/throttling or download errors; do not automatically retry.
- Backfill resumes reuse verified local receipts and recheck earlier EIM skips
  against the fresh EIM inventory. Completed months have a persistent ledger, and
  resumes start at the first incomplete month. Unreceived files remain eligible. Limits of
  500 GHTK pages, 2,000 manifest entries and 20,000 EIM names fail visibly.
- A new export tab at `cache.giaohangtietkiem.vn/undefined` stops the run with a
  source-file error immediately. It is not a successful download and is never
  automatically retried.
- New validated files use the selected source's existing handoff/workflow settings.
  No setting is enabled or changed by creating or starting the task.

## Verification

`python3 -m unittest test_docsync_sources test_doc_sync_app -q`

`node --test test-docsync-source-adapters.cjs`

`node --test test-docsync-source-bridge.cjs`

Tests cover monthly ordering and scope, no manifest truncation, required EIM
coverage, exact skip authorization, interruption/resumption, duplicate start
prevention, EIM page assertions, cancellation and throttling. Live authenticated
GHTK export acceptance is performed by the user clicking Bắt đầu in Chrome.

Both injected source and EIM adapters return explicit success/error envelopes to the runner.
This preserves specific failure codes on Chrome versions that otherwise omit
exceptions from executeScript results.

The page bridge catches both synchronous invalidated-context exceptions and
rejected runtime messages. Failed start requests restore the previous run binding;
the rejected run cannot send file receipts through the bridge. Reloading the
extension still requires reloading the DocSync page to replace its old content script.
