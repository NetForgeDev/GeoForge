import csv
from datetime import datetime, timezone
import io
import ipaddress
import json
import os
import struct
import time
import urllib.request

IPV4_SOURCES = [
    ("cidr", "https://raw.githubusercontent.com/datasets/geoip2-ipv4/main/data/geoip2-ipv4.csv"),
    ("cidr", "https://datahub.io/core/geoip2-ipv4/_r/-/data/geoip2-ipv4.csv"),
    ("range", "https://raw.githubusercontent.com/sapics/ip-location-db/main/geolite2-country/geolite2-country-ipv4.csv"),
    ("range", "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-country/dbip-country-ipv4.csv"),
]
IPV6_SOURCES = [
    ("range", "https://raw.githubusercontent.com/sapics/ip-location-db/main/geolite2-country/geolite2-country-ipv6.csv"),
    ("range", "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-country/dbip-country-ipv6.csv"),
    ("range", "https://raw.githubusercontent.com/sapics/ip-location-db/main/user-country/user-country-ipv6.csv"),
]
MASK64 = (1 << 64) - 1

root_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
src_dir, dist_dir = os.path.join(root_dir, "src"), os.path.join(root_dir, "dist")
os.makedirs(src_dir, exist_ok=True)
os.makedirs(dist_dir, exist_ok=True)


def download_text(url, retries=3):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "GeoForge-Builder/2.0"})
            with urllib.request.urlopen(req, timeout=90) as resp:
                return resp.read().decode("utf-8")
        except Exception as err:
            last_err = err
            if attempt < retries:
                time.sleep(attempt * 3)
    raise last_err


def merge_ranges(ranges):
    ranges.sort(key=lambda x: (x[0], x[1]))
    merged = []
    for start, end, cid in ranges:
        if merged and merged[-1][2] == cid and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, cid])
    return merged


def get_cid(countries, country_map, iso_to_cid, iso, name, cont_code="", cont_name=""):
    key = (iso, name, cont_code, cont_name)
    if key not in country_map:
        cid = len(countries)
        country_map[key] = cid
        countries.append([iso, name, cont_code, cont_name])
        if iso and iso not in iso_to_cid:
            iso_to_cid[iso] = cid
        return cid
    return country_map[key]


def load_ipv4():
    for fmt, url in IPV4_SOURCES:
        try:
            print(f"Trying IPv4 ({fmt}): {url}")
            text = download_text(url)
            countries = [["", "Unknown", "", ""]]
            country_map = {("", "Unknown", "", ""): 0}
            iso_to_cid, ranges, iran_cidrs = {}, [], []

            if fmt == "cidr":
                for row in csv.DictReader(io.StringIO(text)):
                    net_str = (row.get("network") or "").strip()
                    cont_code = (row.get("continent_code") or "").strip()
                    cont_name = (row.get("continent_name") or "").strip()
                    iso = (row.get("country_iso_code") or "").strip().upper()
                    name = (row.get("country_name") or "").strip()
                    if not net_str or (not iso and not cont_code):
                        continue
                    try:
                        net = ipaddress.IPv4Network(net_str, strict=False)
                        s, e = int(net.network_address), int(net.broadcast_address)
                    except ValueError:
                        continue
                    cid = get_cid(countries, country_map, iso_to_cid, iso, name, cont_code, cont_name)
                    ranges.append((s, e, cid))
                    if iso == "IR":
                        iran_cidrs.append((s, net.prefixlen))
            else:
                for row in csv.reader(io.StringIO(text)):
                    if len(row) < 3:
                        continue
                    s_str, e_str, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                    if not s_str or not e_str or not iso:
                        continue
                    try:
                        s_addr, e_addr = ipaddress.IPv4Address(s_str), ipaddress.IPv4Address(e_str)
                    except ValueError:
                        continue
                    cid = get_cid(countries, country_map, iso_to_cid, iso, "Iran" if iso == "IR" else iso)
                    ranges.append((int(s_addr), int(e_addr), cid))
                    if iso == "IR":
                        for net in ipaddress.summarize_address_range(s_addr, e_addr):
                            iran_cidrs.append((int(net.network_address), net.prefixlen))

            if len(ranges) < 50000:
                raise RuntimeError(f"Too few IPv4 rows: {len(ranges)}")
            return ranges, iran_cidrs, countries, country_map, iso_to_cid, url
        except Exception as err:
            print(f"IPv4 source failed ({url}): {err}")
    raise RuntimeError("All IPv4 sources failed.")


