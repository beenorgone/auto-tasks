# DocSync Sources 0.1

Chrome Manifest V3 extension for the local DocSync **Nguồn tải** tab.

## Installation and accounts

1. Open `chrome://extensions` in each Chrome Profile, enable **Developer mode**, choose **Load unpacked**, and select this directory containing `manifest.json`.
2. Open/reload `http://127.0.0.1:8787/sources` in that same profile. Give it a useful label in **Kết nối Chrome Profile & cách sử dụng**.
3. Add a source with its account label and exact GHTK shop code (`S…`) or Shopee header login name. A source runs only from its bound profile. Log into the site normally: existing Chrome sessions are reused. The extension never reads/stores passwords, cookies or OTPs.
4. Use a separate Chrome Profile per account on the same site. The extension cannot launch a closed profile from another profile: open DocSync in the named profile first. Do not copy a profile's extension storage to another profile.
5. Choose the downstream destination explicitly. **Workflow hiện tại** sends files to existing behavior (GHTK → EIM/IVAR; Shopee → Theanmarket, subject to existing enabled/credential settings). Choose **Giữ riêng theo nguồn** for accounts whose destination is not configured. Held files are in `<DOCSYNC_ROOT>/.docsync/source-inbox/<source-id>/` and do not enter automatic business workflows.
6. Set the initial GHTK date. Existing historical files are not silently counted as successful acquisition receipts. The first run may reacquire files within the chosen scope.
7. Match Chrome's default download folder to **Downloads** in DocSync Settings. Click **Quét & tải** and keep the Sources tab and runner window open. Do not use the controlled site tabs for other work while running.

One global run at a time limits traffic. Account/shop identity is checked on the export page; a changed login stops the run. GHTK identity comes from chat report filenames/settlement rows. Shopee identity comes from the header login name. Switching shops within a Shopee parent/subaccount is not supported in v0.1: use one fixed shop/login per profile. A minimal browser with independent persistent contexts is a future alternative; v0.1 uses real Chrome profiles.

Source identity (kind, login label, shop, profile, URL, initial date, destination) is immutable. Edit notes, or create a new source and archive the old one when identity changes.

## Acquisition rules

- **GHTK pickup:** read the configured actual report chat and the content `Báo cáo vận hành và dòng tiền ngày DD/MM/YYYY`, match shop and attachment filename, scroll older messages until the initial date is covered, then download exact attachment links. Ignore other chat attachments. The year comes from report-message content. Unsupported older history stops without marking unseen files.
- **GHTK carrier:** open settlement history, select **Tất cả** in the date control, inspect required pages, identify each `BC….S….DDMMYY` session and press only its **Xuất excel** control. Same-day sessions remain separate. Stop at dates older than the configured scope or the final page. Repeated/unsorted pages stop as incomplete.
- **Shopee:** record a baseline from the actual report list, open **Xuất Tất cả Đơn hàng**, select day 1 of the current month through today (Asia/Ho_Chi_Minh), verify the displayed date range, request export, and download only a newly created matching report row absent from that baseline. A stale same-name report is not accepted. Re-export the current month on each request because statuses can change.
- GHTK successful remote keys are never downloaded again for that source. Older gaps remain eligible even when newer files succeed. Batches take at most 31 pending files, oldest first. The displayed latest successful date is informational and does not assert completeness of every older day.
- Shopee exact-byte SHA-256 repeats are logged without passing the same bytes to DocSync again. This is byte deduplication, not normalized spreadsheet-content equality.

## File, ledger and failure boundaries

Chrome staging files are in `<Downloads or DocSync root>/DocSync-Staging/<run-id>/` and remain available for inspection. Receipt acceptance requires a finished safe download, exact staging-directory boundary, regular non-symlink file, expected shop/filename, size at most 32 MiB, stable complete bytes and existing report-header validation. A verified snapshot is atomically published to existing intake or the source holding folder.

The SQLite ledger is `<DOCSYNC_ROOT>/.docsync/sources.sqlite3` (0600). It records profile/source identity, run states and file dates, remote keys, names, byte counts and hashes. No passwords, cookies, raw page content, download URLs or raw browser errors are stored. UI history is bounded to 60 runs and 60 files; historical receipts remain for deduplication. Cancel preserves completed receipts; a vanished runner becomes interrupted after 15 minutes without heartbeat. There is no automatic retry of an uncertain export.

Mutations keep DocSync's loopback Host/Origin/CSRF checks. The extension bridge works only on the Sources page at port 8787. Permissions are limited to storage, tabs, scripting and downloads plus the two source hosts. There is no remote JavaScript, arbitrary recipe/script execution, debugger access, cookie access or native messaging.

CAPTCHA/OTP/login and site UI changes require user action. Ambiguous downloads and report-generation timeouts stop the run. Payment/Shopee click downloads require the exact controlled-page referrer; sites omitting that signal fail closed. The extension does not configure downstream credentials/site mappings or confirm payments.

Recognizable export downloads whose source/referrer cannot be attributed during an active export are kept in `DocSync-Staging/unmatched/<run-id>/`. They are not allowed to fall into loose Downloads and accidentally trigger an existing workflow. Avoid simultaneous manual report downloads during an automated run. Chrome download completion/filename handling follows the [official downloads API](https://developer.chrome.com/docs/extensions/reference/api/downloads).

## Validation

From the repository root:

```sh
python3 -m unittest test_docsync_sources test_doc_sync_app test_docsync_workflows test_docsync_shopee -q
node --test test-docsync-source-adapters.cjs
```

DOM adapter tests require locally available `jsdom`. They use sanitized fixtures to check report-date extraction, shop mismatch, exact export controls, same-day session identity, current-month range verification and exclusion of stale Shopee reports. Authenticated live GHTK/Shopee pages were inspected to obtain selectors; full real downloads through the installed extension still require installation and a supervised first run per profile. This distinction matters: syntax and simulated DOM checks do not prove end-to-end browser downloads.
