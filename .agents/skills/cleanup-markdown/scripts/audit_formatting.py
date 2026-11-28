import argparse
import re
from collections import Counter, defaultdict
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DIST_POSTS = ROOT / "dist" / "posts"
REVIEWED_FILE = Path(__file__).resolve().parents[1] / "reviewed.txt"

PRE_RE = re.compile(r'<pre class="post-pre">(.*?)</pre>', re.DOTALL)
P_RE = re.compile(r"<p>(.*?)</p>", re.DOTALL)
OL_RE = re.compile(r"<ol>\n(.*?)\n</ol>", re.DOTALL)
TAG_RE = re.compile(r"<[^>]+>")

DIAGRAM_HINT_RE = re.compile(r"(?:\+[-=]{2,}|[-=]{2,}\+|\|\s{2,}\||<[-=]{2,}|[-=]{2,}>)")
HEADER_HINT_RE = re.compile(r"\bFrom:\s+\S.*\b(?:Date|Subject|Newsgroups):\s+")


def strip_tags(html):
    return unescape(TAG_RE.sub("", html)).strip()


def audit_file(html_path):
    text = html_path.read_text(encoding="utf-8")
    slug = html_path.stem
    findings = []

    # 1. Single-line <pre class="post-pre"> that looks like prose/list continuation
    for m in PRE_RE.finditer(text):
        body = unescape(m.group(1))
        if "\n" not in body:
            stripped = body.strip()
            # Ignore short sign-offs, commands, or obvious diagram/code lines
            if (
                len(stripped) > 25
                and not stripped.startswith(("$", "#", "git ", "make ", "python", "http"))
                and not DIAGRAM_HINT_RE.search(stripped)
                and "|" not in stripped
                and ";" not in stripped
                and "\t" not in body
                and not stripped.endswith(":")
            ):
                findings.append(("single_line_pre", slug, stripped[:100]))

    # 2. Mid-thread unparsed headers inside <p>
    for m in P_RE.finditer(text):
        plain = strip_tags(m.group(1))
        if HEADER_HINT_RE.search(plain) and len(plain) < 500:
            findings.append(("unparsed_headers", slug, plain[:100]))
        if DIAGRAM_HINT_RE.search(plain) or plain.count("|") >= 3:
            findings.append(("collapsed_diagram", slug, plain[:100]))

    # 3. Single-item <ol> (often a numbered section heading or wrapped number)
    for m in OL_RE.finditer(text):
        items = re.findall(r"<li>(.*?)</li>", m.group(1), re.DOTALL)
        if len(items) == 1:
            plain = strip_tags(items[0])
            findings.append(("short_ol_split", slug, plain[:100]))

    return findings


def load_reviewed():
    if not REVIEWED_FILE.exists():
        return set()
    return {
        line.strip()
        for line in REVIEWED_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }


def mark_reviewed(slugs):
    existing = load_reviewed()
    updated = sorted(existing | set(slugs))
    REVIEWED_FILE.write_text("\n".join(updated) + "\n", encoding="utf-8")
    print(f"Marked {len(set(slugs))} post(s) reviewed ({len(updated)} total in {REVIEWED_FILE.name}).")


def main():
    parser = argparse.ArgumentParser(description="Audit formatted post HTML for anomalies.")
    parser.add_argument("--limit", type=int, default=15, help="Max examples per category")
    parser.add_argument("--category", type=str, default="", help="Filter to one category")
    parser.add_argument("--include-reviewed", action="store_true", help="Include posts in reviewed.txt")
    parser.add_argument("--mark-reviewed", nargs="+", metavar="SLUG", help="Mark slug(s) as good enough in reviewed.txt")
    args = parser.parse_args()

    if args.mark_reviewed:
        mark_reviewed(args.mark_reviewed)
        return

    if not DIST_POSTS.exists():
        raise SystemExit("dist/posts/ not found; run `make build` first.")

    reviewed = set() if args.include_reviewed else load_reviewed()
    counts = Counter()
    examples = defaultdict(list)
    skipped = 0

    for html_path in sorted(DIST_POSTS.glob("*.html")):
        if html_path.stem in reviewed:
            skipped += 1
            continue
        for cat, slug, sample in audit_file(html_path):
            if args.category and cat != args.category:
                continue
            counts[cat] += 1
            if len(examples[cat]) < args.limit:
                examples[cat].append((slug, sample))

    if skipped:
        print(f"(Skipped {skipped} reviewed post(s) listed in {REVIEWED_FILE.name})")

    if not counts:
        print("No anomalies found.")
        return

    print("Summary:")
    for cat, count in counts.most_common():
        print(f"  {cat}: {count}")

    for cat, _ in counts.most_common():
        print(f"\n[{cat}] (showing {len(examples[cat])} of {counts[cat]}):")
        for slug, sample in examples[cat]:
            print(f"  - {slug}: {sample!r}")


if __name__ == "__main__":
    main()
