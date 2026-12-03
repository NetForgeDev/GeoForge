import v4GlobalBuf from "./db-v4-global.bin";
import v6GlobalBuf from "./db-v6-global.bin";
import countries from "./countries.json";
import meta from "./meta.json";

const v4Global = new Uint32Array(v4GlobalBuf);
const v4GlobalCount = v4Global.length / 3;
const v6Global = new BigUint64Array(v6GlobalBuf);
const v6GlobalCount = v6Global.length / 5;

const v4JumpStart = new Int32Array(256).fill(-1);
const v4JumpEnd = new Int32Array(256).fill(-1);
for (let i = 0; i < v4GlobalCount; i++) {
  const sOct = v4Global[i * 3] >>> 24;
  const eOct = v4Global[i * 3 + 1] >>> 24;
  for (let o = sOct; o <= eOct; o++) {
    if (v4JumpStart[o] === -1) v4JumpStart[o] = i;
    v4JumpEnd[o] = i;
  }
}

export function isoToFlag(iso) {
  if (!iso || iso.length !== 2) return "🌐";
  const c0 = iso.charCodeAt(0), c1 = iso.charCodeAt(1);
  if (c0 < 65 || c0 > 90 || c1 < 65 || c1 > 90) return "🌐";
  return String.fromCodePoint(127397 + c0, 127397 + c1);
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

function formatCountry(cid) {
  const [country_code, country, continent_code, continent] = countries[cid] || ["", "Unknown", "", ""];
  return { country: country || null, country_code: country_code || null, continent: continent || null, continent_code: continent_code || null, flag: isoToFlag(country_code) };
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

export function lookupV4(ipInt) {
  const oct = ipInt >>> 24;
  let low = v4JumpStart[oct], high = v4JumpEnd[oct];
  if (low === -1) return null;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    const base = mid * 3;
    const s = v4Global[base], e = v4Global[base + 1];
    if (ipInt >= s && ipInt <= e) return formatCountry(v4Global[base + 2]);
    if (ipInt < s) high = mid - 1; else low = mid + 1;
  }
  return null;
}

export function lookupV6(hi, lo) {
  let low = 0, high = v6GlobalCount - 1;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    const base = mid * 5;
    const sHi = v6Global[base], sLo = v6Global[base + 1], eHi = v6Global[base + 2], eLo = v6Global[base + 3];
    if (hi < sHi || (hi === sHi && lo < sLo)) high = mid - 1;
    else if (hi > eHi || (hi === eHi && lo > eLo)) low = mid + 1;
    else return formatCountry(Number(v6Global[base + 4]));
  }
  return null;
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
    countriesCount: countries.length - 1,
    sizesKB: { v4Global: Math.round(v4GlobalBuf.byteLength / 1024), v6Global: Math.round(v6GlobalBuf.byteLength / 1024) },
    meta,
  };
}

export function getDownloadableFile(fileName) {
  const files = {
    "db-v4-global.bin": { content: v4GlobalBuf, type: "application/octet-stream" },
    "db-v6-global.bin": { content: v6GlobalBuf, type: "application/octet-stream" },
    "countries.json": { content: JSON.stringify(countries), type: "application/json" },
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