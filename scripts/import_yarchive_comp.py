#!/usr/bin/env python3
import argparse
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import yaml

INDEX_URL = "https://yarchive.net/comp/index.html"
USER_AGENT = "archive-importer/1.0"


class PreformattedText(HTMLParser):
    """Extract plain text from each <pre>...</pre> block in an HTML page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_pre = False
        self.current = []
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag == "pre":
            self.in_pre = True
            self.current = []

    def handle_endtag(self, tag):
        if tag == "pre" and self.in_pre:
            text = "".join(self.current).strip("\r\n")
            if text.strip():
                self.blocks.append(text)
            self.in_pre = False

    def handle_data(self, data):
        if self.in_pre:
            self.current.append(data)


class IndexParser(HTMLParser):
    """Parse yarchive.net/comp/index.html into topic-tagged article entries."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.current_topic = "Uncategorized"
        self.in_h2 = False
        self.h2_buf = []
        self.in_a = False
        self.a_href = ""
        self.a_buf = []
        self.pending_entry = None
        self.trailing_buf = []
        self.entries = []

    def _flush_pending(self):
        if not self.pending_entry:
            return
        trailing = " ".join("".join(self.trailing_buf).split())
        author = ""
        match = re.match(r"^\(([^)]+)\)", trailing)
        if match:
            author = match.group(1).strip()
        self.pending_entry["author"] = author
        self.entries.append(self.pending_entry)
        self.pending_entry = None
        self.trailing_buf = []

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag == "h2":
            self._flush_pending()
            self.in_h2 = True
            self.h2_buf = []
        elif tag == "a":
            href = attr_map.get("href", "").strip()
            if href and not href.startswith(("../", "http://", "https://", "#")) and href.endswith(".html"):
                self._flush_pending()
                self.in_a = True
                self.a_href = href
                self.a_buf = []
        elif tag == "br":
            self._flush_pending()

    def handle_endtag(self, tag):
        if tag == "h2" and self.in_h2:
            self.in_h2 = False
            topic = " ".join("".join(self.h2_buf).split())
            if topic:
                self.current_topic = topic
        elif tag == "a" and self.in_a:
            self.in_a = False
            title = " ".join("".join(self.a_buf).split())
            if title:
                self.pending_entry = {
                    "href": self.a_href,
                    "title": title,
                    "topic": self.current_topic,
                }
                self.trailing_buf = []

    def handle_data(self, data):
        if self.in_h2:
            self.h2_buf.append(data)
        elif self.in_a:
            self.a_buf.append(data)
        elif self.pending_entry is not None:
            self.trailing_buf.append(data)

    def close(self):
        super().close()
        self._flush_pending()


def fetch_text(url, timeout=20):
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=timeout) as response:
        raw = response.read()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def slugify(href):
    stem = Path(href).stem.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", stem).strip("-")
    return slug or "article"


def extract_origin(blocks):
    for block in blocks:
        for line in block.splitlines()[:12]:
            if line.startswith("Newsgroups:"):
                groups = line[len("Newsgroups:"):].strip()
                if groups:
                    return groups.split(",", 1)[0].strip()
    return "yarchive.net"


def import_entry(entry, base_url, output_dir, overwrite=False):
    slug = slugify(entry["href"])
    out_path = output_dir / f"{slug}.txt"
    if out_path.exists() and not overwrite:
        return ("skipped", slug, entry["topic"])

    url = urljoin(base_url, entry["href"])
    html = fetch_text(url)
    parser = PreformattedText()
    parser.feed(html)
    parser.close()
    if not parser.blocks:
        return ("empty", slug, entry["topic"])

    metadata = {
        "title": entry["title"],
        "topic": entry["topic"],
    }
    if entry.get("author"):
        metadata["author"] = entry["author"]
    origin = extract_origin(parser.blocks)
    if origin:
        metadata["origin"] = origin
    metadata["source"] = url

    header = "---\n" + yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).strip() + "\n---\n"
    separator = "\n<!-- horizontal-rule -->\n\n"
    body = separator.join(block.rstrip() for block in parser.blocks) + "\n"
    out_path.write_text(header + body, encoding="utf-8")
    return ("imported", slug, entry["topic"])


def main():
    parser = argparse.ArgumentParser(description="Import yarchive.net/comp articles into src/.")
    parser.add_argument("--index-url", default=INDEX_URL, help="yarchive comp index URL")
    parser.add_argument("--output-dir", type=Path, default=Path("src"), help="output directory")
    parser.add_argument("--limit", type=int, default=0, help="max number of articles to import (0 = all)")
    parser.add_argument("--workers", type=int, default=8, help="concurrent download workers")
    parser.add_argument("--overwrite", action="store_true", help="overwrite existing files")
    args = parser.parse_args()

    index_html = fetch_text(args.index_url)
    idx_parser = IndexParser()
    idx_parser.feed(index_html)
    idx_parser.close()

    entries = idx_parser.entries
    if args.limit > 0:
        entries = entries[:args.limit]

    args.output_dir.mkdir(parents=True, exist_ok=True)
    counts = {"imported": 0, "skipped": 0, "empty": 0, "failed": 0}

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(import_entry, entry, args.index_url, args.output_dir, args.overwrite): entry
            for entry in entries
        }
        for future in as_completed(futures):
            entry = futures[future]
            try:
                status, slug, _topic = future.result()
                counts[status] += 1
            except Exception as err:
                counts["failed"] += 1
                print(f"failed {entry['href']}: {err}", file=sys.stderr)

    print(
        f"Total indexed: {len(idx_parser.entries)} | "
        f"processed: {len(entries)} | "
        f"imported: {counts['imported']} | "
        f"skipped: {counts['skipped']} | "
        f"empty: {counts['empty']} | "
        f"failed: {counts['failed']}"
    )


if __name__ == "__main__":
    main()
