import adminHtml from "./admin.html";
import { getSettings, getTokens, hashPassword, normalizeAdminPath, randomHex, saveSettings, saveTokens, signSession, verifyAdminPassword, verifySession } from "./auth.js";
import { extractHostname, getCountriesList, getDbStats, getDownloadableFile, ipv4ToUint32, ipv6ToPair, lookupV4, lookupV6, resolveDomain } from "./geoip.js";
import { queryAnalytics, recordUsage } from "./analytics.js";

function json(body, status = 200, extra = {}) {
  return new Response(JSON.stringify(body, null, 2), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Headers": "Authorization, X-API-Key, Content-Type",
      ...extra,
    },
  });
}

function extractApiToken(request, url) {
  const q = url.searchParams.get("token") || url.searchParams.get("key");
  if (q) return q.trim();
  const xKey = request.headers.get("X-API-Key");
  if (xKey) return xKey.trim();
  const auth = request.headers.get("Authorization") || "";
  return auth.toLowerCase().startsWith("bearer ") ? auth.slice(7).trim() : "";
}

function parseCountries(raw) {
  const arr = Array.isArray(raw) ? raw : String(raw || "").split(",");
  return [...new Set(arr.map((s) => String(s).trim().toUpperCase()).filter((s) => /^[A-Z]{2}$/.test(s)))];
}

const VALID_FIELDS = new Set(["country", "country_code", "continent", "continent_code", "flag", "region", "timezone", "asn", "isp", "is_datacenter"]);

function parseFields(raw) {
  const arr = Array.isArray(raw) ? raw : String(raw || "").split(",");
  return [...new Set(arr.map((s) => String(s).trim().toLowerCase()).filter((s) => VALID_FIELDS.has(s)))];
}

async function authorizeApi(request, url, env, settings, bodyToken = "") {
  const rawToken = extractApiToken(request, url) || String(bodyToken || "").trim();
  if (!settings.requireAuth) return { ok: true, allowedCountries: null, allowedFields: null, tokenId: rawToken || "public" };
  const tokenObj = (await getTokens(env))[rawToken];
  if (!tokenObj || !tokenObj.active) {
    return { error: json({ success: false, message: "Invalid or missing API token" }, 401), tokenId: rawToken || "none" };
  }
  if (tokenObj.expiresAt && Date.parse(tokenObj.expiresAt) < Date.now()) {
    return { error: json({ success: false, message: "API token has expired" }, 401), tokenId: rawToken };
  }
  const allowedCountries = Array.isArray(tokenObj.allowedCountries) && tokenObj.allowedCountries.length
    ? tokenObj.allowedCountries
    : (tokenObj.scope === "iran" ? ["IR"] : null);
  const allowedFields = Array.isArray(tokenObj.allowedFields) && tokenObj.allowedFields.length ? tokenObj.allowedFields : null;
  return { ok: true, allowedCountries, allowedFields, tokenId: rawToken };
}

function cleanTarget(raw) {
  const s = String(raw || "").trim();
  if (!s) return "";
  const v6Br = s.match(/^\[([^\]]+)\](?::\d+)?$/);
  if (v6Br) return v6Br[1].trim();
  const v4Port = s.match(/^(\d{1,3}(?:\.\d{1,3}){3}):\d+$/);
  return v4Port ? v4Port[1] : s;
}

