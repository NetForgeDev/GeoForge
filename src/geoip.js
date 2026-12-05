import v4GlobalBuf from "./db-v4-global.bin";
import v6GlobalBuf from "./db-v6-global.bin";
import countries from "./countries.json";
import v4AsnBuf from "./db-v4-asn.bin";
import v6AsnBuf from "./db-v6-asn.bin";
import asns from "./asns.json";
import v4StateBuf from "./db-v4-state.bin";
import states from "./states.json";
import meta from "./meta.json";

const v4Global = new Uint32Array(v4GlobalBuf), v4GlobalCount = v4Global.length / 3;
const v6Global = new BigUint64Array(v6GlobalBuf), v6GlobalCount = v6Global.length / 5;
const v4Asn = new Uint32Array(v4AsnBuf), v4AsnCount = v4Asn.length / 3;
const v6Asn = new BigUint64Array(v6AsnBuf), v6AsnCount = v6Asn.length / 5;
const v4State = new Uint32Array(v4StateBuf), v4StateCount = v4State.length / 3;

function buildJumpTable(arr, count) {
  const start = new Int32Array(256).fill(-1);
  const end = new Int32Array(256).fill(-1);
  for (let i = 0; i < count; i++) {
    const sOct = arr[i * 3] >>> 24;
    const eOct = arr[i * 3 + 1] >>> 24;
    for (let o = sOct; o <= eOct; o++) {
      if (start[o] === -1) start[o] = i;
      end[o] = i;
    }
  }
  return [start, end];
}

const v4Jump = buildJumpTable(v4Global, v4GlobalCount);
const v4AsnJump = buildJumpTable(v4Asn, v4AsnCount);
const v4StateJump = buildJumpTable(v4State, v4StateCount);

// تشخیص خودکار کشورهای تک‌تایم‌زونه برای پشتیبانی تایم‌زون روی IPv6 بدون جدول اضافه
const singleCountryTz = {};
const multiTzTrack = {};
for (let i = 1; i < states.length; i++) {
  const [iso, , tz] = String(states[i] || "").split("|");
  if (!iso || !tz) continue;
  if (!(iso in multiTzTrack)) { multiTzTrack[iso] = tz; singleCountryTz[iso] = tz; }
  else if (multiTzTrack[iso] !== tz) { delete singleCountryTz[iso]; }
}

const DC_REGEX = /amazon|aws|google|microsoft|azure|cloudflare|digitalocean|hetzner|ovh|linode|akamai|vultr|choopa|oracle|alibaba|tencent|contabo|scaleway|leaseweb|cogent|psychz|quadranet|datacamp|m247|cdn77|fastly|fly\.io|render|vercel|netlify|heroku|rackspace|upcloud|ionos|hostinger|godaddy|namecheap|bluehost|dreamhost|kamatera|equinix|hosting|datacenter|data center|colocation|server|vps|cloud/i;

export function isoToFlag(iso) {
  if (!iso || iso.length !== 2) return "🌐";
  const c0 = iso.charCodeAt(0), c1 = iso.charCodeAt(1);
  return (c0 < 65 || c0 > 90 || c1 < 65 || c1 > 90) ? "🌐" : String.fromCodePoint(127397 + c0, 127397 + c1);
}

export function ipv4ToUint32(ip) {
  const parts = ip.split(".");
  if (parts.length !== 4) return null;
  let res = 0;
  for (let i = 0; i < 4; i++) {
    const p = parts[i];
    if (!/^\d{1,3}$/.test(p) || (p.length > 1 && p[0] === "0")) return null;
    const n = Number(p);
    if (n > 255) return null;
    res = (res << 8) | n;
  }
  return res >>> 0;
}

export function ipv6ToPair(ip) {
  let work = ip.split("%")[0].trim();
  if (!work.includes(":")) return null;
  if (work.includes(".")) {
    const idx = work.lastIndexOf(":");
    const v4 = ipv4ToUint32(work.slice(idx + 1));
    if (v4 === null) return null;
    work = `${work.slice(0, idx)}:${((v4 >>> 16) & 0xffff).toString(16)}:${(v4 & 0xffff).toString(16)}`;
  }
  const dbl = work.split("::");
  if (dbl.length > 2) return null;
  let hextets = [];
  if (dbl.length === 2) {
    const left = dbl[0] ? dbl[0].split(":") : [];
    const right = dbl[1] ? dbl[1].split(":") : [];
    const missing = 8 - (left.length + right.length);
    if (missing < 1) return null;
    hextets = [...left, ...Array(missing).fill("0"), ...right];
  } else {
    hextets = work.split(":");
    if (hextets.length !== 8) return null;
  }
  const vals = [];
  for (const h of hextets) {
    if (!/^[0-9a-fA-F]{1,4}$/.test(h)) return null;
    vals.push(BigInt(parseInt(h, 16)));
  }
  return [
    (vals[0] << 48n) | (vals[1] << 32n) | (vals[2] << 16n) | vals[3],
    (vals[4] << 48n) | (vals[5] << 32n) | (vals[6] << 16n) | vals[7],
  ];
}

