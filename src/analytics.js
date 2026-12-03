export function recordUsage(env, request, { status, type, country, tokenId, count = 1, okCount = 1 }) {
  try {
    if (!env.GEOIP_AE) return;
    env.GEOIP_AE.writeDataPoint({
      blobs: [
        String(status || "ok"),
        String(type || "other"),
        String(country || "--"),
        String(tokenId || "public"),
        String(request.cf?.colo || "unknown"),
        String(request.cf?.country || "--"),
      ],
      doubles: [Number(count) || 1, Number(okCount) || 0],
      indexes: [String(tokenId || "public")],
    });
  } catch {
    // Non-blocking telemetry must never fail API requests
  }
}

async function runAeSql(accountId, apiToken, sql) {
  const endpoint = `https://api.cloudflare.com/client/v4/accounts/${encodeURIComponent(accountId)}/analytics_engine/sql`;
  const resp = await fetch(endpoint, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiToken}`,
      "Content-Type": "text/plain",
    },
    body: `${sql.trim()} FORMAT JSON`,
  });

  if (!resp.ok) {
    const errText = await resp.text();
    const err = new Error(errText || `HTTP ${resp.status}`);
    err.status = resp.status;
    throw err;
  }
  const parsed = await resp.json();
  return Array.isArray(parsed.data) ? parsed.data : [];
}

export async function queryAnalytics(accountId, apiToken, daysInput = 7) {
  if (!accountId || !apiToken) return { configured: false };
  const days = [1, 7, 30].includes(Number(daysInput)) ? Number(daysInput) : 7;
  const bucket = days === 1 ? "toStartOfInterval(timestamp, INTERVAL '1' HOUR)" : "toStartOfInterval(timestamp, INTERVAL '1' DAY)";
  const win = `timestamp > NOW() - INTERVAL '${days}' DAY`;

  try {
    const [sumRows, tlRows, countryRows, tokenRows, coloRows] = await Promise.all([
      runAeSql(
        accountId,
        apiToken,
        `SELECT sum(_sample_interval * double1) AS total, sum(_sample_interval * double2) AS ok, sum(if(blob1 = 'blocked', _sample_interval * double1, 0)) AS blocked, sum(if(blob2 = 'IPv4', _sample_interval * double1, 0)) AS ipv4, sum(if(blob2 = 'IPv6', _sample_interval * double1, 0)) AS ipv6 FROM geoforge_events WHERE ${win}`
      ),
      runAeSql(
        accountId,
        apiToken,
        `SELECT ${bucket} AS ts, sum(_sample_interval * double1) AS total, sum(_sample_interval * double2) AS ok FROM geoforge_events WHERE ${win} GROUP BY ts ORDER BY ts ASC`
      ),
      runAeSql(
        accountId,
        apiToken,
        `SELECT blob3 AS country, sum(_sample_interval * double1) AS hits FROM geoforge_events WHERE ${win} AND blob3 != '--' AND blob3 != 'batch' GROUP BY country ORDER BY hits DESC LIMIT 8`
      ),
      runAeSql(
        accountId,
        apiToken,
        `SELECT blob4 AS token_id, sum(_sample_interval * double1) AS hits FROM geoforge_events WHERE ${win} GROUP BY token_id ORDER BY hits DESC LIMIT 8`
      ),
      runAeSql(
        accountId,
        apiToken,
        `SELECT blob5 AS colo, sum(_sample_interval) AS hits FROM geoforge_events WHERE ${win} GROUP BY colo ORDER BY hits DESC LIMIT 6`
      ),
    ]);

    const s = sumRows[0] || {};
    return {
      configured: true,
      empty: false,
      days,
      summary: {
        total: Math.round(Number(s.total || 0)),
        ok: Math.round(Number(s.ok || 0)),
        blocked: Math.round(Number(s.blocked || 0)),
        ipv4: Math.round(Number(s.ipv4 || 0)),
        ipv6: Math.round(Number(s.ipv6 || 0)),
      },
      timeline: tlRows.map((r) => ({ ts: r.ts, total: Math.round(Number(r.total || 0)), ok: Math.round(Number(r.ok || 0)) })),
      topCountries: countryRows.map((r) => ({ country: r.country, hits: Math.round(Number(r.hits || 0)) })),
      topTokens: tokenRows.map((r) => ({ tokenId: r.token_id, hits: Math.round(Number(r.hits || 0)) })),
      topColos: coloRows.map((r) => ({ colo: r.colo, hits: Math.round(Number(r.hits || 0)) })),
    };
  } catch (err) {
    const msg = String(err.message || "");
    if (/unknown table|does not exist|not found/i.test(msg)) {
      return { configured: true, empty: true, days };
    }
    if (err.status === 401 || err.status === 403) {
      return { configured: true, error: "Invalid Cloudflare Account ID or Analytics Read Token (requires Account Analytics: Read)." };
    }
    return { configured: true, error: `Analytics query error: ${msg.slice(0, 160)}` };
  }
}