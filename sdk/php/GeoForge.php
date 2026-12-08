<?php

/**
 * GeoForge PHP SDK (V3 Columnar) — Worker API Mode + Offline Forward & Reverse Lookup
 * Requirements: PHP 7.4+ (zero external extensions)
 */
class GeoForge {
    private const DC_REGEX = '/amazon|aws|google|microsoft|azure|cloudflare|digitalocean|hetzner|ovh|linode|akamai|vultr|choopa|oracle|alibaba|tencent|contabo|scaleway|leaseweb|cogent|psychz|quadranet|datacamp|m247|cdn77|fastly|fly\.io|render|vercel|netlify|heroku|rackspace|upcloud|ionos|hostinger|godaddy|namecheap|bluehost|dreamhost|kamatera|equinix|hosting|datacenter|data center|colocation|server|vps|cloud/i';

    private string $baseUrl = '';
    private string $token = '';
    private int $timeout = 8;
    private ?string $dataDir = null;
    private array $countries = [['', 'Unknown', '', '']];
    private array $asns = ["0\tUnknown"];
    private array $states = ['||'];
    private ?array $cities = null;
    private array $singleTz = [];

    public function __construct(string $baseUrl, string $token = '', int $timeout = 8) {
        $this->baseUrl = rtrim($baseUrl, '/');
        $this->token = trim($token);
        $this->timeout = max(1, $timeout);
    }

    /** Create an offline V3 Columnar reader pointing to the extracted Global or Iran bundle folder. */
    public static function fromDirectory(string $dataDir): self {
        $inst = new self('');
        $inst->dataDir = rtrim($dataDir, "/\\");
        $dictPath = $inst->p('dict.json');
        if (file_exists($dictPath)) {
            $d = json_decode((string) file_get_contents($dictPath), true);
            if (is_array($d)) {
                $inst->countries = $d['countries'] ?? $inst->countries;
                $inst->asns = $d['asns'] ?? $inst->asns;
                $inst->states = $d['states'] ?? $inst->states;
            }
        }
        $citiesPath = $inst->p('cities.json');
        if (file_exists($citiesPath)) {
            $c = json_decode((string) file_get_contents($citiesPath), true);
            if (is_array($c)) $inst->cities = $c;
        }
        $track = [];
        foreach (array_slice($inst->states, 1) as $row) {
            $p = explode('|', (string) $row);
            if (!empty($p[0]) && !empty($p[2])) {
                if (!isset($track[$p[0]])) { $track[$p[0]] = $p[2]; $inst->singleTz[$p[0]] = $p[2]; }
                elseif ($track[$p[0]] !== $p[2]) unset($inst->singleTz[$p[0]]);
            }
        }
        return $inst;
    }

    private function p(string $name): string { return $this->dataDir . DIRECTORY_SEPARATOR . $name; }

    public function lookup(?string $ip = null): array {
        if ($this->dataDir !== null) return $this->lookupOffline((string) $ip);
        $qs = ($ip !== null && trim($ip) !== '') ? '?ip=' . rawurlencode(trim($ip)) : '';
        return $this->request('GET', '/' . $qs);
    }

    public function lookupBatch(array $ips): array {
        if ($this->dataDir !== null) return ['success' => true, 'count' => count($ips), 'results' => array_map([$this, 'lookupOffline'], $ips)];
        return $this->request('POST', '/batch', ['ips' => array_values($ips)]);
    }

    public function isCountry(string $ip, $countries): bool { return $this->allowOnly($ip, $countries) !== false; }

    public function allowOnly(string $ip, $countries) {
        $list = is_array($countries) ? $countries : explode(',', (string) $countries);
        $allowed = array_filter(array_map(fn($c) => strtoupper(trim((string) $c)), $list));
        $res = $this->lookup($ip);
        if (empty($res['success']) || empty($res['country_code'])) return false;
        return in_array(strtoupper($res['country_code']), $allowed, true) ? $res : false;
    }

    public function isBlocked(string $ip, $blockedCountries): bool { return $this->isCountry($ip, $blockedCountries); }