def load_ipv6(countries, country_map, iso_to_cid):
    for _, url in IPV6_SOURCES:
        try:
            print(f"Trying IPv6: {url}")
            text = download_text(url)
            c_copy, cm_copy, i2c_copy = list(countries), dict(country_map), dict(iso_to_cid)
            ranges = []
            for row in csv.reader(io.StringIO(text)):
                if len(row) < 3:
                    continue
                s_str, e_str, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                if not s_str or not e_str or not iso:
                    continue
                try:
                    s_int, e_int = int(ipaddress.IPv6Address(s_str)), int(ipaddress.IPv6Address(e_str))
                except ValueError:
                    continue
                cid = i2c_copy.get(iso) or get_cid(c_copy, cm_copy, i2c_copy, iso, iso)
                ranges.append((s_int, e_int, cid))
            if len(ranges) < 10000:
                raise RuntimeError(f"Too few IPv6 rows: {len(ranges)}")
            return ranges, c_copy, i2c_copy, url
        except Exception as err:
            print(f"IPv6 source failed ({url}): {err}")
    raise RuntimeError("All IPv6 sources failed.")


def source_label(url):
    parts = url.split("/")
    if "raw.githubusercontent.com" in url and len(parts) >= 5:
        repo = f"{parts[3]}/{parts[4]}"
        if "sapics/ip-location-db" in repo and len(parts) >= 7:
            return f"{repo} ({parts[6]})"
        return repo
    if "datahub.io" in url and len(parts) >= 5:
        return f"datahub.io/{parts[3]}/{parts[4]}"
    return parts[2] if "://" in url else url


def build():
    v4_ranges, v4_iran_cidrs, countries, country_map, iso_to_cid, v4_url = load_ipv4()
    v6_ranges, countries, iso_to_cid, v6_url = load_ipv6(countries, country_map, iso_to_cid)

    v4_merged = merge_ranges(v4_ranges)
    with open(os.path.join(src_dir, "db-v4-global.bin"), "wb") as f:
        for s, e, cid in v4_merged:
            f.write(struct.pack("<III", s, e, cid))

    v4_iran_cidrs.sort(key=lambda x: x[0])
    with open(os.path.join(dist_dir, "db-v4-iran.bin"), "wb") as f:
        for ip_int, prefix in v4_iran_cidrs:
            f.write(struct.pack("!IB2s25s", ip_int, prefix, b"IR", b"Iran".ljust(25, b"\0")))

    v6_merged = merge_ranges(v6_ranges)
    with open(os.path.join(src_dir, "db-v6-global.bin"), "wb") as f:
        for s, e, cid in v6_merged:
            f.write(struct.pack("<QQQQQ", s >> 64, s & MASK64, e >> 64, e & MASK64, cid))

    ir_cid = iso_to_cid.get("IR")
    v6_iran = [r for r in v6_merged if ir_cid is not None and r[2] == ir_cid]
    with open(os.path.join(dist_dir, "db-v6-iran.bin"), "wb") as f:
        for s, e, _ in v6_iran:
            f.write(struct.pack("<QQQQ", s >> 64, s & MASK64, e >> 64, e & MASK64))

    with open(os.path.join(src_dir, "countries.json"), "w", encoding="utf-8") as f:
        json.dump(countries, f, ensure_ascii=False, separators=(",", ":"))

    meta = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "v4Source": source_label(v4_url),
        "v6Source": source_label(v6_url),
        "v4Count": len(v4_merged),
        "v6Count": len(v6_merged),
        "v4IranCount": len(v4_iran_cidrs),
        "v6IranCount": len(v6_iran),
    }
    with open(os.path.join(src_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, separators=(",", ":"))

    print(f"Done! v4={len(v4_merged)} (IR={len(v4_iran_cidrs)}), v6={len(v6_merged)} (IR={len(v6_iran)})")


if __name__ == "__main__":
    build()