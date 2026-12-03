<?php

/**
 * GeoForge PHP SDK — Official drop-in client (API Mode + Offline .bin Mode)
 * Requirements: PHP 7.4+ (zero external dependencies)
 */
class GeoForge {
    private string $baseUrl = '';
    private string $token = '';
    private int $timeout = 8;
    private ?string $binPath = null;
    private ?array $countries = null;

    public function __construct(string $baseUrl, string $token = '', int $timeout = 8) {
        $this->baseUrl = rtrim($baseUrl, '/');
        $this->token = trim($token);
        $this->timeout = max(1, $timeout);
    }

    /** Create an offline instance reading .bin directly (pass $countriesJsonPath for 12-byte global db-v4-global.bin). */
    public static function fromBinary(string $binPath, ?string $countriesJsonPath = null): self {
        $instance = new self('');
        $instance->binPath = $binPath;
        if ($countriesJsonPath !== null && file_exists($countriesJsonPath)) {
            $decoded = json_decode((string) file_get_contents($countriesJsonPath), true);
            $instance->countries = is_array($decoded) ? $decoded : [];
        }
        return $instance;
    }

    /** Lookup IPv4, IPv6, domain, or URL (null/empty = caller IP in API mode). */
    public function lookup(?string $ip = null): array {
        if ($this->binPath !== null) {
            return $this->lookupOffline((string) $ip);
        }
        $qs = ($ip !== null && trim($ip) !== '') ? '?ip=' . rawurlencode(trim($ip)) : '';
        return $this->request('GET', '/' . $qs);
    }

    /** Batch lookup up to 500 IPs / ~48 unique domains (API mode only). */
    public function lookupBatch(array $ips): array {
        if ($this->binPath !== null) {
            return ['success' => true, 'count' => count($ips), 'results' => array_map([$this, 'lookupOffline'], $ips)];
        }
        return $this->request('POST', '/batch', ['ips' => array_values($ips)]);
    }

    /** Returns true if IP belongs to given ISO country/countries (e.g. 'IR' or ['IR','TR']), else false. */
    public function isCountry(string $ip, $countries): bool {
        return $this->allowOnly($ip, $countries) !== false;
    }

    /** Returns full location array if IP matches allowed country/countries, otherwise false. */
    public function allowOnly(string $ip, $countries) {
        $list = is_array($countries) ? $countries : explode(',', (string) $countries);
        $allowed = array_filter(array_map(fn($c) => strtoupper(trim((string) $c)), $list));
        $res = $this->lookup($ip);
        if (empty($res['success']) || empty($res['country_code'])) {
            return false;
        }
        return in_array(strtoupper($res['country_code']), $allowed, true) ? $res : false;
    }

    /** Returns true if IP belongs to any blocked country, else false. */
    public function isBlocked(string $ip, $blockedCountries): bool {
        return $this->isCountry($ip, $blockedCountries);
    }

