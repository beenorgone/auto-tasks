#!/bin/sh
# Shell integration test for the managed WIP route phase (--plan-managed-rules /
# --apply-managed-rules) in ivar-documents-organizer.sh. Runs entirely inside a
# temporary HOME so it never touches the real Documents tree or its databases.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ORGANIZER="${SCRIPT_DIR}/ivar-documents-organizer.sh"
WIP_PY="${SCRIPT_DIR}/wip-organizer.py"

TMP_HOME=$(mktemp -d "${TMPDIR:-/tmp}/ivar-managed-routes-test.XXXXXX")
cleanup() { rm -rf "$TMP_HOME"; }
trap cleanup EXIT INT TERM

YEAR_ROOT="${TMP_HOME}/Documents/WIP & Reference"
IVAR_DATA_DIR="${TMP_HOME}/ivar-data"
STATE_DIR_TEST="${TMP_HOME}/state"

mkdir -p "$YEAR_ROOT" "$IVAR_DATA_DIR"

python3 "$WIP_PY" --year-root "$YEAR_ROOT" init >/dev/null

VAT_FILE="iv-company-batch1-20260819-000000.xlsx"
SHOPEE_FILE="orders_2026-07-01_2026-07-31.xlsx"
GHTK_FILE="GHTK_bao_cao_test.xlsx"
RECON_FILE="bien_ban_doi_soat_test.xlsx"
SAOKE_FILE="11090087_SAOKE_TK_202608.pdf"
PLAN_JUNK_LOG="preview-must-not-delete.log"
PLAN_PO_FILE="PO-9988 preview must not move.txt"
PLAN_MO_FILE="MO-9988 production order.txt"
PURCHASE_ZIP="ho so PO9989 - 2026-08-25 - NCC Test.zip"

printf 'vat report' >"${YEAR_ROOT}/${VAT_FILE}"
printf 'shopee report' >"${YEAR_ROOT}/${SHOPEE_FILE}"
printf 'ghtk report' >"${YEAR_ROOT}/${GHTK_FILE}"
printf 'reconciliation report' >"${YEAR_ROOT}/${RECON_FILE}"
printf 'bank statement' >"${YEAR_ROOT}/${SAOKE_FILE}"
printf 'preview junk log' >"${YEAR_ROOT}/${PLAN_JUNK_LOG}"
printf 'preview purchase order' >"${YEAR_ROOT}/${PLAN_PO_FILE}"
printf 'production order' >"${YEAR_ROOT}/${PLAN_MO_FILE}"
python3 - "$YEAR_ROOT/$PURCHASE_ZIP" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1], 'w') as archive:
    archive.writestr('invoice.txt', 'purchase dossier attachment')
PY
PURCHASE_SHA=$(sha256sum "$YEAR_ROOT/$PURCHASE_ZIP" | cut -d' ' -f1)

mkdir -p "${YEAR_ROOT}/Giao vận/GHTK"
printf 'pre-existing file with the same name' >"${YEAR_ROOT}/Giao vận/GHTK/${GHTK_FILE}"

fail() {
  printf 'FAIL: %s\n' "$1" >&2
  exit 1
}

run_organizer() {
  HOME="$TMP_HOME" IVAR_DATA="$IVAR_DATA_DIR" STATE_DIR="$STATE_DIR_TEST" \
    CURRENT_DATE="2026-08-25" \
    sh "$ORGANIZER" --no-sync --quiet "$@"
}

echo "== plan mode: must not move any file =="
run_organizer --plan-managed-rules

