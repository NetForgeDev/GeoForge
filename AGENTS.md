# GeoForge — AI Agent Instructions & Architecture (AGENTS.md)

> **Instructions for AI Assistants:** Read this document completely before modifying any file in this repository. It defines the project goals, strict Cloudflare Workers constraints, binary schemas, KV structure, and roadmap.

## 1. Project Identity & Ownership
- **Project:** GeoForge (`https://github.com/NetForgeDev/GeoForge`)
- **Author:** NetForgeDev
- **License:** Custom Source-Available / Personal Self-Hosting Only (`LICENSE`). Redistribution, rebranding, or commercial resale is prohibited. Generated databases use MaxMind GeoLite2 data (CC BY-SA 4.0).
- **Language Policy:** All code, comments, Admin UI, and API responses must remain in **English** (only `README.fa.md` is in Persian).

## 2. Core Goals & Hard Constraints
- **100% Free-Tier Friendly:** Must run smoothly on **Cloudflare Workers Free Plan** (10ms CPU limit, 128MB RAM, 64MiB uncompressed bundle, 50 external subrequests/request, 100k req/day) and **Cloudflare KV** (100k reads/day, 1k writes/day).
- **Zero Per-Request KV Writes:** NEVER write analytics, counters, or rate-limit records to KV on public API requests (would exhaust the 1,000 free writes/day limit). Use Cloudflare Workers Analytics Engine (`GEOIP_AE`) for non-blocking global telemetry.
- **Zero-I/O Edge Lookups:** Geolocation databases are bundled directly into the Worker as `.bin` files (`ArrayBuffer` via Wrangler) and searched in RAM. Do NOT replace this with D1, KV per-IP reads, or JSON/CSV parsing.
- **No Separate Iran DB in Cloudflare:** Only global IPv4/IPv6 binaries live in `src/`. Per-token country restrictions filter the unified global database dynamically.
- **Unified V3 Columnar Binary Format:** Every binary across the Worker, Global ZIP, Iran ZIP, and SDKs uses one format:
  - `*-ranges.bin` (`GFR4` 4B / `GFR6` 16B `start_ip` only, 16-byte header — contiguous partition with `0` for gaps)
  - `*.bin` columns (`GFC3`, 16-byte header — `2B` country/state, `3B` asn/city, `O(1)` read by row index)
  - `*.idx.bin` reverse indexes (`GFI3`, 16-byte header — CSR directory + Run-Length `(row_start, row_end)` spans for ~1ms Reverse Lookup)

## 3. Repository Structure
- `scripts/sources.py`, `scripts/tz_map.py`, `scripts/v3_format.py`, `scripts/build_db.py`: Modular Python 3.12 pipeline with retry + failover mirrors (`datasets`, `datahub`, `sapics`, `iptoasn.com`) and cached `TimezoneFinder`. Outputs:
  - `dist/global/` -> `GeoForge.Global-IPv4_IPv6.zip` (base `v4/v6` ranges/columns, optional `city` ranges/columns, all `*.idx.bin`, `dict.json`, `cities.json`, `meta.json`, `BUILD_INFO.json`, `BUILD_INFO.md`)
  - `dist/iran/` -> `GeoForge.Iran-IPv4_IPv6.zip` (exact same V3 modular format clipped to Iran with compact dictionaries)
  - `src/` -> lightweight Worker subset (`v4/v6-ranges`, `country`, `asn`, `state`, `dict.json`, `meta.json`) copied from `dist/global/`
  - `dist/RELEASE_NOTES.md` -> auto-generated Release changelog with Primary/Fallback source status & file table
