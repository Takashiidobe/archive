#!/usr/bin/env python3
import argparse
from collections import deque
from html import unescape
from html.parser import HTMLParser
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen


def normalize_message_url(url):
    parts = urlsplit(url)
    if parts.hostname != "lists.launchpad.net":
        raise ValueError("URL must be a lists.launchpad.net archive page")
    match = re.fullmatch(r"(/[^/]+)/(msg\d+\.html)", parts.path)
    if not match:
        raise ValueError("URL must point to a Launchpad MHonArc message page (msgNNNNN.html)")
    base_url = urlunsplit(("https", "lists.launchpad.net", match.group(1) + "/", "", ""))
    return base_url, match.group(2)


class HeaderParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_li = False
        self.items = []
        self.current = []

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            self.in_li = True
            self.current = []

    def handle_endtag(self, tag):
        if tag == "li" and self.in_li:
            text = re.sub(r"\s+", " ", "".join(self.current)).strip()
            if text:
                self.items.append(text)
            self.in_li = False

    def handle_data(self, data):
        if self.in_li:
            self.current.append(data)


class BodyParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "br", "li", "pre", "blockquote", "div"}:
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in {"p", "br", "li", "pre", "blockquote", "div"}:
            self.chunks.append("\n")

    def handle_data(self, data):
        self.chunks.append(data)


def extract_section(html, start_marker, end_marker):
    start = html.find(start_marker)
    if start == -1:
        return ""
    start += len(start_marker)
    end = html.find(end_marker, start)
    if end == -1:
        return ""
    return html[start:end]


def remove_patch(text):
    lines = text.splitlines()
    output = []
    dropping = False
    for line in lines:
        if re.match(
            r"(?:diff (?:--git |-[a-zA-Z]*u[a-zA-Z]* )|=== (?:added|modified|removed|renamed) file )",
            line,
        ):
            dropping = True
        if dropping:
            continue
        output.append(line)
    return "\n".join(output).rstrip()


def parse_message(html):
    head_html = extract_section(html, "<!--X-Head-of-Message-->", "<!--X-Head-of-Message-End-->")
    head_parser = HeaderParser()
    head_parser.feed(head_html)
    headers = {}
    for item in head_parser.items:
        if ":" in item:
            key, value = item.split(":", 1)
            headers[key.strip()] = unescape(value.strip())

    body_html = extract_section(html, "<!--X-Body-of-Message-->", "<!--X-Body-of-Message-End-->")
    body_parser = BodyParser()
    body_parser.feed(body_html)
    body = unescape("".join(body_parser.chunks))
    body = re.sub(r"[ \t]+\n", "\n", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    body = remove_patch(body)

    header_lines = []
    for key in ("From", "Date", "Subject"):
        if value := headers.get(key):
            header_lines.append(f"{key}: {value}")
    message = "\n".join(header_lines + ([""] if header_lines else []) + [body]).rstrip()

    related = []
    for start, end in (
        ("<!--X-Follow-Ups-->", "<!--X-Follow-Ups-End-->"),
        ("<!--X-References-->", "<!--X-References-End-->"),
    ):
        section = extract_section(html, start, end)
        related.extend(re.findall(r'href="(msg\d+\.html)"', section))

    return message, related


def fetch_thread(base_url, start_msg):
    queue = deque([start_msg])
    seen = set()
    messages = {}
    while queue:
        msg_file = queue.popleft()
        if msg_file in seen:
            continue
        seen.add(msg_file)
        request = Request(base_url + msg_file, headers={"User-Agent": "archive-importer/1.0"})
        with urlopen(request, timeout=30) as response:
            html = response.read().decode("utf-8", errors="replace")
        message, related = parse_message(html)
        if message:
            messages[msg_file] = message
        for neighbor in related:
            if neighbor not in seen:
                queue.append(neighbor)

    ordered = sorted(
        messages.items(),
        key=lambda item: int(re.search(r"msg(\d+)\.html", item[0]).group(1)),
    )
    return [text for _, text in ordered]


def main():
    parser = argparse.ArgumentParser(description="Import a Launchpad MHonArc mailing-list thread.")
    parser.add_argument("url", help="Launchpad mailing-list message URL")
    parser.add_argument("output", type=Path, help="output transcript path")
    parser.add_argument("--title", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--origin", default="maria-developers")
    args = parser.parse_args()

    try:
        base_url, start_msg = normalize_message_url(args.url)
        posts = fetch_thread(base_url, start_msg)
    except Exception as error:
        parser.error(f"could not fetch thread from {args.url}: {error}")

    if not posts:
        parser.error("no mailing-list posts found")

    title = f'"{args.title}"' if ": " in args.title else args.title
    metadata = (
        f"---\ntitle: {title}\ntopic: {args.topic}\n"
        f"author: {args.author}\norigin: {args.origin}\nsource: {args.url}\n---\n"
    )
    separator = "\n<!-- horizontal-rule -->\n\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(metadata + separator.join(posts) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
