"""
GeoForge Python SDK (V3 Columnar) — Worker API Mode + Offline Forward & Reverse Lookup
Requirements: Python 3.8+ (zero external dependencies)
"""

import ipaddress
import json
import os
import re
import struct
import urllib.error
import urllib.parse
import urllib.request

MAX_V4, MAX_V6 = (1 << 32) - 1, (1 << 128) - 1
DC_RE = re.compile(r"amazon|aws|google|microsoft|azure|cloudflare|digitalocean|hetzner|ovh|linode|akamai|vultr|choopa|oracle|alibaba|tencent|contabo|scaleway|leaseweb|cogent|psychz|quadranet|datacamp|m247|cdn77|fastly|fly\.io|render|vercel|netlify|heroku|rackspace|upcloud|ionos|hostinger|godaddy|namecheap|bluehost|dreamhost|kamatera|equinix|hosting|datacenter|data center|colocation|server|vps|cloud", re.I)


def _iso_to_flag(iso: str) -> str:
    iso = (iso or "").strip().upper()
    return chr(127397 + ord(iso[0])) + chr(127397 + ord(iso[1])) if len(iso) == 2 and "A" <= iso[0] <= "Z" and "A" <= iso[1] <= "Z" else "🌐"


def _normalize_countries(countries) -> set[str]:
    items = countries if isinstance(countries, (list, tuple, set)) else str(countries).split(",")
    return {str(c).strip().upper() for c in items if str(c).strip()}


class _BaseFilterMixin:
    def lookup(self, ip: str | None = None) -> dict:
        raise NotImplementedError

    def is_country(self, ip: str, countries) -> bool:
        return self.allow_only(ip, countries) is not False

    def allow_only(self, ip: str, countries):
        allowed = _normalize_countries(countries)
        res = self.lookup(ip)
        code = (res.get("country_code") or "").upper()
        return res if res.get("success") and code in allowed else False

    def is_blocked(self, ip: str, blocked_countries) -> bool:
        return self.is_country(ip, blocked_countries)


class GeoForgeClient(_BaseFilterMixin):
    """Connects to your GeoForge Cloudflare Worker API (default token-in-path /tk_.../)."""

    def __init__(self, base_url: str, token: str = "", timeout: int = 8):
        self.base_url = base_url.rstrip("/")
        self.token = token.strip()
        self.timeout = timeout

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        headers = {"Accept": "application/json", "User-Agent": "GeoForge-Python-SDK/3.0"}
        prefix = f"/{urllib.parse.quote(self.token, safe='')}" if self.token else ""
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base_url}{prefix}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            try:
                return json.loads(err.read().decode("utf-8"))
            except Exception:
                return {"success": False, "message": f"HTTP {err.code}"}
        except Exception as exc:
            return {"success": False, "message": str(exc)}

    def lookup(self, ip: str | None = None) -> dict:
        qs = f"?ip={urllib.parse.quote(ip.strip())}" if ip and ip.strip() else ""
        return self._request("GET", f"/{qs}")

    def lookup_batch(self, ips: list[str]) -> dict:
        return self._request("POST", "/batch", {"ips": list(ips)})


