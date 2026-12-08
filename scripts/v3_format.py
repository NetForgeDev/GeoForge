import json
import os
import struct

MASK64 = (1 << 64) - 1
MAX_V4 = (1 << 32) - 1
MAX_V6 = (1 << 128) - 1


def build_partition(layers, max_ip):
    k = len(layers)
    ptrs = [0] * k
    lens = [len(L) for L in layers]
    starts = []
    cols = [[] for _ in range(k)]
    pos = 0
    while pos <= max_ip:
        cur = [0] * k
        nxt = max_ip + 1
        for j in range(k):
            L, p, n = layers[j], ptrs[j], lens[j]
            while p < n and L[p][1] < pos:
                p += 1
            ptrs[j] = p
            if p < n:
                s, e, cid = L[p]
                if s <= pos <= e:
                    cur[j] = cid
                    if e + 1 < nxt:
                        nxt = e + 1
                elif s < nxt:
                    nxt = s
        if not (starts and all(cols[j][-1] == cur[j] for j in range(k))):
            starts.append(pos)
            for j in range(k):
                cols[j].append(cur[j])
        pos = nxt
    return starts, cols


def write_ranges_v4(path, starts):
    n = len(starts)
    with open(path, "wb") as f:
        f.write(struct.pack("<4s3I", b"GFR4", 3, n, 0))
        for i in range(0, n, 100000):
            chunk = starts[i : i + 100000]
            f.write(struct.pack(f"<{len(chunk)}I", *chunk))


def write_ranges_v6(path, starts):
    n = len(starts)
    with open(path, "wb") as f:
        f.write(struct.pack("<4s3I", b"GFR6", 3, n, 0))
        for s in starts:
            f.write(struct.pack("<QQ", s >> 64, s & MASK64))


def write_column(path, values, width):
    n = len(values)
    with open(path, "wb") as f:
        f.write(struct.pack("<4s3I", b"GFC3", width, n, 0))
        if width == 2:
            for i in range(0, n, 100000):
                chunk = values[i : i + 100000]
                f.write(struct.pack(f"<{len(chunk)}H", *chunk))
        elif width == 3:
            for i in range(0, n, 200000):
                chunk = values[i : i + 200000]
                buf = bytearray(len(chunk) * 3)
                for idx, v in enumerate(chunk):
                    o = idx * 3
                    buf[o] = v & 0xFF
                    buf[o + 1] = (v >> 8) & 0xFF
                    buf[o + 2] = (v >> 16) & 0xFF
                f.write(buf)
        else:
            for i in range(0, n, 100000):
                chunk = values[i : i + 100000]
                f.write(struct.pack(f"<{len(chunk)}I", *chunk))


def write_inverted_index(path, col_values, num_ids):
    by_id = [[] for _ in range(num_ids)]
    n = len(col_values)
    i = 0
    while i < n:
        val = col_values[i]
        j = i
        while j + 1 < n and col_values[j + 1] == val:
            j += 1
        if 0 < val < num_ids:
            by_id[val].append((i, j))
        i = j + 1

    total_spans = sum(len(s) for s in by_id)
    with open(path, "wb") as f:
        f.write(struct.pack("<4s3I", b"GFI3", num_ids, total_spans, 0))
        offset = 0
        for spans in by_id:
            cnt = len(spans)
            f.write(struct.pack("<II", offset, cnt))
            offset += cnt
        for spans in by_id:
            for r0, r1 in spans:
                f.write(struct.pack("<II", r0, r1))
    return total_spans


def clip_ranges_to_mask(ranges, mask):
    out = []
    i = j = 0
    nr, nm = len(ranges), len(mask)
    while i < nr and j < nm:
        s, e, cid = ranges[i]
        ms, me = mask[j][0], mask[j][1]
        if e < ms:
            i += 1
        elif me < s:
            j += 1
        else:
            out.append((max(s, ms), min(e, me), cid))
            if e <= me:
                i += 1
            else:
                j += 1
    return out


def compact_dict(ranges_list, full_list, zero_entry):
    new_list = [zero_entry]
    old_to_new = {}
    remapped = []
    for ranges in ranges_list:
        out = []
        for s, e, cid in ranges:
            if cid <= 0 or cid >= len(full_list):
                continue
            if cid not in old_to_new:
                old_to_new[cid] = len(new_list)
                new_list.append(full_list[cid])
            out.append((s, e, old_to_new[cid]))
        remapped.append(out)
    return remapped, new_list


