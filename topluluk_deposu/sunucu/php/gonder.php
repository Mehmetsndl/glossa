<?php
/*
 * Glossa gönderim noktası (PHP 7.4+ ve cURL; paylaşımlı hosting'de çalışır, veritabanı gerekmez)
 *
 * Program "Yayınla" deyince paketi buraya yollar. Bu dosya paketi glossa-library deposunda yeni
 * bir dala koyar ve çekme isteği açar. Gönderenin GitHub hesabı gerekmez; paket, depo sahibi
 * onaylayınca Mağaza'da görünür. Ayrıntılı paket denetimini depodaki GitHub Action yapar.
 *
 * Kurulum: ayar.php dosyasına GitHub anahtarını yaz (bkz. README).
 */

const REPO = 'Mehmetsndl/glossa-library';
const BRANCH = 'main';
const MAX_B64 = 34 * 1024 * 1024;   // ~25 MB paket
const PER_HOUR = 6;                 // aynı IP'den saatte en fazla gönderim

header('Content-Type: application/json; charset=utf-8');
header('Access-Control-Allow-Origin: *');

function out($data, $status = 200) {
    http_response_code($status);
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

$cfg = is_file(__DIR__ . '/ayar.php') ? (include __DIR__ . '/ayar.php') : [];
$token = is_array($cfg) ? trim($cfg['github_token'] ?? '') : '';
$GLOBALS['api'] = is_array($cfg) && !empty($cfg['api']) ? $cfg['api'] : 'https://api.github.com';   // sadece test için

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    out(['glossa' => true, 'hazir' => $token !== '' && function_exists('curl_init'), 'depo' => REPO]);
}
if ($token === '') out(['hata' => 'Sunucu ayarlanmamış (ayar.php içinde github_token yok).'], 500);
if (!function_exists('curl_init')) out(['hata' => 'Sunucuda PHP cURL eklentisi kapalı.'], 500);

function gh($token, $method, $path, $body = null) {
    $ch = curl_init($GLOBALS['api'] . $path);
    $headers = ['Authorization: Bearer ' . $token, 'Accept: application/vnd.github+json',
                'X-GitHub-Api-Version: 2022-11-28', 'User-Agent: glossa-gonderim'];
    if ($body !== null) $headers[] = 'Content-Type: application/json';
    curl_setopt_array($ch, [CURLOPT_CUSTOMREQUEST => $method, CURLOPT_HTTPHEADER => $headers,
        CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 120, CURLOPT_CONNECTTIMEOUT => 15]);
    if ($body !== null) curl_setopt($ch, CURLOPT_POSTFIELDS, $body);
    $res = curl_exec($ch);
    $code = (int) curl_getinfo($ch, CURLINFO_HTTP_CODE);
    curl_close($ch);
    return [$code, $res === false ? null : json_decode($res, true)];
}

function limited() {
    $ip = $_SERVER['REMOTE_ADDR'] ?? '';
    if ($ip === '') return false;
    $dir = __DIR__ . '/veri';
    if (!is_dir($dir)) { @mkdir($dir, 0700); @file_put_contents($dir . '/.htaccess', "Require all denied\nDeny from all\n"); }
    $f = $dir . '/sinir_' . substr(sha1($ip . date('YmdH')), 0, 20);
    $n = (int) @file_get_contents($f);
    if ($n >= PER_HOUR) return true;
    @file_put_contents($f, (string) ($n + 1));
    foreach (glob($dir . '/sinir_*') ?: [] as $old) {           // eski sayaçları temizle
        if (filemtime($old) < time() - 7200) @unlink($old);
    }
    return false;
}

function clean($s, $n) {
    $s = preg_replace('/[\x00-\x1f<>`]/u', ' ', (string) $s);
    return mb_substr(trim($s), 0, $n);
}

function slug($s) {
    $s = mb_strtolower($s, 'UTF-8');
    $s = strtr($s, ['ç' => 'c', 'ğ' => 'g', 'ı' => 'i', 'ö' => 'o', 'ş' => 's', 'ü' => 'u', 'â' => 'a', 'î' => 'i', 'û' => 'u']);
    if (function_exists('iconv')) $s = @iconv('UTF-8', 'ASCII//TRANSLIT//IGNORE', $s) ?: $s;
    $s = trim(preg_replace('/[^a-z0-9]+/', '-', $s), '-');
    return substr($s, 0, 60) ?: 'oyun';
}

