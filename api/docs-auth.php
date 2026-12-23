<?php
// Общий вход по пин-кодам для служебных страниц agregatory.pro:
// /dokumenty (api/docs.php) и раздел «Заявки» (api/crm.php).
// Пин-коды одни и те же, сменённые хранятся в api/data/docs/users.json.
// Файл, который подключает этот, сам определяет функцию out($code, $data).

// Кабинеты. Пин-кодов и их отпечатков в коде нет (с 12.11.2026): свой пин-код каждого хранится только
// на хостинге (api/data/docs/users.json), временный выдаёт бот заявок командой /pin в личном чате.
// all = видит весь журнал; tpl = прежняя папка шаблонов (до переезда в api/data/docs/tpl/).
const DOCS_USERS = [
    ['id' => 'alisa', 'name' => 'Алиса', 'all' => true, 'tpl' => ''],
    ['id' => 'yuri', 'name' => 'Юрий', 'all' => true, 'tpl' => 'yuri/', 'admin' => true],
    ['id' => 'lilia', 'name' => 'Лиля', 'all' => false, 'tpl' => 'lilia/'],
];
$USER = null;
$TK = '';          // ключ шаблонов: первый пин-код кабинета (шаблоны зашифрованы им)
$MUST_CHANGE = false;

// Свои пин-коды: после первого входа человек меняет выданный пин на свой.
// Хранятся на хостинге (api/data/docs/users.json, закрыто от чтения): хеш нового пина и ключ шаблонов.
function pins_file() { return __DIR__ . '/data/docs/users.json'; }
function pins_read() { return @json_decode((string)@file_get_contents(pins_file()), true) ?: []; }
function pins_write($p) { @file_put_contents(pins_file(), json_encode($p, JSON_UNESCAPED_UNICODE), LOCK_EX); }

