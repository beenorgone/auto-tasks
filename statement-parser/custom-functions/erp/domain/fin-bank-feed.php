<?php
/**
 * Tài chính — luật thuần của nguồn ngân hàng: khoảng kéo bù, chuẩn hoá API v1, retry và trạng thái độ phủ.
 * Không HTTP, không render, không lưu số tài khoản hoặc API token trong tiến độ.
 *
 * @package ivarvietnam-child
 */
if (!defined('ABSPATH')) { exit; }

const IVAR_FIN_SEPAY_PULL_LIMIT = 100;

/** Bản băm nhận diện số tài khoản ngân hàng (chỉ chữ số, bỏ khoảng trắng / dấu). '' nếu không có số. Hàm thuần. */
function ivar_fin_bank_account_key_hash(string $account_number): string
{
    $digits = preg_replace('/\D+/', '', $account_number) ?? '';

    return strlen($digits) >= 4 ? hash('sha256', 'ivar-fin-acc|' . $digits) : '';
}

/** Parse timestamp giờ Việt Nam chặt, không dùng timezone mặc định của server. */
function ivar_fin_feed_timestamp(string $date): ?int
{
    $d = DateTimeImmutable::createFromFormat('!Y-m-d H:i:s', $date, new DateTimeZone('Asia/Ho_Chi_Minh'));
    return $d && $d->format('Y-m-d H:i:s') === $date ? $d->getTimestamp() : null;
}

/** Format timestamp ngân hàng theo giờ Việt Nam. */
function ivar_fin_feed_date(int $at): string
{
    return (new DateTimeImmutable('@' . $at))->setTimezone(new DateTimeZone('Asia/Ho_Chi_Minh'))->format('Y-m-d H:i:s');
}

/** Chuẩn hoá một giao dịch v1, cả vào/ra; dữ liệu không chặt → lỗi, không coi là một dòng đã xử lý. */
function ivar_fin_sepay_v1_row(array $raw, int $from, int $to)
{
    foreach (['id', 'transaction_date', 'account_number', 'reference_number', 'transaction_content'] as $field) {
        if (isset($raw[$field]) && !is_scalar($raw[$field])) { return new WP_Error('fin_feed_row', 'Trường giao dịch API không hợp lệ.'); }
    }
    $id = (string) ($raw['id'] ?? '');
    $date = (string) ($raw['transaction_date'] ?? '');
    $at = ivar_fin_feed_timestamp($date);
    $in = $raw['amount_in'] ?? null;
    $out = $raw['amount_out'] ?? null;
    if (!preg_match('/^[1-9][0-9]{0,63}$/D', $id) || $at === null || $at < $from || $at > $to
        || !is_numeric($in) || !is_numeric($out) || !is_finite((float) $in) || !is_finite((float) $out)
        || (float) $in < 0 || (float) $out < 0 || (((float) $in > 0) === ((float) $out > 0))
        || !preg_match('/^[0-9 .-]{4,64}$/D', (string) ($raw['account_number'] ?? ''))
        || ivar_fin_bank_account_key_hash((string) ($raw['account_number'] ?? '')) === ''
        || (isset($raw['accumulated']) && (!is_numeric($raw['accumulated']) || !is_finite((float) $raw['accumulated'])))) {
        return new WP_Error('fin_feed_row', 'Giao dịch API thiếu dữ liệu, sai chiều hoặc ngoài khoảng yêu cầu.');
    }
    return [
        'ext_id' => $id, 'txn_at' => $date, 'direction' => (float) $in > 0 ? 'in' : 'out',
        'amount' => round((float) $in > 0 ? (float) $in : (float) $out, 2),
        'bank_ref' => (string) ($raw['reference_number'] ?? ''), 'content' => (string) ($raw['transaction_content'] ?? ''),
        'balance' => isset($raw['accumulated']) ? round((float) $raw['accumulated'], 2) : null,
        // Chỉ dùng trong bộ nhớ để chọn TK; không lưu số TK từ API vào option hoặc log.
        'account_hash' => ivar_fin_bank_account_key_hash((string) $raw['account_number']),
        // Chỉ trong bộ nhớ, cho bên dùng thông báo (EIM chọn site theo TK / tài khoản phụ) — sổ không lưu.
        'account_number' => (string) $raw['account_number'],
        'sub_account'    => is_scalar($raw['sub_account'] ?? null) ? (string) $raw['sub_account'] : '',
        'gateway'        => is_scalar($raw['bank_brand_name'] ?? null) ? (string) $raw['bank_brand_name'] : '',
    ];
}