function searchV4(arr, jump, ipInt) {
  const oct = ipInt >>> 24;
  let low = jump[0][oct], high = jump[1][oct];
  if (low === -1) return 0;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    const base = mid * 3;
    const s = arr[base], e = arr[base + 1];
    if (ipInt >= s && ipInt <= e) return arr[base + 2];
    if (ipInt < s) high = mid - 1; else low = mid + 1;
  }
  return 0;
}

function searchV6(arr, count, hi, lo) {
  let low = 0, high = count - 1;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    const base = mid * 5;
    const sHi = arr[base], sLo = arr[base + 1], eHi = arr[base + 2], eLo = arr[base + 3];
    if (hi < sHi || (hi === sHi && lo < sLo)) high = mid - 1;
    else if (hi > eHi || (hi === eHi && lo > eLo)) low = mid + 1;
    else return Number(arr[base + 4]);
  }
  return 0;
}

function buildResult(countryCid, asnCid, stateCid) {
  const [country_code, country, continent_code, continent] = countries[countryCid] || ["", "Unknown", "", ""];
  const [, region, tz] = stateCid > 0 ? String(states[stateCid] || "").split("|") : ["", "", ""];
  const [asnNum, org] = asnCid > 0 ? String(asns[asnCid] || "").split("\t") : ["", ""];
  const asn = asnNum && asnNum !== "0" ? `AS${asnNum}` : null;
  const isp = org && org !== "Unknown" ? org : null;
  return {
    country: country || null,
    country_code: country_code || null,
    continent: continent || null,
    continent_code: continent_code || null,
    flag: isoToFlag(country_code),
    region: region || null,
    timezone: tz || singleCountryTz[country_code] || null,
    asn,
    isp,
    is_datacenter: isp ? DC_REGEX.test(isp) : null,
  };
}

export function lookupV4(ipInt) {
  const cid = searchV4(v4Global, v4Jump, ipInt);
  return cid ? buildResult(cid, searchV4(v4Asn, v4AsnJump, ipInt), searchV4(v4State, v4StateJump, ipInt)) : null;
}

export function lookupV6(hi, lo) {
  const cid = searchV6(v6Global, v6GlobalCount, hi, lo);
  return cid ? buildResult(cid, searchV6(v6Asn, v6AsnCount, hi, lo), 0) : null;
}

export function extractHostname(raw) {
  let s = String(raw || "").trim();
  if (!s) return "";
  if (/^https?:\/\//i.test(s)) {
    try { s = new URL(s).hostname; } catch { return ""; }
  } else {
    s = s.split("/")[0];
    if (/^[^:]+:\d+$/.test(s)) s = s.split(":")[0];
  }
  return /^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/.test(s) ? s.toLowerCase() : "";
}

export async function resolveDomain(hostname, allowV6, budget = null) {
  const query = async (type) => {
    if (budget && budget.left <= 0) return null;
    if (budget) budget.left--;
    const r = await fetch(`https://cloudflare-dns.com/dns-query?name=${encodeURIComponent(hostname)}&type=${type}`, { headers: { Accept: "application/dns-json" } });
    if (!r.ok) return null;
    const rec = ((await r.json()).Answer || []).find((a) => a.type === (type === "A" ? 1 : 28));
    return rec ? rec.data : null;
  };
  return (await query("A")) || (allowV6 ? await query("AAAA") : null);
}

export function getDbStats() {
  return {
    v4GlobalCount,
    v6GlobalCount,
    v4AsnCount,
    v6AsnCount,
    v4StateCount,
    countriesCount: countries.length - 1,
    asnsCount: asns.length - 1,
    statesCount: states.length - 1,
    sizesKB: {
      v4Global: Math.round(v4GlobalBuf.byteLength / 1024),
      v6Global: Math.round(v6GlobalBuf.byteLength / 1024),
      v4Asn: Math.round(v4AsnBuf.byteLength / 1024),
      v6Asn: Math.round(v6AsnBuf.byteLength / 1024),
      v4State: Math.round(v4StateBuf.byteLength / 1024),
    },
    meta,
  };
}

export function getDownloadableFile(fileName) {
  const files = {
    "db-v4-global.bin": { content: v4GlobalBuf, type: "application/octet-stream" },
    "db-v6-global.bin": { content: v6GlobalBuf, type: "application/octet-stream" },
    "db-v4-asn.bin": { content: v4AsnBuf, type: "application/octet-stream" },
    "db-v6-asn.bin": { content: v6AsnBuf, type: "application/octet-stream" },
    "db-v4-state.bin": { content: v4StateBuf, type: "application/octet-stream" },
    "countries.json": { content: JSON.stringify(countries), type: "application/json" },
    "asns.json": { content: JSON.stringify(asns), type: "application/json" },
    "states.json": { content: JSON.stringify(states), type: "application/json" },
    "meta.json": { content: JSON.stringify(meta), type: "application/json" },
  };
  return files[fileName] || null;
}

export function getCountriesList() {
  const seen = new Set(), list = [];
  for (let i = 1; i < countries.length; i++) {
    const [code, name] = countries[i];
    if (code && !seen.has(code)) { seen.add(code); list.push([code, name || code]); }
  }
  return list.sort((a, b) => a[1].localeCompare(b[1]));
}