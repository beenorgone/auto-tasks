<?php
/**
 * Finance — parser sao kê ngân hàng (§10.5, §10.5.1 của plan).
 *
 * Kỹ thuật đọc .xlsx port từ `vn-einvoice-manager` (`eim_read_xlsx_rows()`),
 * KHÔNG `require` file EIM (theme không phụ thuộc ngược vào plugin — xem lý
 * do ở plan §9). Chỉ tái dùng kỹ thuật, viết lại trong theme.
 *
 * ⚠️ KHÔNG hỗ trợ `.xls` nhị phân cũ (OLE2/BIFF — kiểu VietinBank eFAST xuất
 * ra thực tế): không có thư viện đọc BIFF nào sẵn trong repo (repo không có
 * bước build, không kéo thư viện ngoài), viết parser BIFF từ đầu là việc lớn
 * không tương xứng ở đây. Hướng dẫn người dùng đổi sang xuất `.xlsx`/`.csv`,
 * hoặc mở file bằng Excel/LibreOffice rồi copy-paste dữ liệu vào ô dán text
 * (dùng chung đường dẫn parse-từ-text bên dưới).
 *
 * @package ivarvietnam-child
 */

if (!defined('ABSPATH')) {
    exit;
}

/**
 * Số tiền sao kê ngân hàng: `,` = phân cách nghìn, `.` = phân cách thập phân
 * (`"2,981,096.00"`). KHÁC `eim_cf_num()` của EIM (chuẩn GHTK, chấm = nghìn) —
 * dùng nhầm hàm đó sẽ nhân giá trị lên 100 lần (bẫy #16, plan §10.9).
 */
function ivar_fin_bank_statement_num(string $v): float
{
    $v = trim(str_replace([',', ' '], '', $v));
    return $v === '' || $v === '-' ? 0.0 : (float) $v;
}

/**
 * Chuẩn hoá ngày sao kê về Y-m-d. Chấp nhận dd/mm/yyyy, dd-mm-yyyy, có thể kèm
 * giờ. Trả '' nếu không phải ngày hợp lệ — dùng làm điều kiện NHẬN DIỆN dòng dữ
 * liệu thật (bỏ qua dòng header phụ/dòng tổng xen giữa, xem §10.5.1).
 */
function ivar_fin_bank_statement_parse_date(string $v): string
{
    $v = trim($v);
    if ($v === '') {
        return '';
    }
    if (preg_match('/^(\d{2})[\/\-](\d{2})[\/\-](\d{4})/', $v, $m)) {
        $day = (int) $m[1];
        $mon = (int) $m[2];
        $yr  = (int) $m[3];
        if (checkdate($mon, $day, $yr)) {
            return sprintf('%04d-%02d-%02d', $yr, $mon, $day);
        }
    }
    if (preg_match('/^(\d{4})-(\d{2})-(\d{2})/', $v, $m)) {
        if (checkdate((int) $m[2], (int) $m[3], (int) $m[1])) {
            return $m[1] . '-' . $m[2] . '-' . $m[3];
        }
    }
    return '';
}

/**
 * Đọc .xlsx (sheet đầu) → mảng dòng. Merged cell chỉ có giá trị ở ô đầu vùng —
 * các ô còn lại rỗng (đúng như quan sát thực tế ở mẫu Techcombank, §10.5.1).
 *
 * @return array[]|null null nếu không đọc được.
 */
