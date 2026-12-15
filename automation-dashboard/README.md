# Local automation dashboard

Open http://127.0.0.1:8795 on this machine. Python 3 standard library only.

Ubuntu app: run `python3 automation-dashboard/install-desktop.py` once after installing the service. Open **Automation Dashboard** / **Tự động hóa trên máy** in Applications. The launcher starts the existing service, waits for readiness and opens a dedicated Chrome/Chromium app window; other desktops fall back to the default browser. No additional browser profile or credentials are created.

Board cards show only the name, unit, status and next scheduled run. Click a card (or use Enter/Space) for the full details and controls in a modal. Escape or **Đóng** closes details. Status continues updating while details are open; control actions retain their separate confirmation dialog.

Shows directly installed user systemd services/timers as a searchable Kanban board, with last systemd result, PID, next trigger, startup configuration and dependencies. Status refreshes every 10 seconds while visible; backend snapshots are cached for 4 seconds. Active services do not prove business-level success.

Start, stop and restart are limited to actual unit files owned by the current user in `~/.config/systemd/user`. Mask symlinks, OS units and the dashboard itself are excluded. No enable/disable or root commands are exposed. Stopping a service does not stop its timer. Stopping a timer does not stop its currently running service. Startup configuration remains unchanged by dashboard controls.

Controls require browser confirmation, same origin and a per-process CSRF token. Requests use fixed subprocess arguments without a shell. The server binds only to loopback and rejects unexpected Host headers. Action requests are recorded in `~/.local/state/automation-dashboard/actions.jsonl` before dispatch. The audit records intent; current systemd state provides the execution result. Environment variables, ExecStart commands and application logs are not exposed.

Run manually: `python3 automation-dashboard/server.py`. Service: `systemctl --user status automation-dashboard.service`. Tests: `cd automation-dashboard && python3 -m unittest -v`.

Scope exclusions are visible in the UI: Chrome extension schedules, ChatGPT/Codex jobs, system cron, Docker, manually started processes and remote website tasks. These require separate adapters and are not reported as stopped. An inactive timer linked to a missing service is flagged for attention; the dashboard does not repair it automatically.