/** Kiểm response v1 hoàn chỉnh; đạt limit → chia khoảng, không suy tiến độ từ ID lớn nhất. */
function ivar_fin_sepay_v1_page(array $data, int $from, int $to, int $limit = IVAR_FIN_SEPAY_PULL_LIMIT)
{
    if (!in_array($data['status'] ?? null, [200, '200'], true) || !empty($data['error']) || !in_array($data['messages']['success'] ?? null, [true, 1, '1'], true)
        || !isset($data['transactions']) || !is_array($data['transactions']) || array_values($data['transactions']) !== $data['transactions']
        || count($data['transactions']) > $limit) {
        return new WP_Error('fin_feed_response', 'API trả dữ liệu không đầy đủ/hợp lệ; chưa xác nhận độ phủ.');
    }
    $rows = [];
    $seen = [];
    foreach ($data['transactions'] as $raw) {
        $row = is_array($raw) ? ivar_fin_sepay_v1_row($raw, $from, $to) : new WP_Error('fin_feed_row', 'Dòng API không hợp lệ.');
        if (is_wp_error($row)) { return $row; }
        if (isset($seen[$row['ext_id']])) { return new WP_Error('fin_feed_response', 'API lặp ID trong một trang; chưa xác nhận độ phủ.'); }
        $seen[$row['ext_id']] = true;
        $rows[] = $row;
    }
    if (count($rows) === $limit) {
        if ($from >= $to) { return new WP_Error('fin_feed_dense', 'API chạm giới hạn ngay trong một giây. Cần sao kê hoặc nguồn API khác để xác minh khoảng thiếu.'); }
        $mid = $from + intdiv($to - $from, 2);
        return ['split' => [[$from, $mid], [$mid + 1, $to]], 'rows' => []];
    }
    return ['split' => [], 'rows' => $rows];
}

/** Giãn nhịp lỗi; Retry-After dạng số hoặc HTTP date, không chạy trước thời điểm server cho phép. */
function ivar_fin_feed_retry_at(int $now, int $failures, string $header = ''): int
{
    $delay = min(21600, 60 * (2 ** min(8, max(0, $failures - 1))));
    $server = ctype_digit(trim($header)) ? $now + (int) trim($header) : (strtotime($header) ?: 0);
    return max($now + $delay, $server);
}

/** Khởi tạo/chạy tiếp kế hoạch; mỗi TK đổi danh tính hoặc ngày bắt đầu phải quét lại từ mốc đã khai. */
function ivar_fin_feed_plan(array $accounts, array $state, int $now): array
{
    $identities = [];
    $starts = [];
    foreach ($accounts as $a) {
        $id = (int) $a['id'];
        $start = ivar_fin_feed_timestamp($a['pull_from'] . ' 00:00:00');
        $identity = hash('sha256', $a['feed_key_hash'] . '|' . $a['pull_from']);
        $identities[$id] = $identity;
        if (($state['identities'][$id] ?? '') !== $identity) {
            unset($state['covered'][$id], $state['last_transaction'][$id], $state['balances'][$id]);
        }
        $starts[] = max($start, (int) ($state['covered'][$id] ?? $start) - 3 * 86400);
    }
    if (($state['identities'] ?? []) !== $identities) { unset($state['job']); }
    $state['identities'] = $identities;
    if ($starts && empty($state['job'])) {
        $from = min($starts);
        $state['job'] = ['from' => $from, 'to' => $now, 'pending' => [[$from, $now]]];
    }
    return $state;
}