function ivar_fin_read_xlsx_rows(string $path): ?array
{
    if (!class_exists('ZipArchive')) {
        return null;
    }
    $zip = new ZipArchive();
    if ($zip->open($path) !== true) {
        return null;
    }

    $shared = [];
    $ss     = $zip->getFromName('xl/sharedStrings.xml');
    if ($ss !== false) {
        $xml = @simplexml_load_string($ss);
        if ($xml !== false) {
            foreach ($xml->si as $si) {
                if (isset($si->t)) {
                    $shared[] = (string) $si->t;
                } else {
                    $txt = '';
                    foreach ($si->r as $r) {
                        $txt .= (string) $r->t;
                    }
                    $shared[] = $txt;
                }
            }
        }
    }

    $sheet = $zip->getFromName('xl/worksheets/sheet1.xml');
    if ($sheet === false) {
        for ($i = 0; $i < $zip->numFiles; $i++) {
            $name = $zip->getNameIndex($i);
            if (preg_match('#^xl/worksheets/sheet\d+\.xml$#', (string) $name)) {
                $sheet = $zip->getFromName($name);
                break;
            }
        }
    }
    $zip->close();
    if ($sheet === false) {
        return null;
    }
    $xml = @simplexml_load_string($sheet);
    if ($xml === false) {
        return null;
    }

    $rows = [];
    foreach ($xml->sheetData->row as $row) {
        $cells = [];
        foreach ($row->c as $c) {
            $ref = (string) $c['r'];
            $col = 0;
            if (preg_match('/^([A-Z]+)/', $ref, $m)) {
                foreach (str_split($m[1]) as $ch) {
                    $col = $col * 26 + (ord($ch) - 64);
                }
                $col--;
            } else {
                $col = count($cells);
            }
            $type = (string) $c['t'];
            $v    = isset($c->v) ? (string) $c->v : '';
            if ($type === 's') {
                $v = $shared[(int) $v] ?? '';
            } elseif ($type === 'inlineStr' && isset($c->is->t)) {
                $v = (string) $c->is->t;
            }
            $cells[$col] = $v;
        }
        if ($cells) {
            $max = max(array_keys($cells));
            $out = array_fill(0, $max + 1, '');
            foreach ($cells as $i => $v) {
                $out[$i] = $v;
            }
            $rows[] = $out;
        } else {
            $rows[] = [];
        }
    }
    return $rows;
}

/**
 * Parse text dán (CSV/TSV) — tự dò dấu phân cách bằng đếm tab vs phẩy ở dòng
 * đầu (paste từ Excel luôn ra tab).
 *
 * @return array[]
 */
function ivar_fin_bank_statement_rows_from_text(string $text): array
{
    // Bank exports often start with a one-cell title. Inspect bounded records, respecting quoted commas,
    // instead of guessing the delimiter from that title and treating the actual header as one giant cell.
    $widths = ["\t" => 1, ',' => 1];
    $sample = array_slice(preg_split('/\r\n|\r|\n/', $text, 61) ?: [], 0, 60);
    foreach ($sample as $line) {
        foreach (array_keys($widths) as $candidate) {
            $widths[$candidate] = max($widths[$candidate], count(str_getcsv($line, $candidate)));
        }
    }
    $delimiter = $widths["\t"] >= $widths[','] ? "\t" : ',';

    $rows = [];
    $fh   = fopen('php://temp', 'r+');
    fwrite($fh, $text);
    rewind($fh);
    while (($r = fgetcsv($fh, 0, $delimiter)) !== false) {
        $rows[] = $r;
    }
    fclose($fh);
    return $rows;
}

/**
 * Định nghĩa 4 profile đã khảo sát (plan §10.5.1). `fields` = field logic =>
 * chuỗi cần tìm thấy TRONG một ô của dòng header (không cần khớp index cố
 * định — tự dò cột, kể cả cột rải rác do merge cell như Techcombank).
 *
 * Key hoá theo (bank, export_tool) — VietinBank có 2 profile khác nhau dù
 * cùng ngân hàng (bẫy #17, plan §10.9).
 */
function ivar_fin_bank_statement_profiles(): array
{
    return [
        'acb' => [
            'label'     => 'ACB',
            'signature' => ['BẢNG SAO KÊ GIAO DỊCH', 'Tài khoản định danh'],
            'fields'    => [
                'date'        => 'Ngày giao dịch',
                'debit'       => 'Số tiền rút ra',
                'credit'      => 'Số tiền gửi vào',
                'description' => 'Nội dung giao dịch',
            ],
        ],
        'vietinbank_efast' => [
            'label'     => 'VietinBank — eFAST',
            // CHỈ 1 signature — "Accounting date" từng bị dùng làm needle thứ 2
            // nhưng đó cũng là text xuất hiện ở dòng header tiếng Anh lặp lại của
            // mẫu `vietinbank_branch` → nhận nhầm profile (bắt bằng test, xem
            // tests/test-finance-recording.php nhóm 9).
            'signature' => ['VIETINBANK eFAST'],
            'fields'    => [
                'date'         => 'Ngày hạch toán',
                'debit'        => 'Nợ/',
                'credit'       => 'Có /',
                'description'  => 'Mô tả giao dịch',
                'counterparty' => 'Tên tài khoản đối ứng',
            ],
        ],
        'vietinbank_branch' => [
            'label'     => 'VietinBank — quầy/CN (Sổ phụ)',
            'signature' => ['SAO KÊ CHI TIẾT GIAO DỊCH', 'ACCOUNT STATEMENT'],
            'fields'    => [
                'date'              => ['Ngày hạch toán', 'Ngày giao dịch'],
                'debit'             => 'Nợ',
                'credit'            => 'Có',
                'description'       => 'Mô tả giao dịch',
                'counterparty'      => 'Tên tài khoản đối ứng',
                'counterparty_bank' => 'Ngân hàng đối ứng',
            ],
        ],
        'techcombank' => [
            'label'     => 'Techcombank',
            'signature' => ['NGÂN HÀNG TMCP KỸ THƯƠNG VIỆT NAM'],
            'fields'    => [
                'date'              => 'Ngày giao dịch',
                'debit'             => 'Nợ TKTT',
                'credit'            => 'Có TKTT',
                'description'       => 'Diễn giải',
                'counterparty'      => 'Đối tác',
                'counterparty_bank' => 'NH Đối tác',
            ],
        ],
    ];
}

