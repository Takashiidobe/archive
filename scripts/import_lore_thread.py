#!/usr/bin/env python3
import argparse
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen


class PreformattedText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_pre = False
        self.current = []
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag == "pre":
            self.in_pre = True
            self.current = []

    def handle_endtag(self, tag):
        if tag == "pre" and self.in_pre:
            self.blocks.append("".join(self.current))
            self.in_pre = False

    def handle_data(self, data):
        if self.in_pre:
            self.current.append(data)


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


def remove_recipients(text):
    lines = text.splitlines()
    output = []
    dropping = False
    for line in lines:
        if re.match(r"\s+(?:To|Cc):", line):
            dropping = True
            continue
        if dropping and (line.startswith("\t") or line.startswith(" ")):
            continue
        dropping = False
        output.append(line)
    return "\n".join(output)


def extract_posts(html):
    parser = PreformattedText()
    parser.feed(html)
    posts = []
    for block in parser.blocks:
        match = re.search(r"(?m)^From: ", block)
        if not match:
            continue
        post = block[match.start():].strip()
        post = re.sub(r"(?m)^\^ permalink raw reply.*\Z", "", post).strip()
        post = remove_recipients(post)
        post = remove_patch(post)
        if post:
            posts.append(post)
    return posts


def main():
    parser = argparse.ArgumentParser(description="Import a Lore mailing-list thread as plain text.")
    parser.add_argument("url", help="Lore thread URL")
    parser.add_argument("output", type=Path, help="output transcript path")
    parser.add_argument("--title", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--origin", required=True)
    args = parser.parse_args()

    request = Request(args.url, headers={"User-Agent": "archive-importer/1.0"})
    with urlopen(request) as response:
        html = response.read().decode("utf-8", errors="replace")
    posts = extract_posts(html)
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
