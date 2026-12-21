<?php
/** Desktop-only statement extraction using the same parser as Accounting. No database, network or WordPress bootstrap. */
if (PHP_SAPI !== 'cli') { http_response_code(404); exit; }
define('ABSPATH', dirname(__DIR__) . '/');
require ABSPATH . 'custom-functions/erp/domain/fin-bank-feed.php';
require ABSPATH . 'custom-functions/erp/reports/finance/includes/bank-statement-parser.php';
$options = getopt('', ['file:', 'name:', 'version', 'identify:']);
$version = ivar_fin_statement_desktop_version();
try {
    if (array_key_exists('version', $options)) {
        echo json_encode(['protocol' => 'ivar_fin_statement_desktop/v1', 'parser_version' => $version], JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
        exit;
    }
    if (isset($options['identify'])) { echo json_encode(ivar_fin_statement_name_identity((string) $options['identify']), JSON_THROW_ON_ERROR); exit; }
    $path = (string) ($options['file'] ?? '');
    $name = (string) ($options['name'] ?? basename($path));
    $ext = strtolower(pathinfo($name, PATHINFO_EXTENSION));
    if (!is_file($path) || is_link($path) || !is_readable($path) || filesize($path) <= 0 || filesize($path) > 10 * 1024 * 1024
        || !in_array($ext, ['xlsx', 'csv'], true)) {
        throw new RuntimeException('Cần file sao kê XLSX/CSV đọc được, tối đa 10 MB.');
    }
    if (!extension_loaded('mbstring')) { throw new RuntimeException('Desktop cần PHP mbstring để dùng parser Kế toán.'); }
    $sha = hash_file('sha256', $path);
    if ($ext === 'xlsx') {
        if (!class_exists('ZipArchive') || !function_exists('simplexml_load_string')) { throw new RuntimeException('Desktop cần PHP zip và xml để đọc XLSX.'); }
        $zip = new ZipArchive();
        if ($zip->open($path) !== true) { throw new RuntimeException('XLSX không hợp lệ.'); }
        $expanded = 0;
        for ($i = 0; $i < $zip->numFiles; $i++) { $item = $zip->statIndex($i); $expanded += (int) ($item['size'] ?? 0); }
        $zip->close();
        if ($expanded > 40 * 1024 * 1024) { throw new RuntimeException('XLSX giải nén vượt 40 MB.'); }
        $raw = ivar_fin_read_xlsx_rows($path);
    } else { $raw = ivar_fin_bank_statement_rows_from_text((string) file_get_contents($path)); }
    if (!is_array($raw) || count($raw) > 20000) { throw new RuntimeException('Không đọc đủ sao kê hoặc vượt 20.000 dòng.'); }
    $profile = ivar_fin_bank_statement_detect_profile($raw);
    $parsed = $profile !== '' ? ivar_fin_bank_statement_parse($raw, $profile) : [];
    if (empty($parsed['ok'])) { throw new RuntimeException('Chưa nhận diện được mẫu sao kê; cần kế toán kiểm tra.'); }
    $check = $parsed['statement_check'] ?? [];
    if (($check['status'] ?? '') !== 'balanced' || empty($check['account_hash']) || empty($check['declared_from']) || empty($check['declared_to'])) {
        throw new RuntimeException('Sao kê chưa đủ tài khoản/kỳ/số dư cân; cần kế toán kiểm tra.');
    }
    if (!hash_equals($sha, hash_file('sha256', $path))) { throw new RuntimeException('File đổi trong lúc xử lý; đợi bản ổn định.'); }
    echo json_encode(['protocol' => 'ivar_fin_statement_desktop/v1', 'parser_version' => $version,
        'sha256' => $sha, 'profile_key' => $profile, 'statement_check' => $check,
        'transaction_count' => count($parsed['rows']), 'raw_rows' => $raw], JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
} catch (Throwable $error) {
    fwrite(STDERR, json_encode(['error' => $error->getMessage()], JSON_UNESCAPED_UNICODE) . "\n");
    exit(2);
}
