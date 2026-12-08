import csv
from datetime import datetime, timezone
import ipaddress
import json
import os
import shutil
from sources import CITY4_SOURCES, CITY6_SOURCES, load_asn_pair, load_ipv4, load_ipv6, make_source_info, merge_ranges, open_text_stream
from tz_map import resolve_tz
from v3_format import MAX_V4, MAX_V6, build_partition, clip_ranges_to_mask, compact_dict, write_build_reports, write_column, write_inverted_index, write_ranges_v4, write_ranges_v6

root_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
src_dir = os.path.join(root_dir, "src")
dist_dir = os.path.join(root_dir, "dist")
global_dir = os.path.join(dist_dir, "global")
iran_dir = os.path.join(dist_dir, "iran")
for d in (src_dir, dist_dir, global_dir, iran_dir):
    os.makedirs(d, exist_ok=True)


def load_city_and_state():
    states, state_map, state_tz = ["||"], {("", ""): 0}, {}
    cities, city_map = ["|||||"], {("", "", "", "", ""): 0}
    state_ranges, c4_starts, c4_vals, ir_c4 = [], [], [], []
    c6_starts, c6_vals, ir_c6 = [], [], []
    city4_src = city6_src = None

    for idx, url in enumerate(CITY4_SOURCES, 1):
        try:
            print(f"Trying City IPv4: {url}")
            prev_e = -1
            st_r, s4, v4, ir4 = [], [], [], []
            for row in csv.reader(open_text_stream(url)):
                if len(row) < 9:
                    continue
                s_s, e_s, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                st, ct = row[3].strip().replace("|", " "), row[5].strip().replace("|", " ")
                lat_s, lon_s = row[7].strip(), row[8].strip()
                tz_raw = row[9].strip() if len(row) > 9 else ""
                if not s_s or not e_s or not iso:
                    continue
                try:
                    s_i, e_i = int(ipaddress.IPv4Address(s_s)), int(ipaddress.IPv4Address(e_s))
                except ValueError:
                    continue
                sk = (iso, st)
                if sk not in state_map:
                    tz = tz_raw or state_tz.get(sk) or resolve_tz(iso, lat_s or None, lon_s or None)
                    state_tz[sk] = tz
                    state_map[sk] = len(states)
                    states.append(f"{iso}|{st}|{tz}")
                st_r.append((s_i, e_i, state_map[sk]))

                ck = (iso, st, ct, lat_s, lon_s)
                if ck not in city_map:
                    tz_c = tz_raw or resolve_tz(iso, lat_s or None, lon_s or None) or state_tz.get(sk, "")
                    city_map[ck] = len(cities)
                    cities.append(f"{iso}|{st}|{ct}|{lat_s}|{lon_s}|{tz_c}")
                cid = city_map[ck]
                if iso == "IR":
                    ir4.append((s_i, e_i, cid))
                if s_i <= prev_e:
                    s_i = prev_e + 1
                if s_i > e_i:
                    continue
                if s_i > prev_e + 1 and (not s4 or v4[-1] != 0):
                    s4.append(prev_e + 1); v4.append(0)
                if not s4 or v4[-1] != cid:
                    s4.append(s_i); v4.append(cid)
                prev_e = e_i
            if s4 and prev_e < MAX_V4 and v4[-1] != 0:
                s4.append(prev_e + 1); v4.append(0)
            if len(s4) < 100000:
                raise RuntimeError(f"Too few City v4 rows: {len(s4)}")
            state_ranges, c4_starts, c4_vals, ir_c4 = merge_ranges(st_r), s4, v4, merge_ranges(ir4)
            city4_src = make_source_info(url, idx)
            break
        except Exception as err:
            print(f"City IPv4 failed ({url}): {err}")

    if city4_src:
        for idx, url in enumerate(CITY6_SOURCES, 1):
            try:
                print(f"Trying City IPv6: {url}")
                prev_e, s6, v6, ir6 = -1, [], [], []
                for row in csv.reader(open_text_stream(url)):
                    if len(row) < 9:
                        continue
                    s_s, e_s, iso = row[0].strip(), row[1].strip(), row[2].strip().upper()
                    st, ct = row[3].strip().replace("|", " "), row[5].strip().replace("|", " ")
                    lat_s, lon_s = row[7].strip(), row[8].strip()
                    tz_raw = row[9].strip() if len(row) > 9 else ""
                    try:
                        s_i, e_i = int(ipaddress.IPv6Address(s_s)), int(ipaddress.IPv6Address(e_s))
                    except ValueError:
                        continue
                    ck = (iso, st, ct, lat_s, lon_s)
                    if ck not in city_map:
                        tz_c = tz_raw or resolve_tz(iso, lat_s or None, lon_s or None) or state_tz.get((iso, st), "")
                        city_map[ck] = len(cities)
                        cities.append(f"{iso}|{st}|{ct}|{lat_s}|{lon_s}|{tz_c}")
                    cid = city_map[ck]
                    if iso == "IR":
                        ir6.append((s_i, e_i, cid))
                    if s_i <= prev_e:
                        s_i = prev_e + 1
                    if s_i > e_i:
                        continue
                    if s_i > prev_e + 1 and (not s6 or v6[-1] != 0):
                        s6.append(prev_e + 1); v6.append(0)
                    if not s6 or v6[-1] != cid:
                        s6.append(s_i); v6.append(cid)
                    prev_e = e_i
                if s6 and prev_e < MAX_V6 and v6[-1] != 0:
                    s6.append(prev_e + 1); v6.append(0)
                c6_starts, c6_vals, ir_c6 = s6, v6, merge_ranges(ir6)
                city6_src = make_source_info(url, idx)
                break
            except Exception as err:
                print(f"City IPv6 failed ({url}): {err}")

    return state_ranges, states, cities, (c4_starts, c4_vals), (c6_starts, c6_vals), ir_c4, ir_c6, city4_src, city6_src


