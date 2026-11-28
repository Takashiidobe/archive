import re
import shutil
import subprocess
from collections import defaultdict
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import yaml


ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
DIST = ROOT / "dist"

SEARCH = """<section aria-labelledby="search-heading">
  <h2 id="search-heading">Search</h2>
  <div role="search" aria-labelledby="search-heading">
    <pagefind-config></pagefind-config>
    <pagefind-input placeholder="Search posts"></pagefind-input>
    <pagefind-summary></pagefind-summary>
    <pagefind-results></pagefind-results>
  </div>
  <noscript>Search requires JavaScript. Browse the topics below.</noscript>
</section>
<script>
  document.querySelector("pagefind-config").setAttribute(
    "base-url", new URL("./", document.baseURI).pathname
  );
</script>
<script src="pagefind/pagefind-component-ui.js" type="module"></script>"""


def page(title, content, prefix="", search=False):
    search_css = (
        '\n  <link rel="stylesheet" href="pagefind/pagefind-component-ui.css">'
        if search else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <link rel="stylesheet" href="{prefix}styleless.css">{search_css}
</head>
<body>
<div id="top">
{content}
</div>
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


def write_entry(output, slug, entry, transcript):
    source_link = ""
    if source := entry.get("source"):
        url = urlsplit(source)
        if url.scheme not in {"http", "https"} or not url.netloc:
            raise ValueError(f"Invalid source URL for {slug}: {source!r}")
        source_link = f' · <a href="{escape(source)}">Original source</a>'

    title = entry["title"]
    posts = re.split(r"(?m)^<!-- horizontal-rule -->\s*$", transcript.decode("utf-8"))
    text = '\n<hr>\n'.join(escape(post, quote=False) for post in posts)
    attribution = " · ".join(escape(entry[key]) for key in ("author", "origin", "topic") if entry[key])
    content = f"""<nav aria-label="Archive"><a href="../">Archive index</a></nav>
<main>
  <article data-pagefind-body>
    <h1>{escape(title)}</h1>
    <p>{attribution}</p>
    <p data-pagefind-ignore><a href="{slug}.txt">Plain text</a>{source_link}</p>
    <pre style="overflow-x: auto"><span>{text}</span></pre>
  </article>
</main>"""
    posts = output / "posts"
    (posts / f"{slug}.html").write_text(page(title, content, "../"), encoding="utf-8")
    (posts / f"{slug}.txt").write_bytes(transcript)


def write_index(output, topics):
    sections = []
    for topic, entries in sorted(topics.items(), key=lambda item: item[0].casefold()):
        items = []
        for slug, entry in sorted(entries, key=lambda item: item[1]["title"].casefold()):
            attribution = " · ".join(escape(entry[key]) for key in ("author", "origin") if entry[key])
            suffix = f" ({attribution})" if attribution else ""
            link = f'<a href="posts/{slug}.html">{escape(entry["title"])}</a>'
            items.append(f"    <li>{link}{suffix}</li>")
        sections.append("\n".join((f"  <h2>{escape(topic)}</h2>", "  <ul>", *items, "  </ul>")))

    content = "\n".join((
        "<main>",
        "<h1>Archive</h1>",
        "<p>Selected posts and threads from Usenet and mailing lists.</p>",
        SEARCH,
        "<hr>",
        *sections,
        "</main>",
    ))
    (output / "index.html").write_text(page("Archive", content, search=True), encoding="utf-8")


def build():
    with TemporaryDirectory(prefix=".archive-build-", dir=ROOT) as staging:
        output = Path(staging) / "dist"
        (output / "posts").mkdir(parents=True)
        shutil.copyfile(ROOT / "styleless.css", output / "styleless.css")

        topics = defaultdict(list)
        for path in sorted(SRC.glob("*.txt")):
            entry, transcript = read_post(path)
            write_entry(output, path.stem, entry, transcript)
            topics[entry["topic"]].append((path.stem, entry))
        write_index(output, topics)
        subprocess.run(["pagefind", "--site", str(output)], check=True, cwd=ROOT)

        if DIST.exists():
            shutil.rmtree(DIST)
        output.rename(DIST)


if __name__ == "__main__":
    build()
