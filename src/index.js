import adminHtml from "./admin.html";
import {
  getSettings,
  getTokens,
  hashPassword,
  randomHex,
  saveSettings,
  saveTokens,
  signSession,
  verifyAdminPassword,
  verifySession,
} from "./auth.js";
import {
  getDbStats,
  getDownloadableFile,
  ipv4ToUint32,
  ipv6ToPair,
  lookupV4,
  lookupV6,
  resolveDomain,
} from "./geoip.js";

function normalizeAdminPath(raw) {
  let p = String(raw || "").trim();
  if (!p) return "/admin";
  if (!p.startsWith("/")) p = `/${p}`;
  p = p.replace(/\/+$/, "").replace(/\/{2,}/g, "/");
  if (!p || p === "/" || p === "/api" || p.startsWith("/api/") || !/^\/[a-zA-Z0-9/_-]+$/.test(p)) {
    return null;
  }
  return p;
}

function json(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body, null, 2), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Headers": "Authorization, X-API-Key, Content-Type",
      ...extraHeaders,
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

async function handleAdminApi(request, env, url, isHttps, adminBase) {
  const path = url.pathname.slice(adminBase.length);
  const settings = await getSettings(env, true);

  if (path === "/api/login" && request.method === "POST") {
    const body = await request.json().catch(() => ({}));
    if (!(await verifyAdminPassword(String(body.password || ""), env, settings))) {
      return json({ error: "Invalid admin password" }, 401);
    }
    const token = await signSession(env, settings);
    const flags = `HttpOnly; Path=/; SameSite=Strict; Max-Age=86400${isHttps ? "; Secure" : ""}`;
    return json({ ok: true }, 200, { "Set-Cookie": `geoip_session=${token}; ${flags}` });
  }

  if (path === "/api/logout" && request.method === "POST") {
    return json({ ok: true }, 200, { "Set-Cookie": "geoip_session=; HttpOnly; Path=/; Max-Age=0" });
  }

  if (!(await verifySession(request, env, settings))) {
    return json({ error: "Unauthorized" }, 401);
  }

  if (path === "/api/state" && request.method === "GET") {
    const tokens = await getTokens(env, true);
    return json({
      settings: {
        requireAuth: settings.requireAuth,
        allowIpv6: settings.allowIpv6,
        allowDomainLookup: settings.allowDomainLookup,
        hasCustomPassword: Boolean(settings.adminPasswordHash),
        adminPath: adminBase,
      },
      tokens: Object.values(tokens),
      stats: getDbStats(),
    });
  }

  if (path === "/api/tokens" && request.method === "POST") {
    const body = await request.json().catch(() => ({}));
    const tokens = await getTokens(env, true);

    if (body.action === "toggle" && body.id && tokens[body.id]) {
      tokens[body.id].active = !tokens[body.id].active;
      await saveTokens(env, tokens);
      return json({ ok: true, token: tokens[body.id] });
    }

    const name = String(body.name || "").trim().slice(0, 60);
    if (!name) return json({ error: "Application name is required" }, 400);

    const scope = ["all", "global", "iran"].includes(body.scope) ? body.scope : "all";
    const id = `tk_${randomHex(18)}`;
    tokens[id] = {
      id,
      name,
      scope,
      note: String(body.note || "").trim().slice(0, 120),
      active: true,
      createdAt: new Date().toISOString(),
    };
    await saveTokens(env, tokens);
    return json({ ok: true, token: tokens[id] });
  }

  if (path === "/api/tokens" && request.method === "DELETE") {
    const id = url.searchParams.get("id");
    const tokens = await getTokens(env, true);
    if (!id || !tokens[id]) return json({ error: "Token not found" }, 404);
    delete tokens[id];
    await saveTokens(env, tokens);
    return json({ ok: true });
  }

  if (path === "/api/settings" && request.method === "POST") {
    const body = await request.json().catch(() => ({}));
    const nextAdminPath = body.adminPath !== undefined ? normalizeAdminPath(body.adminPath) : adminBase;
    if (!nextAdminPath) return json({ error: "Invalid admin path (e.g. /my-panel)" }, 400);

    const updated = {
      ...settings,
      requireAuth: Boolean(body.requireAuth),
      allowIpv6: Boolean(body.allowIpv6),
      allowDomainLookup: Boolean(body.allowDomainLookup),
      adminPath: nextAdminPath,
    };

    if (body.newPassword) {
      const pw = String(body.newPassword);
      if (pw.length < 6) return json({ error: "New password must be at least 6 characters" }, 400);
      updated.adminPasswordHash = await hashPassword(pw, randomHex(16));
    }

    await saveSettings(env, updated);
    return json({ ok: true, adminPath: updated.adminPath });
  }

  if (path.startsWith("/api/download/")) {
    const fileName = path.replace("/api/download/", "");
    const file = getDownloadableFile(fileName);
    if (!file) return json({ error: "File not found" }, 404);
    return new Response(file.content, {
      headers: { "Content-Type": file.type, "Content-Disposition": `attachment; filename="${fileName}"` },
    });
  }

  return json({ error: "Not found" }, 404);
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") {
      return new Response(null, {
        headers: {
          "Access-Control-Allow-Origin": "*",
          "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
          "Access-Control-Allow-Headers": "Authorization, X-API-Key, Content-Type",
        },
      });
    }

    const url = new URL(request.url);
    const path = url.pathname;

    if (path !== "/" && path !== "/api") {
      const fresh = await getSettings(env, true);
      const adminBase = normalizeAdminPath(fresh.adminPath) || "/admin";
      if (path === adminBase || path === `${adminBase}/`) {
        return new Response(adminHtml, {
          headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
        });
      }
      if (path.startsWith(`${adminBase}/api/`)) {
        return handleAdminApi(request, env, url, url.protocol === "https:", adminBase);
      }
      return json({ error: "Endpoint not found. Use /?ip=8.8.8.8" }, 404);
    }

    const settings = await getSettings(env);
    let effectiveScope = url.searchParams.get("scope") === "iran" ? "iran" : "global";

    if (settings.requireAuth) {
      const tokenObj = (await getTokens(env))[extractApiToken(request, url)];
      if (!tokenObj || !tokenObj.active) {
        return json({ error: "Invalid or missing API token" }, 401);
      }
      if (tokenObj.scope === "global" && effectiveScope === "iran") {
        return json({ error: "This token is restricted to 'global' scope only" }, 403);
      }
      if (tokenObj.scope === "iran") {
        effectiveScope = "iran";
      }
    }

    const input = (url.searchParams.get("ip") || request.headers.get("CF-Connecting-IP") || "").trim();
    let v4Int = ipv4ToUint32(input);
    let v6Pair = v4Int === null ? ipv6ToPair(input) : null;
    let resolvedIp = input;

    if (v4Int === null && v6Pair === null && settings.allowDomainLookup && /^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/.test(input)) {
      const resolved = await resolveDomain(input, settings.allowIpv6);
      if (resolved) {
        resolvedIp = resolved;
        v4Int = ipv4ToUint32(resolved);
        if (v4Int === null) v6Pair = ipv6ToPair(resolved);
      }
    }

    if (v6Pair && v6Pair[0] === 0n && (v6Pair[1] >> 32n) === 0xffffn) {
      v4Int = Number(v6Pair[1] & 0xffffffffn);
      v6Pair = null;
    }

    if (v4Int === null && v6Pair === null) {
      return json({ error: "Invalid or missing IP address" }, 400);
    }
    if (v6Pair && !settings.allowIpv6) {
      return json({ error: "IPv6 lookup is disabled in admin settings" }, 403);
    }

    const loc = v4Int !== null ? lookupV4(v4Int) : lookupV6(v6Pair[0], v6Pair[1]);
    const version = v4Int !== null ? 4 : 6;

    if (effectiveScope === "iran") {
      const isIran = loc?.country_code === "IR";
      return json(
        {
          ip: resolvedIp,
          version,
          scope: "iran",
          is_iran: isIran,
          country_code: isIran ? "IR" : null,
          flag: isIran ? "🇮🇷" : "🌐",
        },
        200,
        { "Cache-Control": "public, max-age=3600" }
      );
    }

    if (!loc) return json({ ip: resolvedIp, version, error: "IP not found." }, 404);
    return json({ ip: resolvedIp, version, scope: "global", ...loc }, 200, { "Cache-Control": "public, max-age=3600" });
  },
};