async function lookupSingle(rawInput, settings, allowedCountries, allowedFields = null) {
  const query = String(rawInput || "").trim();
  const target = cleanTarget(query);
  let v4Int = ipv4ToUint32(target);
  let v6Pair = v4Int === null ? ipv6ToPair(target) : null;
  let resolvedIp = target;

  if (v4Int === null && v6Pair === null && settings.allowDomainLookup) {
    const host = extractHostname(target);
    if (host) {
      const resolved = await resolveDomain(host, settings.allowIpv6);
      if (resolved) {
        resolvedIp = resolved;
        v4Int = ipv4ToUint32(resolved);
        if (v4Int === null) v6Pair = ipv6ToPair(resolved);
      }
    }
  }

  if (v6Pair && v6Pair[0] === 0n && (v6Pair[1] >> 32n) === 0xffffn) {
    v4Int = Number(v6Pair[1] & 0xffffffffn);
    v6Pair = null;
  }

  if (v4Int === null && v6Pair === null) {
    return { status: 400, body: { success: false, ip: null, query, message: "Invalid or missing IP address or domain" } };
  }
  if (v6Pair && !settings.allowIpv6) {
    return { status: 403, body: { success: false, ip: resolvedIp, query, message: "IPv6 lookup is disabled" } };
  }

  const type = v4Int !== null ? "IPv4" : "IPv6";
  const fieldSet = allowedFields && allowedFields.length ? new Set(allowedFields) : null;
  const queryFs = (allowedCountries && fieldSet && !fieldSet.has("country_code")) ? new Set([...fieldSet, "country_code"]) : fieldSet;
  const loc = v4Int !== null ? lookupV4(v4Int, queryFs) : lookupV6(v6Pair[0], v6Pair[1], queryFs);
  if (!loc) {
    return { status: 404, body: { success: false, ip: resolvedIp, query, type, message: "IP not found in database" } };
  }
  if (allowedCountries && (!loc.country_code || !allowedCountries.includes(loc.country_code))) {
    return { status: 403, body: { success: false, ip: resolvedIp, query, type, message: "Country access restricted for this API token" } };
  }
  if (fieldSet && !fieldSet.has("country_code")) delete loc.country_code;
  return { status: 200, body: { success: true, ip: resolvedIp, query, type, ...loc } };
}

async function runBatch(rawIps, settings, allowedCountries, allowedFields = null) {
  const items = rawIps.slice(0, 500).map((s) => String(s || "").trim());
  const budget = { left: 48 };
  const dnsCache = new Map();
  const uniqueHosts = [];
  let ipCount = 0;
  let skippedDomains = 0;

  for (const item of items) {
    const target = cleanTarget(item);
    if (ipv4ToUint32(target) !== null || ipv6ToPair(target) !== null) {
      ipCount++;
      continue;
    }
    const host = settings.allowDomainLookup ? extractHostname(target) : "";
    if (host && !dnsCache.has(host)) {
      dnsCache.set(host, undefined);
      uniqueHosts.push(host);
    }
  }

  await Promise.all(
    uniqueHosts.map(async (host) => {
      if (budget.left <= 0) { dnsCache.set(host, "__LIMIT__"); return; }
      const ip = await resolveDomain(host, settings.allowIpv6, budget);
      dnsCache.set(host, ip || null);
    })
  );

  const results = await Promise.all(
    items.map(async (item) => {
      const target = cleanTarget(item);
      if (ipv4ToUint32(target) === null && ipv6ToPair(target) === null && settings.allowDomainLookup) {
        const host = extractHostname(target);
        if (host) {
          const cached = dnsCache.get(host);
          if (cached === "__LIMIT__") {
            skippedDomains++;
            return { success: false, ip: null, query: item, message: "Skipped: batch DNS limit reached (max ~48 domain lookups per request)" };
          }
          if (!cached) return { success: false, ip: null, query: item, message: "Could not resolve domain to IP" };
          const r = await lookupSingle(cached, { ...settings, allowDomainLookup: false }, allowedCountries, allowedFields);
          return { ...r.body, query: item };
        }
      }
      return (await lookupSingle(item, settings, allowedCountries, allowedFields)).body;
    })
  );

  return { success: true, count: results.length, summary: { ips: ipCount, uniqueDomains: uniqueHosts.length, skippedDomains }, results };
}