- `.gitignore`: Excludes `src/*.bin`, `src/*.json`, `dist/`, `*.zip`, and `wrangler.jsonc` so the Git repo stays tiny and private IDs never leak.
- `wrangler.example.jsonc`: Public template (`REPLACE_WITH_YOUR_KV_NAMESPACE_ID`). CI generates `wrangler.jsonc` dynamically using `secrets.CLOUDFLARE_KV_ID`.
- `src/geoip.js`: Zero-copy V3 columnar engine (`Uint32Array`/`Uint16Array`/`Uint8Array` + `/8` jump table for IPv4, `BigUint64Array` for IPv6) performing a single binary search per IP to read Country, ASN/ISP/Datacenter, and State/Timezone.
- `src/auth.js`: KV helpers (`cacheTtl: 60` for public API reads, `fresh = true` for admin API reads), default admin password fallback `"0000"`, `SHA-256 + salt` password hashing, auto-generated persistent `sessionSecret` in KV, `HMAC-SHA256` session cookies (`Path=/`), and `normalizeAdminPath()`.
- `src/index.js`: Main router (supports `/tk_...` & `/token/tk_...` path tokens, flexible GET query/bare-path & POST JSON/form/text inputs, `POST /batch` up to 500 items with hostname deduplication and ~48 DNS subrequest budget, dynamic `adminBase` routing, and `/api/*` admin endpoints including `/api/lookup` and `/api/batch` admin bypass).
- `src/analytics.js`: Writes non-blocking global events to Cloudflare Workers Analytics Engine (`GEOIP_AE` / `geoforge_events`) and queries the Cloudflare SQL API for the Admin dashboard.
- `src/admin.html`: Self-contained Geist/shadcn + MD3 mobile-first SPA (`lang="en"`), Dark/Light theme toggle, sticky sidebar & mobile bottom nav, inline SVG logo/favicon, Edge & Connection Health + Global Traffic Analytics SVG charts, Playground & Snippets (`cURL`, `JS`, `PHP`, `Python`), Token Manager with visual country picker/editor/regenerator, and Settings with path/password generators.
- `sdk/`: Zero-dependency drop-in client libraries (`sdk/js/geoforge.js`, `sdk/php/GeoForge.php`, `sdk/python/geoforge.py`) supporting both Worker API mode and offline V3 columnar directory mode (`fromDirectory`/`GeoForgeBinary`) with forward + CSR reverse lookup (`reverse()`) with country filtering helpers (`isCountry`, `allowOnly`, `isBlocked`).
- `.github/workflows/update-and-deploy.yml`: Runs weekly (Monday 03:00 UTC, controlled by vars.WEEKLY_MODE || 'all') and manually via `workflow_dispatch` with 3 modes: `all`, `db_only`, `deploy_only` (downloads `GeoForge.Global-IPv4_IPv6.zip` from the latest Release or `vars.UPSTREAM_REPO`, extracts only Worker base columns; injects `GEOIP_AE` binding only when `vars.ENABLE_ANALYTICS == 'true'`). Publishes 2 dated V3 modular ZIPs (`GeoForge.Global-IPv4_IPv6.zip` + `GeoForge.Iran-IPv4_IPv6.zip`) using `--notes-file dist/RELEASE_NOTES.md`.

## 4. KV Schema (`GEOIP_KV`)
- `settings`: `{ requireAuth: boolean, allowIpv6: boolean, allowDomainLookup: boolean, cacheTtl: number, adminPath: string, cfAccountId: string, cfAnalyticsToken: string, adminPasswordHash: string, sessionSecret: string }`
- `tokens`: `{ [id: "tk_..."]: { id, name, note, allowedCountries: string[], allowedFields: string[], expiresAt: string|null, active: boolean, createdAt: string } }`

## 5. Standard API Contract
- **Success (`200`):** `{ success: true, ip, query, type: "IPv4"|"IPv6", continent, continent_code, country, country_code, flag, region, timezone, asn, isp, is_datacenter }`
- **Error (`400|401|403|404`):** `{ success: false, ip, query, type?, message }`
- **Batch (`POST /batch`):** Accepts `{ ips: string[] }` (max 500 items; max ~48 unique domain DNS lookups). Returns `{ success: true, count, summary: { ips, uniqueDomains, skippedDomains }, results: [...] }`.
- **Clean Omission Rule:** Missing optional `.bin` modules (or token-restricted `allowedFields`) omit those keys from JSON completely; `null` is only returned when a module exists and has no data for that IP.

## 6. Roadmap & Safe Extension Ideas
1. **IPv6 `/16` Jump Table:** Add a fast prefix index for IPv6 (`2000::/3` or top 16 bits) to cut binary search steps in half.
2. **ASN / Organization Lookup (Optional):** Bundle GeoLite2-ASN binary if total bundle stays safely under Cloudflare's 64 MiB uncompressed limit.
3. **Custom Domain & WAF Rules:** Bind a custom domain in Cloudflare Workers and optionally attach Cloudflare WAF rate-limiting rules without modifying Worker code.
4. **Strict Per-Token Daily Quotas (Only if moving beyond KV limits):** Implement with Cloudflare D1 or Durable Objects (never KV).
5. **Admin UI Polish:** Keep `src/admin.html` self-contained, dependency-free, and XSS-safe (`textContent` / `createElement` only).