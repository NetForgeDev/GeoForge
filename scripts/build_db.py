import csv
from datetime import datetime, timezone
import gzip
import io
import ipaddress
import json
import os
import struct
import time
import urllib.request
from tz_map import resolve_tz

IPV4_SOURCES = [
    ("cidr", "https://raw.githubusercontent.com/datasets/geoip2-ipv4/main/data/geoip2-ipv4.csv"),
    ("cidr", "https://datahub.io/core/geoip2-ipv4/_r/-/data/geoip2-ipv4.csv"),
    ("range", "https://raw.githubusercontent.com/sapics/ip-location-db/main/geolite2-country/geolite2-country-ipv4.csv"),
    ("range", "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-country/dbip-country-ipv4.csv"),
]
IPV6_SOURCES = [
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/geolite2-country/geolite2-country-ipv6.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-country/dbip-country-ipv6.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/user-country/user-country-ipv6.csv",
]
ASN4_SOURCES = [
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/asn/asn-ipv4.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/geolite2-asn/geolite2-asn-ipv4.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-asn/dbip-asn-ipv4.csv",
]
ASN6_SOURCES = [
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/asn/asn-ipv6.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/geolite2-asn/geolite2-asn-ipv6.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-asn/dbip-asn-ipv6.csv",
]
CITY4_SOURCES = [
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-city/dbip-city-ipv4.csv.gz",
    "https://github.com/sapics/ip-location-db/releases/download/latest/dbip-city-ipv4.csv.gz",
]
CITY6_SOURCES = [
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-city/dbip-city-ipv6.csv.gz",
    "https://github.com/sapics/ip-location-db/releases/download/latest/dbip-city-ipv6.csv.gz",
]
MASK64 = (1 << 64) - 1

root_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
src_dir, dist_dir = os.path.join(root_dir, "src"), os.path.join(root_dir, "dist")
os.makedirs(src_dir, exist_ok=True)
os.makedirs(dist_dir, exist_ok=True)


def download_bytes(url, retries=3):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "GeoForge-Builder/2.1"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                return resp.read()
        except Exception as err:
            last_err = err
            if attempt < retries:
                time.sleep(attempt * 3)
    raise last_err


def open_text_stream(url):
    raw = download_bytes(url)
    if url.endswith(".gz"):
        return io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(raw)), encoding="utf-8", errors="replace")
    return io.StringIO(raw.decode("utf-8", errors="replace"))


def merge_ranges(ranges):
    ranges.sort(key=lambda x: (x[0], x[1]))
    merged = []
    for start, end, cid in ranges:
        if merged and merged[-1][2] == cid and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end, cid])
    return merged


def source_label(url):
    parts = url.split("/")
    if "github.com" in url and len(parts) >= 5:
        repo = f"{parts[3]}/{parts[4]}"
        if "sapics/ip-location-db" in repo and len(parts) >= 7:
            return f"{repo} ({parts[6]})"
        return repo
    if "datahub.io" in url and len(parts) >= 5:
        return f"datahub.io/{parts[3]}/{parts[4]}"
    return parts[2] if "://" in url else url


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
            stream = open_text_stream(url)
            countries, country_map = [["", "Unknown", "", ""]], {("", "Unknown", "", ""): 0}
            iso_to_cid, ranges, iran_cidrs = {}, [], []
            if fmt == "cidr":
                for row in csv.DictReader(stream):
                    net_str = (row.get("network") or "").strip()
                    cc, cn = (row.get("continent_code") or "").strip(), (row.get("continent_name") or "").strip()
                    iso, name = (row.get("country_iso_code") or "").strip().upper(), (row.get("country_name") or "").strip()
                    if not net_str or (not iso and not cc):
                        continue
                    try:
                        net = ipaddress.IPv4Network(net_str, strict=False)
                        s, e = int(net.network_address), int(net.broadcast_address)
                    except ValueError:
                        continue
                    cid = get_cid(countries, country_map, iso_to_cid, iso, name, cc, cn)
                    ranges.append((s, e, cid))
                    if iso == "IR":
                        iran_cidrs.append((s, net.prefixlen))
            else:
                for row in csv.reader(stream):
                    if len(row) < 3:
                        continue
                    s_str, e_str, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                    if not s_str or not e_str or not iso:
                        continue
                    try:
                        s_a, e_a = ipaddress.IPv4Address(s_str), ipaddress.IPv4Address(e_str)
                    except ValueError:
                        continue
                    cid = get_cid(countries, country_map, iso_to_cid, iso, "Iran" if iso == "IR" else iso)
                    ranges.append((int(s_a), int(e_a), cid))
                    if iso == "IR":
                        for net in ipaddress.summarize_address_range(s_a, e_a):
                            iran_cidrs.append((int(net.network_address), net.prefixlen))
            if len(ranges) < 50000:
                raise RuntimeError(f"Too few IPv4 rows: {len(ranges)}")
            return ranges, iran_cidrs, countries, country_map, iso_to_cid, url
        except Exception as err:
            print(f"IPv4 source failed ({url}): {err}")
    raise RuntimeError("All IPv4 sources failed.")