$len = (int) ($_SERVER['CONTENT_LENGTH'] ?? 0);
if ($len > MAX_B64) out(['hata' => 'Paket çok büyük (en fazla 25 MB).'], 413);
$content = trim((string) file_get_contents('php://input'));
if ($content === '' && $len > 0) out(['hata' => 'Paket sunucunun yükleme sınırını aşıyor (post_max_size).'], 413);
if (limited()) out(['hata' => 'Bu saat için gönderim sınırına ulaştın; biraz sonra tekrar dene.'], 429);

$info = json_decode((string) base64_decode($_SERVER['HTTP_X_GLOSSA_BILGI'] ?? '', true), true);
if (!is_array($info)) out(['hata' => 'Paket bilgisi okunamadı. Programı güncelle.'], 400);
// gzip başlığı base64'te "H4sI" ile başlar
if (strlen($content) < 40 || strlen($content) > MAX_B64 || strncmp($content, 'H4sI', 4) !== 0
    || !preg_match('/^[A-Za-z0-9+\/=]+$/', substr($content, -64))) {
    out(['hata' => 'Geçerli bir Glossa paketi değil.'], 400);
}

$id = preg_replace('/[^0-9a-f]/', '', clean($info['id'] ?? '', 16));
$game = clean($info['game'] ?? '', 120);
if (strlen($id) < 8 || $game === '') out(['hata' => 'Paket bilgisi eksik.'], 400);
$entries = max(0, (int) ($info['entries'] ?? 0));
$g = slug($game);
$branch = "gonderim/$g-$id";
$path = "packs/$g/$id.glossa";
$owner = explode('/', REPO)[0];

[$code, $ref] = gh($token, 'GET', '/repos/' . REPO . '/git/ref/heads/' . BRANCH);
if ($code !== 200) out(['hata' => "Kütüphaneye ulaşılamadı ($code)."], 502);
[$code] = gh($token, 'POST', '/repos/' . REPO . '/git/refs',
             json_encode(['ref' => "refs/heads/$branch", 'sha' => $ref['object']['sha']]));
if ($code === 422) {   // aynı paket daha önce gönderilmiş
    [, $list] = gh($token, 'GET', '/repos/' . REPO . '/pulls?state=all&head=' . rawurlencode("$owner:$branch"));
    out(['adres' => $list[0]['html_url'] ?? 'https://github.com/' . REPO . '/pulls', 'zaten' => true]);
}
if ($code !== 201) out(['hata' => "Dal oluşturulamadı ($code)."], 502);

$msg = json_encode("$game: Türkçe çeviri paketi ($entries satır)", JSON_UNESCAPED_UNICODE);
$body = '{"message":' . $msg . ',"branch":' . json_encode($branch) . ',"content":"' . $content . '"}';
unset($content);
[$code] = gh($token, 'PUT', '/repos/' . REPO . '/contents/' . $path, $body);
if ($code !== 201 && $code !== 200) out(['hata' => "Paket yüklenemedi ($code)."], 502);

$author = clean($info['author'] ?? '', 40) ?: 'anonim';
$appid = preg_match('/^\d+$/', (string) ($info['appid'] ?? '')) ? $info['appid'] : '';
$text = implode("\n", [
    "**Oyun:** $game",
    "**Satır:** $entries",
    '**Elle düzeltilen:** ' . (int) ($info['reviewed'] ?? 0),
    '**Model:** ' . (clean($info['model'] ?? '', 60) ?: '-'),
    '**Steam:** ' . ($appid ? "[$appid](https://store.steampowered.com/app/$appid)" : '-'),
    "**Gönderen:** $author",
    '**Glossa sürümü:** ' . (clean($info['version'] ?? '', 20) ?: '-'),
    '', clean($info['notes'] ?? '', 600), '',
    '_Glossa programından hesapsız gönderildi. Pakette orijinal oyun metni yoktur, sadece parmak izi + çeviri. '
    . 'Denetim yeşilse birleştirmen yeterli._',
]);
[$code, $pr] = gh($token, 'POST', '/repos/' . REPO . '/pulls', json_encode(
    ['title' => "$game - Türkçe çeviri ($author)", 'head' => $branch, 'base' => BRANCH, 'body' => $text],
    JSON_UNESCAPED_UNICODE));
if ($code !== 201) out(['hata' => "Çekme isteği açılamadı ($code)."], 502);
out(['adres' => $pr['html_url']]);
