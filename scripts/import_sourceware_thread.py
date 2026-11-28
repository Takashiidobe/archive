#!/usr/bin/env python3
import argparse
import gzip
import mailbox
import re
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen


def fetch_mbox(thread_url):
    base = thread_url.split("#", 1)[0].rstrip("/")
    if base.endswith("/T"):
        base = base[:-2]
    request = Request(base + "/t.mbox.gz", headers={"User-Agent": "archive-importer/1.0"})
    with urlopen(request) as response:
        return gzip.decompress(response.read())


def message_text(message):
    chunks = []
    parts = message.walk() if message.is_multipart() else [message]
    for part in parts:
        if part.get_content_type() != "text/plain" or part.get_content_disposition() == "attachment":
            continue
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        charset = part.get_content_charset() or "utf-8"
        chunks.append(payload.decode(charset, errors="replace"))
    return "\n\n".join(chunks).strip()


def remove_patch(text):
    lines = text.splitlines()
    output = []
    dropping = False
    dropping_stats = False
    for index, line in enumerate(lines):
        unquoted = line.lstrip("> ")
        if re.match(r"diff (?:--git |-[a-zA-Z]*u[a-zA-Z]* )", unquoted):
            dropping = True
        if dropping:
            continue
        if unquoted == "---" and any(
            "files changed" in candidate.lstrip("> ")
            for candidate in lines[index + 1:index + 40]
        ):
            dropping_stats = True
            continue
        if dropping_stats:
            if re.match(r"(?:> ?)*--\s*$", line):
                dropping_stats = False
                continue
            if re.search(r"\|\s*\d+|files changed|create mode|delete mode|rename ", unquoted):
                continue
            if not unquoted.strip():
                continue
            dropping_stats = False
        output.append(line)
    text = "\n".join(output)
    text = re.sub(
        r"(?m)^(?:> ?)?[ \t]+\S[^\n]*\|\s*\d+[^\n]*\n"
        r"(?:(?:> ?)?[ \t]+\S[^\n]*\|\s*\d+[^\n]*\n)*"
        r"(?:> ?)?[ \t]*\d+ files? changed[^\n]*\n"
        r"(?:(?:> ?)?[ \t]*(?:create mode|delete mode|rename )[^\n]*\n)*",
        "",
        text,
    )
    return text.rstrip()


def load_messages(mbox_bytes):
    with tempfile.NamedTemporaryFile() as temporary:
        temporary.write(mbox_bytes)
        temporary.flush()
        archive = mailbox.mbox(temporary.name)
        messages = []
        for message in archive:
            sender = str(message.get("From", "Unknown sender"))
            date = str(message.get("Date", "")).strip()
            body = remove_patch(message_text(message))
            headers = f"From: {sender}" + (f"\nDate: {date}" if date else "")
            messages.append(f"{headers}\n\n{body}".rstrip())
        return messages


def main():
    parser = argparse.ArgumentParser(description="Import a Sourceware public-inbox thread.")
    parser.add_argument("url", help="Sourceware inbox thread URL")
    parser.add_argument("output", type=Path, help="output transcript path")
    parser.add_argument("--title", required=True)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--author", required=True)
    parser.add_argument("--origin", default="Sourceware mailing list")
    args = parser.parse_args()

    messages = load_messages(fetch_mbox(args.url))
    if not messages:
        parser.error("no messages found in the thread mbox")
    metadata = (
        f"---\ntitle: {args.title}\ntopic: {args.topic}\n"
        f"author: {args.author}\norigin: {args.origin}\nsource: {args.url}\n---\n"
    )
    separator = "\n<!-- horizontal-rule -->\n\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(metadata + separator.join(messages) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