def load_ipv6(countries, country_map, iso_to_cid):
    for url in IPV6_SOURCES:
        try:
            print(f"Trying IPv6: {url}")
            c_cp, cm_cp, i2c_cp, ranges = list(countries), dict(country_map), dict(iso_to_cid), []
            for row in csv.reader(open_text_stream(url)):
                if len(row) < 3:
                    continue
                s_str, e_str, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                if not s_str or not e_str or not iso:
                    continue
                try:
                    s_i, e_i = int(ipaddress.IPv6Address(s_str)), int(ipaddress.IPv6Address(e_str))
                except ValueError:
                    continue
                cid = i2c_cp.get(iso) or get_cid(c_cp, cm_cp, i2c_cp, iso, iso)
                ranges.append((s_i, e_i, cid))
            if len(ranges) < 10000:
                raise RuntimeError(f"Too few IPv6 rows: {len(ranges)}")
            return ranges, c_cp, i2c_cp, url
        except Exception as err:
            print(f"IPv6 source failed ({url}): {err}")
    raise RuntimeError("All IPv6 sources failed.")


def load_asn_pair():
    asns, asn_map = ["0\tUnknown"], {("0", "Unknown"): 0}
    def parse_asn(sources, is_v6):
        for url in sources:
            try:
                print(f"Trying ASN {'v6' if is_v6 else 'v4'}: {url}")
                a_cp, am_cp, ranges = list(asns), dict(asn_map), []
                cls = ipaddress.IPv6Address if is_v6 else ipaddress.IPv4Address
                for row in csv.reader(open_text_stream(url)):
                    if len(row) < 4:
                        continue
                    s_str, e_str = row[0].strip(), row[1].strip()
                    num = row[2].strip().lstrip("ASas") or "0"
                    org = row[3].strip().replace("\t", " ") or "Unknown"
                    try:
                        s_i, e_i = int(cls(s_str)), int(cls(e_str))
                    except ValueError:
                        continue
                    k = (num, org)
                    if k not in am_cp:
                        am_cp[k] = len(a_cp)
                        a_cp.append(f"{num}\t{org}")
                    ranges.append((s_i, e_i, am_cp[k]))
                if len(ranges) < 10000:
                    raise RuntimeError(f"Too few ASN rows: {len(ranges)}")
                return ranges, a_cp, am_cp, url
            except Exception as err:
                print(f"ASN source failed ({url}): {err}")
        return None
    r4 = parse_asn(ASN4_SOURCES, False)
    if not r4:
        return [], [], asns, ""
    v4_ranges, asns, asn_map, url4 = r4
    r6 = parse_asn(ASN6_SOURCES, True)
    v6_ranges = r6[0] if r6 else []
    if r6:
        asns = r6[1]
    return merge_ranges(v4_ranges), merge_ranges(v6_ranges), asns, url4


