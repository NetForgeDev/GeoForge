/**
 * GeoForge JavaScript SDK (Node.js 18+, Deno, Bun, Browser, Cloudflare Workers)
 * Zero external dependencies.
 */
export class GeoForge {
  constructor(baseUrl, { token = "", timeoutMs = 8000 } = {}) {
    this.baseUrl = String(baseUrl || "").replace(/\/+$/, "");
    this.token = String(token || "").trim();
    this.timeoutMs = timeoutMs;
  }

  async _request(path, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    const headers = { ...(options.headers || {}) };
    const prefix = this.token ? `/${encodeURIComponent(this.token)}` : "";

    try {
      const res = await fetch(`${this.baseUrl}${prefix}${path}`, {
        ...options,
        headers,
        signal: controller.signal,
      });
      const data = await res.json().catch(() => ({ success: false, message: `HTTP ${res.status}` }));
      return { ...data, httpStatus: res.status };
    } catch (err) {
      return { success: false, message: err.name === "AbortError" ? "Request timeout" : err.message };
    } finally {
      clearTimeout(timer);
    }
  }

  /** Lookup a single IPv4, IPv6, domain, or URL (empty = caller IP). */
  async lookup(ip = "") {
    const qs = ip ? `?ip=${encodeURIComponent(String(ip).trim())}` : "";
    return this._request(`/${qs}`);
  }

  /** Batch lookup up to 500 IPs / ~48 unique domains. */
  async lookupBatch(ips = []) {
    return this._request("/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ips }),
    });
  }

  /** Returns true if IP belongs to allowed country/countries (e.g. "IR" or ["IR", "TR"]), else false. */
  async isCountry(ip, countries) {
    const set = new Set((Array.isArray(countries) ? countries : [countries]).map((c) => String(c).trim().toUpperCase()));
    const res = await this.lookup(ip);
    return Boolean(res.success && res.country_code && set.has(res.country_code.toUpperCase()));
  }

  /** Returns full location object if IP matches allowed country/countries, otherwise false. */
  async allowOnly(ip, countries) {
    const set = new Set((Array.isArray(countries) ? countries : [countries]).map((c) => String(c).trim().toUpperCase()));
    const res = await this.lookup(ip);
    return res.success && res.country_code && set.has(res.country_code.toUpperCase()) ? res : false;
  }

  /** Returns true if IP belongs to any blocked country (e.g. ["CN", "RU"]), else false. */
  async isBlocked(ip, blockedCountries) {
    return this.isCountry(ip, blockedCountries);
  }
}

/* Example Usage:
import { GeoForge } from "./geoforge.js";

const geo = new GeoForge("https://geoforge.your-subdomain.workers.dev", { token: "tk_..." });
const info = await geo.lookup("8.8.8.8");
if (await geo.isCountry("5.200.1.1", ["IR", "TR"])) {
  console.log("Allowed country!");
}
*/