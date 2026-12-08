import v4RangesBuf from "./v4-ranges.bin";
import v4CountryBuf from "./v4-country.bin";
import v4AsnBuf from "./v4-asn.bin";
import v4StateBuf from "./v4-state.bin";
import v6RangesBuf from "./v6-ranges.bin";
import v6CountryBuf from "./v6-country.bin";
import v6AsnBuf from "./v6-asn.bin";
import dict from "./dict.json";
import meta from "./meta.json";

const v4Count = v4RangesBuf.byteLength >= 16 ? new DataView(v4RangesBuf).getUint32(8, true) : 0;
const v4Starts = new Uint32Array(v4RangesBuf, 16, v4Count);
const v4Country = new Uint16Array(v4CountryBuf, 16, v4Count);
const v4AsnBytes = new Uint8Array(v4AsnBuf, 16, v4Count * 3);
const v4State = new Uint16Array(v4StateBuf, 16, v4Count);

const v6Count = v6RangesBuf.byteLength >= 16 ? new DataView(v6RangesBuf).getUint32(8, true) : 0;
const v6Starts = new BigUint64Array(v6RangesBuf, 16, v6Count * 2);
const v6Country = new Uint16Array(v6CountryBuf, 16, v6Count);
const v6AsnBytes = new Uint8Array(v6AsnBuf, 16, v6Count * 3);

const countries = dict.countries || [["", "Unknown", "", ""]];
const asns = dict.asns || ["0\tUnknown"];
const states = dict.states || ["||"];

const v4JumpStart = new Int32Array(256).fill(-1);
const v4JumpEnd = new Int32Array(256).fill(-1);
for (let i = 0; i < v4Count; i++) {
  const sOct = v4Starts[i] >>> 24;
  const eIp = i + 1 < v4Count ? (v4Starts[i + 1] - 1) >>> 0 : 0xffffffff;
  const eOct = eIp >>> 24;
  for (let o = sOct; o <= eOct; o++) {
    if (v4JumpStart[o] === -1) v4JumpStart[o] = i;
    v4JumpEnd[o] = i;
  }
}

const singleCountryTz = {};
const multiTzTrack = {};
for (let i = 1; i < states.length; i++) {
  const [iso, , tz] = String(states[i] || "").split("|");
  if (!iso || !tz) continue;
  if (!(iso in multiTzTrack)) { multiTzTrack[iso] = tz; singleCountryTz[iso] = tz; }
  else if (multiTzTrack[iso] !== tz) { delete singleCountryTz[iso]; }
}

const DC_REGEX = /amazon|aws|google|microsoft|azure|cloudflare|digitalocean|hetzner|ovh|linode|akamai|vultr|choopa|oracle|alibaba|tencent|contabo|scaleway|leaseweb|cogent|psychz|quadranet|datacamp|m247|cdn77|fastly|fly\.io|render|vercel|netlify|heroku|rackspace|upcloud|ionos|hostinger|godaddy|namecheap|bluehost|dreamhost|kamatera|equinix|hosting|datacenter|data center|colocation|server|vps|cloud/i;

function readU24(u8, idx) {
  const o = idx * 3;
  return u8[o] | (u8[o + 1] << 8) | (u8[o + 2] << 16);
}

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

const COUNTRY_KEYS = ["country", "country_code", "continent", "continent_code", "flag"];
const ASN_KEYS = ["asn", "isp", "is_datacenter"];
const wantAny = (fs, keys) => !fs || keys.some((k) => fs.has(k));

function buildResult({ countryCid, asnCid, stateCid, hasCountry, hasAsn, hasState, fs }) {
  const out = {};
  let iso = "";
  if (hasCountry) {
    const [ccode, country, contCode, cont] = countries[countryCid] || ["", "Unknown", "", ""];
    iso = ccode || "";
    if (!fs || fs.has("country")) out.country = country || null;
    if (!fs || fs.has("country_code")) out.country_code = iso || null;
    if (!fs || fs.has("continent")) out.continent = cont || null;
    if (!fs || fs.has("continent_code")) out.continent_code = contCode || null;
    if (!fs || fs.has("flag")) out.flag = isoToFlag(iso);
  }
  if (hasState) {
    const [, region, tz] = stateCid > 0 ? String(states[stateCid] || "").split("|") : ["", "", ""];
    if (!fs || fs.has("region")) out.region = region || null;
    if (!fs || fs.has("timezone")) out.timezone = tz || singleCountryTz[iso] || null;
  } else if (hasCountry && (!fs || fs.has("timezone")) && singleCountryTz[iso]) {
    out.timezone = singleCountryTz[iso];
  }
  if (hasAsn) {
    const [asnNum, org] = asnCid > 0 ? String(asns[asnCid] || "").split("\t") : ["", ""];
    const asn = asnNum && asnNum !== "0" ? `AS${asnNum}` : null;
    const isp = org && org !== "Unknown" ? org : null;
    if (!fs || fs.has("asn")) out.asn = asn;
    if (!fs || fs.has("isp")) out.isp = isp;
    if (!fs || fs.has("is_datacenter")) out.is_datacenter = isp ? DC_REGEX.test(isp) : null;
  }
  return out;
}