def build_state_and_city():
    states, state_map, state_tz = ["||"], {("", ""): 0}, {}
    cities, city_map = ["|||||"], {("", "", "", "", ""): 0}
    state_ranges, city4_count, city6_count, city_url = [], 0, 0, ""

    for url in CITY4_SOURCES:
        try:
            print(f"Trying City IPv4: {url}")
            stream = open_text_stream(url)
            city_bin_path = os.path.join(dist_dir, "db-v4-city.bin")
            prev = None
            with open(city_bin_path, "wb") as cf:
                for row in csv.reader(stream):
                    if len(row) < 9:
                        continue
                    s_str, e_str, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                    st = row[3].strip().replace("|", " ")
                    ct = row[5].strip().replace("|", " ")
                    lat_s, lon_s = row[7].strip(), row[8].strip()
                    tz_raw = row[9].strip() if len(row) > 9 else ""
                    if not s_str or not e_str or not iso:
                        continue
                    try:
                        s_i, e_i = int(ipaddress.IPv4Address(s_str)), int(ipaddress.IPv4Address(e_str))
                    except ValueError:
                        continue
                    sk = (iso, st)
                    if sk not in state_map:
                        tz = tz_raw or state_tz.get(sk) or resolve_tz(iso, lat_s or None, lon_s or None)
                        state_tz[sk] = tz
                        state_map[sk] = len(states)
                        states.append(f"{iso}|{st}|{tz}")
                    state_ranges.append((s_i, e_i, state_map[sk]))

                    ck = (iso, st, ct, lat_s, lon_s)
                    if ck not in city_map:
                        tz_c = tz_raw or resolve_tz(iso, lat_s or None, lon_s or None) or state_tz.get(sk, "")
                        city_map[ck] = len(cities)
                        cities.append(f"{iso}|{st}|{ct}|{lat_s}|{lon_s}|{tz_c}")
                    cid = city_map[ck]
                    if prev and prev[2] == cid and s_i <= prev[1] + 1:
                        prev[1] = max(prev[1], e_i)
                    else:
                        if prev:
                            cf.write(struct.pack("<III", *prev))
                            city4_count += 1
                        prev = [s_i, e_i, cid]
                if prev:
                    cf.write(struct.pack("<III", *prev))
                    city4_count += 1
            if city4_count < 100000:
                raise RuntimeError(f"Too few City v4 rows: {city4_count}")
            city_url = url
            break
        except Exception as err:
            print(f"City IPv4 failed ({url}): {err}")
            state_ranges, city4_count = [], 0

    if city_url:
        for url in CITY6_SOURCES:
            try:
                print(f"Trying City IPv6: {url}")
                prev = None
                with open(os.path.join(dist_dir, "db-v6-city.bin"), "wb") as cf6:
                    for row in csv.reader(open_text_stream(url)):
                        if len(row) < 9:
                            continue
                        s_str, e_str, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                        st, ct = row[3].strip().replace("|", " "), row[5].strip().replace("|", " ")
                        lat_s, lon_s = row[7].strip(), row[8].strip()
                        tz_raw = row[9].strip() if len(row) > 9 else ""
                        try:
                            s_i, e_i = int(ipaddress.IPv6Address(s_str)), int(ipaddress.IPv6Address(e_str))
                        except ValueError:
                            continue
                        ck = (iso, st, ct, lat_s, lon_s)
                        if ck not in city_map:
                            tz_c = tz_raw or resolve_tz(iso, lat_s or None, lon_s or None) or state_tz.get((iso, st), "")
                            city_map[ck] = len(cities)
                            cities.append(f"{iso}|{st}|{ct}|{lat_s}|{lon_s}|{tz_c}")
                        cid = city_map[ck]
                        if prev and prev[2] == cid and s_i <= prev[1] + 1:
                            prev[1] = max(prev[1], e_i)
                        else:
                            if prev:
                                s, e, c_id = prev
                                cf6.write(struct.pack("<QQQQQ", s >> 64, s & MASK64, e >> 64, e & MASK64, c_id))
                                city6_count += 1
                            prev = [s_i, e_i, cid]
                    if prev:
                        s, e, c_id = prev
                        cf6.write(struct.pack("<QQQQQ", s >> 64, s & MASK64, e >> 64, e & MASK64, c_id))
                        city6_count += 1
                break
            except Exception as err:
                print(f"City IPv6 failed ({url}): {err}")

    if city_url:
        with open(os.path.join(dist_dir, "cities.json"), "w", encoding="utf-8") as f:
            json.dump(cities, f, ensure_ascii=False, separators=(",", ":"))
    return merge_ranges(state_ranges) if state_ranges else [], states, city_url, city4_count, city6_count


def build():
    v4_ranges, v4_iran_cidrs, countries, country_map, iso_to_cid, v4_url = load_ipv4()
    v6_ranges, countries, iso_to_cid, v6_url = load_ipv6(countries, country_map, iso_to_cid)
    asn4, asn6, asns, asn_url = load_asn_pair()
    state4, states, city_url, city4_cnt, city6_cnt = build_state_and_city()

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

    with open(os.path.join(src_dir, "db-v4-asn.bin"), "wb") as f:
        for s, e, aid in asn4:
            f.write(struct.pack("<III", s, e, aid))
    with open(os.path.join(src_dir, "db-v6-asn.bin"), "wb") as f:
        for s, e, aid in asn6:
            f.write(struct.pack("<QQQQQ", s >> 64, s & MASK64, e >> 64, e & MASK64, aid))
    with open(os.path.join(src_dir, "asns.json"), "w", encoding="utf-8") as f:
        json.dump(asns, f, ensure_ascii=False, separators=(",", ":"))

    with open(os.path.join(src_dir, "db-v4-state.bin"), "wb") as f:
        for s, e, sid in state4:
            f.write(struct.pack("<III", s, e, sid))
    with open(os.path.join(src_dir, "states.json"), "w", encoding="utf-8") as f:
        json.dump(states, f, ensure_ascii=False, separators=(",", ":"))

    with open(os.path.join(src_dir, "countries.json"), "w", encoding="utf-8") as f:
        json.dump(countries, f, ensure_ascii=False, separators=(",", ":"))

    meta = {
        "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "v4Source": source_label(v4_url),
        "v6Source": source_label(v6_url),
        "asnSource": source_label(asn_url) if asn_url else "unavailable",
        "citySource": source_label(city_url) if city_url else "unavailable",
        "v4Count": len(v4_merged),
        "v6Count": len(v6_merged),
        "asnV4Count": len(asn4),
        "asnV6Count": len(asn6),
        "stateV4Count": len(state4),
        "cityV4Count": city4_cnt,
        "cityV6Count": city6_cnt,
    }
    with open(os.path.join(src_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, separators=(",", ":"))

    print(f"Done! v4={len(v4_merged)}, v6={len(v6_merged)}, asn4={len(asn4)}, asn6={len(asn6)}, state4={len(state4)}, city4={city4_cnt}, city6={city6_cnt}")


if __name__ == "__main__":
    build()