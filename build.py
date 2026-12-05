import hashlib
import json
import re
import shutil
import unicodedata
import xml.etree.ElementTree as etree
from collections import Counter, defaultdict
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import markdown
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor
import yaml

from format_email import format_email_message


ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
DIST = ROOT / "dist"
SITE_URL = "https://archive.takashiidobe.com"


def write_sitemap(output, slugs):
    urlset = etree.Element(
        "urlset",
        xmlns="http://www.sitemaps.org/schemas/sitemap/0.9",
    )
    for path in ["", *(f"posts/{slug}.html" for slug in slugs)]:
        url = etree.SubElement(urlset, "url")
        etree.SubElement(url, "loc").text = f"{SITE_URL}/{path}"
    etree.ElementTree(urlset).write(
        output / "sitemap.xml",
        encoding="utf-8",
        xml_declaration=True,
    )

def render_search(index_version):
    return f"""<style>
  #search-form {{
    position: relative;
    display: flex;
    align-items: center;
    max-width: 42rem;
    margin: 0.5rem 0;
  }}
  #search-form .search-icon {{
    position: absolute;
    left: 0.85rem;
    width: 1.05rem;
    height: 1.05rem;
    opacity: 0.55;
    pointer-events: none;
  }}
  #search-input {{
    width: 100%;
    padding: 0.65rem 2.4rem 0.65rem 2.5rem;
    font: inherit;
    font-size: 1rem;
    color: inherit;
    background: transparent;
    border: 1px solid color-mix(in srgb, currentColor 22%, transparent);
    border-radius: 8px;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
    appearance: none;
    -webkit-appearance: none;
  }}
  #search-input::-webkit-search-cancel-button {{
    -webkit-appearance: none;
  }}
  #search-input:focus {{
    outline: 2px solid #0969da;
    outline-offset: -1px;
    border-color: transparent;
  }}
  #search-clear {{
    position: absolute;
    right: 0.6rem;
    display: none;
    align-items: center;
    justify-content: center;
    width: 1.6rem;
    height: 1.6rem;
    padding: 0;
    border: 0;
    border-radius: 4px;
    background: transparent;
    color: inherit;
    opacity: 0.6;
    font-size: 1.15rem;
    line-height: 1;
    cursor: pointer;
  }}
  #search-clear:hover {{
    opacity: 1;
    background: color-mix(in srgb, currentColor 10%, transparent);
  }}
  #search-form.has-query #search-clear {{
    display: flex;
  }}
  #search-status {{
    margin: 0.5rem 0;
    font-size: 0.9rem;
    opacity: 0.75;
  }}
  #search-results ul {{
    list-style: none;
    padding: 0;
    margin: 0.5rem 0 0;
  }}
  #search-results li {{
    padding: 0.75rem 0;
    border-top: 1px solid color-mix(in srgb, currentColor 12%, transparent);
  }}
  #search-results li > a {{
    font-weight: 600;
  }}
  #search-results li p {{
    margin: 0.35rem 0 0.25rem;
    font-size: 0.95rem;
    line-height: 1.45;
  }}
  #search-results mark {{
    background: none;
    color: inherit;
    text-decoration: underline solid #e53935 2px;
    text-underline-offset: 2px;
  }}
</style>
<section aria-labelledby="search-heading">
  <h2 id="search-heading">Search</h2>
  <form role="search" aria-labelledby="search-heading" id="search-form" data-index-version="{escape(index_version)}">
    <svg class="search-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
      <circle cx="8.5" cy="8.5" r="5.5"/>
      <path d="M12.5 12.5L17 17" stroke-linecap="round"/>
    </svg>
    <input id="search-input" type="search" name="q" placeholder="Search posts" autocomplete="off">
    <button id="search-clear" type="button" aria-label="Clear search">&times;</button>
  </form>
  <p id="search-status" aria-live="polite"></p>
  <div id="search-results"></div>
  <noscript>Search requires JavaScript. Browse the topics below.</noscript>
</section>
<script src="search.js" type="module"></script>"""


