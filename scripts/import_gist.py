#!/usr/bin/env python3
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import yaml


def extract_gist_id(url_or_id):
    if re.fullmatch(r"[0-9a-fA-F]+", url_or_id.strip()):
        return url_or_id.strip()
    path_parts = [p for p in urlparse(url_or_id).path.split("/") if p]
    if not path_parts:
        raise ValueError(f"Could not extract gist ID from {url_or_id!r}")
    return path_parts[-1]


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "gist-note"


def fetch_gist(gist_id):
    req = Request(
        f"https://api.github.com/gists/{gist_id}",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "archive-importer/1.0",
        },
    )
    with urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="Import a GitHub Gist into src/ as a Markdown or text note.")
    parser.add_argument("gist", help="GitHub Gist URL or ID")
    parser.add_argument("--topic", default="Uncategorized", help="Archive topic")
    parser.add_argument("--title", help="Override title (defaults to gist description)")
    parser.add_argument("--author", help="Override author (defaults to gist owner)")
    parser.add_argument("--origin", default="GitHub Gist", help="Origin label")
    parser.add_argument("--slug", help="Override output filename slug")
    parser.add_argument("--file", dest="filename", help="Specific file in a multi-file gist")
    parser.add_argument("--output-dir", type=Path, default=Path("src"), help="Output directory")
    args = parser.parse_args()

    gist_id = extract_gist_id(args.gist)
    data = fetch_gist(gist_id)
    files = data.get("files") or {}
    if not files:
        parser.error("Gist has no files")

    if args.filename:
        if args.filename not in files:
            parser.error(f"File {args.filename!r} not found in gist (available: {', '.join(files)})")
        selected = [files[args.filename]]
    else:
        selected = list(files.values())

    is_markdown = any(f["filename"].lower().endswith((".md", ".markdown")) for f in selected)
    ext = ".md" if is_markdown else ".txt"

    title = args.title or (data.get("description") or "").strip() or Path(selected[0]["filename"]).stem
    author = args.author or (data.get("owner") or {}).get("login") or "GitHub Gist"
    slug = args.slug or slugify(Path(selected[0]["filename"]).stem if len(selected) == 1 else title)

    if len(selected) == 1:
        body = selected[0]["content"].rstrip() + "\n"
    else:
        parts = []
        for f in selected:
            heading = f"## {f['filename']}\n\n" if is_markdown else f"=== {f['filename']} ===\n\n"
            parts.append(heading + f["content"].rstrip())
        body = "\n\n".join(parts) + "\n"

    metadata = {
        "title": title,
        "topic": args.topic,
        "author": author,
        "origin": args.origin,
        "source": data.get("html_url") or f"https://gist.github.com/{gist_id}",
    }
    header = "---\n" + yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).strip() + "\n---\n"

    args.output_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.output_dir / f"{slug}{ext}"
    out_path.write_text(header + body, encoding="utf-8")
    print(f"Imported {out_path}")


if __name__ == "__main__":
    main()
