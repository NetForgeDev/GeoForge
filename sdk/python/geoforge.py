"""
GeoForge Python SDK — Official drop-in client (API Mode + Offline .bin Mode)
Requirements: Python 3.8+ (zero external dependencies)
"""

import ipaddress
import json
import os
import struct
import urllib.error
import urllib.parse
import urllib.request

MASK64 = (1 << 64) - 1


def _iso_to_flag(iso: str) -> str:
    iso = (iso or "").strip().upper()
    if len(iso) == 2 and "A" <= iso[0] <= "Z" and "A" <= iso[1] <= "Z":
        return chr(127397 + ord(iso[0])) + chr(127397 + ord(iso[1]))
    return "🌐"


def _normalize_countries(countries) -> set[str]:
    items = countries if isinstance(countries, (list, tuple, set)) else str(countries).split(",")
    return {str(c).strip().upper() for c in items if str(c).strip()}


class _BaseFilterMixin:
    def lookup(self, ip: str | None = None) -> dict:
        raise NotImplementedError

    def is_country(self, ip: str, countries) -> bool:
        """Returns True if IP belongs to allowed country/countries (e.g. 'IR' or ['IR', 'TR']), else False."""
        return self.allow_only(ip, countries) is not False

    def allow_only(self, ip: str, countries):
        """Returns location dict if IP matches allowed country/countries, otherwise False."""
        allowed = _normalize_countries(countries)
        res = self.lookup(ip)
        code = (res.get("country_code") or "").upper()
        return res if res.get("success") and code in allowed else False

    def is_blocked(self, ip: str, blocked_countries) -> bool:
        """Returns True if IP belongs to any blocked country, else False."""
        return self.is_country(ip, blocked_countries)


class GeoForgeClient(_BaseFilterMixin):
    """Connects to your GeoForge Cloudflare Worker API."""

    def __init__(self, base_url: str, token: str = "", timeout: int = 8):
        self.base_url = base_url.rstrip("/")
        self.token = token.strip()
        self.timeout = timeout

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        headers = {"Accept": "application/json", "User-Agent": "GeoForge-Python-SDK/1.0"}
        prefix = f"/{urllib.parse.quote(self.token, safe='')}" if self.token else ""
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")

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
    """Offline reader for GeoForge .bin databases (global 12B/40B + countries.json, or 32B Iran .bin)."""

    def __init__(self, v4_bin_path: str | None = None, countries_json_path: str | None = None, v6_bin_path: str | None = None):
        self.v4_bin_path = v4_bin_path
        self.v6_bin_path = v6_bin_path
        self.countries = None
        if countries_json_path and os.path.exists(countries_json_path):
            with open(countries_json_path, "r", encoding="utf-8") as f:
                self.countries = json.load(f)

    def _format_cid(self, ip_str: str, ip_type: str, cid: int) -> dict:
        c = self.countries[cid] if (self.countries and 0 <= cid < len(self.countries)) else ["", "Unknown", "", ""]
        return {
            "success": True, "ip": ip_str, "query": ip_str, "type": ip_type,
            "continent": c[3] or None, "continent_code": c[2] or None,
            "country": c[1] or None, "country_code": c[0] or None, "flag": _iso_to_flag(c[0]),
        }

    def lookup(self, ip: str | None = None) -> dict:
        raw = (ip or "").strip()
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            return {"success": False, "ip": None, "query": raw, "message": "Invalid IP address"}

        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped

        if isinstance(addr, ipaddress.IPv4Address):
            if not self.v4_bin_path or not os.path.exists(self.v4_bin_path):
                return {"success": False, "ip": str(addr), "query": raw, "message": "IPv4 binary database not found"}
            return self._search_v4(str(addr), int(addr))

        if not self.v6_bin_path or not os.path.exists(self.v6_bin_path):
            return {"success": False, "ip": str(addr), "query": raw, "message": "IPv6 binary database not found"}
        return self._search_v6(str(addr), int(addr))

    def lookup_batch(self, ips: list[str]) -> dict:
        results = [self.lookup(x) for x in ips]
        return {"success": True, "count": len(results), "results": results}

    def _search_v4(self, ip_str: str, target: int) -> dict:
        is_global = self.countries is not None
        rec_size = 12 if is_global else 32
        total = os.path.getsize(self.v4_bin_path) // rec_size
        low, high = 0, total - 1
        with open(self.v4_bin_path, "rb") as f:
            while low <= high:
                mid = (low + high) // 2
                f.seek(mid * rec_size)
                buf = f.read(rec_size)
                if is_global:
                    s, e, cid = struct.unpack("<III", buf)
                    if s <= target <= e:
                        return self._format_cid(ip_str, "IPv4", cid)
                else:
                    s, prefix, iso_b, name_b = struct.unpack("!IB2s25s", buf)
                    e = s + (1 << (32 - prefix)) - 1
                    if s <= target <= e:
                        iso = iso_b.rstrip(b"\0").decode("ascii", "ignore")
                        name = name_b.rstrip(b"\0").decode("utf-8", "ignore")
                        return {"success": True, "ip": ip_str, "query": ip_str, "type": "IPv4", "country": name or None, "country_code": iso or None, "flag": _iso_to_flag(iso)}
                if target < s:
                    high = mid - 1
                else:
                    low = mid + 1
        return {"success": False, "ip": ip_str, "query": ip_str, "type": "IPv4", "message": "IP not found in database"}

    def _search_v6(self, ip_str: str, target: int) -> dict:
        is_global = self.countries is not None
        rec_size = 40 if is_global else 32
        total = os.path.getsize(self.v6_bin_path) // rec_size
        low, high = 0, total - 1
        with open(self.v6_bin_path, "rb") as f:
            while low <= high:
                mid = (low + high) // 2
                f.seek(mid * rec_size)
                buf = f.read(rec_size)
                if is_global:
                    s_hi, s_lo, e_hi, e_lo, cid = struct.unpack("<QQQQQ", buf)
                else:
                    s_hi, s_lo, e_hi, e_lo = struct.unpack("<QQQQ", buf)
                s, e = (s_hi << 64) | s_lo, (e_hi << 64) | e_lo
                if s <= target <= e:
                    if is_global:
                        return self._format_cid(ip_str, "IPv6", cid)
                    return {"success": True, "ip": ip_str, "query": ip_str, "type": "IPv6", "country": "Iran", "country_code": "IR", "flag": _iso_to_flag("IR")}
                if target < s:
                    high = mid - 1
                else:
                    low = mid + 1
        return {"success": False, "ip": ip_str, "query": ip_str, "type": "IPv6", "message": "IP not found in database"}


# Example Usage:
# geo = GeoForgeClient("https://geoforge.your-subdomain.workers.dev", token="tk_your_token")
# if not geo.is_country("8.8.8.8", ["IR", "TR"]):
#     print("Blocked or unsupported country!")
#
# offline = GeoForgeBinary(v4_bin_path="db-v4-global.bin", countries_json_path="countries.json")
# res = offline.allow_only("5.200.1.1", "IR")  # returns dict or False