def page(title, content, prefix="", search=False):
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <script>
    try {{
      if (localStorage.getItem('theme') === 'dark') document.documentElement.dataset.theme = 'dark';
    }} catch (e) {{}}
  </script>
  <link rel="stylesheet" href="{prefix}styleless.css">
</head>
<body>
<div id="top">
<div class="theme-controls"><button class="view-toggle" id="theme-toggle" type="button" hidden></button></div>
{content}
</div>
<script>
  const themeButton = document.getElementById('theme-toggle');
  function updateThemeButton() {{
    const dark = document.documentElement.dataset.theme === 'dark';
    themeButton.textContent = dark ? 'Light mode' : 'Dark mode';
    themeButton.setAttribute('aria-pressed', String(dark));
  }}
  updateThemeButton();
  themeButton.hidden = false;
  themeButton.addEventListener('click', () => {{
    const dark = document.documentElement.dataset.theme !== 'dark';
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    try {{ localStorage.setItem('theme', dark ? 'dark' : 'light'); }} catch (e) {{}}
    updateThemeButton();
  }});
</script>
</body>
</html>
"""


def read_post(path):
    slug = path.stem
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError(f"{path.name}: use a lowercase, hyphenated filename")

    fields = {
        "title": slug.replace("-", " ").capitalize(),
        "topic": "Uncategorized",
        "author": "",
        "origin": "",
        "source": "",
    }
    transcript = path.read_bytes()
    opening = re.match(rb"---\r?\n", transcript)
    if opening:
        rest = transcript[opening.end():]
        closing = re.search(rb"(?m)^---(?:\r?\n|\Z)", rest)
        if not closing:
            raise ValueError(f"{path.name}: YAML metadata needs a closing ---")

        try:
            metadata = yaml.safe_load(rest[:closing.start()])
        except yaml.YAMLError as error:
            raise ValueError(f"{path.name}: invalid YAML metadata\n{error}") from error
        if metadata is not None and not isinstance(metadata, dict):
            raise ValueError(f"{path.name}: YAML metadata must contain key-value pairs")

        for key, value in (metadata or {}).items():
            if key not in fields:
                raise ValueError(f"{path.name}: unknown metadata field {key!r}")
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{path.name}: {key} must be a non-empty string")
            fields[key] = value.strip()
        transcript = rest[closing.end():]
    return fields, transcript


def extract_message_headers(post_text, fallback_author):
    """Extract From and Date headers from the leading lines of a message."""
    msg_author = ""
    msg_date = ""
    for line in post_text.lstrip().splitlines()[:10]:
        if not line.strip():
            break
        if not msg_author and line.startswith("From:"):
            msg_author = line[5:].strip()
        elif not msg_date and line.startswith("Date:"):
            msg_date = line[5:].strip()
    return msg_author or fallback_author, msg_date


def sql_quote(value):
    escaped = value.replace("\x00", "").replace("'", "''")
    escaped = re.sub(
        r"\b(BEGIN|COMMIT)\b",
        lambda m: f"{m.group(0)[:3]}' || '{m.group(0)[3:]}",
        escaped,
        flags=re.IGNORECASE,
    )
    return "'" + escaped + "'"


def message_content_hash(msg):
    """Return a stable content hash for diffing D1 rows across deploys."""
    payload = json.dumps(
        [msg[k] for k in ("title", "topic", "author", "origin", "msg_author", "msg_date", "body")],
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def chunk_sql_text(text, max_quoted_bytes):
    """Split text into chunks whose sql_quote() UTF-8 encoding fits within max_quoted_bytes."""
    if max_quoted_bytes < 64:
        raise ValueError("max_quoted_bytes too small to chunk SQL text")
    chunks = []
    start = 0
    n = len(text)
    while start < n:
        lo = start + 1
        hi = min(n, start + max_quoted_bytes)
        best = lo
        while lo <= hi:
            mid = (lo + hi) // 2
            if len(sql_quote(text[start:mid]).encode("utf-8")) <= max_quoted_bytes:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        chunks.append(text[start:best])
        start = best
    return chunks


SEARCH_FIELDS = ("title", "topic", "author", "origin", "msg_author", "body")
TERM_PATTERN = re.compile(r"[^\W_]+")
MIN_TERM_DOCS = 2
MIN_TERM_LEN = 3
MAX_TERM_LEN = 32


def normalize_term_text(text):
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def search_terms(messages):
    """Return {term: doc_count} of unstemmed words that fuzzy matching may suggest."""
    doc_counts = Counter()
    for msg in messages:
        text = normalize_term_text(" ".join(msg[k] for k in SEARCH_FIELDS))
        doc_counts.update(set(TERM_PATTERN.findall(text)))
    return {
        term: count
        for term, count in sorted(doc_counts.items())
        if count >= MIN_TERM_DOCS
        and MIN_TERM_LEN <= len(term) <= MAX_TERM_LEN
        and any(ch.isalpha() for ch in term)
    }


def write_search_seed(output, messages):
    """Write an idempotent SQL seed file and JSON manifest for Cloudflare D1."""
    lines = ["DELETE FROM messages;", "DELETE FROM terms;"]
    cols = "(slug, msg_num, title, topic, author, origin, msg_author, msg_date, body, content_hash)"
    max_stmt_bytes = 32_000
    batch = []
    batch_bytes = 0

    def format_row(msg, body_text):
        return (
            "("
            + ", ".join((
                sql_quote(msg["slug"]),
                str(msg["msg_num"]),
                sql_quote(msg["title"]),
                sql_quote(msg["topic"]),
                sql_quote(msg["author"]),
                sql_quote(msg["origin"]),
                sql_quote(msg["msg_author"]),
                sql_quote(msg["msg_date"]),
                sql_quote(body_text),
                sql_quote(msg["content_hash"]),
            ))
            + ")"
        )

    def flush_batch():
        if not batch:
            return
        values = ",\n".join(batch)
        lines.append(f"INSERT INTO messages {cols} VALUES\n{values};")
        batch.clear()

    manifest = []
    for msg in messages:
        content_hash = message_content_hash(msg)
        row_msg = {**msg, "content_hash": content_hash}
        manifest.append(row_msg)
        row_sql = format_row(row_msg, msg["body"])
        row_bytes = len(row_sql.encode("utf-8"))
        if row_bytes > max_stmt_bytes:
            flush_batch()
            batch_bytes = 0
            overhead = len(format_row(row_msg, "").encode("utf-8")) + 128
            body_chunks = chunk_sql_text(msg["body"], max(1024, max_stmt_bytes - overhead))
            lines.append(f"INSERT INTO messages {cols} VALUES\n{format_row(row_msg, body_chunks[0])};")
            where = f"slug = {sql_quote(msg['slug'])} AND msg_num = {msg['msg_num']}"
            for chunk in body_chunks[1:]:
                lines.append(f"UPDATE messages SET body = body || {sql_quote(chunk)} WHERE {where};")
            continue
        if batch and batch_bytes + row_bytes > max_stmt_bytes:
            flush_batch()
            batch_bytes = 0
        batch.append(row_sql)
        batch_bytes += row_bytes

    flush_batch()

    terms = search_terms(messages)
    term_rows = [f"({sql_quote(term)}, {count})" for term, count in terms.items()]
    for start in range(0, len(term_rows), 500):
        lines.append("INSERT INTO terms (term, doc_count) VALUES\n" + ",\n".join(term_rows[start:start + 500]) + ";")

    seed_path = ROOT / "search" / "seed.sql"
    seed_path.parent.mkdir(parents=True, exist_ok=True)
    seed_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (ROOT / "search" / "messages.json").write_text(
        json.dumps(manifest, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (ROOT / "search" / "terms.json").write_text(
        json.dumps(terms, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


POST_HIGHLIGHT = """<style>
  .post-msg {
    content-visibility: auto;
    contain-intrinsic-size: auto 200px;
  }
  pre.post-pre {
    overflow-x: auto;
    white-space: pre;
  }
  @keyframes search-target-flash {
    0%, 70% { text-decoration-color: #e53935; }
    100% { text-decoration-color: transparent; }
  }
  mark.search-find {
    background: none;
    color: inherit;
    text-decoration: underline solid #e53935 2px;
    text-underline-offset: 2px;
    animation: search-target-flash 3s ease-out forwards;
  }
</style>
<script>
  (() => {
    const q = new URLSearchParams(location.search).get("q");
    if (!q) return;
    const terms = [...new Set(
      q.trim().split(/\\s+/).map(t => t.replace(/^"|"$/g, "").replace(/\\*$/, "")).filter(t => t.length >= 2)
    )];
    if (!terms.length) return;
    const root = (location.hash && document.getElementById(location.hash.slice(1)))
      || document.querySelector("article .post-msg, article pre, article .markdown-body");
    if (root) {
      const escaped = terms.map(t => t.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\\\$&"));
      const re = new RegExp(`(${escaped.join("|")})`, "i");
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const node = walker.currentNode;
        const match = re.exec(node.nodeValue);
        if (!match) continue;
        const frag = document.createDocumentFragment();
        if (match.index > 0) frag.append(node.nodeValue.slice(0, match.index));
        const mark = document.createElement("mark");
        mark.className = "search-find";
        mark.textContent = match[0];
        frag.append(mark);
        const after = match.index + match[0].length;
        if (after < node.nodeValue.length) frag.append(node.nodeValue.slice(after));
        node.parentNode.replaceChild(frag, node);
        mark.scrollIntoView({ block: "center" });
        break;
      }
    }
  })();
  (() => {
    const btn = document.getElementById("view-toggle");
    const formatted = document.getElementById("formatted-view");
    const plain = document.getElementById("plain-view");
    if (!btn || !formatted || !plain) return;
    let loaded = false;
    let showingPlain = false;
    btn.addEventListener("click", async () => {
      if (!loaded) {
        btn.disabled = true;
        try {
          const res = await fetch(btn.dataset.raw);
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const text = await res.text();
          const parts = btn.dataset.raw.endsWith(".md")
            ? [text]
            : text.split(/^<!-- horizontal-rule -->\\s*$/m);
          parts.forEach((part, idx) => {
            if (idx > 0) plain.append(document.createElement("hr"));
            const pre = document.createElement("pre");
            pre.className = "post-msg post-pre";
            pre.textContent = part;
            plain.append(pre);
          });
          loaded = true;
        } catch {
          location.href = btn.dataset.raw;
          return;
        } finally {
          btn.disabled = false;
        }
      }
      showingPlain = !showingPlain;
      formatted.hidden = showingPlain;
      plain.hidden = !showingPlain;
      btn.textContent = showingPlain ? "Formatted view" : "Plain text view";
      btn.setAttribute("aria-pressed", String(showingPlain));
    });
  })();
</script>"""


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "blockquote"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"td", "th"}:
            self.parts.append(" ")


def html_to_text(html):
    extractor = _TextExtractor()
    extractor.feed(html)
    extractor.close()
    return re.sub(r"\n{3,}", "\n\n", "".join(extractor.parts)).strip()


BARE_URL_RE = r'(?<![\w"\'=/])(https?://[^\s<>\[\]()]+(?:\([^\s<>\[\]()]*\)[^\s<>\[\]()]*)*)'


class _BareUrlProcessor(InlineProcessor):
    def handleMatch(self, m, data):
        url = m.group(1).rstrip(".,;:!?")
        trim = len(m.group(1)) - len(url)
        el = etree.Element("a")
        el.set("href", url)
        el.text = url
        return el, m.start(1), m.end(1) - trim


class _BareUrlExtension(Extension):
    def extendMarkdown(self, md):
        md.inlinePatterns.register(_BareUrlProcessor(BARE_URL_RE, md), "bare_url", 10)


def write_entry(output, slug, entry, transcript, is_markdown=False, prev_post=None, next_post=None):
    source_link = ""
    if source := entry.get("source"):
        url = urlsplit(source)
        if url.scheme not in {"http", "https"} or not url.netloc:
            raise ValueError(f"Invalid source URL for {slug}: {source!r}")
        source_link = f' · <a href="{escape(source)}">Original source</a>'

    title = entry["title"]
    raw_text = transcript.decode("utf-8")
    posts_dir = output / "posts"

    if is_markdown:
        rendered = markdown.markdown(
            raw_text,
            extensions=["tables", "fenced_code", "sane_lists", _BareUrlExtension()],
        )
        blocks = f'<div id="msg-1" class="markdown-body">\n{rendered}\n</div>'
        raw_ext = "md"
        raw_label = "Markdown"
        messages = [{
            "slug": slug,
            "msg_num": 1,
            "title": title,
            "topic": entry["topic"],
            "author": entry["author"],
            "origin": entry["origin"],
            "msg_author": entry["author"],
            "msg_date": "",
            "body": html_to_text(rendered),
        }]
    else:
        posts = re.split(r"(?m)^<!-- horizontal-rule -->\s*$", raw_text)
        blocks = '\n<hr>\n'.join(
            f'<div id="msg-{i}" class="post-msg">\n{format_email_message(post)}\n</div>'
            for i, post in enumerate(posts, start=1)
        )
        raw_ext = "txt"
        raw_label = "Plain text"
        messages = []
        for i, post in enumerate(posts, start=1):
            body = post.strip()
            if not body:
                continue
            msg_author, msg_date = extract_message_headers(body, entry["author"])
            messages.append({
                "slug": slug,
                "msg_num": i,
                "title": title,
                "topic": entry["topic"],
                "author": entry["author"],
                "origin": entry["origin"],
                "msg_author": msg_author,
                "msg_date": msg_date,
                "body": body,
            })

    prev_html = f'&larr; <a href="{prev_post[0]}.html">{escape(prev_post[1])}</a>' if prev_post else ""
    next_html = f'<a href="{next_post[0]}.html">{escape(next_post[1])}</a> &rarr;' if next_post else ""
    bottom_nav = (
        '<nav class="post-nav" aria-label="Post navigation">'
        f'<span class="post-nav-prev">{prev_html}</span>'
        '<span class="post-nav-home"><a href="../">Archive index</a></span>'
        f'<span class="post-nav-next">{next_html}</span>'
        "</nav>"
    )

    attribution = " · ".join(escape(entry[key]) for key in ("author", "origin", "topic") if entry[key])
    content = f"""<nav aria-label="Archive"><a href="../">Archive index</a></nav>
<main>
  <article>
    <h1>{escape(title)}</h1>
    <p>{attribution}</p>
    <p><button type="button" id="view-toggle" class="view-toggle" data-raw="{slug}.{raw_ext}" aria-pressed="false">Plain text view</button> · <a href="{slug}.{raw_ext}">Raw {raw_label.lower()}</a>{source_link}</p>
    <div id="formatted-view">
    {blocks}
    </div>
    <div id="plain-view" hidden></div>
    {bottom_nav}
  </article>
</main>
{POST_HIGHLIGHT}"""
    (posts_dir / f"{slug}.html").write_text(page(title, content, "../"), encoding="utf-8")
    (posts_dir / f"{slug}.{raw_ext}").write_bytes(transcript)
    return messages


INDEX_TOPICS_SCRIPT = """<script>
  (() => {
    const GROUPING_KEY = "archive-index-grouping";
    const EXPANDED_KEYS = {
      topic: "archive-expanded-topics",
      origin: "archive-expanded-origins",
    };

    const views = {
      topic: document.getElementById("group-by-topic"),
      origin: document.getElementById("group-by-origin"),
    };
    if (!views.topic || !views.origin) return;

    const loadExpanded = (key) => {
      try {
        const raw = localStorage.getItem(key);
        if (!raw) return new Set();
        const parsed = JSON.parse(raw);
        return new Set(Array.isArray(parsed) ? parsed : []);
      } catch {
        return new Set();
      }
    };

    const saveExpanded = (key, expanded) => {
      try {
        if (expanded.size === 0) {
          localStorage.removeItem(key);
        } else {
          localStorage.setItem(key, JSON.stringify([...expanded]));
        }
      } catch {}
    };

    const viewState = {};
    for (const [mode, container] of Object.entries(views)) {
      const storageKey = EXPANDED_KEYS[mode];
      const groups = [...container.querySelectorAll("details.topic-group")];
      const expanded = loadExpanded(storageKey);
      for (const details of groups) {
        if (expanded.has(details.dataset.topic)) {
          details.open = true;
        }
        details.addEventListener("toggle", () => {
          const name = details.dataset.topic;
          if (details.open === expanded.has(name)) return;
          if (details.open) {
            expanded.add(name);
          } else {
            expanded.delete(name);
          }
          saveExpanded(storageKey, expanded);
        });
      }
      viewState[mode] = { container, groups, expanded, storageKey };
    }

    let currentMode = "topic";
    try {
      if (localStorage.getItem(GROUPING_KEY) === "origin") {
        currentMode = "origin";
      }
    } catch {}

    const controls = document.getElementById("topic-controls");
    const toggleBtn = document.getElementById("toggle-grouping");
    const randomBtn = document.getElementById("random-post");
    const expandAll = document.getElementById("expand-all");
    const collapseAll = document.getElementById("collapse-all");

    const applyMode = (mode) => {
      currentMode = mode;
      const byOrigin = mode === "origin";
      views.topic.hidden = byOrigin;
      views.origin.hidden = !byOrigin;
      if (toggleBtn) {
        toggleBtn.setAttribute("aria-pressed", String(byOrigin));
        toggleBtn.textContent = byOrigin ? "Group by category" : "Group by list/newsgroup";
      }
      try {
        if (byOrigin) {
          localStorage.setItem(GROUPING_KEY, "origin");
        } else {
          localStorage.removeItem(GROUPING_KEY);
        }
      } catch {}
    };

    applyMode(currentMode);

    if (controls && expandAll && collapseAll) {
      controls.hidden = false;
      if (toggleBtn) {
        toggleBtn.addEventListener("click", () => {
          applyMode(currentMode === "topic" ? "origin" : "topic");
        });
      }
      if (randomBtn) {
        const links = [...views.topic.querySelectorAll("a[href]")];
        randomBtn.addEventListener("click", () => {
          if (!links.length) return;
          const pick = links[Math.floor(Math.random() * links.length)];
          window.location.href = pick.getAttribute("href");
        });
      }
      expandAll.addEventListener("click", () => {
        const { groups, expanded, storageKey } = viewState[currentMode];
        expanded.clear();
        for (const details of groups) {
          details.open = true;
          expanded.add(details.dataset.topic);
        }
        saveExpanded(storageKey, expanded);
      });
      collapseAll.addEventListener("click", () => {
        const { groups, expanded, storageKey } = viewState[currentMode];
        expanded.clear();
        for (const details of groups) {
          details.open = false;
        }
        saveExpanded(storageKey, expanded);
      });
    }
  })();
</script>"""


def _render_group_sections(grouped, attr_keys):
    sections = []
    for group_name, entries in sorted(grouped.items(), key=lambda item: item[0].casefold()):
        items = []
        for slug, entry in sorted(entries, key=lambda item: item[1]["title"].casefold()):
            attribution = " · ".join(escape(entry[key]) for key in attr_keys if entry[key])
            suffix = f" ({attribution})" if attribution else ""
            link = f'<a href="posts/{slug}.html">{escape(entry["title"])}</a>'
            items.append(f"    <li>{link}{suffix}</li>")
        sections.append("\n".join((
            f'<details class="topic-group" data-topic="{escape(group_name)}">',
            f'  <summary><h2>{escape(group_name)}</h2> <small class="topic-count">({len(entries)})</small></summary>',
            "  <ul>",
            *items,
            "  </ul>",
            "</details>",
        )))
    return sections


def write_index(output, topics, origins, index_version):
    topic_sections = _render_group_sections(topics, ("author", "origin"))
    origin_sections = _render_group_sections(origins, ("author", "topic"))

    controls = (
        '<div id="topic-controls" class="topic-controls" hidden>'
        '<button type="button" id="toggle-grouping" class="view-toggle" aria-pressed="false">Group by list/newsgroup</button>'
        '<button type="button" id="random-post" class="view-toggle">Random</button>'
        '<button type="button" id="expand-all" class="view-toggle">Expand all</button>'
        '<button type="button" id="collapse-all" class="view-toggle">Collapse all</button>'
        "</div>"
    )

    content = "\n".join((
        "<main>",
        "<h1>Archive</h1>",
        "<p>Selected posts and threads from Usenet and mailing lists.</p>",
        render_search(index_version),
        "<hr>",
        controls,
        '<div id="group-by-topic">',
        *topic_sections,
        "</div>",
        '<div id="group-by-origin" hidden>',
        *origin_sections,
        "</div>",
        INDEX_TOPICS_SCRIPT,
        "</main>",
    ))
    (output / "index.html").write_text(page("Archive", content, search=True), encoding="utf-8")


def build():
    with TemporaryDirectory(prefix=".archive-build-", dir=ROOT) as staging:
        output = Path(staging) / "dist"
        (output / "posts").mkdir(parents=True)
        if (SRC / "assets").is_dir():
            shutil.copytree(SRC / "assets", output / "posts" / "assets")
        shutil.copyfile(ROOT / "styleless.css", output / "styleless.css")
        shutil.copyfile(ROOT / "search" / "search.js", output / "search.js")

        topics = defaultdict(list)
        origins = defaultdict(list)
        all_messages = []
        slugs = []
        hasher = hashlib.sha256()
        source_files = sorted(
            (p for p in SRC.iterdir() if p.is_file() and p.suffix in {".txt", ".md"}),
            key=lambda p: p.name,
        )
        loaded_posts = []
        for path in source_files:
            hasher.update(path.name.encode("utf-8"))
            hasher.update(path.read_bytes())
            entry, transcript = read_post(path)
            loaded_posts.append((path, entry, transcript))

        ordered_posts = sorted(
            loaded_posts,
            key=lambda item: (item[1]["topic"].casefold(), item[1]["title"].casefold(), item[0].stem),
        )
        for idx, (path, entry, transcript) in enumerate(ordered_posts):
            prev_post = (ordered_posts[idx - 1][0].stem, ordered_posts[idx - 1][1]["title"]) if idx > 0 else None
            next_post = (
                (ordered_posts[idx + 1][0].stem, ordered_posts[idx + 1][1]["title"])
                if idx + 1 < len(ordered_posts)
                else None
            )
            all_messages.extend(
                write_entry(
                    output,
                    path.stem,
                    entry,
                    transcript,
                    is_markdown=(path.suffix == ".md"),
                    prev_post=prev_post,
                    next_post=next_post,
                )
            )
            slugs.append(path.stem)
            topics[entry["topic"]].append((path.stem, entry))
            origins[entry["origin"] or "Other"].append((path.stem, entry))

        index_version = hasher.hexdigest()[:12]
        write_search_seed(output, all_messages)
        write_index(output, topics, origins, index_version)
        write_sitemap(output, slugs)

        if DIST.exists():
            shutil.rmtree(DIST)
        output.rename(DIST)


if __name__ == "__main__":
    build()
