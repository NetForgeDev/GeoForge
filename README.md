<div align="center">
  <img src="assets/logo.svg" alt="GeoForge Logo" width="108" height="108" />
  <h1>GeoForge</h1>
  <p><strong>Ultra-fast IPv4 &amp; IPv6 Edge GeoIP API on Cloudflare Workers with Built-in Control Plane, Country Access Rules &amp; Automated Weekly Binary Builds.</strong></p>

  <p>
    <a href="README.md"><strong>🇬🇧 English</strong></a> ·
    <a href="README.fa.md">🇮🇷 فارسی (Persian)</a>
  </p>

  <p>
    <img src="https://img.shields.io/badge/Cloudflare-Workers-F38020?style=flat-square&logo=cloudflare&logoColor=white" alt="Cloudflare Workers" />
    <img src="https://img.shields.io/badge/IPv4%20%2B%20IPv6-Supported-3b82f6?style=flat-square" alt="IPv4 and IPv6" />
    <img src="https://img.shields.io/badge/Auto%20Update-Weekly%20Cron-10b981?style=flat-square" alt="Weekly Auto Update" />
    <img src="https://img.shields.io/badge/License-Custom%20Source--Available-64748b?style=flat-square" alt="License" />
  </p>
</div>

---

## 📸 Control Plane Preview

<div align="center">
  <img src="assets/preview.svg" alt="GeoForge Desktop and Mobile Control Plane" width="900" />
</div>

---

## ✨ Features

- **Microsecond In-Memory Lookups:** Compact binary databases (`Uint32Array` + `/8` jump table for IPv4, `BigUint64Array` for IPv6) bundled directly into Worker RAM — zero external DB roundtrips.
- **IPv4 + IPv6 + Domain/URL Extraction:** Accepts raw IPv4, IPv6, `::ffff:` mapped addresses, hostnames (`google.com`), or full URLs (`https://google.com/path`) via Cloudflare DoH.
- **Standard GeoIP JSON Format:** Clean responses with `success`, `ip`, `query`, `type`, `continent`, `continent_code`, `country`, `country_code`, and zero-byte computed emoji `flag`.
- **Built-in Control Plane (`/admin`):** Dark glassmorphic dashboard with live edge telemetry, single & bulk playground (`POST /batch` up to 500 IPs / ~48 unique domains), and ready-to-use cURL/JS/PHP/Python snippets.
- **Global Traffic Analytics (Optional):** Powered by Cloudflare Workers Analytics Engine (`24h` / `7d` / `30d` SVG timeline chart, success rate, top countries, top app tokens, and top edge PoPs across all 300+ datacenters).
- **Per-App Token & Country Rules:** Create, edit, pause, expire, or regenerate API keys with visual country allowlists (e.g., restrict a token to `IR` or `IR,DE,TR`) and choose exact **Allowed Response Fields** per token so unrequested modules/regexes are skipped for maximum speed.
- **Dynamic Security Settings:** Random generators for custom admin URL paths (`/cp-xxxx`) and strong admin passwords, configurable edge cache TTL, and optional public/auth mode.
- **Automated Weekly Pipeline:** GitHub Actions downloads fresh GeoLite2 CSVs every Monday, builds optimized `.bin` files, publishes dated GitHub Releases, and deploys to Cloudflare Workers.

---

## 🚀 Complete Step-by-Step Setup Guide

> Works 100% on the **Cloudflare Free Plan** and **GitHub Actions** — no terminal commands required.

### Step 1: Create Your Repository
1. Fork or clone **`NetForgeDev/GeoForge`** to your GitHub account.
2. *(Optional)* Set repository visibility to **Private** if you want your instance configuration hidden (GitHub gives Private repos 2,000 free Actions minutes/month; GeoForge uses ~4 min/month).