class GeoForgeBinary(_BaseFilterMixin):
    """Unified V3 Columnar offline reader (Forward + Reverse Lookup) for Global & Iran bundles."""

    def __init__(self, data_dir: str):
        self.dir = data_dir
        self.countries = [["", "Unknown", "", ""]]
        self.asns = ["0\tUnknown"]
        self.states = ["||"]
        self.cities = None
        self.single_tz = {}

        dict_p = self._p("dict.json")
        if os.path.exists(dict_p):
            with open(dict_p, "r", encoding="utf-8") as f:
                d = json.load(f)
            self.countries = d.get("countries") or self.countries
            self.asns = d.get("asns") or self.asns
            self.states = d.get("states") or self.states
        cities_p = self._p("cities.json")
        if os.path.exists(cities_p):
            with open(cities_p, "r", encoding="utf-8") as f:
                self.cities = json.load(f)

        track = {}
        for row in self.states[1:]:
            parts = str(row).split("|")
            if len(parts) >= 3 and parts[0] and parts[2]:
                iso, tz = parts[0], parts[2]
                if iso not in track:
                    track[iso] = self.single_tz[iso] = tz
                elif track[iso] != tz:
                    self.single_tz.pop(iso, None)

    def _p(self, name: str) -> str:
        return os.path.join(self.dir, name)

    @staticmethod
    def _read_start(f, idx: int, is_v6: bool) -> int:
        if is_v6:
            f.seek(16 + idx * 16)
            hi, lo = struct.unpack("<QQ", f.read(16))
            return (hi << 64) | lo
        f.seek(16 + idx * 4)
        return struct.unpack("<I", f.read(4))[0]

    def _bsearch_ranges(self, path: str, target: int, is_v6: bool) -> int:
        if not os.path.exists(path):
            return -1
        with open(path, "rb") as f:
            magic, _, count, _ = struct.unpack("<4s3I", f.read(16))
            if count == 0 or magic != (b"GFR6" if is_v6 else b"GFR4"):
                return -1
            low, high, ans = 0, count - 1, -1
            while low <= high:
                mid = (low + high) // 2
                if self._read_start(f, mid, is_v6) <= target:
                    ans, low = mid, mid + 1
                else:
                    high = mid - 1
            return ans

    @staticmethod
    def _read_col(path: str, row_idx: int) -> int:
        if row_idx < 0 or not os.path.exists(path):
            return 0
        with open(path, "rb") as f:
            magic, width, count, _ = struct.unpack("<4s3I", f.read(16))
            if magic != b"GFC3" or row_idx >= count:
                return 0
            f.seek(16 + row_idx * width)
            return int.from_bytes(f.read(width), "little")

    def lookup(self, ip: str | None = None) -> dict:
        raw = (ip or "").strip()
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            return {"success": False, "ip": None, "query": raw, "message": "Invalid IP address"}
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped

        is_v6 = isinstance(addr, ipaddress.IPv6Address)
        pfx, ip_str, ip_type, target = ("v6" if is_v6 else "v4"), str(addr), ("IPv6" if is_v6 else "IPv4"), int(addr)
        c_path, a_path, s_path = self._p(f"{pfx}-country.bin"), self._p(f"{pfx}-asn.bin"), self._p("v4-state.bin")
        has_country, has_asn = os.path.exists(c_path), os.path.exists(a_path)
        has_state = (not is_v6) and os.path.exists(s_path)
        has_city = self.cities is not None and os.path.exists(self._p(f"{pfx}-city-ranges.bin")) and os.path.exists(self._p(f"{pfx}-city.bin"))

        row_idx = self._bsearch_ranges(self._p(f"{pfx}-ranges.bin"), target, is_v6)
        c_cid = self._read_col(c_path, row_idx) if has_country else 0
        a_cid = self._read_col(a_path, row_idx) if has_asn else 0
        s_cid = self._read_col(s_path, row_idx) if has_state else 0
        city_cid = self._read_col(self._p(f"{pfx}-city.bin"), self._bsearch_ranges(self._p(f"{pfx}-city-ranges.bin"), target, is_v6)) if has_city else 0

        if not c_cid and not a_cid and not s_cid and not city_cid:
            return {"success": False, "ip": ip_str, "query": raw, "type": ip_type, "message": "IP not found in database"}

        out = {"success": True, "ip": ip_str, "query": raw, "type": ip_type}
        iso = ""
        if has_country:
            c = self.countries[c_cid] if 0 < c_cid < len(self.countries) else ["", "", "", ""]
            iso = c[0] or ""
            out.update({"continent": c[3] or None, "continent_code": c[2] or None, "country": c[1] or None, "country_code": iso or None, "flag": _iso_to_flag(iso)})

        region = tz = city = lat = lon = None
        if has_state and 0 < s_cid < len(self.states):
            sp = str(self.states[s_cid]).split("|")
            region, tz = (sp[1] or None), (sp[2] or None)
        if has_city and 0 < city_cid < len(self.cities):
            cp = str(self.cities[city_cid]).split("|")
            if not has_country and cp[0]:
                iso = cp[0]
                out.update({"country_code": iso, "flag": _iso_to_flag(iso)})
            region, city = (cp[1] or region), (cp[2] or None)
            try:
                lat = float(cp[3]) if cp[3] else None
                lon = float(cp[4]) if cp[4] else None
            except ValueError:
                pass
            tz = cp[5] or tz

        if has_state or has_city:
            out["region"] = region
        if has_state or has_city or (has_country and iso in self.single_tz):
            out["timezone"] = tz or self.single_tz.get(iso) or None
        if has_city:
            if not has_country and "country_code" not in out:
                out.update({"country_code": None, "flag": "🌐"})
            out.update({"city": city, "latitude": lat, "longitude": lon})
        if has_asn:
            ap = str(self.asns[a_cid]).split("\t") if 0 < a_cid < len(self.asns) else ["", ""]
            asn = f"AS{ap[0]}" if ap[0] and ap[0] != "0" else None
            isp = ap[1] if len(ap) > 1 and ap[1] != "Unknown" else None
            out.update({"asn": asn, "isp": isp, "is_datacenter": bool(DC_RE.search(isp)) if isp else None})
        return out

    def lookup_batch(self, ips: list[str]) -> dict:
        results = [self.lookup(x) for x in ips]
        return {"success": True, "count": len(results), "results": results}

    def _read_index_spans(self, range_file: str, idx_file: str, ids: list[int], is_v6: bool, as_cidr: bool, limit: int) -> list:
        rp, ip = self._p(range_file), self._p(idx_file)
        if not ids or not os.path.exists(rp) or not os.path.exists(ip):
            return []
        out, addr_cls, max_ip = [], (ipaddress.IPv6Address if is_v6 else ipaddress.IPv4Address), (MAX_V6 if is_v6 else MAX_V4)
        with open(ip, "rb") as ixf, open(rp, "rb") as rf:
            imagic, num_ids, _, _ = struct.unpack("<4s3I", ixf.read(16))
            rmagic, _, rcount, _ = struct.unpack("<4s3I", rf.read(16))
            if imagic != b"GFI3" or rmagic != (b"GFR6" if is_v6 else b"GFR4"):
                return []
            spans_base = 16 + num_ids * 8
            for cid in ids:
                if cid <= 0 or cid >= num_ids:
                    continue
                ixf.seek(16 + cid * 8)
                off, cnt = struct.unpack("<II", ixf.read(8))
                if not cnt:
                    continue
                ixf.seek(spans_base + off * 8)
                raw_spans = ixf.read(cnt * 8)
                for k in range(0, len(raw_spans), 8):
                    r0, r1 = struct.unpack("<II", raw_spans[k : k + 8])
                    s_int = self._read_start(rf, r0, is_v6)
                    e_int = (self._read_start(rf, r1 + 1, is_v6) - 1) if (r1 + 1 < rcount) else max_ip
                    if as_cidr:
                        for net in ipaddress.summarize_address_range(addr_cls(s_int), addr_cls(e_int)):
                            out.append(str(net))
                            if len(out) >= limit:
                                return out
                    else:
                        out.append({"start": str(addr_cls(s_int)), "end": str(addr_cls(e_int))})
                        if len(out) >= limit:
                            return out
        return out

    def reverse(self, field: str, query: str, ip_version: str = "both", as_cidr: bool = False, limit: int = 5000) -> dict:
        """Reverse lookup: find IP ranges/CIDRs for a country, asn, isp, state, timezone, or city."""
        f = (field or "").strip().lower()
        q = (query or "").strip().lower()
        ids, mod, rng_pfx = [], "", ""

        if f == "country":
            ids = [i for i, c in enumerate(self.countries) if i > 0 and (c[0].lower() == q or c[1].lower() == q)]
            mod, rng_pfx = "country", ""
        elif f in ("asn", "isp", "org"):
            q_num = q.lstrip("as")
            ids = [i for i, row in enumerate(self.asns) if i > 0 and ((f == "asn" and row.split("\t")[0].lower() == q_num) or (f != "asn" and q in row.lower()))]
            mod, rng_pfx = "asn", ""
        elif f in ("state", "region", "timezone"):
            idx_pos = 2 if f == "timezone" else 1
            ids = [i for i, row in enumerate(self.states) if i > 0 and len(row.split("|")) > idx_pos and q in row.split("|")[idx_pos].lower()]
            mod, rng_pfx = "state", ""
        elif f == "city" and self.cities:
            ids = [i for i, row in enumerate(self.cities) if i > 0 and len(row.split("|")) > 2 and q in row.split("|")[2].lower()]
            mod, rng_pfx = "city", "city-"
        else:
            return {"success": False, "message": f"Unsupported field or missing dictionary: {field}"}

        v4 = self._read_index_spans(f"v4-{rng_pfx}ranges.bin", f"v4-{mod}.idx.bin", ids, False, as_cidr, limit) if ip_version in ("both", "v4", "4") else []
        v6 = self._read_index_spans(f"v6-{rng_pfx}ranges.bin", f"v6-{mod}.idx.bin", ids, True, as_cidr, limit) if (ip_version in ("both", "v6", "6") and mod != "state") else []
        return {"success": True, "field": f, "query": query, "ipv4_count": len(v4), "ipv6_count": len(v6), "ipv4": v4, "ipv6": v6}