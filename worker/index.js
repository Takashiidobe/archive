const SNIPPET_START = "\u0001";
const SNIPPET_END = "\u0002";

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

function escapeHtml(str) {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatSnippet(rawSnippet) {
  if (!rawSnippet) return "";
  return escapeHtml(rawSnippet)
    .replaceAll(SNIPPET_START, "<mark>")
    .replaceAll(SNIPPET_END, "</mark>");
}

/**
 * Convert a free-text query into a safe FTS5 MATCH expression.
 * Preserves quoted phrases and trailing '*' prefix wildcards while quoting
 * individual tokens so punctuation like '-', '+', ':', '#' cannot trigger FTS5 syntax errors.
 */
function buildFtsQuery(raw) {
  const tokens = [];
  const pattern = /"([^"]+)"|(\S+)/g;
  for (const match of raw.matchAll(pattern)) {
    if (match[1]) {
      const phrase = match[1].trim().replace(/"/g, '""');
      if (phrase) tokens.push(`"${phrase}"`);
      continue;
    }
    const word = match[2];
    const hasPrefix = word.endsWith("*") && word.length > 1;
    const core = (hasPrefix ? word.slice(0, -1) : word).replace(/[^\p{L}\p{N}_]+/gu, " ").trim();
    if (!core) continue;
    for (const part of core.split(/\s+/)) {
      const quoted = `"${part.replace(/"/g, '""')}"`;
      tokens.push(hasPrefix ? `${quoted}*` : quoted);
    }
  }
  return tokens.join(" ");
}

function normalizeQuery(q) {
  return q.trim().replace(/\s+/g, " ");
}

function jsonResponse(payload, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...CORS_HEADERS,
      ...extraHeaders,
    },
  });
}

async function handleSearch(request, env, ctx) {
  const startMs = Date.now();
  const url = new URL(request.url);
  const rawQuery = url.searchParams.get("q") || "";
  const normalizedQuery = normalizeQuery(rawQuery);
  const topic = (url.searchParams.get("topic") || "").trim();
  const version = (url.searchParams.get("v") || "").trim();
  const limitParam = Number.parseInt(url.searchParams.get("limit") || "20", 10);
  const limit = Number.isFinite(limitParam) ? Math.min(Math.max(limitParam, 1), 50) : 20;

  if (!normalizedQuery) {
    return jsonResponse({
      query: "",
      total: 0,
      results: [],
      tookMs: Date.now() - startMs,
    });
  }

  const host = (request.headers.get("host") || url.hostname).split(":")[0];
  const isLocal = host === "localhost" || host === "127.0.0.1";

  // Canonicalize cache key so equivalent queries share one cached entry.
  const cacheUrl = new URL(url.origin + "/api/search");
  cacheUrl.searchParams.set("q", normalizedQuery.toLowerCase());
  if (topic) cacheUrl.searchParams.set("topic", topic);
  if (limit !== 20) cacheUrl.searchParams.set("limit", String(limit));
  if (version) cacheUrl.searchParams.set("v", version);
  const cacheKey = new Request(cacheUrl.toString(), { method: "GET" });

  let cache = null;
  if (!isLocal) {
    try {
      cache = caches.default;
      const cached = await cache.match(cacheKey);
      if (cached) {
        const hit = new Response(cached.body, cached);
        hit.headers.set("X-Search-Cache", "HIT");
        return hit;
      }
    } catch {
      cache = null;
    }
  }

  const ftsQuery = buildFtsQuery(normalizedQuery);
  if (!ftsQuery) {
    return jsonResponse({
      query: normalizedQuery,
      total: 0,
      results: [],
      tookMs: Date.now() - startMs,
    });
  }

  const fetchLimit = Math.min(limit * 3, 100);
  const sql = `
    SELECT
      m.slug,
      m.msg_num,
      m.title,
      m.topic,
      m.author,
      m.origin,
      m.msg_author,
      m.msg_date,
      snippet(messages_fts, 5, ?, ?, ' … ', 28) AS raw_snippet,
      bm25(messages_fts, 10.0, 4.0, 3.0, 2.0, 3.0, 1.0) AS rank
    FROM messages_fts
    JOIN messages m ON messages_fts.rowid = m.id
    WHERE messages_fts MATCH ?
      ${topic ? "AND m.topic = ?" : ""}
    ORDER BY rank
    LIMIT ?
  `;

  const bindings = [SNIPPET_START, SNIPPET_END, ftsQuery];
  if (topic) bindings.push(topic);
  bindings.push(fetchLimit);

  const { results: rows } = await env.DB.prepare(sql).bind(...bindings).all();

  // Group matching messages by thread slug so one long thread does not crowd out others.
  const grouped = new Map();
  for (const row of rows || []) {
    const existing = grouped.get(row.slug);
    if (!existing) {
      if (grouped.size >= limit) continue;
      grouped.set(row.slug, {
        slug: row.slug,
        url: `posts/${row.slug}.html#msg-${row.msg_num}`,
        msgNum: row.msg_num,
        title: row.title,
        topic: row.topic,
        author: row.author,
        origin: row.origin,
        msgAuthor: row.msg_author,
        msgDate: row.msg_date,
        snippet: formatSnippet(row.raw_snippet),
        extraMatches: [],
      });
    } else if (existing.extraMatches.length < 3 && row.msg_num !== existing.msgNum) {
      existing.extraMatches.push({
        msgNum: row.msg_num,
        url: `posts/${row.slug}.html#msg-${row.msg_num}`,
        msgAuthor: row.msg_author,
      });
    }
  }

  const results = Array.from(grouped.values());
  const shouldCache = !isLocal && results.length > 0;
  const response = jsonResponse(
    {
      query: normalizedQuery,
      total: results.length,
      results,
      tookMs: Date.now() - startMs,
    },
    200,
    shouldCache
      ? {
          "Cache-Control": "public, max-age=3600, s-maxage=86400",
          "X-Search-Cache": "MISS",
        }
      : {
          "Cache-Control": "no-store",
          "X-Search-Cache": "BYPASS",
        },
  );

  if (cache && shouldCache) {
    ctx.waitUntil(cache.put(cacheKey, response.clone()));
  }
  return response;
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    const url = new URL(request.url);
    if (url.pathname === "/api/search" && request.method === "GET") {
      try {
        return await handleSearch(request, env, ctx);
      } catch (err) {
        return jsonResponse(
          { error: "Search failed", detail: err instanceof Error ? err.message : String(err) },
          500,
        );
      }
    }

    if (env.ASSETS) {
      return env.ASSETS.fetch(request);
    }
    return new Response("Not found", { status: 404 });
  },
};
