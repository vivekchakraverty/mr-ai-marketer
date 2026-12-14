/**
 * Tranco top-1M mirror.
 *
 * Copies https://tranco-list.eu/top-1m.csv.zip into R2 once a day and serves it back, so
 * the desktop app's outbound-link picker keeps working when tranco-list.eu is down or
 * rate-limits. The zip is stored byte-for-byte (no parsing here): that keeps every run
 * to a few milliseconds of CPU, which fits the Workers free plan. Parsing and indexing
 * happen in the app, which downloads the zip about once a week.
 *
 * Routes
 *   GET  /v1/meta                         {listId, fetchedAt, checkedAt, bytes, ...}
 *   GET  /v1/top-1m.csv.zip               latest list (rank,domain CSV inside a zip)
 *   GET  /v1/lists/<ID>/top-1m.csv.zip    an archived list by its Tranco ID
 *   POST /v1/refresh                      refresh now if the copy is stale (20h+)
 */

const TRANCO = "https://tranco-list.eu";
const UA = "tranco-mirror/1.0 (Cloudflare Worker; daily mirror of the Tranco list)";
const STALE_MS = 20 * 60 * 60 * 1000;
const KEEP_ARCHIVES = 8;
const LATEST_KEY = "latest/top-1m.csv.zip";
const META_KEY = "meta.json";
const ID_RE = /^[A-Z0-9]{3,12}$/;

function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data, null, 2), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...extra },
  });
}

async function readMeta(env) {
  const obj = await env.BUCKET.get(META_KEY);
  return obj ? obj.json() : null;
}

async function fetchListId() {
  try {
    const r = await fetch(`${TRANCO}/top-1m-id`, { headers: { "user-agent": UA } });
    if (!r.ok) return null;
    const id = (await r.text()).trim();
    return ID_RE.test(id) ? id : null;
  } catch {
    return null;
  }
}

async function pruneArchives(env) {
  const listed = await env.BUCKET.list({ prefix: "lists/" });
  const objs = listed.objects.sort((a, b) => b.uploaded - a.uploaded);
  for (const o of objs.slice(KEEP_ARCHIVES)) await env.BUCKET.delete(o.key);
}

export async function refresh(env, { force = false } = {}) {
  const meta = await readMeta(env);
  const now = new Date();
  if (!force && meta && now - Date.parse(meta.checkedAt) < STALE_MS) {
    return { status: "fresh", meta };
  }

  const listId = await fetchListId();
  if (listId && meta && meta.listId === listId) {
    const next = { ...meta, checkedAt: now.toISOString() };
    await env.BUCKET.put(META_KEY, JSON.stringify(next), { httpMetadata: { contentType: "application/json" } });
    return { status: "unchanged", meta: next };
  }

  const r = await fetch(`${TRANCO}/top-1m.csv.zip`, { headers: { "user-agent": UA } });
  if (!r.ok) throw new Error(`tranco-list.eu answered HTTP ${r.status}`);
  const buf = await r.arrayBuffer();
  const head = new Uint8Array(buf, 0, 4);
  // A real list is several MB and starts with the zip local-file signature; anything else
  // (an HTML error page, a truncated body) must never replace the last good copy.
  if (buf.byteLength < 1_000_000 || head[0] !== 0x50 || head[1] !== 0x4b || head[2] !== 0x03 || head[3] !== 0x04) {
    throw new Error(`unexpected download (${buf.byteLength} bytes) — kept the previous copy`);
  }

  const id = listId || `unknown-${now.toISOString().slice(0, 10)}`;
  const http = { httpMetadata: { contentType: "application/zip" } };
  await env.BUCKET.put(`lists/${id}/top-1m.csv.zip`, buf, http);
  await env.BUCKET.put(LATEST_KEY, buf, http);
  const next = {
    listId: id,
    fetchedAt: now.toISOString(),
    checkedAt: now.toISOString(),
    bytes: buf.byteLength,
    source: `${TRANCO}/top-1m.csv.zip`,
    citation: `Tranco list ${id} — https://tranco-list.eu/list/${id}`,
  };
  await env.BUCKET.put(META_KEY, JSON.stringify(next), { httpMetadata: { contentType: "application/json" } });
  await pruneArchives(env);
  return { status: "updated", meta: next };
}

async function serveObject(env, key, request) {
  const obj = await env.BUCKET.get(key, { onlyIf: request.headers });
  if (!obj) return json({ error: "not found" }, 404);
  const headers = new Headers();
  obj.writeHttpMetadata(headers);
  headers.set("etag", obj.httpEtag);
  headers.set("cache-control", "public, max-age=3600");
  if (!("body" in obj) || !obj.body) return new Response(null, { status: 304, headers });
  headers.set("content-length", String(obj.size));
  return new Response(request.method === "HEAD" ? null : obj.body, { headers });
}

export default {
  async fetch(request, env, ctx) {
    const { pathname } = new URL(request.url);
    const method = request.method;

    if ((method === "GET" || method === "HEAD") && pathname === "/v1/top-1m.csv.zip") {
      return serveObject(env, LATEST_KEY, request);
    }
    const archived = pathname.match(/^\/v1\/lists\/([A-Za-z0-9-]{3,40})\/top-1m\.csv\.zip$/);
    if ((method === "GET" || method === "HEAD") && archived) {
      return serveObject(env, `lists/${archived[1]}/top-1m.csv.zip`, request);
    }
    if (method === "GET" && pathname === "/v1/meta") {
      const meta = await readMeta(env);
      return meta ? json(meta) : json({ error: "no list stored yet" }, 404);
    }
    if (method === "POST" && pathname === "/v1/refresh") {
      // Never forced from outside: anyone may ask, but a fresh copy is left alone, so the
      // endpoint can't be used to hammer tranco-list.eu.
      ctx.waitUntil(refresh(env).catch((e) => console.error("refresh failed:", e.message)));
      return json({ status: "accepted" }, 202);
    }
    if (method === "GET" && pathname === "/") {
      return json({
        service: "tranco-mirror",
        routes: ["GET /v1/meta", "GET /v1/top-1m.csv.zip", "GET /v1/lists/<ID>/top-1m.csv.zip", "POST /v1/refresh"],
        attribution: "Tranco: Le Pochat et al., NDSS 2019 — https://tranco-list.eu",
      });
    }
    return json({ error: "not found" }, 404);
  },

  async scheduled(_event, env, ctx) {
    ctx.waitUntil(
      refresh(env).then(
        (r) => console.log("tranco refresh:", r.status, r.meta?.listId),
        (e) => console.error("tranco refresh failed:", e.message),
      ),
    );
  },
};
