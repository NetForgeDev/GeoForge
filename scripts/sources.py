import csv
import gzip
import io
import ipaddress
import time
import urllib.request

IPV4_SOURCES = [
    ("cidr", "https://raw.githubusercontent.com/datasets/geoip2-ipv4/main/data/geoip2-ipv4.csv"),
    ("cidr", "https://datahub.io/core/geoip2-ipv4/_r/-/data/geoip2-ipv4.csv"),
    ("range", "https://github.com/sapics/ip-location-db/releases/download/latest/geolite2-country-ipv4.csv"),
    ("range", "https://github.com/sapics/ip-location-db/releases/download/latest/dbip-country-ipv4.csv"),
]
IPV6_SOURCES = [
    "https://github.com/sapics/ip-location-db/releases/download/latest/geolite2-country-ipv6.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/geolite2-country/geolite2-country-ipv6.csv",
    "https://github.com/sapics/ip-location-db/releases/download/latest/dbip-country-ipv6.csv",
    "https://github.com/sapics/ip-location-db/releases/download/latest/user-country-ipv6.csv",
]
ASN4_SOURCES = [
    "https://github.com/sapics/ip-location-db/releases/download/latest/geolite2-asn-ipv4.csv",
    "https://github.com/sapics/ip-location-db/releases/download/latest/dbip-asn-ipv4.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/asn/asn-ipv4.csv",
]
ASN6_SOURCES = [
    "https://github.com/sapics/ip-location-db/releases/download/latest/geolite2-asn-ipv6.csv",
    "https://github.com/sapics/ip-location-db/releases/download/latest/dbip-asn-ipv6.csv",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/asn/asn-ipv6.csv",
]
IPTOASN_URL = "https://iptoasn.com/data/ip2asn-combined.tsv.gz"
CITY4_SOURCES = [
    "https://github.com/sapics/ip-location-db/releases/download/latest/dbip-city-ipv4.csv.gz",
    "https://github.com/sapics/ip-location-db/releases/download/latest/geolite2-city-ipv4.csv.gz",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-city/dbip-city-ipv4.csv.gz",
]
CITY6_SOURCES = [
    "https://github.com/sapics/ip-location-db/releases/download/latest/dbip-city-ipv6.csv.gz",
    "https://github.com/sapics/ip-location-db/releases/download/latest/geolite2-city-ipv6.csv.gz",
    "https://raw.githubusercontent.com/sapics/ip-location-db/main/dbip-city/dbip-city-ipv6.csv.gz",
]


def open_text_stream(url, retries=3):
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "GeoForge-Builder/2.2"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                raw = resp.read()
            if url.endswith(".gz"):
                return io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(raw)), encoding="utf-8", errors="replace")
            return io.StringIO(raw.decode("utf-8", errors="replace"))
        except Exception as err:
            last_err = err
            if attempt < retries:
                time.sleep(attempt * 3)
    raise last_err


def merge_ranges(ranges):
    ranges.sort(key=lambda x: (x[0], x[1]))
    merged = []
    for start, end, cid in ranges:
        if not merged:
            merged.append([start, end, cid])
            continue
        prev = merged[-1]
        if prev[2] == cid and start <= prev[1] + 1:
            if end > prev[1]:
                prev[1] = end
        else:
            if start <= prev[1]:
                start = prev[1] + 1
            if start <= end:
                merged.append([start, end, cid])
    return merged


def make_source_info(url, idx):
    return {"url": url, "label": source_label(url), "mirrorIndex": idx, "isFallback": idx > 1}


def source_label(url):
    parts = url.split("/")
    if ("github.com" in url or "raw.githubusercontent.com" in url) and len(parts) >= 5:
        repo = f"{parts[3]}/{parts[4]}"
        if "sapics/ip-location-db" in repo:
            fname = parts[-1].replace(".csv.gz", "").replace(".csv", "")
            return f"{repo} ({fname})"
        return repo
    if "datahub.io" in url and len(parts) >= 5:
        return f"datahub.io/{parts[3]}/{parts[4]}"
    return parts[2] if "://" in url else url


def get_cid(tbl, tbl_map, iso_to_cid, iso, name, cc="", cn=""):
    key = (iso, name, cc, cn)
    if key not in tbl_map:
        cid = len(tbl)
        tbl_map[key] = cid
        tbl.append([iso, name, cc, cn])
        if iso and iso not in iso_to_cid:
            iso_to_cid[iso] = cid
        return cid
    return tbl_map[key]


