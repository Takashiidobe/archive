const form = document.getElementById("search-form");
const input = document.getElementById("search-input");
const clearBtn = document.getElementById("search-clear");
const statusEl = document.getElementById("search-status");
const resultsEl = document.getElementById("search-results");

const indexVersion = form?.dataset.indexVersion || "";
let activeController = null;
let debounceTimer = null;

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function withQueryParam(url, query) {
  const [path, hash] = url.split("#");
  const params = new URLSearchParams({ q: query });
  return `${path}?${params.toString()}${hash ? `#${hash}` : ""}`;
}

function renderResults(data) {
  if (!data.query) {
    statusEl.textContent = "";
    resultsEl.innerHTML = "";
    return;
  }

  const count = data.total;
  const noun = count === 1 ? "result" : "results";
  const suggestions = (data.corrections || []).flatMap((c) => c.suggestions);
  const alsoMatching = suggestions.length > 0 ? `, also matching ${suggestions.join(", ")}` : "";
  statusEl.textContent = `${count} ${noun} for "${data.query}"${alsoMatching} (${data.tookMs} ms)`;

  if (count === 0) {
    resultsEl.innerHTML = "";
    return;
  }

  const list = document.createElement("ul");
  for (const item of data.results) {
    const li = document.createElement("li");

    const link = document.createElement("a");
    link.href = withQueryParam(item.url, data.query);
    link.textContent = item.title;
    li.appendChild(link);

    const metaParts = [item.msgAuthor || item.author, item.origin, item.topic].filter(Boolean);
    if (metaParts.length > 0) {
      const meta = document.createElement("small");
      meta.textContent = ` (${metaParts.join(" · ")})`;
      li.appendChild(meta);
    }

    if (item.snippet) {
      const p = document.createElement("p");
      p.innerHTML = item.snippet;
      li.appendChild(p);
    }

    if (item.extraMatches && item.extraMatches.length > 0) {
      const extra = document.createElement("small");
      extra.append("Also in thread: ");
      item.extraMatches.forEach((m, idx) => {
        if (idx > 0) extra.append(", ");
        const a = document.createElement("a");
        a.href = withQueryParam(m.url, data.query);
        a.textContent = m.msgAuthor ? `#${m.msgNum} (${m.msgAuthor})` : `#${m.msgNum}`;
        extra.appendChild(a);
      });
      li.appendChild(extra);
    }

    list.appendChild(li);
  }
  resultsEl.replaceChildren(list);
}

async function runSearch(query) {
  const trimmed = query.trim();
  if (!trimmed) {
    if (activeController) activeController.abort();
    renderResults({ query: "", total: 0, results: [], tookMs: 0 });
    return;
  }

  if (activeController) activeController.abort();
  activeController = new AbortController();

  const params = new URLSearchParams({ q: trimmed });
  if (indexVersion) params.set("v", indexVersion);

  try {
    const res = await fetch(`/api/search?${params.toString()}`, {
      signal: activeController.signal,
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderResults(data);
  } catch (err) {
    if (err.name === "AbortError") return;
    statusEl.textContent = "Search backend unavailable.";
    resultsEl.innerHTML = "";
  }
}

form?.addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(debounceTimer);
  runSearch(input.value);
});

input?.addEventListener("input", () => {
  form?.classList.toggle("has-query", input.value.length > 0);
  clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => runSearch(input.value), 180);
});

clearBtn?.addEventListener("click", () => {
  input.value = "";
  form?.classList.remove("has-query");
  clearTimeout(debounceTimer);
  runSearch("");
  input.focus();
});
