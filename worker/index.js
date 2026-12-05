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

const MIN_AUTO_PREFIX_LEN = 3;
const MIN_FUZZY_LEN = 4;
const MAX_SUGGESTIONS = 3;
const MAX_FUZZY_CANDIDATES = 200;

/**
 * Split a free-text query into quoted phrases and word tokens. Punctuation inside
 * words becomes a token boundary so '-', '+', ':', '#' cannot trigger FTS5 syntax errors.
 * The final word is treated as a prefix so search-as-you-type matches partial words.
 */
function parseQuery(raw) {
  const tokens = [];
  const pattern = /"([^"]+)"|(\S+)/g;
  for (const match of raw.matchAll(pattern)) {
    if (match[1]) {
      const phrase = match[1].trim();
      if (phrase) tokens.push({ phrase });
      continue;
    }
    const word = match[2];
    const explicitPrefix = word.endsWith("*") && word.length > 1;
    const core = (explicitPrefix ? word.slice(0, -1) : word).replace(/[^\p{L}\p{N}_]+/gu, " ").trim();
    if (!core) continue;
    for (const part of core.split(/\s+/)) {
      tokens.push({ word: part, prefix: explicitPrefix });
    }
  }
  const last = tokens.at(-1);
  if (last?.word && [...last.word].length >= MIN_AUTO_PREFIX_LEN) last.prefix = true;
  return tokens;
}

function quoteFts(text) {
  return `"${text.replace(/"/g, '""')}"`;
}

function renderFtsQuery(tokens) {
  return tokens
    .map((token) => {
      if (token.phrase) return quoteFts(token.phrase);
      const star = token.prefix ? "*" : "";
      const alternatives = [token.word, ...(token.suggestions || [])].map((w) => quoteFts(w) + star);
      return alternatives.length === 1 ? alternatives[0] : `(${alternatives.join(" OR ")})`;
    })
    .join(" AND ");
}

function normalizeTerm(word) {
  return word.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();
}

function maxEditDistance(length) {
  return length >= 8 ? 2 : 1;
}

/** Optimal string alignment distance (Levenshtein plus adjacent transpositions). */
function editDistance(a, b, limit) {
  if (Math.abs(a.length - b.length) > limit) return limit + 1;
  let prevPrev = null;
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    let rowMin = i;
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let d = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        d = Math.min(d, prevPrev[j - 2] + 1);
      }
      row.push(d);
      rowMin = Math.min(rowMin, d);
    }
    if (rowMin > limit) return limit + 1;
    prevPrev = prev;
    prev = row;
  }
  return prev[b.length];
}

function prefixDistance(prefix, term, limit) {
  let best = limit + 1;
  for (let len = prefix.length - limit; len <= prefix.length + limit; len++) {
    if (len < 1 || len > term.length) continue;
    best = Math.min(best, editDistance(prefix, term.slice(0, len), limit));
  }
  return best;
}

function trigrams(word) {
  const chars = [...word];
  const grams = new Set();
  for (let i = 0; i + 3 <= chars.length; i++) grams.add(chars.slice(i, i + 3).join(""));
  return [...grams];
}

/**
 * For each word that is not in the vocabulary (or, for a prefix, starts no word in it),
 * attach up to MAX_SUGGESTIONS close vocabulary words found via the trigram index.
 */
async function addSpellingSuggestions(db, tokens) {
  const candidates = tokens.filter(
    (t) => t.word && [...t.word].length >= MIN_FUZZY_LEN && /^[\p{L}\p{N}]+$/u.test(t.word) && /\p{L}/u.test(t.word),
  );
  if (candidates.length === 0) return [];

  const known = await db.batch(
    candidates.map((t) => {
      const term = normalizeTerm(t.word);
      return t.prefix
        ? db.prepare("SELECT EXISTS(SELECT 1 FROM terms WHERE term >= ?1 AND term < ?1 || char(1114111)) AS hit").bind(term)
        : db.prepare("SELECT EXISTS(SELECT 1 FROM terms WHERE term = ?) AS hit").bind(term);
    }),
  );
  const misses = candidates.filter((_, i) => !known[i].results[0].hit);
  if (misses.length === 0) return [];

  const lookups = await db.batch(
    misses.map((t) => {
      const term = normalizeTerm(t.word);
      const len = [...term].length;
      const limit = maxEditDistance(len);
      const match = trigrams(term).map(quoteFts).join(" OR ");
      return db
        .prepare(`
          SELECT t.term, t.doc_count
          FROM terms_fts
          JOIN terms t ON t.id = terms_fts.rowid
          WHERE terms_fts MATCH ?
            AND length(t.term) BETWEEN ? AND ?
          ORDER BY bm25(terms_fts)
          LIMIT ?
        `)
        .bind(match, len - limit, t.prefix ? 1000 : len + limit, MAX_FUZZY_CANDIDATES);
    }),
  );

  const corrections = [];
  misses.forEach((token, i) => {
    const term = normalizeTerm(token.word);
    const limit = maxEditDistance([...term].length);
    const scored = lookups[i].results
      .map((row) => {
        const wholeWord = editDistance(term, row.term, limit);
        return {
          term: row.term,
          docCount: row.doc_count,
          wholeWord: wholeWord <= limit,
          distance: token.prefix ? Math.min(wholeWord, prefixDistance(term, row.term, limit)) : wholeWord,
        };
      })
      .filter((c) => c.distance <= limit);
    if (scored.length === 0) return;
    const pool = scored.some((c) => c.wholeWord) ? scored.filter((c) => c.wholeWord) : scored;
    const best = Math.min(...pool.map((c) => c.distance));
    token.suggestions = pool
      .filter((c) => c.distance === best)
      .sort((a, b) => b.docCount - a.docCount)
      .slice(0, MAX_SUGGESTIONS)
      .map((c) => c.term);
    corrections.push({ term: token.word, suggestions: token.suggestions });
  });
  return corrections;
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

  const tokens = parseQuery(normalizedQuery);
  if (tokens.length === 0) {
    return jsonResponse({
      query: normalizedQuery,
      total: 0,
      results: [],
      tookMs: Date.now() - startMs,
    });
  }

  const corrections = await addSpellingSuggestions(env.DB, tokens);
  const ftsQuery = renderFtsQuery(tokens);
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
      corrections,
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