export function lookupV4(ipInt, fs = null) {
  const oct = ipInt >>> 24;
  let low = v4JumpStart[oct], high = v4JumpEnd[oct];
  if (low === -1) return null;
  let ans = low;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    if (v4Starts[mid] <= ipInt) { ans = mid; low = mid + 1; }
    else high = mid - 1;
  }
  const hasCountry = v4Country.length > 0;
  const cid = hasCountry ? v4Country[ans] : 0;
  if (hasCountry && !cid) return null;
  const hasAsn = v4AsnBytes.length > 0 && wantAny(fs, ASN_KEYS);
  const hasState = v4State.length > 0 && (!fs || fs.has("region") || fs.has("timezone"));
  return buildResult({
    countryCid: cid,
    asnCid: hasAsn ? readU24(v4AsnBytes, ans) : 0,
    stateCid: hasState ? v4State[ans] : 0,
    hasCountry: hasCountry && (wantAny(fs, COUNTRY_KEYS) || (!fs || fs.has("timezone"))),
    hasAsn,
    hasState,
    fs,
  });
}

export function lookupV6(hi, lo, fs = null) {
  let low = 0, high = v6Count - 1, ans = -1;
  while (low <= high) {
    const mid = (low + high) >>> 1;
    const sHi = v6Starts[mid * 2], sLo = v6Starts[mid * 2 + 1];
    if (sHi < hi || (sHi === hi && sLo <= lo)) { ans = mid; low = mid + 1; }
    else high = mid - 1;
  }
  if (ans < 0) return null;
  const hasCountry = v6Country.length > 0;
  const cid = hasCountry ? v6Country[ans] : 0;
  if (hasCountry && !cid) return null;
  const hasAsn = v6AsnBytes.length > 0 && wantAny(fs, ASN_KEYS);
  return buildResult({
    countryCid: cid,
    asnCid: hasAsn ? readU24(v6AsnBytes, ans) : 0,
    stateCid: 0,
    hasCountry: hasCountry && (wantAny(fs, COUNTRY_KEYS) || (!fs || fs.has("timezone"))),
    hasAsn,
    hasState: false,
    fs,
  });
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
  const v4Bytes = v4RangesBuf.byteLength + v4CountryBuf.byteLength + v4AsnBuf.byteLength + v4StateBuf.byteLength;
  const v6Bytes = v6RangesBuf.byteLength + v6CountryBuf.byteLength + v6AsnBuf.byteLength;
  return {
    v4GlobalCount: v4Count, v6GlobalCount: v6Count,
    v4AsnCount: meta.asnV4Count || 0, v6AsnCount: meta.asnV6Count || 0, v4StateCount: meta.stateV4Count || 0,
    countriesCount: countries.length - 1, asnsCount: asns.length - 1, statesCount: states.length - 1,
    sizesKB: { v4: Math.round(v4Bytes / 1024), v6: Math.round(v6Bytes / 1024) },
    meta,
  };
}

export function getDownloadableFile(fileName) {
  const files = {
    "v4-ranges.bin": { content: v4RangesBuf, type: "application/octet-stream" },
    "v4-country.bin": { content: v4CountryBuf, type: "application/octet-stream" },
    "v4-asn.bin": { content: v4AsnBuf, type: "application/octet-stream" },
    "v4-state.bin": { content: v4StateBuf, type: "application/octet-stream" },
    "v6-ranges.bin": { content: v6RangesBuf, type: "application/octet-stream" },
    "v6-country.bin": { content: v6CountryBuf, type: "application/octet-stream" },
    "v6-asn.bin": { content: v6AsnBuf, type: "application/octet-stream" },
    "dict.json": { content: JSON.stringify(dict), type: "application/json" },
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