### Step 2: Gather 3 Values from Cloudflare
Log in to [dash.cloudflare.com](https://dash.cloudflare.com):
1. **Create a KV Namespace (`CLOUDFLARE_KV_ID`):**
   - Go to **Storage & Databases → KV** → **Create a namespace**.
   - Name it `GEOIP_KV` and click **Add**.
   - Copy the **Namespace ID** (32-character hex string).
2. **Copy Your Account ID (`CLOUDFLARE_ACCOUNT_ID`):**
   - Go to **Compute (Workers) → Workers & Pages** and copy your **Account ID** from the right sidebar.
   - Make sure your `*.workers.dev` subdomain is registered on this page.
3. **Create an API Token (`CLOUDFLARE_API_TOKEN`):**
   - Top-right profile icon → **My Profile → API Tokens → Create Token**.
   - Select **Edit Cloudflare Workers** → **Use template** → choose your account/zones → **Continue to summary → Create Token** and copy the token.

### Step 3: Add Secrets to GitHub
In your GitHub repository, go to **Settings → Secrets and variables → Actions → New repository secret** and add:

| Secret Name | Value |
| :--- | :--- |
| `CLOUDFLARE_KV_ID` | KV Namespace ID from Step 2.1 |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare Account ID from Step 2.2 |
| `CLOUDFLARE_API_TOKEN` | Cloudflare API Token from Step 2.3 |

### Step 4: Run the Pipeline
1. Open the **Actions** tab → **GeoForge Build & Deploy** → **Run workflow**.
2. Choose mode **`all`** and click **Run workflow**.
3. Wait ~1 minute for the green checkmark ✅.

### Step 5: First Login & Security Hardening
1. Open `https://geoforge.<your-subdomain>.workers.dev/admin`.
2. Sign in with the default password: **`0000`**.
3. Immediately open **Settings & Security**:
   - Click **Generate** next to **New Admin Password** and copy your new password.
   - Click **Generate** next to **Admin Panel Path** to hide `/admin` behind a secret path.
   - Click **Save Settings**.
4. Open **Apps & Country Access** to create API tokens for your apps.
5. *(Optional)* To view global analytics inside the dashboard, enable **Workers Analytics Engine** in Cloudflare, add a GitHub Repository Variable `ENABLE_ANALYTICS` = `true`, and enter your **Account ID** + a Cloudflare API Token with **Account | Account Analytics | Read** under **Settings → Global Analytics Engine**.

---

## 🔄 GitHub Actions Execution Modes

The workflow runs automatically every **Monday at 03:00 UTC**, or manually via **Actions → Run workflow**:
- `all` — Downloads fresh CSVs, builds `.bin` files, publishes a dated Release, and deploys the Worker.
- `db_only` — Builds `.bin` files and publishes a dated Release without redeploying the Worker.
- `deploy_only` — Downloads `GeoForge.Global-IPv4_IPv6.zip` from the latest Release (or `UPSTREAM_REPO`), extracts only the lightweight Worker base modules (`v4/v6-ranges`, `country`, `asn`, `state`, `dict.json`, `meta.json`), and deploys the Worker. Releases publish **2 modular V3 ZIPs** (`GeoForge.Global-IPv4_IPv6.zip` and `GeoForge.Iran-IPv4_IPv6.zip`) with `BUILD_INFO` reports and automatic source/size tables in the Release notes.

> **Tip (DB-Only Weekly Mode):** To run weekly builds/Releases without deploying to Cloudflare, add a Repository Variable named `WEEKLY_MODE` set to `db_only` under **Settings → Secrets and variables → Actions → Variables**.
>
> **Tip (Worker-Only / Upstream Sync Mode):** To skip building CSVs yourself and update your Worker weekly using pre-built databases from `NetForgeDev/GeoForge`, add two Repository Variables: `WEEKLY_MODE` = `deploy_only` and `UPSTREAM_REPO` = `NetForgeDev/GeoForge`.

---

## 📡 API Reference

### Authentication
When **Require API Token** is enabled, pass your token via:
- **Path (Default):** `/tk_.../8.8.8.8` (also supports `/token/tk_.../8.8.8.8`)
- **Query string:** `?token=tk_...`
- **Headers:** `X-API-Key: tk_...` or `Authorization: Bearer tk_...`
- **POST Body:** `{"token":"tk_...","ip":"8.8.8.8"}`

### Single Lookup (`GET` or `POST`)
```bash
curl "https://geoforge.<subdomain>.workers.dev/tk_your_token/8.8.8.8"
```
Supports all flexible input styles: `?ip=8.8.8.8` (or `query`/`q`/`address`/`host`/`domain`), bare query `?8.8.8.8`, path style `GET /8.8.8.8` or `GET /google.com`, `POST /` (JSON, form-data, or plain text), ports/brackets (`8.8.8.8:443`), or empty `GET /` for the caller's `CF-Connecting-IP`.

**Success Response (`200 OK`):**
```json
{
  "success": true,
  "ip": "8.8.8.8",
  "query": "8.8.8.8",
  "type": "IPv4",
  "continent": "North America",
  "continent_code": "NA",
  "country": "United States",
  "country_code": "US",
  "flag": "🇺🇸",
  "region": "California",
  "timezone": "America/Los_Angeles",
  "asn": "AS15169",
  "isp": "Google LLC",
  "is_datacenter": true
}
```

**Restricted / Error Response (`400` / `401` / `403` / `404`):**
```json
{
  "success": false,
  "ip": "8.8.8.8",
  "query": "8.8.8.8",
  "type": "IPv4",
  "message": "Country access restricted for this API token"
}
```

### Bulk Lookup (`POST /batch`)
Send up to **500 items** (`IPv4`, `IPv6`, or domains). Repeated domains are deduplicated automatically, and DNS lookups are capped at ~48 unique domains per request to respect Cloudflare Free Plan subrequest limits:
```bash
curl -X POST -H "Content-Type: application/json" \
  -d '{"ips":["8.8.8.8","1.1.1.1","google.com","2001:4860:4860::8888"]}' \
  "https://geoforge.<subdomain>.workers.dev/tk_your_token/batch"
```

---

## 📦 Drop-in Client Libraries (`sdk/`)

Ready-to-use, zero-dependency libraries are included in `sdk/` for **PHP** (`sdk/php/GeoForge.php`), **Python** (`sdk/python/geoforge.py`), and **JavaScript** (`sdk/js/geoforge.js`):

- **API Mode:** Connects to your GeoForge Cloudflare Worker (`lookup`, `lookupBatch`, `isCountry`, `allowOnly`, `isBlocked` — returns `false` if a country does not match or is restricted).
- **Offline V3 Columnar Mode (PHP & Python):** Point `GeoForge::fromDirectory('./db')` or `GeoForgeBinary('./db')` at any extracted Global or Iran ZIP folder. Supports pluggable modules (keep only the columns your hardware needs), single-search Forward lookups (`country`, `region`, `city`, `lat/lon`, `timezone`, `asn`, `isp`, `is_datacenter`), and millisecond **Reverse Lookups** via `*.idx.bin` (`reverse('country'|'asn'|'isp'|'state'|'timezone'|'city', query)`).

### Modular V3 Files Guide (Global & Iran ZIPs)
You never need to configure file paths manually — just extract the ZIP into a folder and pass that folder to the SDK. If you delete an optional module, its keys are cleanly **omitted** from the JSON (not set to `null`):

| File(s) | Role | Optional? |
| :--- | :--- | :--- |
| `dict.json` | Countries, ASNs & States dictionary | Required (unless using `cities.json` alone) |
| `v4-ranges.bin` / `v6-ranges.bin` | Master `start_ip` index | Required for IPv4 / IPv6 lookups |
| `v4-country.bin` / `v6-country.bin` | Country, ISO, Continent & Flag | Optional |
| `v4-asn.bin` / `v6-asn.bin` | `asn`, `isp`, `is_datacenter` | Optional |
| `v4-state.bin` | `region` & `timezone` | Optional |
| `*-city-ranges.bin`, `*-city.bin`, `cities.json` | `city`, `latitude`, `longitude` | Optional (delete to save ~130 MB) |
| `*.idx.bin` (`v4-country.idx.bin`, etc.) | **Reverse lookup** CSR indexes | Optional (delete any you don't reverse-query) |
| `BUILD_INFO.*`, `meta.json` | Build source & stats report | Informational only |

```php
// PHP (Offline Folder + Reverse Lookup)
require_once 'sdk/php/GeoForge.php';
$geo = GeoForge::fromDirectory(__DIR__ . '/db');
$info = $geo->lookup('8.8.8.8');
$iranIps = $geo->reverse('country', 'IR', 'v4'); // needs v4-country.idx.bin
```

```python
# Python (Offline Folder + Reverse Lookup)
from sdk.python.geoforge import GeoForgeBinary
geo = GeoForgeBinary('./db')
info = geo.lookup('8.8.8.8')
google_cidrs = geo.reverse('asn', 'AS15169', as_cidr=True)  # needs v4/v6-asn.idx.bin
```

---

## 💻 Local Development
```bash
cp wrangler.example.jsonc wrangler.jsonc   # Add your local KV Namespace ID
python scripts/build_db.py                 # Generate .bin files in src/ and dist/
npm install && npx wrangler dev            # Start local Worker dev server
```

---

## 📜 License & Attribution
- **Software:** Copyright © 2026 **NetForgeDev**. Licensed for personal/internal self-hosting only. Redistribution, rebranding, or commercial resale is prohibited — see [LICENSE](LICENSE).
- **Geolocation Data:** Generated databases include GeoLite2-derived data created by **MaxMind** ([maxmind.com](https://www.maxmind.com)), available under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), sourced via `datasets/geoip2-ipv4` and `sapics/ip-location-db`.