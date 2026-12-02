const encoder = new TextEncoder();

const DEFAULT_ADMIN_PASSWORD = "0000";

export const DEFAULT_SETTINGS = {
  requireAuth: true,
  allowIpv6: true,
  allowDomainLookup: true,
  adminPasswordHash: "",
  sessionSecret: "",
  adminPath: "/admin",
};

export function normalizeAdminPath(raw) {
  let p = String(raw || "").trim();
  if (!p) return "/admin";
  if (!p.startsWith("/")) p = `/${p}`;
  p = p.replace(/\/+$/, "").replace(/\/{2,}/g, "/");
  if (!p || p === "/" || p === "/api" || !/^\/[a-zA-Z0-9/_-]+$/.test(p)) return null;
  return p;
}

export function toHex(buf) {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function randomHex(byteLen = 16) {
  return toHex(crypto.getRandomValues(new Uint8Array(byteLen)));
}

function timingSafeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export async function getSettings(env) {
  const saved = await env.GEOIP_KV.get("settings", { type: "json", cacheTtl: 60 });
  return { ...DEFAULT_SETTINGS, ...(saved || {}) };
}

export async function saveSettings(env, settings) {
  await env.GEOIP_KV.put("settings", JSON.stringify(settings));
}

export async function getTokens(env) {
  return (await env.GEOIP_KV.get("tokens", { type: "json", cacheTtl: 60 })) || {};
}

export async function saveTokens(env, tokens) {
  await env.GEOIP_KV.put("tokens", JSON.stringify(tokens));
}

export async function hashPassword(password, saltHex) {
  const digest = await crypto.subtle.digest("SHA-256", encoder.encode(`${saltHex}:${password}`));
  return `${saltHex}:${toHex(digest)}`;
}

export async function verifyAdminPassword(input, env, settings) {
  if (settings.adminPasswordHash && settings.adminPasswordHash.includes(":")) {
    const [salt] = settings.adminPasswordHash.split(":");
    const computed = await hashPassword(input, salt);
    return timingSafeEqual(computed, settings.adminPasswordHash);
  }
  if (!env.ADMIN_PASSWORD) return false;
  return timingSafeEqual(input, env.ADMIN_PASSWORD);
}

async function hmacSign(secret, data) {
  const key = await crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return toHex(await crypto.subtle.sign("HMAC", key, encoder.encode(data)));
}

export async function signSession(env) {
  const secret = env.SESSION_SECRET || env.ADMIN_PASSWORD;
  if (!secret) throw new Error("ADMIN_PASSWORD secret is not configured.");
  const payload = btoa(JSON.stringify({ exp: Date.now() + 86400 * 1000 }));
  const sig = await hmacSign(secret, payload);
  return `${payload}.${sig}`;
}

export async function verifySession(request, env) {
  const secret = env.SESSION_SECRET || env.ADMIN_PASSWORD;
  if (!secret) return false;
  const cookie = request.headers.get("Cookie") || "";
  const match = cookie.match(/(?:^|;\s*)geoip_session=([^;]+)/);
  if (!match) return false;
  const [payload, sig] = match[1].split(".");
  if (!payload || !sig) return false;
  const expectedSig = await hmacSign(secret, payload);
  if (!timingSafeEqual(sig, expectedSig)) return false;
  try {
    const data = JSON.parse(atob(payload));
    return typeof data.exp === "number" && data.exp > Date.now();
  } catch {
    return false;
  }
}