    private static function readStart($fp, int $idx, bool $isV6) {
        if ($isV6) {
            fseek($fp, 16 + $idx * 16);
            $buf = fread($fp, 16);
            return strrev(substr($buf, 0, 8)) . strrev(substr($buf, 8, 8));
        }
        fseek($fp, 16 + $idx * 4);
        return (float) sprintf('%u', unpack('Vs', fread($fp, 4))['s']);
    }

    private static function bsearchRanges(string $path, $target, bool $isV6): int {
        if (!file_exists($path)) return -1;
        $fp = fopen($path, 'rb');
        if (!$fp) return -1;
        $h = unpack('a4magic/Vver/Vcount/Vrsv', fread($fp, 16));
        if ($h['count'] <= 0 || $h['magic'] !== ($isV6 ? 'GFR6' : 'GFR4')) { fclose($fp); return -1; }
        $low = 0; $high = (int) $h['count'] - 1; $ans = -1;
        while ($low <= $high) {
            $mid = ($low + $high) >> 1;
            $s = self::readStart($fp, $mid, $isV6);
            $le = $isV6 ? (strcmp($s, $target) <= 0) : ($s <= $target);
            if ($le) { $ans = $mid; $low = $mid + 1; } else $high = $mid - 1;
        }
        fclose($fp);
        return $ans;
    }

    private static function readCol(string $path, int $rowIdx): int {
        if ($rowIdx < 0 || !file_exists($path)) return 0;
        $fp = fopen($path, 'rb');
        if (!$fp) return 0;
        $h = unpack('a4magic/Vwidth/Vcount/Vrsv', fread($fp, 16));
        if ($h['magic'] !== 'GFC3' || $rowIdx >= $h['count']) { fclose($fp); return 0; }
        $w = (int) $h['width'];
        fseek($fp, 16 + $rowIdx * $w);
        $raw = fread($fp, $w);
        fclose($fp);
        if ($w === 2) return (int) unpack('vval', $raw)['val'];
        if ($w === 3) { $b = unpack('C3', $raw); return $b[1] | ($b[2] << 8) | ($b[3] << 16); }
        if ($w === 4) return (int) unpack('Vval', $raw)['val'];
        return $w === 1 ? ord($raw[0]) : 0;
    }