async function handleAdminApi(request, env, url, isHttps, adminBase) {
  const path = url.pathname.slice(adminBase.length);
  const settings = await getSettings(env, true);

  if (path === "/api/login" && request.method === "POST") {
    const body = await request.json().catch(() => ({}));
    if (!(await verifyAdminPassword(String(body.password || ""), env, settings))) {
      return json({ success: false, message: "Invalid admin password" }, 401);
    }
    const token = await signSession(env, settings);
    return json({ ok: true }, 200, { "Set-Cookie": `geoip_session=${token}; HttpOnly; Path=/; SameSite=Strict; Max-Age=86400${isHttps ? "; Secure" : ""}` });
  }
  if (path === "/api/logout" && request.method === "POST") {
    return json({ ok: true }, 200, { "Set-Cookie": "geoip_session=; HttpOnly; Path=/; Max-Age=0" });
  }
  if (!(await verifySession(request, env, settings))) return json({ success: false, message: "Unauthorized" }, 401);

  if (path === "/api/state" && request.method === "GET") {
    const tokens = await getTokens(env, true);
    const clientIp = (request.headers.get("CF-Connecting-IP") || "").trim();
    let clientLoc = null;
    const cV4 = ipv4ToUint32(clientIp);
    if (cV4 !== null) clientLoc = lookupV4(cV4);
    else {
      const cV6 = ipv6ToPair(clientIp);
      if (cV6) clientLoc = lookupV6(cV6[0], cV6[1]);
    }
    return json({
      settings: {
        requireAuth: settings.requireAuth,
        allowIpv6: settings.allowIpv6,
        allowDomainLookup: settings.allowDomainLookup,
        cacheTtl: settings.cacheTtl ?? 3600,
        hasCustomPassword: Boolean(settings.adminPasswordHash),
        adminPath: adminBase,
        cfAccountId: settings.cfAccountId || env.CF_ACCOUNT_ID || "",
        hasAnalyticsToken: Boolean(settings.cfAnalyticsToken || env.CF_ANALYTICS_TOKEN),
      },
      connection: {
        ip: clientIp || "Local",
        colo: request.cf?.colo || "Local",
        httpProtocol: request.cf?.httpProtocol || "HTTP",
        country: clientLoc?.country || request.cf?.country || "Unknown",
        flag: clientLoc?.flag || "🌐",
      },
      tokens: Object.values(tokens),
      stats: getDbStats(),
      countries: getCountriesList(),
    });
  }

  if (path === "/api/analytics" && request.method === "GET") {
    const accId = settings.cfAccountId || env.CF_ACCOUNT_ID || "";
    const aeTok = settings.cfAnalyticsToken || env.CF_ANALYTICS_TOKEN || "";
    return json(await queryAnalytics(accId, aeTok, url.searchParams.get("days") || "7"));
  }

  if (path === "/api/lookup" && request.method === "GET") {
    const res = await lookupSingle(url.searchParams.get("ip") || request.headers.get("CF-Connecting-IP") || "", settings, null);
    return json(res.body, res.status);
  }

  if (path === "/api/batch" && request.method === "POST") {
    const body = await request.json().catch(() => ({}));
    const ips = Array.isArray(body.ips) ? body.ips : [];
    if (!ips.length) return json({ success: false, message: "Provide an 'ips' array (max 500)" }, 400);
    return json(await runBatch(ips, settings, null));
  }

  if (path === "/api/tokens" && request.method === "POST") {
    const body = await request.json().catch(() => ({}));
    const tokens = await getTokens(env, true);
    if (body.action === "toggle" && body.id && tokens[body.id]) {
      tokens[body.id].active = !tokens[body.id].active;
      await saveTokens(env, tokens);
      return json({ ok: true, token: tokens[body.id] });
    }
    if (body.action === "regenerate" && body.id && tokens[body.id]) {
      const newId = `tk_${randomHex(18)}`;
      tokens[newId] = { ...tokens[body.id], id: newId };
      delete tokens[body.id];
      await saveTokens(env, tokens);
      return json({ ok: true, token: tokens[newId] });
    }
    const name = String(body.name || "").trim().slice(0, 60);
    if (!name) return json({ success: false, message: "Application name is required" }, 400);
    const allowedCountries = parseCountries(body.allowedCountries);
    const allowedFields = parseFields(body.allowedFields);
    const days = Number(body.expiresDays || 0);
    const expiresAt = days > 0 ? new Date(Date.now() + days * 86400_000).toISOString() : null;
    const note = String(body.note || "").trim().slice(0, 120);

    if (body.action === "update" && body.id && tokens[body.id]) {
      tokens[body.id] = { ...tokens[body.id], name, note, allowedCountries, allowedFields, ...(body.expiresDays !== undefined ? { expiresAt } : {}) };
      await saveTokens(env, tokens);
      return json({ ok: true, token: tokens[body.id] });
    }

    const id = `tk_${randomHex(18)}`;
    tokens[id] = { id, name, note, allowedCountries, allowedFields, expiresAt, active: true, createdAt: new Date().toISOString() };
    await saveTokens(env, tokens);
    return json({ ok: true, token: tokens[id] });
  }

  if (path === "/api/tokens" && request.method === "DELETE") {
    const id = url.searchParams.get("id");
    const tokens = await getTokens(env, true);
    if (!id || !tokens[id]) return json({ success: false, message: "Token not found" }, 404);
    delete tokens[id];
    await saveTokens(env, tokens);
    return json({ ok: true });
  }

  if (path === "/api/settings" && request.method === "POST") {
    const body = await request.json().catch(() => ({}));
    const nextAdminPath = body.adminPath !== undefined ? normalizeAdminPath(body.adminPath) : adminBase;
    if (!nextAdminPath) return json({ success: false, message: "Invalid admin path (e.g. /my-panel)" }, 400);
    const ttl = Math.max(0, Math.min(86400, Number(body.cacheTtl ?? settings.cacheTtl ?? 3600) || 0));
    const updated = {
      ...settings,
      requireAuth: Boolean(body.requireAuth),
      allowIpv6: Boolean(body.allowIpv6),
      allowDomainLookup: Boolean(body.allowDomainLookup),
      cacheTtl: ttl,
      adminPath: nextAdminPath,
      cfAccountId: body.cfAccountId !== undefined ? String(body.cfAccountId).trim() : settings.cfAccountId,
      cfAnalyticsToken: body.clearAnalytics ? "" : (body.cfAnalyticsToken ? String(body.cfAnalyticsToken).trim() : settings.cfAnalyticsToken),
    };
    if (body.newPassword) {
      const pw = String(body.newPassword);
      if (pw.length < 6) return json({ success: false, message: "New password must be at least 6 characters" }, 400);
      updated.adminPasswordHash = await hashPassword(pw, randomHex(16));
    }
    await saveSettings(env, updated);
    return json({ ok: true, adminPath: updated.adminPath });
  }

  if (path.startsWith("/api/download/")) {
    const fileName = path.replace("/api/download/", "");
    const file = getDownloadableFile(fileName);
    if (!file) return json({ success: false, message: "File not found" }, 404);
    return new Response(file.content, { headers: { "Content-Type": file.type, "Content-Disposition": `attachment; filename="${fileName}"` } });
  }

  return json({ success: false, message: "Not found" }, 404);
}