/**
 * Cột tuỳ chọn của mọi mẫu sao kê: khoá → các chuỗi tiêu đề có thể gặp. Thiếu thì bỏ qua (không làm hỏng mẫu cũ).
 *
 * @return array<string,string[]>
 */
function ivar_fin_bank_statement_optional_fields(): array
{
    return [
        'balance' => ['Số dư', 'Balance'],
        // ACB cuts statement periods by this date; entry_date stays the real transaction date.
        'value_date' => ['Ngày hiệu lực'],
        'ref'     => ['Số tham chiếu', 'Mã tham chiếu', 'Số bút toán', 'Mã giao dịch', 'Số giao dịch', 'Số GD', 'Reference', 'Transaction No'],
    ];
}

/**
 * Dò profile theo signature xuất hiện ở đâu đó trong N dòng đầu. Trả '' nếu
 * không nhận diện được (người dùng chọn tay ở form upload).
 */
function ivar_fin_bank_statement_detect_profile(array $rows): string
{
    $sample = array_slice($rows, 0, 60);
    $joined = '';
    foreach ($sample as $row) {
        $joined .= ' ' . implode(' ', array_map('strval', $row));
    }

    foreach (ivar_fin_bank_statement_profiles() as $key => $profile) {
        foreach ($profile['signature'] as $needle) {
            if (mb_stripos($joined, $needle) !== false) {
                return $key;
            }
        }
    }

    return '';
}

/**
 * Tìm dòng header + map field => cột, bằng cách tìm chuỗi cần thiết ở BẤT KỲ
 * ô nào trong dòng (không theo index cố định — bắt buộc với Techcombank vì
 * cột merge rải rác, §10.5.1).
 *
 * @return array{row_index:int,col_map:array<string,int>}|null
 */
function ivar_fin_bank_statement_find_header(array $rows, array $fields): ?array
{
    foreach ($rows as $row_index => $row) {
        $col_map = [];
        foreach ($fields as $field_key => $needles) {
            foreach ($row as $col_index => $cell) {
                foreach ((array) $needles as $needle) {
                    if ($cell !== '' && mb_stripos((string) $cell, $needle) !== false) {
                        $col_map[$field_key] = $col_index;
                        break 2;
                    }
                }
            }
        }
        if (count($col_map) === count($fields)) {
            return ['row_index' => $row_index, 'col_map' => $col_map];
        }
    }

    return null;
}

/**
 * Parse toàn bộ rows thô theo 1 profile → danh sách giao dịch chuẩn hoá.
 *
 * Không "dừng" ở dòng đầu tiên không hợp lệ — CHỈ BỎ QUA (skip) — vì các mẫu
 * VietinBank quầy có dòng header tiếng Anh lặp lại + dòng "Số dư đầu kỳ" xen
 * giữa header và dữ liệu thật (§10.5.1); dừng sớm sẽ bỏ sót toàn bộ dữ liệu.
 *
 * @return array{ok:bool,error?:string,rows:array,count:int}
 */
