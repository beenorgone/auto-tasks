#!/bin/sh
# Organizer rclone step with ERP Drive zones, against a fake rclone that records its arguments.
# Runs in a temporary HOME; never calls the real rclone.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ORGANIZER="${SCRIPT_DIR}/ivar-documents-organizer.sh"
TMP_HOME=$(mktemp -d "${TMPDIR:-/tmp}/erp-zones-sync-test.XXXXXX")
cleanup() { rm -rf "$TMP_HOME"; }
trap cleanup EXIT INT TERM

mkdir -p "$TMP_HOME/bin" "$TMP_HOME/ivar-data" "$TMP_HOME/state" "$TMP_HOME/Documents/WIP & Reference"
: >"$TMP_HOME/.rclone-filters-gprj"
CALLS="$TMP_HOME/calls"
cat >"$TMP_HOME/bin/rclone" <<'FAKE'
#!/bin/sh
{ printf 'CALL'; for a in "$@"; do printf ' <%s>' "$a"; done; printf '\n'
  for a in "$@"; do f=${a#--filter-from=}; case "$f" in /*) [ -f "$f" ] && sed 's/^/  FILE /' "$f" ;; esac; done; } >>"$RCLONE_CALLS"
FAKE
chmod +x "$TMP_HOME/bin/rclone"
printf 'Working/IVAR/Sources\nWorking/IVAR/QC - x/Service Orders\n' >"$TMP_HOME/zones.txt"

run() {
  : >"$CALLS"
  HOME="$TMP_HOME" PATH="$TMP_HOME/bin:$PATH" RCLONE_CALLS="$CALLS" IVAR_DATA="$TMP_HOME/ivar-data" \
    STATE_DIR="$TMP_HOME/state" DOCSYNC_ERP_ZONES="$TMP_HOME/zones.txt" XDG_CONFIG_HOME="$TMP_HOME/.config" \
    sh "$ORGANIZER" --quiet >/dev/null 2>&1 || true
}
fail() { echo "FAIL: $1"; cat "$CALLS"; exit 1; }

# 1. Nothing migrated: push as before, no exclusion, no pull.
run
[ "$(grep -c '^CALL <copy>' "$CALLS")" -eq 1 ] || fail "push should run once"
grep -q '^CALL <sync>' "$CALLS" && fail "no pull before migrate"
grep -q 'FILE - /' "$CALLS" && fail "no zone excluded before migrate"

# 2. One zone migrated: excluded from push, pulled with a backup dir; the other still pushed.
printf '{"Working/IVAR/QC - x/Service Orders": "2026-12-15"}' >"$TMP_HOME/state/erp-zones-migrated.json"
run
grep -q 'FILE - /Working/IVAR/QC - x/Service Orders/\*\*' "$CALLS" || fail "migrated zone excluded from push"
grep -q 'FILE - /Working/IVAR/Sources/' "$CALLS" && fail "unmigrated zone must still be pushed"
grep -q "^CALL <sync> <beenorgone-gDrive:Working/IVAR/QC - x/Service Orders> <$TMP_HOME/Documents/Drives/gDriveProjects/Working/IVAR/QC - x/Service Orders>.*<--backup-dir>" "$CALLS" \
  || fail "migrated zone pulled with backup dir"
[ "$(grep -c '^CALL <sync>' "$CALLS")" -eq 1 ] || fail "only migrated zone pulled"

# 3. Invalid zones file: no sync at all.
printf 'Working/*\n' >"$TMP_HOME/zones.txt"
run
grep -q '^CALL' "$CALLS" && fail "invalid zones file must skip rclone"

# 4. Another machine: its own remote and folder; an empty remote turns Drive off.
printf 'Working/IVAR/Sources\n' >"$TMP_HOME/zones.txt"
drive() {
  HOME="$TMP_HOME" XDG_CONFIG_HOME="$TMP_HOME/.config" PYTHONPATH="$SCRIPT_DIR" python3 -c 'import sys
from docsync_paths import save_drive_settings
save_drive_settings({"DOCSYNC_RCLONE_REMOTE": sys.argv[1], "DOCSYNC_GDRIVE_LOCAL": sys.argv[2]})' "$1" "$TMP_HOME/Kho Drive"
}
drive kho
run
grep -q "^CALL <copy> <$TMP_HOME/Kho Drive/> <kho:>" "$CALLS" || fail "configured remote and folder used"
drive ''
run
grep -q '^CALL' "$CALLS" && fail "empty remote must skip rclone"

echo "test_erp_zones_sync: OK"
