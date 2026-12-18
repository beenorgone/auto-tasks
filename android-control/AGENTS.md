# Reusing Android Control

- Read README.md before operating a phone. Prefer `./android-control devices`, `open`, `snapshot`, `tap`, `text`, `key`, `scroll`, and `screenshot` over raw coordinate-based ADB scripts.
- Select the exact USB serial if more than one phone is authorized. Never switch to Wi-Fi or a different phone automatically.
- Obtain a fresh snapshot for every guarded action. Tokens expire after 60 seconds and are one-use. On a changed-screen error, inspect a new snapshot rather than retrying stale coordinates.
- Opening an app is separate from sending a message. Send only when the user has requested sending with a clear recipient and content; verify both in the current UI. Do not send a real test message or automate bulk outreach.
- Ask the user to stop using the phone concurrently before a sequence of UI actions. Stop if the user changes the foreground app. ADB screen checks reduce mistakes but cannot eliminate all races.
- CLI `text` supports one-line ASCII and never Enter. For Vietnamese/Unicode, use the scrcpy clipboard workflow in README.md. Do not silently substitute unaccented text or install a replacement input method.
- Do not reset app storage, sign out, remove offline files or change phone settings as part of connecting/mirroring. Do not bypass Secure Folder, locked screens or capture restrictions.
- Snapshots expose private UI content to the current session. Do not persist or publish message/contact contents. Keep screenshots only when requested for the task; remove temporary diagnostic captures after verification.
- Daily browser launch uses `web_launch.py` and the user's normal Chrome profile. Do not use a Playwright profile as the user-facing app. Browser test automation may run headless separately; explain before opening any visible test browser.