/** Trạng thái TK tách API/độ phủ/giao dịch gần nhất; im lặng không tự coi là mất đồng bộ. */
function ivar_fin_feed_health(array $account, array $state, int $now): array
{
    $id = (int) $account['id'];
    $base = ['key' => 'off', 'label' => 'Chưa bật kéo bù', 'next' => 'Khai nguồn Sepay và ngày bắt đầu để chạy kéo bù.'];
    if (empty($account['pull_from'])) { return $base; }
    if (($account['feed'] ?? '') !== 'sepay' || empty($account['feed_key_hash']) || empty($account['is_active'])) {
        return ['key' => 'error', 'label' => 'Cấu hình chưa đủ', 'next' => 'Kiểm tra trạng thái tài khoản, nguồn Sepay và dấu nhận diện số TK.'];
    }
    if (!empty($state['error'])) {
        return ['key' => 'error', 'label' => 'Kéo bù gặp lỗi', 'next' => (string) $state['error']];
    }
    if (empty($state['last_api_ok']) && !empty($account['pull_configured_at']) && $now - (int) $account['pull_configured_at'] > 7200) {
        return ['key' => 'error', 'label' => 'Chưa chạy được API', 'next' => 'Kiểm tra WP-Cron và API token; chưa có lần API thành công từ khi bật nguồn.'];
    }
    if (empty($state['last_api_ok'])) { return ['key' => 'pending', 'label' => 'Chờ lần chạy đầu', 'next' => 'Kiểm API token v1 ở Cài đặt → Cổng Sepay; cron sẽ thử theo lịch.']; }
    if ($now - (int) $state['last_api_ok'] > 7200) {
        return ['key' => 'error', 'label' => 'API quá hạn', 'next' => 'Kiểm tra WP-Cron, kết nối và API token; có thể tải sao kê trong lúc chờ.'];
    }
    $covered = (int) ($state['covered'][$id] ?? 0);
    if (!empty($state['job']) || !$covered || $now - $covered > 7200) {
        return ['key' => 'pending', 'label' => 'Đang kéo bù', 'next' => 'Giữ nguyên tiến độ; hệ thống tiếp tục từ khoảng chưa hoàn tất.'];
    }
    return ['key' => 'ok', 'label' => 'API đang hoạt động', 'next' => 'Tiếp tục đối chiếu sổ và sao kê; API thành công không chứng minh ngân hàng đã báo đủ.'];
}

/** Đối chiếu dấu TK sao kê với tài khoản đã chọn; thiếu bằng chứng giữ unknown, mâu thuẫn thì chặn. */
function ivar_fin_statement_check_account(array $account, array $check)
{
    if (($check['status'] ?? '') === 'invalid') {
        return new WP_Error('invalid', 'Sao kê có số dư/kỳ/TK mâu thuẫn hoặc ngày giao dịch ngoài kỳ khai. Kiểm file trước khi nhập.');
    }
    $check['account_check'] = 'unknown';
    if (!empty($check['account_hash']) && !empty($account['feed_key_hash'])) {
        if (!hash_equals((string) $account['feed_key_hash'], (string) $check['account_hash'])) {
            return new WP_Error('invalid', 'Số tài khoản trên sao kê không khớp tài khoản đã chọn. Chưa nhập giao dịch.');
        }
        $check['account_check'] = 'matched';
    }
    return $check;
}