function extractQueryTarget(url, path) {
  for (const key of ["ip", "query", "q", "address", "host", "domain"]) {
    const val = url.searchParams.get(key);
    if (val && val.trim()) return val.trim();
  }
  for (const [k, v] of url.searchParams.entries()) {
    if (v === "" && !["scope", "token", "key"].includes(k)) return k.trim();
  }
  if (path !== "/" && path !== "/api" && path !== "/batch") {
    const stripped = path.startsWith("/api/") ? path.slice(5) : path.slice(1);
    try { return decodeURIComponent(stripped).trim(); } catch { return stripped.trim(); }
  }
  return "";
}

async function readPostInput(request, forceBatch) {
  const ct = (request.headers.get("Content-Type") || "").toLowerCase();
  if (ct.includes("form-data")) {
    const fd = await request.formData().catch(() => null);
    if (!fd) return { mode: "single", target: "", token: "" };
    const token = String(fd.get("token") || fd.get("key") || "");
    const ipsVal = fd.get("ips");
    if (ipsVal) return { mode: "batch", ips: String(ipsVal).split(/[\r\n,]+/).map((s) => s.trim()).filter(Boolean), token };
    const target = String(fd.get("ip") || fd.get("query") || fd.get("q") || fd.get("address") || fd.get("host") || fd.get("domain") || "");
    return { mode: forceBatch ? "batch" : "single", target, ips: target ? [target] : [], token };
  }
  if (ct.includes("application/x-www-form-urlencoded")) {
    const params = new URLSearchParams(await request.text());
    const token = params.get("token") || params.get("key") || "";
    const ipsVal = params.get("ips");
    if (ipsVal) return { mode: "batch", ips: ipsVal.split(/[\r\n,]+/).map((s) => s.trim()).filter(Boolean), token };
    const target = params.get("ip") || params.get("query") || params.get("q") || params.get("address") || params.get("host") || params.get("domain") || "";
    return { mode: forceBatch ? "batch" : "single", target, ips: target ? [target] : [], token };
  }
  const raw = (await request.text()).trim();
  if (!raw) return { mode: forceBatch ? "batch" : "single", target: "", ips: [], token: "" };
  if (ct.includes("json") || raw.startsWith("{") || raw.startsWith("[")) {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) return { mode: "batch", ips: parsed, token: "" };
      if (parsed && typeof parsed === "object") {
        const token = String(parsed.token || parsed.key || "");
        const list = Array.isArray(parsed.ips) ? parsed.ips : (Array.isArray(parsed.queries) ? parsed.queries : null);
        if (list) return { mode: "batch", ips: list, token };
        const target = String(parsed.ip ?? parsed.query ?? parsed.q ?? parsed.address ?? parsed.host ?? parsed.domain ?? "");
        return { mode: forceBatch ? "batch" : "single", target, ips: target ? [target] : [], token };
      }
    } catch {
      return { mode: "error", message: "Invalid JSON payload" };
    }
  }
  const lines = raw.split(/[\r\n,]+/).map((s) => s.trim()).filter(Boolean);
  if (forceBatch || lines.length > 1) return { mode: "batch", ips: lines, token: "" };
  return { mode: "single", target: lines[0] || "", token: "" };
}

