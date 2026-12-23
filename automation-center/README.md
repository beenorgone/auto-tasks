# Automation Center

Automation Center is the DocSync app (`ivar-document-sync-app.service`, http://127.0.0.1:8787)
with a **Tự động hóa** tab at `/automation`. It replaced the separate Automation Dashboard
(port 8795, `automation-dashboard.service`) on 2026-12-17.

- `automation_center.py` (repo root): discovers user systemd services/timers in
  `~/.config/systemd/user`, classifies them into a Kanban board and performs start/stop/restart.
- `docsync_automations.py`: catalog of flows attached to DocSync; cards of member units carry a
  DOCSYNC tag, and the same catalog feeds the section at the end of the Workflows tab.
- Page: `automation-center.html`, `automation-center.js`, `automation-center.css` (served as
  `/assets/automation.*`).

Safety: controls only touch unit files owned by this user, never enable/disable, and never the app's
own service. Requests need the DocSync session token and a local Host/Origin. Each action is written
to `~/.local/state/automation-dashboard/actions.jsonl` before dispatch. Environment variables,
ExecStart commands and logs are not exposed. Active services do not prove business-level success.

Ubuntu launcher: `python3 automation-center/install-desktop.py` (one-time). It installs
**Automation Center** and removes the old *Automation Dashboard* and *DocSync* entries.

Tests: `python3 -m unittest test_automation_center test_docsync_automations`.