    private function lookupOffline(string $ip): array {
        $raw = trim($ip); $isV6 = false; $bin16 = false;
        if (filter_var($raw, FILTER_VALIDATE_IP, FILTER_FLAG_IPV6)) {
            $bin16 = @inet_pton($raw);
            if ($bin16 !== false && substr($bin16, 0, 12) === "\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\xff\xff") {
                $raw = @inet_ntop(substr($bin16, 12, 4)) ?: $raw;
            } else { $isV6 = true; }
        }
        if (!$isV6 && !filter_var($raw, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4)) {
            return ['success' => false, 'ip' => null, 'query' => $ip, 'message' => 'Invalid IP address'];
        }
        $pfx = $isV6 ? 'v6' : 'v4'; $type = $isV6 ? 'IPv6' : 'IPv4';
        $target = $isV6 ? $bin16 : (float) sprintf('%u', ip2long($raw));
        $cPath = $this->p("$pfx-country.bin"); $aPath = $this->p("$pfx-asn.bin"); $sPath = $this->p('v4-state.bin');
        $hasCountry = file_exists($cPath); $hasAsn = file_exists($aPath); $hasState = !$isV6 && file_exists($sPath);
        $hasCity = $this->cities !== null && file_exists($this->p("$pfx-city-ranges.bin")) && file_exists($this->p("$pfx-city.bin"));

        $row = self::bsearchRanges($this->p("$pfx-ranges.bin"), $target, $isV6);
        $cCid = $hasCountry ? self::readCol($cPath, $row) : 0;
        $aCid = $hasAsn ? self::readCol($aPath, $row) : 0;
        $sCid = $hasState ? self::readCol($sPath, $row) : 0;
        $cityCid = $hasCity ? self::readCol($this->p("$pfx-city.bin"), self::bsearchRanges($this->p("$pfx-city-ranges.bin"), $target, $isV6)) : 0;

        if (!$cCid && !$aCid && !$sCid && !$cityCid) {
            return ['success' => false, 'ip' => $raw, 'query' => $ip, 'type' => $type, 'message' => 'IP not found in database'];
        }

        $out = ['success' => true, 'ip' => $raw, 'query' => $ip, 'type' => $type];
        $iso = '';
        if ($hasCountry) {
            $c = ($cCid > 0 && isset($this->countries[$cCid])) ? $this->countries[$cCid] : ['', '', '', ''];
            $iso = $c[0] ?? '';
            $out += ['continent' => ($c[3] ?? '') ?: null, 'continent_code' => ($c[2] ?? '') ?: null, 'country' => ($c[1] ?? '') ?: null, 'country_code' => $iso ?: null, 'flag' => self::isoToFlag($iso)];
        }

        $region = null; $tz = null; $city = null; $lat = null; $lon = null;
        if ($hasState && $sCid > 0 && isset($this->states[$sCid])) {
            $sp = explode('|', (string) $this->states[$sCid]);
            $region = ($sp[1] ?? '') ?: null; $tz = ($sp[2] ?? '') ?: null;
        }
        if ($hasCity && $cityCid > 0 && isset($this->cities[$cityCid])) {
            $cp = explode('|', (string) $this->cities[$cityCid]);
            if (!$hasCountry && !empty($cp[0])) { $iso = $cp[0]; $out += ['country_code' => $iso, 'flag' => self::isoToFlag($iso)]; }
            $region = ($cp[1] ?? '') ?: $region; $city = ($cp[2] ?? '') ?: null;
            if (isset($cp[3]) && $cp[3] !== '') $lat = (float) $cp[3];
            if (isset($cp[4]) && $cp[4] !== '') $lon = (float) $cp[4];
            $tz = ($cp[5] ?? '') ?: $tz;
        }

        if ($hasState || $hasCity) $out['region'] = $region;
        if ($hasState || $hasCity || ($hasCountry && isset($this->singleTz[$iso]))) $out['timezone'] = $tz ?: ($this->singleTz[$iso] ?? null);
        if ($hasCity) {
            if (!$hasCountry && !isset($out['country_code'])) $out += ['country_code' => null, 'flag' => '🌐'];
            $out += ['city' => $city, 'latitude' => $lat, 'longitude' => $lon];
        }
        if ($hasAsn) {
            $ap = ($aCid > 0 && isset($this->asns[$aCid])) ? explode("\t", (string) $this->asns[$aCid], 2) : ['', ''];
            $asn = (!empty($ap[0]) && $ap[0] !== '0') ? 'AS' . $ap[0] : null;
            $isp = (!empty($ap[1]) && $ap[1] !== 'Unknown') ? $ap[1] : null;
            $out += ['asn' => $asn, 'isp' => $isp, 'is_datacenter' => $isp !== null ? (preg_match(self::DC_REGEX, $isp) === 1) : null];
        }
        return $out;
    }

    private static function decBin16(string $bin16): string {
        $b = array_values(unpack('C16', $bin16));
        for ($i = 15; $i >= 0; $i--) {
            if ($b[$i] > 0) { $b[$i]--; break; }
            $b[$i] = 255;
        }
        return pack('C16', ...$b);
    }

