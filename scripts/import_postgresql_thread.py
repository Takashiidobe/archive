#!/usr/bin/env python3
import argparse
from concurrent.futures import ThreadPoolExecutor
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit
from urllib.request import Request, urlopen


def thread_url(url):
    parts = urlsplit(url)
    if parts.hostname not in {"postgresql.org", "www.postgresql.org"}:
        raise ValueError("URL must be a postgresql.org message page")
    match = re.fullmatch(r"/message-id/(?:flat/)?(.+?)/?", parts.path)
    if not match:
        raise ValueError("URL must point to a PostgreSQL message-id page")
    message_id = unquote(match.group(1))
    path = "/message-id/" + quote(message_id, safe="")
    return urlunsplit(("https", "www.postgresql.org", path, "", ""))


class ThreadPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_select = False
        self.in_option = False
        self.option_value = None
        self.message_ids = []
        self.in_content = False
        self.content_depth = 0
        self.content = []
        self.in_header = False
        self.header_depth = 0
        self.header_row = None
        self.header_cell = None
        self.headers = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "select" and attrs.get("id") == "thread_select":
            self.in_select = True
        if tag == "option" and self.in_select:
            self.in_option = True
            self.option_value = attrs.get("value")
        if tag == "div" and "message-content" in classes:
            self.in_content = True
            self.content_depth = 1
        elif self.in_content and tag in {"div", "blockquote"}:
            self.content_depth += 1
        if tag == "table" and "message-header" in classes:
            self.in_header = True
            self.header_depth = 1
        elif self.in_header and tag == "table":
            self.header_depth += 1
        if self.in_header and tag == "tr":
            self.header_row = ["", ""]
        if self.in_header and tag == "th":
            self.header_cell = 0
        elif self.in_header and tag == "td":
            self.header_cell = 1
        if self.in_content and tag in {"p", "br", "li", "pre", "blockquote"}:
            self.content.append("\n")

    def handle_endtag(self, tag):
        if tag == "select" and self.in_select:
            self.in_select = False
        if tag == "option" and self.in_option:
            if self.option_value:
                self.message_ids.append(self.option_value)
            self.in_option = False
            self.option_value = None
        if self.in_header and tag in {"th", "td"}:
            self.header_cell = None
        if self.in_header and tag == "tr" and self.header_row:
            key, value = (item.strip() for item in self.header_row)
            if key and value:
                self.headers[key.rstrip(":")] = value
            self.header_row = None
        if self.in_header and tag == "table":
            self.header_depth -= 1
            if self.header_depth == 0:
                self.in_header = False
        if self.in_content and tag in {"p", "br", "li", "pre", "blockquote"}:
            self.content.append("\n")
        if self.in_content and tag == "div":
            self.content_depth -= 1
            if self.content_depth == 0:
                self.in_content = False

    def handle_data(self, data):
        if self.in_header and self.header_row is not None and self.header_cell is not None:
            self.header_row[self.header_cell] += data
        if self.in_content:
            self.content.append(data)


def parse_page(html):
    parser = ThreadPage()
    parser.feed(html)
    body = "".join(parser.content)
    body = re.sub(r"[ \t]+\n", "\n", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    header = []
    for key in ("From", "Date"):
        if value := parser.headers.get(key):
            header.append(f"{key}: {value}")
    if parser.headers.get("Subject"):
        header.append(f"Subject: {parser.headers['Subject']}")
    message = "\n".join(header + ([""] if header else []) + [body])
    return parser.message_ids, remove_patch(message)


def remove_patch(text):
    lines = text.splitlines()
    cleaned = []
    dropping_diff = False
    dropping_stats = False
    for index, line in enumerate(lines):
        stripped = line.lstrip("> ")
        if re.match(r"(?:> )*Signed-off-by: ", line):
            cleaned.append(line)
            if index + 1 < len(lines) and re.match(r"(?:> )*---\s*$", lines[index + 1]):
                dropping_diff = True
            continue
        if stripped == "---" and any(
            re.search(r"\|\s*\d+|files changed|create mode|delete mode", item.lstrip("> "))
            for item in lines[index + 1:index + 8]
        ):
            dropping_stats = True
            continue
        if dropping_stats:
            if re.match(r"(?:> )*--\s*$", line):
                dropping_stats = False
                continue
            if re.search(r"\|\s*\d+|files changed|create mode|delete mode", stripped):
                continue
            if not stripped.strip():
                continue
            dropping_stats = False
        if re.match(r"diff --git ", stripped):
            dropping_diff = True
            continue
        if dropping_diff:
            continue
        cleaned.append(line)
    text = "\n".join(cleaned)
    text = re.sub(
        r"(?m)^(?:> ?)?---\s*\n(?:> ?[^\n]*\|\s*\d+[^\n]*\n)*"
        r"(?:> ?[^\n]*files changed[^\n]*\n)"
        r"(?:> ?[^\n]*(?:create mode|delete mode|rename )[^\n]*\n)*",
        "",
        text,
    )
    text = re.sub(
        r"(?m)^(?:> ?)?[ \t]+\S[^\n]*\|\s*\d+[^\n]*\n"
        r"(?:(?:> ?)?[ \t]+\S[^\n]*\|\s*\d+[^\n]*\n)*"
        r"(?:> ?)?[ \t]*\d+ files? changed[^\n]*\n"
        r"(?:(?:> ?)?[ \t]*(?:create mode|delete mode|rename )[^\n]*\n)*",
        "",
        text,
    )
    return text.rstrip()


def main():
    parser = argparse.ArgumentParser(description="Import a PostgreSQL mailing-list thread as plain text.")
    parser.add_argument("url", help="PostgreSQL message-id or whole-thread URL")
    parser.add_argument("output", type=Path, help="output transcript path")
    parser.add_argument("--title", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--origin", default="pgsql-hackers")
    args = parser.parse_args()

    url = thread_url(args.url)
    request = Request(url, headers={"User-Agent": "archive-importer/1.0"})
    try:
        with urlopen(request, timeout=30) as response:
            html = response.read().decode("utf-8", errors="replace")
    except Exception as error:
        parser.error(f"could not fetch thread page {url}: {error}")

    message_ids, first_message = parse_page(html)
    if not message_ids:
        message_ids = [url.rsplit("/", 1)[-1]]

    def fetch_post(encoded_id):
        message_id = unquote(encoded_id)
        message_url = "https://www.postgresql.org/message-id/" + quote(message_id, safe="")
        request = Request(message_url, headers={"User-Agent": "archive-importer/1.0"})
        try:
            with urlopen(request, timeout=30) as response:
                message_html = response.read().decode("utf-8", errors="replace")
        except Exception as error:
            raise RuntimeError(f"could not fetch message {message_id}: {error}") from error
        _, post = parse_page(message_html)
        return post

    try:
        with ThreadPoolExecutor(max_workers=8) as executor:
            posts = [post for post in executor.map(fetch_post, message_ids) if post]
    except RuntimeError as error:
        parser.error(str(error))
    if not posts and first_message:
        posts = [first_message]
    if not posts:
        parser.error("no mailing-list posts found")

    metadata = (
        f"---\ntitle: {args.title}\ntopic: {args.topic}\n"
        f"author: {args.author}\norigin: {args.origin}\nsource: {args.url}\n---\n"
    )
    separator = "\n<!-- horizontal-rule -->\n\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(metadata + separator.join(posts) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
