/**
 * Levaintron provenance collector — Cloudflare Worker (module syntax).
 *
 * LOWER-SURFACE design: this disposable, auto-scaling endpoint takes the public
 * traffic. Your Beelink never listens on the internet; it PULLS hits from here
 * over your own network and emails you (see provenance/pull_and_alert.py).
 *
 * Routes:
 *   POST /          store one beacon hit (what the beacon posts to)
 *   GET  /pull       owner-only: return hits newer than ?since=<iso>, bearer-auth
 *   GET  /           health check
 *
 * Bindings / secrets (see wrangler.toml and `wrangler secret put`):
 *   KV namespace  HITS        -- stores each hit as one key
 *   secret        PULL_TOKEN  -- required bearer token for GET /pull
 *   var           BEACON_TOKEN (optional) -- noise filter for POST; the beacon
 *                 config is public, so this only deters drive-by scanners
 *
 * Edge hardening: body size cap, optional token, and Cloudflare's own
 * rate-limiting / WAF (configure a rate-limit rule in the dashboard). Hits
 * expire after RETENTION_DAYS so storage can't grow without bound.
 */
const MAX_BODY = 8 * 1024;
const MAX_FIELD = 256;
const RETENTION_DAYS = 90;

function truncate(v, depth = 0) {
  if (typeof v === "string") return v.slice(0, MAX_FIELD);
  if (Array.isArray(v)) return v.slice(0, 40).map((x) => truncate(x, depth + 1));
  if (v && typeof v === "object" && depth < 4) {
    const out = {};
    for (const [k, val] of Object.entries(v).slice(0, 40)) out[String(k).slice(0, 64)] = truncate(val, depth + 1);
    return out;
  }
  return v;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "GET" && url.pathname === "/") {
      return new Response("levaintron collector: ok\n", { status: 200 });
    }

    // Owner-only pull of stored hits.
    if (request.method === "GET" && url.pathname === "/pull") {
      const auth = request.headers.get("Authorization") || "";
      const token = auth.replace(/^Bearer\s+/i, "");
      if (!env.PULL_TOKEN || token !== env.PULL_TOKEN) {
        return new Response("forbidden\n", { status: 403 });
      }
      const since = url.searchParams.get("since") || "";
      const list = await env.HITS.list({ prefix: "hit:", limit: 1000 });
      const out = [];
      for (const k of list.keys) {
        // key format: hit:<iso>:<rand> — compare the iso portion
        const iso = k.name.slice(4, k.name.lastIndexOf(":"));
        if (iso > since) {
          const val = await env.HITS.get(k.name);
          if (val) out.push(JSON.parse(val));
        }
      }
      out.sort((a, b) => (a.received_utc < b.received_utc ? -1 : 1));
      return new Response(JSON.stringify({ hits: out }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }

    // Beacon posts a hit here.
    if (request.method === "POST" && url.pathname === "/") {
      if (env.BEACON_TOKEN && request.headers.get("X-Beacon-Token") !== env.BEACON_TOKEN) {
        return new Response(null, { status: 403 });
      }
      const len = Number(request.headers.get("Content-Length") || "0");
      if (len <= 0 || len > MAX_BODY) return new Response(null, { status: 413 });
      let payload;
      try {
        payload = truncate(await request.json());
        if (typeof payload !== "object" || Array.isArray(payload)) throw new Error();
      } catch {
        return new Response(null, { status: 400 });
      }
      const now = new Date().toISOString();
      const record = {
        received_utc: now,
        remote_addr: request.headers.get("CF-Connecting-IP") || "",
        geo: [request.cf?.city, request.cf?.country, request.cf?.asOrganization]
          .filter(Boolean).join(", "),
        payload,
      };
      const key = `hit:${now}:${crypto.randomUUID().slice(0, 8)}`;
      await env.HITS.put(key, JSON.stringify(record), {
        expirationTtl: RETENTION_DAYS * 86400,
      });
      return new Response(null, { status: 204 });
    }

    return new Response("not found\n", { status: 404 });
  },
};