function ivar_fin_bank_statement_parse(array $rows, string $profile_key): array
{
    $profiles = ivar_fin_bank_statement_profiles();
    if (!isset($profiles[$profile_key])) {
        return ['ok' => false, 'error' => 'Không nhận diện được mẫu sao kê.', 'rows' => [], 'count' => 0];
    }

    $profile = $profiles[$profile_key];
    $header  = ivar_fin_bank_statement_find_header($rows, $profile['fields']);
    if (!$header) {
        return ['ok' => false, 'error' => 'Không tìm thấy dòng tiêu đề khớp mẫu ' . $profile['label'] . '.', 'rows' => [], 'count' => 0];
    }

    $col_map = $header['col_map'];
    $out     = [];

    // Cột TUỲ CHỌN (không bắt buộc để nhận mẫu): số dư sau giao dịch + mã tham chiếu — để dòng sao kê ghép đúng
    // giao dịch Sepay / lần tải trước (sổ giao dịch ngân hàng) và để đối chiếu số dư. Chỉ dò trong dòng tiêu đề.
    $header_row = (array) ($rows[$header['row_index']] ?? []);
    foreach (ivar_fin_bank_statement_optional_fields() as $field_key => $needles) {
        foreach ($header_row as $col_index => $cell) {
            if (in_array($col_index, $col_map, true)) {
                continue;
            }
            foreach ($needles as $needle) {
                if ((string) $cell !== '' && mb_stripos((string) $cell, $needle) !== false) {
                    $col_map[$field_key] = $col_index;
                    continue 3;
                }
            }
        }
    }

    foreach (array_slice($rows, $header['row_index'] + 1) as $row) {
        $date = ivar_fin_bank_statement_parse_date((string) ($row[$col_map['date']] ?? ''));
        if ($date === '') {
            continue;
        }

        $debit  = ivar_fin_bank_statement_num((string) ($row[$col_map['debit']] ?? ''));
        $credit = ivar_fin_bank_statement_num((string) ($row[$col_map['credit']] ?? ''));
        if ($debit <= 0 && $credit <= 0) {
            continue;
        }

        $description = trim((string) ($row[$col_map['description']] ?? ''));
        $counterparty = isset($col_map['counterparty'])
            ? trim((string) ($row[$col_map['counterparty']] ?? ''))
            : $description; // ACB không có cột đối tác riêng (§10.5.1) — dùng nguyên mô tả.

        if (isset($col_map['counterparty_bank'])) {
            $bank = trim((string) ($row[$col_map['counterparty_bank']] ?? ''));
            if ($bank !== '') {
                $description = trim($description . ' (NH: ' . $bank . ')');
            }
        }

        $parsed = [
            'entry_date'   => $date,
            'direction'    => $debit > 0 ? 'expense' : 'income',
            'amount'       => $debit > 0 ? $debit : $credit,
            'counterparty' => $counterparty,
            'description'  => $description,
        ];
        if (isset($col_map['balance']) && trim((string) ($row[$col_map['balance']] ?? '')) !== '') {
            $parsed['balance'] = ivar_fin_bank_statement_num((string) $row[$col_map['balance']]);
        }
        if (isset($col_map['value_date'])) {
            $value_date = ivar_fin_bank_statement_parse_date((string) ($row[$col_map['value_date']] ?? ''));
            if ($value_date !== '') { $parsed['value_date'] = $value_date; }
        }
        if (isset($col_map['ref'])) {
            $ref = trim((string) ($row[$col_map['ref']] ?? ''));
            if ($ref !== '') {
                $parsed['bank_ref'] = mb_substr($ref, 0, 64);
            }
        }
        $out[] = $parsed;
    }

    return ['ok' => true, 'rows' => $out, 'count' => count($out),
        'statement_check' => ivar_fin_bank_statement_metadata($rows, $out, (int) $col_map['date'], (int) $header['row_index'])];
}