    private function readIndexSpans(string $rangeFile, string $idxFile, array $ids, bool $isV6, int $limit): array {
        $rp = $this->p($rangeFile); $ip = $this->p($idxFile);
        if (!$ids || !file_exists($rp) || !file_exists($ip)) return [];
        $ixf = fopen($ip, 'rb'); $rf = fopen($rp, 'rb');
        if (!$ixf || !$rf) { if ($ixf) fclose($ixf); if ($rf) fclose($rf); return []; }
        $ih = unpack('a4magic/VnumIds/VnumSpans/Vrsv', fread($ixf, 16));
        $rh = unpack('a4magic/Vver/Vcount/Vrsv', fread($rf, 16));
        $out = [];
        if ($ih['magic'] === 'GFI3' && $rh['magic'] === ($isV6 ? 'GFR6' : 'GFR4')) {
            $spansBase = 16 + $ih['numIds'] * 8;
            $rcount = (int) $rh['count'];
            foreach ($ids as $cid) {
                if ($cid <= 0 || $cid >= $ih['numIds']) continue;
                fseek($ixf, 16 + $cid * 8);
                $d = unpack('Voff/Vcnt', fread($ixf, 8));
                if (!$d['cnt']) continue;
                fseek($ixf, $spansBase + $d['off'] * 8);
                $rawSpans = fread($ixf, $d['cnt'] * 8);
                for ($k = 0; $k < strlen($rawSpans); $k += 8) {
                    $sp = unpack('Vr0/Vr1', substr($rawSpans, $k, 8));
                    $sVal = self::readStart($rf, (int) $sp['r0'], $isV6);
                    if ($isV6) {
                        $eVal = ($sp['r1'] + 1 < $rcount) ? self::decBin16(self::readStart($rf, (int) $sp['r1'] + 1, true)) : str_repeat("\xff", 16);
                        $out[] = ['start' => inet_ntop($sVal), 'end' => inet_ntop($eVal)];
                    } else {
                        $eVal = ($sp['r1'] + 1 < $rcount) ? (self::readStart($rf, (int) $sp['r1'] + 1, false) - 1) : 4294967295.0;
                        $out[] = ['start' => inet_ntop(pack('N', (int) $sVal)), 'end' => inet_ntop(pack('N', (int) $eVal))];
                    }
                    if (count($out) >= $limit) { fclose($ixf); fclose($rf); return $out; }
                }
            }
        }
        fclose($ixf); fclose($rf);
        return $out;
    }

    /** Reverse lookup: find IP ranges for a country, asn, isp, state, timezone, or city. */
    public function reverse(string $field, string $query, string $ipVersion = 'both', int $limit = 5000): array {
        if ($this->dataDir === null) return ['success' => false, 'message' => 'Reverse lookup requires offline V3 directory mode'];
        $f = strtolower(trim($field)); $q = strtolower(trim($query));
        $ids = []; $mod = ''; $rngPfx = '';
        if ($f === 'country') {
            foreach ($this->countries as $i => $c) if ($i > 0 && (strtolower($c[0]) === $q || strtolower($c[1]) === $q)) $ids[] = $i;
            $mod = 'country';
        } elseif ($f === 'asn' || $f === 'isp' || $f === 'org') {
            $qNum = ltrim($q, 'as');
            foreach ($this->asns as $i => $row) {
                if ($i === 0) continue;
                $parts = explode("\t", (string) $row, 2);
                if (($f === 'asn' && strtolower($parts[0]) === $qNum) || ($f !== 'asn' && strpos(strtolower((string) $row), $q) !== false)) $ids[] = $i;
            }
            $mod = 'asn';
        } elseif ($f === 'state' || $f === 'region' || $f === 'timezone') {
            $pos = $f === 'timezone' ? 2 : 1;
            foreach ($this->states as $i => $row) {
                if ($i === 0) continue;
                $p = explode('|', (string) $row);
                if (isset($p[$pos]) && strpos(strtolower($p[$pos]), $q) !== false) $ids[] = $i;
            }
            $mod = 'state';
        } elseif ($f === 'city' && $this->cities !== null) {
            foreach ($this->cities as $i => $row) {
                if ($i === 0) continue;
                $p = explode('|', (string) $row);
                if (isset($p[2]) && strpos(strtolower($p[2]), $q) !== false) $ids[] = $i;
            }
            $mod = 'city'; $rngPfx = 'city-';
        } else {
            return ['success' => false, 'message' => "Unsupported field or missing dictionary: $field"];
        }
        $v4 = in_array($ipVersion, ['both', 'v4', '4'], true) ? $this->readIndexSpans("v4-{$rngPfx}ranges.bin", "v4-$mod.idx.bin", $ids, false, $limit) : [];
        $v6 = (in_array($ipVersion, ['both', 'v6', '6'], true) && $mod !== 'state') ? $this->readIndexSpans("v6-{$rngPfx}ranges.bin", "v6-$mod.idx.bin", $ids, true, $limit) : [];
        return ['success' => true, 'field' => $f, 'query' => $query, 'ipv4_count' => count($v4), 'ipv6_count' => count($v6), 'ipv4' => $v4, 'ipv6' => $v6];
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
            $raw = curl_exec($ch); $err = curl_error($ch); curl_close($ch);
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