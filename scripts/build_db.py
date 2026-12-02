import csv
import io
import ipaddress
import json
import os
import struct
import urllib.request

IPV4_CSV_URL = "https://raw.githubusercontent.com/datasets/geoip2-ipv4/main/data/geoip2-ipv4.csv"
IPV6_CSV_URL = "https://raw.githubusercontent.com/sapics/ip-location-db/main/geolite2-country/geolite2-country-ipv6.csv"
MASK64 = (1 << 64) - 1

root_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
src_dir = os.path.join(root_dir, "src")
dist_dir = os.path.join(root_dir, "dist")
os.makedirs(src_dir, exist_ok=True)
os.makedirs(dist_dir, exist_ok=True)


def download_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "geoip-worker-builder/2.0"})
    with urllib.request.urlopen(req, timeout=90) as resp:
        return resp.read().decode("utf-8")


def merge_ranges(ranges):
    ranges.sort(key=lambda x: (x[0], x[1]))
    merged = []
    for start, end, cid in ranges:
        if merged and merged[-1][2] == cid and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, cid])
    return merged


def build():
    print("Downloading IPv4 CSV...")
    v4_reader = csv.DictReader(io.StringIO(download_text(IPV4_CSV_URL)))

    countries = [["", "Unknown", "", ""]]
    country_map = {("", "Unknown", "", ""): 0}
    iso_to_cid = {}
    v4_ranges = []
    v4_iran_cidrs = []

    for row in v4_reader:
        net_str = (row.get("network") or "").strip()
        cont_code = (row.get("continent_code") or "").strip()
        cont_name = (row.get("continent_name") or "").strip()
        iso = (row.get("country_iso_code") or "").strip().upper()
        name = (row.get("country_name") or "").strip()
        if not net_str or (not iso and not cont_code):
            continue
        try:
            net = ipaddress.IPv4Network(net_str, strict=False)
            start_ip, end_ip = int(net.network_address), int(net.broadcast_address)
        except ValueError:
            continue

        key = (iso, name, cont_code, cont_name)
        if key not in country_map:
            cid = len(countries)
            country_map[key] = cid
            countries.append([iso, name, cont_code, cont_name])
            if iso and iso not in iso_to_cid:
                iso_to_cid[iso] = cid
        else:
            cid = country_map[key]

        v4_ranges.append((start_ip, end_ip, cid))
        if iso == "IR":
            v4_iran_cidrs.append((start_ip, net.prefixlen))

    if len(v4_ranges) < 50000:
        raise RuntimeError(f"IPv4 dataset incomplete: {len(v4_ranges)} rows")

    v4_merged = merge_ranges(v4_ranges)
    with open(os.path.join(src_dir, "db-v4-global.bin"), "wb") as f:
        for s, e, cid in v4_merged:
            f.write(struct.pack("<III", s, e, cid))

    # Iran-only output compatible with PHP script (!IB2s25s = 32 bytes)
    v4_iran_cidrs.sort(key=lambda x: x[0])
    with open(os.path.join(dist_dir, "db-v4-iran.bin"), "wb") as f:
        for ip_int, prefix in v4_iran_cidrs:
            f.write(struct.pack("!IB2s25s", ip_int, prefix, b"IR", b"Iran".ljust(25, b"\0")))

    print("Downloading IPv6 CSV...")
    v6_reader = csv.reader(io.StringIO(download_text(IPV6_CSV_URL)))
    v6_ranges = []
    for row in v6_reader:
        if len(row) < 3:
            continue
        s_str, e_str, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
        if not s_str or not e_str or not iso:
            continue
        try:
            s_int, e_int = int(ipaddress.IPv6Address(s_str)), int(ipaddress.IPv6Address(e_str))
        except ValueError:
            continue

        if iso not in iso_to_cid:
            cid = len(countries)
            countries.append([iso, iso, "", ""])
            iso_to_cid[iso] = cid
        v6_ranges.append((s_int, e_int, iso_to_cid[iso]))

    if len(v6_ranges) < 10000:
        raise RuntimeError(f"IPv6 dataset incomplete: {len(v6_ranges)} rows")

    v6_merged = merge_ranges(v6_ranges)
    with open(os.path.join(src_dir, "db-v6-global.bin"), "wb") as f:
        for s, e, cid in v6_merged:
            f.write(struct.pack("<QQQQQ", s >> 64, s & MASK64, e >> 64, e & MASK64, cid))

    with open(os.path.join(src_dir, "countries.json"), "w", encoding="utf-8") as f:
        json.dump(countries, f, ensure_ascii=False, separators=(",", ":"))

    print(f"Done! v4={len(v4_merged)}, v4_iran_php={len(v4_iran_cidrs)}, v6={len(v6_merged)}")


if __name__ == "__main__":
    build()