/** Liệt kê đúng điều kiện còn thiếu để bật kéo bù; tắt nguồn không bị chặn bởi cấu hình/ngày đã hỏng. */
function ivar_fin_bank_feed_setup_issues(?array $account, bool $enabled, string $from, string $today): array
{
    if (!$account) { return ['account' => 'Không tìm thấy tài khoản. Mở lại trang Tài khoản tiền rồi chọn tài khoản cần kéo bù.']; }
    if (!$enabled) { return []; }
    $issues = [];
    if (empty($account['is_active'])) {
        $issues['inactive'] = 'Tài khoản đang ngưng dùng. Vào Tài khoản tiền, bật “Đang dùng” rồi lưu.';
    }
    if (($account['feed'] ?? '') !== 'sepay') {
        $issues['feed'] = 'Tài khoản chưa chọn nguồn Sepay. Vào Tài khoản tiền → Nguồn giao dịch ngân hàng → Sepay (tự báo về), rồi lưu.';
    }
    if (!preg_match('/^[a-f0-9]{64}$/D', (string) ($account['feed_key_hash'] ?? ''))) {
        $issues['account_number'] = 'Chưa lưu số tài khoản dùng để nhận diện Sepay. Vào Tài khoản tiền, nhập “Số TK nhận diện Sepay / sao kê” rồi lưu. Tên hoặc mã tài khoản có số TK chưa thay cho ô này.';
    }
    $from = trim($from);
    if ($from === '') {
        $issues['date'] = 'Chọn “Bắt đầu quét từ ngày” trước khi bật kéo bù.';
    } elseif (ivar_fin_feed_timestamp($from . ' 00:00:00') === null) {
        $issues['date'] = 'Ngày bắt đầu không hợp lệ. Chọn lại ngày trong ô lịch.';
    } elseif ($from > $today) {
        $issues['date'] = 'Ngày bắt đầu đang ở tương lai. Chọn ngày không sau hôm nay theo giờ Việt Nam.';
    }
    return $issues;
}

/**
 * Độ phủ thông báo Sepay so với sao kê (thuần, plans/sepay-gateway.md §6): theo tài khoản × tháng, CHỈ trong khoảng
 * đã có sao kê của tài khoản đó (ngày sao kê sớm nhất → muộn nhất) — ngoài khoảng đó chưa có gì để so.
 *
 * @param array $days   dòng gom theo ngày: account_id, txn_date (Y-m-d), seen_sepay, seen_statement, n, amount
 * @param array $ranges account_id => ['from' => Y-m-d, 'to' => Y-m-d] khoảng có sao kê
 * @return array<int,array<string,array{stmt:int,stmt_amount:float,with:int,without:int,without_amount:float,sepay_only:int,sepay_only_amount:float}>>
 *         account_id => 'Y-m' => số liệu; `without` = dòng sao kê không có thông báo (Sepay hụt), `sepay_only` = thông
 *         báo không có trên sao kê (nên ≈ 0; có là dấu hiệu cần soát: sai TK, ghép trượt, thông báo lạ)
 */
function ivar_fin_sepay_coverage(array $days, array $ranges): array
{
    $out   = [];
    $blank = ['stmt' => 0, 'stmt_amount' => 0.0, 'with' => 0, 'without' => 0, 'without_amount' => 0.0, 'sepay_only' => 0, 'sepay_only_amount' => 0.0];
    foreach ($days as $d) {
        $aid  = (int) ($d['account_id'] ?? 0);
        $date = (string) ($d['txn_date'] ?? '');
        $r    = $ranges[$aid] ?? null;
        if (!$r || $date < (string) $r['from'] || $date > (string) $r['to']) {
            continue;
        }
        $ym  = substr($date, 0, 7);
        $n   = (int) ($d['n'] ?? 0);
        $amt = (float) ($d['amount'] ?? 0);
        $c   = $out[$aid][$ym] ?? $blank;
        if (!empty($d['seen_statement'])) {
            $c['stmt']        += $n;
            $c['stmt_amount'] += $amt;
            if (!empty($d['seen_sepay'])) {
                $c['with'] += $n;
            } else {
                $c['without']        += $n;
                $c['without_amount'] += $amt;
            }
        } elseif (!empty($d['seen_sepay'])) {
            $c['sepay_only']        += $n;
            $c['sepay_only_amount'] += $amt;
        }
        $out[$aid][$ym] = $c;
    }
    foreach ($out as &$months) {
        krsort($months);
    }
    unset($months);

    return $out;
}