def fmt_size(num_bytes):
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MB"
    return f"{num_bytes / 1024:.1f} KB"


def write_build_reports(out_dir, title, updated_at, sources_meta, file_rows):
    entries = []
    for fname, desc, fmt_str, rows in file_rows:
        fpath = os.path.join(out_dir, fname)
        if not os.path.exists(fpath):
            continue
        sz = os.path.getsize(fpath)
        entries.append({"file": fname, "description": desc, "format": fmt_str, "rows": rows, "bytes": sz, "size": fmt_size(sz)})

    info_json = {"package": title, "formatVersion": 3, "updatedAt": updated_at, "sources": sources_meta, "files": entries}
    with open(os.path.join(out_dir, "BUILD_INFO.json"), "w", encoding="utf-8") as f:
        json.dump(info_json, f, indent=2)

    lines = [f"### {title}", f"- **Built at:** `{updated_at}`", "- **Format:** GeoForge V3 Columnar (`GFR4`/`GFR6` + `GFC3` + `GFI3`)", "", "#### Data Sources", "| Dataset | Source | Status |", "| :--- | :--- | :--- |"]
    for ds_name, s_info in sources_meta.items():
        if not s_info:
            lines.append(f"| {ds_name} | `unavailable` | ❌ Skipped |")
        else:
            st = f"⚠️ Fallback #{s_info['mirrorIndex']}" if s_info.get("isFallback") else "✅ Primary"
            lines.append(f"| {ds_name} | `{s_info['label']}` | {st} |")
    lines += ["", "#### Included Files", "| File | Description | Format | Rows | Size |", "| :--- | :--- | :--- | ---: | ---: |"]
    for e in entries:
        lines.append(f"| `{e['file']}` | {e['description']} | `{e['format']}` | {e['rows']:,} | {e['size']} |")
    md_text = "\n".join(lines) + "\n"
    with open(os.path.join(out_dir, "BUILD_INFO.md"), "w", encoding="utf-8") as f:
        f.write(md_text)
    return entries


def build_release_notes(updated_at, sources_meta, global_entries, iran_entries):
    def fmt_table(entries):
        rows = ["| File | Description | Format | Rows | Size |", "| :--- | :--- | :--- | ---: | ---: |"]
        for e in entries:
            rows.append(f"| `{e['file']}` | {e['description']} | `{e['format']}` | {e['rows']:,} | {e['size']} |")
        return "\n".join(rows)

    g_bytes = sum(e["bytes"] for e in global_entries)
    i_bytes = sum(e["bytes"] for e in iran_entries)
    lines = [
        f"## GeoForge V3 Modular Release (`{updated_at}`)",
        "",
        "| Package | Scope | Files | Uncompressed Size |",
        "| :--- | :--- | ---: | ---: |",
        f"| `GeoForge.Global-IPv4_IPv6.zip` | Worldwide (Country, ASN, State, City + CSR Reverse Indexes) | {len(global_entries)} | {fmt_size(g_bytes)} |",
        f"| `GeoForge.Iran-IPv4_IPv6.zip` | Iran-Only (Country, ASN, Provinces, Cities + CSR Reverse Indexes) | {len(iran_entries)} | {fmt_size(i_bytes)} |",
        "",
        "### Data Sources",
        "| Dataset | Source | Status |",
        "| :--- | :--- | :--- |",
    ]
    for ds_name, s_info in sources_meta.items():
        if not s_info:
            lines.append(f"| {ds_name} | `unavailable` | ❌ Skipped |")
        else:
            st = f"⚠️ Fallback #{s_info['mirrorIndex']}" if s_info.get("isFallback") else "✅ Primary"
            lines.append(f"| {ds_name} | `{s_info['label']}` | {st} |")
    lines += [
        "",
        "<details><summary>📦 Global Package File Manifest</summary>",
        "",
        fmt_table(global_entries),
        "",
        "</details>",
        "",
        "<details><summary>🇮🇷 Iran Package File Manifest</summary>",
        "",
        fmt_table(iran_entries),
        "",
        "</details>",
        "",
    ]
    return "\n".join(lines)