def load_ipv4():
    for idx, (fmt, url) in enumerate(IPV4_SOURCES, 1):
        try:
            print(f"Trying IPv4 ({fmt}): {url}")
            stream = open_text_stream(url)
            countries, cmap = [["", "Unknown", "", ""]], {("", "Unknown", "", ""): 0}
            iso_to_cid, ranges, iran_cidrs = {}, [], []
            if fmt == "cidr":
                for row in csv.DictReader(stream):
                    net_s = (row.get("network") or "").strip()
                    cc, cn = (row.get("continent_code") or "").strip(), (row.get("continent_name") or "").strip()
                    iso, name = (row.get("country_iso_code") or "").strip().upper(), (row.get("country_name") or "").strip()
                    if not net_s or (not iso and not cc):
                        continue
                    try:
                        net = ipaddress.IPv4Network(net_s, strict=False)
                        s, e = int(net.network_address), int(net.broadcast_address)
                    except ValueError:
                        continue
                    ranges.append((s, e, get_cid(countries, cmap, iso_to_cid, iso, name, cc, cn)))
                    if iso == "IR":
                        iran_cidrs.append((s, net.prefixlen))
            else:
                for row in csv.reader(stream):
                    if len(row) < 3:
                        continue
                    s_s, e_s, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                    if not s_s or not e_s or not iso:
                        continue
                    try:
                        s_a, e_a = ipaddress.IPv4Address(s_s), ipaddress.IPv4Address(e_s)
                    except ValueError:
                        continue
                    ranges.append((int(s_a), int(e_a), get_cid(countries, cmap, iso_to_cid, iso, "Iran" if iso == "IR" else iso)))
                    if iso == "IR":
                        for net in ipaddress.summarize_address_range(s_a, e_a):
                            iran_cidrs.append((int(net.network_address), net.prefixlen))
            if len(ranges) < 50000:
                raise RuntimeError(f"Too few IPv4 rows: {len(ranges)}")
            return ranges, iran_cidrs, countries, cmap, iso_to_cid, make_source_info(url, idx)
        except Exception as err:
            print(f"IPv4 source failed ({url}): {err}")
    raise RuntimeError("All IPv4 sources failed.")


def load_ipv6(countries, cmap, iso_to_cid):
    for idx, url in enumerate(IPV6_SOURCES, 1):
        try:
            print(f"Trying IPv6: {url}")
            c_cp, cm_cp, i2c_cp, ranges = list(countries), dict(cmap), dict(iso_to_cid), []
            for row in csv.reader(open_text_stream(url)):
                if len(row) < 3:
                    continue
                s_s, e_s, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                if not s_s or not e_s or not iso:
                    continue
                try:
                    s_i, e_i = int(ipaddress.IPv6Address(s_s)), int(ipaddress.IPv6Address(e_s))
                except ValueError:
                    continue
                cid = i2c_cp.get(iso) or get_cid(c_cp, cm_cp, i2c_cp, iso, iso)
                ranges.append((s_i, e_i, cid))
            if len(ranges) < 10000:
                raise RuntimeError(f"Too few IPv6 rows: {len(ranges)}")
            return ranges, c_cp, i2c_cp, make_source_info(url, idx)
        except Exception as err:
            print(f"IPv6 source failed ({url}): {err}")
    raise RuntimeError("All IPv6 sources failed.")


def load_asn_pair():
    asns, asn_map = ["0\tUnknown"], {("0", "Unknown"): 0}
    def add_asn(tbl, tmap, num, org):
        k = (num, org)
        if k not in tmap:
            tmap[k] = len(tbl)
            tbl.append(f"{num}\t{org}")
        return tmap[k]

    def parse_csv_asn(sources, is_v6, tbl, tmap):
        cls = ipaddress.IPv6Address if is_v6 else ipaddress.IPv4Address
        for idx, url in enumerate(sources, 1):
            try:
                print(f"Trying ASN {'v6' if is_v6 else 'v4'}: {url}")
                a_cp, am_cp, ranges = list(tbl), dict(tmap), []
                for row in csv.reader(open_text_stream(url)):
                    if len(row) < 4:
                        continue
                    try:
                        s_i, e_i = int(cls(row[0].strip())), int(cls(row[1].strip()))
                    except ValueError:
                        continue
                    num = row[2].strip().lstrip("ASas") or "0"
                    org = row[3].strip().replace("\t", " ") or "Unknown"
                    ranges.append((s_i, e_i, add_asn(a_cp, am_cp, num, org)))
                if len(ranges) < 10000:
                    raise RuntimeError(f"Too few ASN rows: {len(ranges)}")
                return ranges, a_cp, am_cp, make_source_info(url, idx)
            except Exception as err:
                print(f"ASN source failed ({url}): {err}")
        return None

    r4 = parse_csv_asn(ASN4_SOURCES, False, asns, asn_map)
    if r4:
        v4_r, asns, asn_map, url4 = r4
        r6 = parse_csv_asn(ASN6_SOURCES, True, asns, asn_map)
        if r6:
            return merge_ranges(v4_r), merge_ranges(r6[0]), r6[1], url4
    try:
        print(f"Trying independent ASN fallback: {IPTOASN_URL}")
        v4_r, v6_r = [], []
        for row in csv.reader(open_text_stream(IPTOASN_URL), delimiter="\t"):
            if len(row) < 5 or row[2].strip() == "0":
                continue
            s_s, e_s = row[0].strip(), row[1].strip()
            num, org = row[2].strip(), row[4].strip().replace("\t", " ") or "Unknown"
            try:
                if ":" in s_s:
                    v6_r.append((int(ipaddress.IPv6Address(s_s)), int(ipaddress.IPv6Address(e_s)), add_asn(asns, asn_map, num, org)))
                else:
                    v4_r.append((int(ipaddress.IPv4Address(s_s)), int(ipaddress.IPv4Address(e_s)), add_asn(asns, asn_map, num, org)))
            except ValueError:
                continue
        if len(v4_r) >= 50000:
            return merge_ranges(v4_r), merge_ranges(v6_r), asns, make_source_info(IPTOASN_URL, len(ASN4_SOURCES) + 1)
    except Exception as err:
        print(f"iptoasn fallback failed: {err}")
    return [], [], asns, None