function parseTokenPath(path) {
  if (path === "/token" || path === "/token/") return { pathToken: "", effectivePath: "/" };
  if (path.startsWith("/token/") || path.startsWith("/tk_")) {
    const rest = path.startsWith("/token/") ? path.slice(7) : path.slice(1);
    const idx = rest.indexOf("/");
    const rawTok = idx === -1 ? rest : rest.slice(0, idx);
    const subPath = idx === -1 ? "/" : `/${rest.slice(idx + 1)}`;
    let pathToken = rawTok;
    try { pathToken = decodeURIComponent(rawTok).trim(); } catch { pathToken = rawTok.trim(); }
    return { pathToken, effectivePath: subPath || "/" };
  }
  return { pathToken: "", effectivePath: path };
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, { headers: { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS", "Access-Control-Allow-Headers": "Authorization, X-API-Key, Content-Type" } });
    }
    const url = new URL(request.url);
    const path = url.pathname;
    if (path === "/favicon.ico" || path === "/robots.txt" || path === "/sitemap.xml") return json({ success: false, message: "Not found" }, 404);

    const { pathToken, effectivePath } = parseTokenPath(path);
    const pathVal = effectivePath.startsWith("/api/") ? effectivePath.slice(5) : effectivePath.slice(1);
    const isDirectIpPath = pathVal !== "" && (ipv4ToUint32(cleanTarget(pathVal)) !== null || ipv6ToPair(cleanTarget(pathVal)) !== null);

    if (!pathToken && path !== "/" && path !== "/api" && path !== "/batch" && !path.startsWith("/token/") && !isDirectIpPath) {
      const fresh = await getSettings(env, true);
      const adminBase = normalizeAdminPath(fresh.adminPath) || "/admin";
      if (path === adminBase || path === `${adminBase}/`) return new Response(adminHtml, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });
      if (path.startsWith(`${adminBase}/api/`)) return handleAdminApi(request, env, url, url.protocol === "https:", adminBase);
    }

      const batchRes = await runBatch(postData.ips, settings, auth.allowedCountries, auth.allowedFields);
    const postData = request.method === "POST" ? await readPostInput(request, effectivePath === "/batch") : null;
    if (postData?.mode === "error") return json({ success: false, message: postData.message }, 400);

    const auth = await authorizeApi(request, url, env, settings, pathToken || postData?.token || "");
    if (auth.error) {
      recordUsage(env, request, { status: "blocked", type: "other", country: "--", tokenId: auth.tokenId, count: 1, okCount: 0 });
      return auth.error;
    }

    if (postData?.mode === "batch") {
      if (!postData.ips.length) return json({ success: false, message: "Provide an 'ips' array or lines (max 500)" }, 400);
      const batchRes = await runBatch(postData.ips, settings, auth.allowedCountries);
      const okCount = batchRes.results.filter((r) => r.success).length;
      recordUsage(env, request, { status: "batch", type: "batch", country: "batch", tokenId: auth.tokenId, count: batchRes.count, okCount });
      return json(batchRes);
    }

    const input = postData?.target || extractQueryTarget(url, effectivePath) || request.headers.get("CF-Connecting-IP") || "";
    const res = await lookupSingle(input, settings, auth.allowedCountries, auth.allowedFields);
    recordUsage(env, request, {
      status: res.status === 200 ? "ok" : (res.status === 403 ? "blocked" : "error"),
      type: res.body.type || "other",
      country: res.body.country_code || "--",
      tokenId: auth.tokenId,
      count: 1,
      okCount: res.status === 200 ? 1 : 0,
    });
    const cc = settings.cacheTtl > 0 ? `public, max-age=${settings.cacheTtl}` : "no-store";
    return json(res.body, res.status, res.status === 200 ? { "Cache-Control": cc } : {});
  },
};