/** Recognize account/period from a statement path without opening any bank document; ambiguous names stay unknown. */
function ivar_fin_statement_name_identity(string $path): array
{
    $out = ['account_hash' => '', 'declared_from' => '', 'declared_to' => ''];
    $name = basename(str_replace('\\', '/', $path));
    if (preg_match('/Saokenhanh-(\d{2})\.(\d{2})\.(\d{4})-(\d{2})\.(\d{2})\.(\d{4})-(\d{4,32})-/i', $name, $m)) {
        if (checkdate((int) $m[2], (int) $m[1], (int) $m[3]) && checkdate((int) $m[5], (int) $m[4], (int) $m[6])) {
            $out = ['account_hash' => ivar_fin_bank_account_key_hash($m[7]),
                'declared_from' => $m[3] . '-' . $m[2] . '-' . $m[1], 'declared_to' => $m[6] . '-' . $m[5] . '-' . $m[4]];
        }
    } elseif (preg_match('/^(\d{6,32})_SAOKE_TK_(20\d{2})(\d{2})(?:(\d{2})-(20\d{2})(\d{2})(\d{2}))?(?!\d)/i', $name, $m)) {
        // ACB export: <account>_SAOKE_TK_YYYYMM or _YYYYMMDD-YYYYMMDD.
        $range = isset($m[4]);
        if (checkdate((int) $m[3], $range ? (int) $m[4] : 1, (int) $m[2]) && (!$range || checkdate((int) $m[6], (int) $m[7], (int) $m[5]))) {
            $from = $m[2] . '-' . $m[3] . '-' . ($range ? $m[4] : '01');
            $out = ['account_hash' => ivar_fin_bank_account_key_hash($m[1]), 'declared_from' => $from,
                'declared_to' => $range ? $m[5] . '-' . $m[6] . '-' . $m[7] : date('Y-m-t', strtotime($from))];
        }
    } else {
        preg_match_all('/(?:\bTK\s*(?:(?:USD|VND)\s*)?|sao[- _]?ke[- _]+)(\d{8,32})(?!\d)/iu', $path, $accounts);
        $numbers = array_values(array_unique($accounts[1]));
        preg_match_all('/(?<!\d)(20\d{2})[-_]?([01]\d)(?:-(\d{2}))?(?!\d)/', $name, $dates, PREG_SET_ORDER);
        if (count($dates) >= 1 && count($dates) <= 2) {
            $ranges = [];
            foreach ($dates as $d) {
                $day = !empty($d[3]) ? (int) $d[3] : 1;
                if (!checkdate((int) $d[2], $day, (int) $d[1])) { return $out; }
                $ranges[] = [$d[1] . '-' . $d[2] . '-' . sprintf('%02d', $day), !empty($d[3])];
            }
            $last = end($ranges);
            $out = ['account_hash' => count($numbers) === 1 ? ivar_fin_bank_account_key_hash($numbers[0]) : '', 'declared_from' => $ranges[0][0],
                'declared_to' => $last[1] ? $last[0] : date('Y-m-t', strtotime($last[0]))];
        }
    }
    if ($out['declared_from'] > $out['declared_to']) { return ['account_hash' => '', 'declared_from' => '', 'declared_to' => '']; }
    return $out;
}

/** Fingerprint the authoritative desktop parser code, never a bank document. */
function ivar_fin_statement_desktop_version(): string
{
    return hash('sha256', hash_file('sha256', __FILE__) . '|'
        . hash_file('sha256', dirname(__DIR__) . '/reports/finance/includes/bank-statement-parser.php'));
}