[ -f "${YEAR_ROOT}/${VAT_FILE}" ] || fail "plan mode moved VAT file"
[ -f "${YEAR_ROOT}/${SHOPEE_FILE}" ] || fail "plan mode moved Shopee file"
[ -f "${YEAR_ROOT}/${GHTK_FILE}" ] || fail "plan mode moved GHTK file"
[ -f "${YEAR_ROOT}/${RECON_FILE}" ] || fail "plan mode moved reconciliation file"
[ -f "${YEAR_ROOT}/${SAOKE_FILE}" ] || fail "plan mode moved SAOKE file"
[ -f "${YEAR_ROOT}/${PLAN_JUNK_LOG}" ] || fail "plan mode deleted a loose log"
[ -f "${YEAR_ROOT}/${PLAN_PO_FILE}" ] || fail "plan mode moved a non-managed PO file"
[ -f "${YEAR_ROOT}/${PLAN_MO_FILE}" ] || fail "plan mode moved a MO file"
[ -d "${YEAR_ROOT}/Giao vận/GHTK" ] || fail "plan mode renamed a managed folder"
[ -d "${YEAR_ROOT}/Kế toán - tài chính/VAT" ] || fail "initialized VAT destination missing"
[ -d "${YEAR_ROOT}/Giao vận/Shopee" ] || fail "initialized Shopee destination missing"
content=$(cat "${YEAR_ROOT}/Giao vận/GHTK/${GHTK_FILE}")
[ "$content" = "pre-existing file with the same name" ] || fail "plan mode altered pre-existing collision file"
echo "OK: plan mode is read-only"

echo "== apply mode: must move the four files into their AT.* folders =="
run_organizer

[ ! -e "${YEAR_ROOT}/${VAT_FILE}" ] || fail "VAT file still present in year root after apply"
[ ! -e "${YEAR_ROOT}/${SHOPEE_FILE}" ] || fail "Shopee file still present in year root after apply"
[ ! -e "${YEAR_ROOT}/${GHTK_FILE}" ] || fail "GHTK file still present in year root after apply"
[ ! -e "${YEAR_ROOT}/${RECON_FILE}" ] || fail "reconciliation file still present in year root after apply"

[ -d "${YEAR_ROOT}/Giao vận/GHTK" ] || fail "report destination missing"
[ -f "${YEAR_ROOT}/Kế toán - tài chính/VAT/${VAT_FILE}" ] || fail "VAT file not routed to Kế toán - tài chính/VAT"
[ -f "${YEAR_ROOT}/Giao vận/Shopee/${SHOPEE_FILE}" ] || fail "Shopee file not routed to Giao vận/Shopee"
[ -f "${YEAR_ROOT}/Giao vận/GHTK/${RECON_FILE}" ] || fail "reconciliation file not routed to Giao vận/GHTK"
[ -f "${YEAR_ROOT}/Kế toán - tài chính/Sao kê/${SAOKE_FILE}" ] || fail "SAOKE file not routed to Kế toán - tài chính/Sao kê"

content=$(cat "${YEAR_ROOT}/Giao vận/GHTK/${GHTK_FILE}")
[ "$content" = "pre-existing file with the same name" ] || fail "collision overwrote the pre-existing GHTK file"

sha_named=$(find "${YEAR_ROOT}/Giao vận/GHTK" -maxdepth 1 -type f -name "GHTK_bao_cao_test_*.xlsx")
[ -n "$sha_named" ] || fail "colliding GHTK file was not renamed with a SHA-256 suffix"
moved_content=$(cat "$sha_named")
[ "$moved_content" = "ghtk report" ] || fail "SHA-suffixed file does not contain the moved source content"
echo "OK: apply mode routed all four files, collision handled with SHA-256 suffix"

echo "== idempotency: a second apply run must not error or reprocess moved files =="
run_organizer --apply-managed-rules
[ -f "${YEAR_ROOT}/Kế toán - tài chính/VAT/${VAT_FILE}" ] || fail "VAT file missing after second apply run"
echo "OK: second apply run is idempotent"