// --- Защита от подбора пин-кода: 5 ошибок за час с одного адреса ----------
function client_ip() {
    // Адрес берём только из того, что выставляет сам хостинг: настоящий адрес соединения,
    // а если запрос пришёл через внутренний прокси хостинга — X-Real-IP или последний адрес
    // в X-Forwarded-For (его дописывает прокси). Первый адрес из X-Forwarded-For присылает
    // посетитель, по нему считать ошибки входа нельзя.
    $pub = fn($ip) => (bool)filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE);
    $ra = trim((string)($_SERVER['REMOTE_ADDR'] ?? ''));
    if ($pub($ra)) return substr($ra, 0, 64);
    $real = trim((string)($_SERVER['HTTP_X_REAL_IP'] ?? ''));
    if ($pub($real)) return substr($real, 0, 64);
    $xff = array_map('trim', explode(',', (string)($_SERVER['HTTP_X_FORWARDED_FOR'] ?? '')));
    $last = (string)end($xff);
    if ($pub($last)) return substr($last, 0, 64);
    return substr($ra !== '' ? $ra : 'unknown', 0, 64);
}
function fails_file() { return __DIR__ . '/data/docs/fails.json'; }
function too_many_fails() {
    $f = @json_decode((string)@file_get_contents(fails_file()), true) ?: [];
    $ip = client_ip();
    $list = array_filter($f[$ip] ?? [], fn($t) => $t > time() - 3600);
    if (count($list) >= 5) return true;
    // Общий предел на кабинет: больше 60 ошибок за час со всех адресов — вход закрыт для всех до конца часа.
    $all = 0;
    foreach ($f as $ts) foreach ((array)$ts as $t) if ($t > time() - 3600) $all++;
    return $all >= 60;
}
function note_fail() {
    $f = @json_decode((string)@file_get_contents(fails_file()), true) ?: [];
    $ip = client_ip();
    $f[$ip] = array_values(array_filter($f[$ip] ?? [], fn($t) => $t > time() - 3600));
    $f[$ip][] = time();
    @file_put_contents(fails_file(), json_encode($f), LOCK_EX);
}
// --- Шаблоны договоров: с 12.11.2026 переезжают в закрытую папку хостинга ---------
// Раньше шаблон лежал в открытом коде, зашифрованный выданным пин-кодом (короткий ключ).
// Теперь сайт сам, один раз для каждого кабинета, перекладывает шаблоны в api/data/docs/tpl/<кабинет>/
// под длинным случайным ключом, который хранится только на хостинге (api/data/docs/tplkeys.json).
function tpl_keys_file() { return __DIR__ . '/data/docs/tplkeys.json'; }
function tpl_keys() { return @json_decode((string)@file_get_contents(tpl_keys_file()), true) ?: []; }
function tpl_dir($id) { return __DIR__ . '/data/docs/tpl/' . $id; }
function tpl_key($id) { return (string)(tpl_keys()[$id]['k'] ?? ''); }
function tpl_dec($raw, $password) {
    if (strlen($raw) < 48 || substr($raw, 0, 4) !== 'AGD1') return false;
    $key = hash_pbkdf2('sha256', $password, substr($raw, 4, 16), 200000, 32, true);
    return openssl_decrypt(substr($raw, 32, -16), 'aes-256-gcm', $key, OPENSSL_RAW_DATA, substr($raw, 20, 12), substr($raw, -16), 'agregatory-docs');
}
function tpl_enc($plain, $password) {
    $salt = random_bytes(16); $nonce = random_bytes(12); $tag = '';
    $key = hash_pbkdf2('sha256', $password, $salt, 200000, 32, true);
    $ct = openssl_encrypt($plain, 'aes-256-gcm', $key, OPENSSL_RAW_DATA, $nonce, $tag, 'agregatory-docs', 16);
    return $ct === false ? false : 'AGD1' . $salt . $nonce . $ct . $tag;
}
// Перекладывает шаблоны одного кабинета. $oldKey = прежний ключ шаблонов (выданный пин-код).
function tpl_migrate($u, $oldKey) {
    if ($oldKey === '' || tpl_key($u['id']) !== '') return tpl_key($u['id']) !== '';
    $files = glob(__DIR__ . '/docs/' . $u['tpl'] . '*.docx.enc') ?: [];
    if (!$files) return false;
    $k = bin2hex(random_bytes(32));
    $out = [];
    foreach ($files as $f) {
        $plain = tpl_dec((string)file_get_contents($f), $oldKey);
        if ($plain === false || substr($plain, 0, 2) !== 'PK') return false; // ключ не подошёл: ничего не трогаем
        $enc = tpl_enc($plain, $k);
        if ($enc === false) return false;
        $out[basename($f)] = $enc;
    }
    $dir = tpl_dir($u['id']);
    if (!is_dir($dir)) @mkdir($dir, 0750, true);
    foreach ($out as $name => $enc) if (@file_put_contents($dir . '/' . $name, $enc, LOCK_EX) === false) return false;
    $keys = tpl_keys();
    $keys[$u['id']] = ['k' => $k, 'at' => date('c'), 'files' => array_keys($out)];
    return @file_put_contents(tpl_keys_file(), json_encode($keys, JSON_UNESCAPED_UNICODE), LOCK_EX) !== false;
}
// --- Замена шаблона договора -------------------------------------------------
// Кабинеты, у которых есть шаблон с таким именем (ip, ooo) в закрытой папке
function tpl_targets($name) {
    $r = [];
    foreach (DOCS_USERS as $u) {
        $f = tpl_dir($u['id']) . '/' . $name . '.docx.enc';
        if (tpl_key($u['id']) !== '' && is_file($f)) $r[$u['id']] = $f;
    }
    return $r;
}
// Ставит новый шаблон во все кабинеты: шифрует ключом каждого, прежний оставляет рядом как копию (.bak-дата).
// Сначала шифрует и проверяет для всех, потом пишет: либо все, либо никто. Возвращает ['users'=>…, 'backup'=>…] или строку с ошибкой.
function tpl_put_all($name, $plain) {
    if (!in_array($name, ['ip', 'ooo'], true)) return 'Неизвестный шаблон';
    if (substr($plain, 0, 2) !== 'PK' || strpos($plain, 'word/document.xml') === false) return 'Это не файл Word (.docx)';
    $targets = tpl_targets($name);
    if (!$targets) return 'Шаблоны ещё не переехали в закрытую папку';
    $ready = [];
    foreach ($targets as $id => $f) {
        $enc = tpl_enc($plain, tpl_key($id));
        if ($enc === false || tpl_dec($enc, tpl_key($id)) !== $plain) return 'Не удалось зашифровать шаблон';
        $ready[$id] = $enc;
    }
    $stamp = date('Ymd-His');
    foreach ($targets as $id => $f) if (!@copy($f, $f . '.bak-' . $stamp)) return 'Не удалось сохранить копию прежнего шаблона';
    foreach ($targets as $id => $f) {
        if (@file_put_contents($f . '.new', $ready[$id], LOCK_EX) === false || !@rename($f . '.new', $f)) return 'Не удалось записать шаблон: ' . $id;
    }
    return ['users' => array_keys($targets), 'backup' => $stamp];
}
// Новый шаблон приезжает с выкладкой (api/tpl-new/ip.docx.box, ooo.docx.box). Репозиторий выкладки открытый,
// поэтому файл зашифрован открытым ключом хостинга: расшифровать его может только сам хостинг.
// Пара ключей создаётся здесь же один раз, закрытый ключ лежит только в api/data/docs/ и никуда не уходит.
function tpl_box_key_file() { return __DIR__ . '/data/docs/tpl-box.pem'; }
function tpl_box_public() {
    $f = tpl_box_key_file();
    if (!is_file($f)) {
        $res = @openssl_pkey_new(['private_key_bits' => 3072, 'private_key_type' => OPENSSL_KEYTYPE_RSA]);
        if (!$res || !@openssl_pkey_export($res, $pem)) return '';
        if (!is_dir(dirname($f))) @mkdir(dirname($f), 0750, true);
        if (@file_put_contents($f, $pem, LOCK_EX) === false) return '';
        @chmod($f, 0600);
    }
    $key = @openssl_pkey_get_private((string)@file_get_contents($f));
    $d = $key ? openssl_pkey_get_details($key) : null;
    return (string)($d['key'] ?? '');
}
// Формат: 'AGB1' | длина ключа 2 байта | ключ AES, зашифрованный RSA-OAEP | nonce 12 байт | шифртекст | тег 16 байт
function tpl_box_open($raw) {
    if (strlen($raw) < 64 || substr($raw, 0, 4) !== 'AGB1') return false;
    $n = unpack('n', substr($raw, 4, 2))[1];
    $priv = @openssl_pkey_get_private((string)@file_get_contents(tpl_box_key_file()));
    if (!$priv || !@openssl_private_decrypt(substr($raw, 6, $n), $k, $priv, OPENSSL_PKCS1_OAEP_PADDING) || strlen($k) !== 32) return false;
    $rest = substr($raw, 6 + $n);
    return openssl_decrypt(substr($rest, 12, -16), 'aes-256-gcm', $k, OPENSSL_RAW_DATA, substr($rest, 0, 12), substr($rest, -16), 'agregatory-tpl-box');
}
// Ставит приехавшие шаблоны. Каждый файл ставится один раз (по отпечатку), поэтому «вернуть прежний» в кабинете не затирается.
function tpl_install_incoming() {
    $log = [];
    $stateFile = __DIR__ . '/data/docs/tpl-installed.json';
    $state = @json_decode((string)@file_get_contents($stateFile), true) ?: [];
    foreach (['ip', 'ooo'] as $name) {
        $f = __DIR__ . '/tpl-new/' . $name . '.docx.box';
        if (!is_file($f)) continue;
        $raw = (string)file_get_contents($f);
        $sha = hash('sha256', $raw);
        if (($state[$name]['sha'] ?? '') === $sha) continue;
        if (!tpl_targets($name)) continue; // шаблоны ещё не переехали: попробуем в следующий раз
        $plain = tpl_box_open($raw);
        $r = $plain === false ? 'не удалось расшифровать приехавший файл' : tpl_put_all($name, $plain);
        if (is_array($r)) {
            $state[$name] = ['sha' => $sha, 'at' => date('c'), 'users' => $r['users'], 'backup' => $r['backup']];
            $log[] = 'шаблон ' . $name . ' обновлён: ' . implode(', ', $r['users']);
        } else {
            // ошибку запоминаем, чтобы не пробовать каждые полчаса один и тот же негодный файл
            $state[$name] = ['sha' => $sha, 'at' => date('c'), 'error' => $r];
            $log[] = 'шаблон ' . $name . ' НЕ обновлён: ' . $r;
        }
        @file_put_contents($stateFile, json_encode($state, JSON_UNESCAPED_UNICODE), LOCK_EX);
    }
    return $log;
}
// Для тех, у кого свой пин-код уже есть, прежний ключ шаблонов лежит на хостинге: перекладываем без входа.
function tpl_migrate_known() {
    $pins = pins_read(); $done = [];
    foreach (DOCS_USERS as $u) {
        $old = (string)($pins[$u['id']]['tk'] ?? '');
        if ($old !== '' && tpl_key($u['id']) === '' && tpl_migrate($u, $old)) $done[] = $u['id'];
        // шаблоны переехали: прежний короткий ключ больше не нужен, стираем
        if ($old !== '' && tpl_key($u['id']) !== '') { $pins[$u['id']]['tk'] = ''; $dirty = true; }
    }
    if (!empty($dirty)) pins_write($pins);
    return $done;
}
// Что уже сделано (без секретов): у кого свой пин-код и у кого шаблоны переехали
function sec_state() {
    $pins = pins_read(); $r = [];
    foreach (DOCS_USERS as $u) $r[$u['id']] = ['own' => !empty($pins[$u['id']]['hash']), 'tpl' => tpl_key($u['id']) !== '',
        // только названия файлов шаблонов в закрытой папке, без содержимого (для проверки, что всё на месте)
        'files' => array_map('basename', glob(tpl_dir($u['id']) . '/*.docx.enc') ?: [])];
    return $r;
}