def write_v3_bundle(out_dir, title, updated_at, sources_meta, v4_layers, v6_layers, c4_part, c6_part, dicts, meta):
    v4_starts, v4_cols = build_partition(v4_layers, MAX_V4)
    v6_starts, v6_cols = build_partition(v6_layers, MAX_V6)
    write_ranges_v4(os.path.join(out_dir, "v4-ranges.bin"), v4_starts)
    write_column(os.path.join(out_dir, "v4-country.bin"), v4_cols[0], 2)
    write_column(os.path.join(out_dir, "v4-asn.bin"), v4_cols[1], 3)
    write_column(os.path.join(out_dir, "v4-state.bin"), v4_cols[2], 2)
    write_ranges_v6(os.path.join(out_dir, "v6-ranges.bin"), v6_starts)
    write_column(os.path.join(out_dir, "v6-country.bin"), v6_cols[0], 2)
    write_column(os.path.join(out_dir, "v6-asn.bin"), v6_cols[1], 3)

    sp_v4c = write_inverted_index(os.path.join(out_dir, "v4-country.idx.bin"), v4_cols[0], len(dicts["countries"]))
    sp_v4a = write_inverted_index(os.path.join(out_dir, "v4-asn.idx.bin"), v4_cols[1], len(dicts["asns"]))
    sp_v4s = write_inverted_index(os.path.join(out_dir, "v4-state.idx.bin"), v4_cols[2], len(dicts["states"]))
    sp_v6c = write_inverted_index(os.path.join(out_dir, "v6-country.idx.bin"), v6_cols[0], len(dicts["countries"]))
    sp_v6a = write_inverted_index(os.path.join(out_dir, "v6-asn.idx.bin"), v6_cols[1], len(dicts["asns"]))

    rows = [
        ("v4-ranges.bin", "IPv4 Master Start Ranges", "GFR4 (4B)", len(v4_starts)),
        ("v4-country.bin", "IPv4 Country Column", "GFC3 (2B)", len(v4_starts)),
        ("v4-asn.bin", "IPv4 ASN/ISP Column", "GFC3 (3B)", len(v4_starts)),
        ("v4-state.bin", "IPv4 State/TZ Column", "GFC3 (2B)", len(v4_starts)),
        ("v6-ranges.bin", "IPv6 Master Start Ranges", "GFR6 (16B)", len(v6_starts)),
        ("v6-country.bin", "IPv6 Country Column", "GFC3 (2B)", len(v6_starts)),
        ("v6-asn.bin", "IPv6 ASN/ISP Column", "GFC3 (3B)", len(v6_starts)),
        ("v4-country.idx.bin", "Reverse Index: IPv4 Country", "GFI3 CSR", sp_v4c),
        ("v4-asn.idx.bin", "Reverse Index: IPv4 ASN", "GFI3 CSR", sp_v4a),
        ("v4-state.idx.bin", "Reverse Index: IPv4 State/TZ", "GFI3 CSR", sp_v4s),
        ("v6-country.idx.bin", "Reverse Index: IPv6 Country", "GFI3 CSR", sp_v6c),
        ("v6-asn.idx.bin", "Reverse Index: IPv6 ASN", "GFI3 CSR", sp_v6a),
    ]
    if c4_part[0]:
        write_ranges_v4(os.path.join(out_dir, "v4-city-ranges.bin"), c4_part[0])
        write_column(os.path.join(out_dir, "v4-city.bin"), c4_part[1], 3)
        sp_c4 = write_inverted_index(os.path.join(out_dir, "v4-city.idx.bin"), c4_part[1], len(dicts["cities"]))
        rows += [("v4-city-ranges.bin", "IPv4 City Start Ranges", "GFR4 (4B)", len(c4_part[0])), ("v4-city.bin", "IPv4 City Column", "GFC3 (3B)", len(c4_part[0])), ("v4-city.idx.bin", "Reverse Index: IPv4 City", "GFI3 CSR", sp_c4)]
    if c6_part[0]:
        write_ranges_v6(os.path.join(out_dir, "v6-city-ranges.bin"), c6_part[0])
        write_column(os.path.join(out_dir, "v6-city.bin"), c6_part[1], 3)
        sp_c6 = write_inverted_index(os.path.join(out_dir, "v6-city.idx.bin"), c6_part[1], len(dicts["cities"]))
        rows += [("v6-city-ranges.bin", "IPv6 City Start Ranges", "GFR6 (16B)", len(c6_part[0])), ("v6-city.bin", "IPv6 City Column", "GFC3 (3B)", len(c6_part[0])), ("v6-city.idx.bin", "Reverse Index: IPv6 City", "GFI3 CSR", sp_c6)]

    with open(os.path.join(out_dir, "dict.json"), "w", encoding="utf-8") as f:
        json.dump({"countries": dicts["countries"], "asns": dicts["asns"], "states": dicts["states"]}, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out_dir, "cities.json"), "w", encoding="utf-8") as f:
        json.dump(dicts["cities"], f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, separators=(",", ":"))
    rows += [("dict.json", "Countries, ASNs & States Dictionary", "JSON", len(dicts["asns"])), ("cities.json", "Cities & Coordinates Dictionary", "JSON", len(dicts["cities"])), ("meta.json", "Build Metadata", "JSON", 1)]
    return write_build_reports(out_dir, title, updated_at, sources_meta, rows)