[ -f "$YEAR_ROOT/$PURCHASE_ZIP" ] || fail "purchase dossier ZIP was moved out of intake"
[ -f "$YEAR_ROOT/Sản xuất/Lệnh sản xuất/$PLAN_MO_FILE" ] || fail "MO file not routed to production work topic"
[ "$(sha256sum "$YEAR_ROOT/$PURCHASE_ZIP" | cut -d' ' -f1)" = "$PURCHASE_SHA" ] || fail "purchase dossier ZIP changed"
[ ! -e "$YEAR_ROOT/Mua hàng - dịch vụ/PO/$PURCHASE_ZIP" ] || fail "purchase dossier ZIP was treated as a PO report"
[ -f "$YEAR_ROOT/Mua hàng - dịch vụ/PO/$PLAN_PO_FILE" ] || fail "standalone PO document was not filed as a report"
echo "OK: purchase dossier ZIP held for review; standalone PO report still routed"

echo "== junk .log cleanup: dry-run preserves, a normal run deletes =="
JUNK_LOG="somesite.com-1755999999999.log"
printf 'junk crawl log' >"${YEAR_ROOT}/${JUNK_LOG}"

run_organizer --dry-run
[ -f "${YEAR_ROOT}/${JUNK_LOG}" ] || fail "dry-run deleted the junk log file"
echo "OK: --dry-run preserves junk .log files"

run_organizer
[ ! -e "${YEAR_ROOT}/${JUNK_LOG}" ] || fail "junk .log file was not deleted on a normal run"
echo "OK: a normal run deletes loose .log files from the year root"

echo "== junk .log cleanup: byte-identical logs must both be deleted, never routed to duplicates/ =="
DUP_LOG_A="sitea.com-1111111111111.log"
DUP_LOG_B="siteb.com-2222222222222.log"
printf 'identical crawl payload' >"${YEAR_ROOT}/${DUP_LOG_A}"
printf 'identical crawl payload' >"${YEAR_ROOT}/${DUP_LOG_B}"

run_organizer
[ ! -e "${YEAR_ROOT}/${DUP_LOG_A}" ] || fail "first byte-identical junk log was not deleted"
[ ! -e "${YEAR_ROOT}/${DUP_LOG_B}" ] || fail "second byte-identical junk log was not deleted"
stray=$(find "${YEAR_ROOT}" -type f -path "*/duplicates/site*.log" 2>/dev/null)
[ -z "$stray" ] || fail "byte-identical junk log was diverted to duplicates/: $stray"
echo "OK: byte-identical junk logs are both deleted outright, none diverted to duplicates/"

echo "== company ACB statements: filed by year/quarter, other accounts untouched =="
ACB_ROOT="${IVAR_DATA_DIR}/ngan hang/sao ke"
mkdir -p "${ACB_ROOT}/2025/quy 4"
for name in 51364767_SAOKE_TK_202611.xlsx 51364767_SAOKE_TK_202512.xlsx 51364767_SAOKE_TK_20260926-20261026.pdf 11090087_SAOKE_TK_202611.xlsx; do
  printf 'statement %s' "$name" >"${YEAR_ROOT}/${name}"
done
run_organizer --plan-managed-rules
[ -f "${YEAR_ROOT}/51364767_SAOKE_TK_202611.xlsx" ] || fail "plan mode moved ACB statement"
run_organizer --apply-managed-rules
[ -f "${ACB_ROOT}/2026/Q4/51364767_SAOKE_TK_202611.xlsx" ] || fail "ACB statement not filed in 2026/Q4"
[ -f "${ACB_ROOT}/2025/quy 4/51364767_SAOKE_TK_202512.xlsx" ] || fail "ACB statement did not reuse the existing quarter folder"
[ -f "${YEAR_ROOT}/Kế toán - tài chính/Sao kê/51364767_SAOKE_TK_20260926-20261026.pdf" ] || fail "cross-quarter statement was not left to the shared rule"
[ -f "${YEAR_ROOT}/Kế toán - tài chính/Sao kê/11090087_SAOKE_TK_202611.xlsx" ] || fail "unreadable personal statement was not left for review"
printf 'different content' >"${YEAR_ROOT}/51364767_SAOKE_TK_202611.xlsx"
run_organizer --apply-managed-rules
[ "$(cat "${ACB_ROOT}/2026/Q4/51364767_SAOKE_TK_202611.xlsx")" = "statement 51364767_SAOKE_TK_202611.xlsx" ] || fail "archived ACB statement was overwritten"
[ -f "${YEAR_ROOT}/51364767_SAOKE_TK_202611.xlsx" ] || fail "colliding ACB statement was lost"
echo "OK: company ACB statements filed by quarter without overwriting"