/** Bằng chứng sao kê từ nhãn rõ ràng; không suy số dư đầu/cuối bằng giao dịch đầu/cuối hoặc bịa kỳ phủ. */
function ivar_fin_bank_statement_metadata(array $raw_rows, array $transactions, int $date_column = -1, int $header_index = -1): array
{
    $meta = ['opening' => null, 'closing' => null, 'declared_from' => '', 'declared_to' => '', 'account_hash' => '', 'status' => 'missing', 'difference' => null, 'ambiguous' => false];
    $sample = array_slice($raw_rows, 0, 120, true) + array_slice($raw_rows, -120, null, true);
    $patterns = ['opening' => '(?:Số dư đầu kỳ|Số dư đầu|Opening balance)(?:\s*\/\s*(?:Beginning balance|Opening balance))?',
        'closing' => '(?:Số dư cuối kỳ|Số dư cuối|Closing balance)(?:\s*\/\s*(?:Ending balance|Closing balance))?'];
    foreach ($sample as $row_index => $row) {
        if ((int) $row_index === $header_index || ($date_column >= 0 && ivar_fin_bank_statement_parse_date((string) ($row[$date_column] ?? '')) !== '')) { continue; }
        $cells = array_values(array_map('strval', $row));
        foreach ($cells as $i => $cell) {
            foreach ($patterns as $key => $label) {
                if (!preg_match('/^\s*' . $label . '\s*:?\s*(.*?)\s*$/iu', $cell, $m)) { continue; }
                $value = trim($m[1]);
                if ($value === '') {
                    foreach (array_slice($cells, $i + 1) as $next) { if (trim($next) !== '') { $value = trim($next); break; } }
                }
                // ACB prints a summary table: labels on one row, amounts in the same columns on the next.
                if (trim($m[1]) === '' && !preg_match('/^-?[0-9]/', $value)) {
                    $value = trim((string) (array_values((array) ($raw_rows[$row_index + 1] ?? []))[$i] ?? ''));
                }
                $value = trim((string) preg_replace('/\s*(?:VND|VNĐ|đ|₫)\s*$/iu', '', $value));
                if (!preg_match('/^-?[0-9][0-9.,\sEe+\-]*$/D', $value)) { $meta['ambiguous'] = true; continue; }
                $numeric = preg_replace('/\s+/u', '', $value);
                if (!preg_match('/^-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?(?:[Ee][+\-]?[0-9]{1,3})?$/D', $numeric)) { $meta['ambiguous'] = true; continue; }
                $number = ivar_fin_bank_statement_num($numeric);
                if (!is_finite($number)) { $meta['ambiguous'] = true; continue; }
                if ($meta[$key] !== null && abs($meta[$key] - $number) >= 0.01) { $meta['ambiguous'] = true; }
                $meta[$key] = $number;
            }
        }
        $text = implode(' ', $cells);
        foreach (['declared_from' => '(?:Từ ngày|From date)', 'declared_to' => '(?:Đến ngày|To date)'] as $key => $label) {
            // A prose footnote such as "Từ ngày 21/03/2025, ngân hàng cập nhật mẫu" is not the statement period.
            $period_pair = preg_match('/(?:Từ ngày|From date).*?(?:Đến ngày|To date)/iu', $text);
            if (!$period_pair && !preg_match('/^\s*' . $label . '\s*:/iu', $text)) { continue; }
            if (preg_match('/' . $label . '\s*:?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[\/-]\d{1,2}[\/-]\d{4})/iu', $text, $m)) {
                $date = ivar_fin_bank_statement_parse_date($m[1]);
                if ($date === '' || ($meta[$key] !== '' && $meta[$key] !== $date)) { $meta['ambiguous'] = true; }
                $meta[$key] = $date;
            }
        }
        if (preg_match('/^\s*Tháng\s*:\s*(\d{1,2})\s+Năm\s*:\s*(20\d{2})\s*$/iu', $text, $m) && checkdate((int) $m[1], 1, (int) $m[2])) {
            $first = sprintf('%04d-%02d-01', $m[2], $m[1]);
            foreach (['declared_from' => $first, 'declared_to' => date('Y-m-t', strtotime($first))] as $key => $date) {
                if ($meta[$key] !== '' && $meta[$key] !== $date) { $meta['ambiguous'] = true; }
                $meta[$key] = $date;
            }
        }
        if (preg_match('/(?:^\s*(?:Số tài khoản|Account number)|Sao kê giao dịch Tài khoản số|^\s*Bảng sao kê giao dịch\s*-\s*Số tài khoản\s*\([A-Z]{3}\))\s*:?\s*([0-9][0-9 .-]{3,63})/iu', $text, $m)) {
            $hash = ivar_fin_bank_account_key_hash(trim($m[1]));
            if ($meta['account_hash'] !== '' && $meta['account_hash'] !== $hash) { $meta['ambiguous'] = true; }
            $meta['account_hash'] = $hash;
        }
    }
    if ($meta['declared_from'] !== '' && $meta['declared_to'] !== '' && $meta['declared_from'] > $meta['declared_to']) { $meta['ambiguous'] = true; }
    $movement = 0.0;
    foreach ($transactions as $row) {
        $movement += ($row['direction'] === 'income' ? 1 : -1) * (float) $row['amount'];
        $period_date = $row['value_date'] ?? $row['entry_date'];
        if (($meta['declared_from'] !== '' && $period_date < $meta['declared_from'])
            || ($meta['declared_to'] !== '' && $period_date > $meta['declared_to'])) { $meta['ambiguous'] = true; }
    }
    if ($meta['opening'] !== null && $meta['closing'] !== null) {
        $meta['difference'] = round($meta['opening'] + $movement - $meta['closing'], 2);
        $meta['status'] = abs($meta['difference']) < 0.01 ? 'balanced' : 'difference';
    }
    if ($meta['ambiguous']) { $meta['status'] = 'invalid'; }
    return $meta;
}