    private function lookupOffline(string $ip): array {
        $ip = trim($ip);
        if (!filter_var($ip, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)) {
            return ['success' => false, 'ip' => null, 'query' => $ip, 'message' => 'Offline binary mode supports IPv4 only'];
        }
        if (!$this->binPath || !file_exists($this->binPath)) {
            return ['success' => false, 'ip' => $ip, 'query' => $ip, 'message' => 'Binary database file not found'];
        }
        $fp = fopen($this->binPath, 'rb');
        if (!$fp) {
            return ['success' => false, 'ip' => $ip, 'query' => $ip, 'message' => 'Could not open binary database'];
        }

        $isGlobal = $this->countries !== null;
        $recSize = $isGlobal ? 12 : 32;
        $total = (int) floor(filesize($this->binPath) / $recSize);
        $target = (float) sprintf('%u', ip2long($ip));
        $low = 0;
        $high = $total - 1;

        while ($low <= $high) {
            $mid = ($low + $high) >> 1;
            fseek($fp, $mid * $recSize);
            $buf = fread($fp, $recSize);
            if ($isGlobal) {
                $u = unpack('Vs/Ve/Vcid', $buf);
                $s = (float) sprintf('%u', $u['s']);
                $e = (float) sprintf('%u', $u['e']);
            } else {
                $u = unpack('Nnet/Cprefix/A2iso/A25name', $buf);
                $s = (float) sprintf('%u', $u['net']);
                $e = $s + pow(2, 32 - $u['prefix']) - 1;
            }
            if ($target >= $s && $target <= $e) {
                fclose($fp);
                if ($isGlobal) {
                    $c = $this->countries[$u['cid']] ?? ['', 'Unknown', '', ''];
                    return ['success' => true, 'ip' => $ip, 'query' => $ip, 'type' => 'IPv4', 'continent' => $c[3] ?: null, 'continent_code' => $c[2] ?: null, 'country' => $c[1] ?: null, 'country_code' => $c[0] ?: null, 'flag' => self::isoToFlag($c[0])];
                }
                $iso = rtrim($u['iso'], "\0");
                return ['success' => true, 'ip' => $ip, 'query' => $ip, 'type' => 'IPv4', 'country' => rtrim($u['name'], "\0") ?: null, 'country_code' => $iso ?: null, 'flag' => self::isoToFlag($iso)];
            }
            if ($target < $s) $high = $mid - 1; else $low = $mid + 1;
        }
        fclose($fp);
        return ['success' => false, 'ip' => $ip, 'query' => $ip, 'type' => 'IPv4', 'message' => 'IP not found in database'];
    }

    private function request(string $method, string $path, ?array $body = null): array {
        $prefix = $this->token !== '' ? '/' . rawurlencode($this->token) : '';
        $url = $this->baseUrl . $prefix . $path;
        $headers = ['Accept: application/json'];
        if ($body !== null) $headers[] = 'Content-Type: application/json';
        $payload = $body !== null ? json_encode($body) : null;

        if (function_exists('curl_init')) {
            $ch = curl_init($url);
            curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => $this->timeout, CURLOPT_HTTPHEADER => $headers, CURLOPT_CUSTOMREQUEST => $method]);
            if ($payload !== null) curl_setopt($ch, CURLOPT_POSTFIELDS, $payload);
            $raw = curl_exec($ch);
            $err = curl_error($ch);
            curl_close($ch);
            if ($raw === false) return ['success' => false, 'message' => $err ?: 'Request failed'];
        } else {
            $ctx = stream_context_create(['http' => ['method' => $method, 'header' => implode("\r\n", $headers), 'content' => $payload ?? '', 'timeout' => $this->timeout, 'ignore_errors' => true]]);
            $raw = @file_get_contents($url, false, $ctx);
            if ($raw === false) return ['success' => false, 'message' => 'HTTP request failed'];
        }
        $decoded = json_decode($raw, true);
        return is_array($decoded) ? $decoded : ['success' => false, 'message' => 'Invalid JSON response'];
    }

    private static function isoToFlag(string $iso): string {
        $iso = strtoupper($iso);
        if (!preg_match('/^[A-Z]{2}$/', $iso)) return '🌐';
        return html_entity_decode('&#' . (127397 + ord($iso[0])) . ';&#' . (127397 + ord($iso[1])) . ';', ENT_NOQUOTES, 'UTF-8');
    }
}

/* Example Usage:
require_once __DIR__ . '/GeoForge.php';

// 1) Cloudflare Worker API Mode:
$geo = new GeoForge('https://geoforge.your-subdomain.workers.dev', 'tk_your_token');
$info = $geo->lookup('8.8.8.8');
if (!$geo->isCountry($_SERVER['REMOTE_ADDR'], ['IR', 'TR'])) {
    http_response_code(403);
    exit('Access denied for your country');
}

// 2) Offline .bin Mode (e.g. Iran 32-byte db-v4-iran.bin or global 12-byte db-v4-global.bin + countries.json):
// $offline = GeoForge::fromBinary(__DIR__ . '/db-v4-iran.bin');
// $res = $offline->allowOnly('5.200.1.1', 'IR'); // returns array or false
*/