echo "== personal accounts: private archive, never the company one =="
PRIVATE_ROOT="${TMP_HOME}/Private/ngan hang/sao ke"
python3 - "$YEAR_ROOT" <<'PY'
import sys, zipfile
def book(name, rows):
    cells = ''.join('<row>' + ''.join(f'<c t="inlineStr"><is><t>{v}</t></is></c>' for v in row) + '</row>' for row in rows)
    with zipfile.ZipFile(f'{sys.argv[1]}/{name}', 'w') as archive:
        archive.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + cells + '</sheetData></worksheet>')
tcb = lambda account: [['Từ ngày/ From: ', '28/07/2026', ' Đến ngày/ To: ', '26/08/2026'], ['Số tài khoản/ Account no.:', account]]
book('11090087_SAOKE_TK_202610.xlsx', [['Chủ tài khoản: NGUYEN VAN A']])
book('SaoKeTK_28072026_26082026.xlsx', tcb('19073007554018'))
book('SaoKeTK_01072026_31072026.xlsx', tcb('99999999999'))
book('Saokenhanh-01.10.2026-31.10.2026-107887962276-0.xlsx', [['Kính gửi quý khách hàng: NGUYEN VAN A']])
book('8700507_SAOKE_TK_202610.xlsx', [['Chủ tài khoản: CONG TY TNHH B']])
PY
run_organizer
[ -f "${PRIVATE_ROOT}/2026/Q4/11090087_SAOKE_TK_202610.xlsx" ] || fail "personal ACB statement not filed"
[ -f "${PRIVATE_ROOT}/2026/Q3/SaoKeTK_28072026_26082026.xlsx" ] || fail "personal Techcombank statement not filed"
[ -f "${PRIVATE_ROOT}/2026/Q4/Saokenhanh-01.10.2026-31.10.2026-107887962276-0.xlsx" ] || fail "personal VietinBank statement not filed"
[ -f "${YEAR_ROOT}/Kế toán - tài chính/Sao kê/SaoKeTK_01072026_31072026.xlsx" ] || fail "unlisted account was not left for review"
[ -f "${YEAR_ROOT}/Kế toán - tài chính/Sao kê/8700507_SAOKE_TK_202610.xlsx" ] || fail "company-held statement entered the private archive"
echo "OK: personal statements filed privately"

echo "== Saokenhanh statements keep their year folder =="
VTB="Saokenhanh-01.11.2026-30.11.2026-113600098383-0.xlsx"
printf 'vietinbank' >"${YEAR_ROOT}/${VTB}"
run_organizer
[ -f "${ACB_ROOT}/2026/${VTB}" ] || fail "Saokenhanh statement routing changed"
echo "OK: Saokenhanh routing unchanged"

echo "ALL MANAGED ROUTE INTEGRATION CHECKS PASSED"

echo "== inbox routing: nested intake reports use canonical destinations =="
mkdir -p "${YEAR_ROOT}/00_INBOX/import-batch"
printf 'new inbox report' >"${YEAR_ROOT}/00_INBOX/import-batch/GHTK_inbox.xlsx"
run_organizer --plan-managed-rules
[ -f "${YEAR_ROOT}/00_INBOX/import-batch/GHTK_inbox.xlsx" ] || fail "preview moved inbox source"
run_organizer
[ -f "${YEAR_ROOT}/Giao vận/GHTK/GHTK_inbox.xlsx" ] || fail "inbox report not routed"
[ ! -e "${YEAR_ROOT}/00_INBOX/import-batch/GHTK_inbox.xlsx" ] || fail "inbox source still present"
echo "OK: nested inbox report routed to canonical target"