const PIN_MIN = 6;          // с 12.11.2026 свой пин-код не короче 6 цифр
const PIN_TEMP_TTL = 86400; // временный пин-код от бота живёт сутки

function auth() {
    if (too_many_fails()) out(429, ['error' => 'Слишком много попыток. Попробуйте через час.']);
    $key = rawurldecode((string)($_SERVER['HTTP_X_DOCS_KEY'] ?? ''));
    // запрос без пин-кода (страница ещё не вошла) попыткой подбора не считаем
    if ($key === '') out(401, ['error' => 'Введите пин-код']);
    global $USER, $TK, $MUST_CHANGE;
    $pins = pins_read();
    $found = null; $legacy = '';
    foreach (DOCS_USERS as $u) {
        $own = $pins[$u['id']] ?? null;
        if ($own) {
            // свой пин-код
            if (!empty($own['hash']) && password_verify($key, $own['hash'])) {
                $found = $u; $legacy = (string)($own['tk'] ?? ''); $MUST_CHANGE = strlen($key) < PIN_MIN; break;
            }
            // временный пин-код, который бот прислал в личный чат (/pin)
            $t = $own['temp'] ?? null;
            if ($t && ($t['at'] ?? 0) > time() - PIN_TEMP_TTL && password_verify($key, (string)$t['hash'])) {
                $found = $u; $legacy = (string)($own['tk'] ?? ''); $MUST_CHANGE = true; break;
            }
        } elseif (!empty($u['hash']) && password_verify($key, $u['hash'])) {
            // выданный пин-код (уходит: после переезда шаблонов отпечатки из кода убираем)
            $found = $u; $legacy = $key; $MUST_CHANGE = true; break;
        }
    }
    if (!$found) { note_fail(); out(401, ['error' => 'Неверный пин-код']); }
    $USER = $found;
    if (tpl_key($USER['id']) === '' && $legacy !== '') { try { tpl_migrate($USER, $legacy); } catch (Throwable $e) { error_log('TPL MIGRATE: ' . $e->getMessage()); } }
    $new = tpl_key($USER['id']);
    $TK = $new !== '' ? $new : $legacy;
}