def build():
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    v4_r, _, countries, cmap, iso_to_cid, v4_src = load_ipv4()
    v6_r, countries, iso_to_cid, v6_src = load_ipv6(countries, cmap, iso_to_cid)
    asn4, asn6, asns, asn_src = load_asn_pair()
    state4, states, cities, c4_part, c6_part, ir_c4, ir_c6, c4_src, c6_src = load_city_and_state()
    v4_c, v6_c = merge_ranges(v4_r), merge_ranges(v6_r)

    sources_meta = {"IPv4 Country": v4_src, "IPv6 Country": v6_src, "ASN / ISP": asn_src, "IPv4 City & State": c4_src, "IPv6 City": c6_src}
    meta = {
        "formatVersion": 3, "updatedAt": updated_at,
        "v4Source": v4_src["label"], "v6Source": v6_src["label"],
        "asnSource": asn_src["label"] if asn_src else "unavailable",
        "citySource": c4_src["label"] if c4_src else "unavailable",
        "v4Count": len(v4_c), "v6Count": len(v6_c), "asnV4Count": len(asn4), "asnV6Count": len(asn6),
        "stateV4Count": len(state4), "cityV4Count": len(c4_part[0]), "cityV6Count": len(c6_part[0]),
    }
    md_global = write_v3_bundle(global_dir, "GeoForge Global Modular (V3)", updated_at, sources_meta, [v4_c, asn4, state4], [v6_c, asn6], c4_part, c6_part, {"countries": countries, "asns": asns, "states": states, "cities": cities}, meta)

    # Copy lightweight Worker base files to src/
    for fname in ("v4-ranges.bin", "v4-country.bin", "v4-asn.bin", "v4-state.bin", "v6-ranges.bin", "v6-country.bin", "v6-asn.bin", "dict.json", "meta.json"):
        shutil.copy2(os.path.join(global_dir, fname), os.path.join(src_dir, fname))

    # Build Iran-only Modular V3 bundle
    ir_cid = iso_to_cid.get("IR")
    ir_v4_c = [r for r in v4_c if ir_cid is not None and r[2] == ir_cid]
    ir_v6_c = [r for r in v6_c if ir_cid is not None and r[2] == ir_cid]
    (ir_v4_c, ir_v6_c), ir_countries = compact_dict([ir_v4_c, ir_v6_c], countries, ["", "Unknown", "", ""])
    (ir_asn4, ir_asn6), ir_asns = compact_dict([clip_ranges_to_mask(asn4, ir_v4_c), clip_ranges_to_mask(asn6, ir_v6_c)], asns, "0\tUnknown")
    (ir_st4,), ir_states = compact_dict([clip_ranges_to_mask(state4, ir_v4_c)], states, "||")
    (ir_ct4, ir_ct6), ir_cities = compact_dict([clip_ranges_to_mask(ir_c4, ir_v4_c), clip_ranges_to_mask(ir_c6, ir_v6_c)], cities, "|||||")
    ir_c4_s, ir_c4_cols = build_partition([ir_ct4], MAX_V4) if ir_ct4 else ([], [[]])
    ir_c6_s, ir_c6_cols = build_partition([ir_ct6], MAX_V6) if ir_ct6 else ([], [[]])
    md_iran = write_v3_bundle(iran_dir, "GeoForge Iran Modular (V3)", updated_at, sources_meta, [ir_v4_c, ir_asn4, ir_st4], [ir_v6_c, ir_asn6], (ir_c4_s, ir_c4_cols[0]), (ir_c6_s, ir_c6_cols[0]), {"countries": ir_countries, "asns": ir_asns, "states": ir_states, "cities": ir_cities}, meta)

    with open(os.path.join(dist_dir, "RELEASE_NOTES.md"), "w", encoding="utf-8") as f:
        f.write(f"## GeoForge V3 Modular Release (`{updated_at}`)\n\nTwo modular ZIP packages are included:\n- **`GeoForge.Global-IPv4_IPv6.zip`**: Full worldwide columnar V3 modules + reverse-lookup `*.idx.bin` indexes.\n- **`GeoForge.Iran-IPv4_IPv6.zip`**: Compact Iran-only columnar V3 modules (Country, ASN, Provinces, Cities + reverse indexes).\n\n---\n\n{md_global}\n---\n\n{md_iran}")
    print("Build complete!")


if __name__ == "__main__":
    build()