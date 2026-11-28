#!/usr/bin/env python3
"""Rank threads in an .mbox (or .mbox.gz) archive by discussion impact metrics."""

import argparse
import email
import email.utils
import gzip
import mailbox
import math
import re
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

import yaml

SUBJ_PREFIX_RE = re.compile(r"^(?:(?:re|fwd|fw)\s*:\s*)+", re.IGNORECASE)
MSG_ID_RE = re.compile(r"<[^>]+>")
SAFELINK_ANGLE_RE = re.compile(r"<https?://[^>\s]*safelinks\.protection\.outlook\.com/[^>]+>")
MAILTO_ANGLE_RE = re.compile(r"<mailto:[^>]+>")
SCRUBBED_ATTACH_RE = re.compile(
    r"(?ms)^(?:>\s*)*-{10,}\s*next part\s*-{10,}\r?\n(?:>\s*)*An HTML attachment was scrubbed\.\.\.\r?\n(?:>\s*)*URL:\s*<[^>]+>\s*"
)
MAILMAN_FOOTER_RE = re.compile(
    r"(?ms)^(?:>\s*)*_{20,}\r?\n(?:>\s*)*[^\n]*mailing list\r?\n(?:>\s*)*[^\n]*\r?\n(?:>\s*)*https?://[^\n]*/mailman/listinfo/[^\n]*\s*"
)


def clean_email_body(body):
    """Strip Mailman footers, scrubbed HTML attachment trailers, and Outlook SafeLinks."""
    body = SCRUBBED_ATTACH_RE.sub("", body)
    body = MAILMAN_FOOTER_RE.sub("", body)
    body = SAFELINK_ANGLE_RE.sub("", body)
    body = MAILTO_ANGLE_RE.sub("", body)
    return body.strip()


def normalize_subject(subject):
    if not subject:
        return "(no subject)"
    cleaned = " ".join(subject.split())
    return SUBJ_PREFIX_RE.sub("", cleaned).strip() or "(no subject)"


def extract_body(msg):
    """Extract plain-text body from an email.message.Message."""
    if msg.is_multipart():
        parts = []
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in (part.get("Content-Disposition") or "").lower():
                payload = part.get_payload(decode=True)
                if payload is not None:
                    charset = part.get_content_charset() or "utf-8"
                    parts.append(payload.decode(charset, errors="replace"))
        return "\n".join(parts)
    payload = msg.get_payload(decode=True)
    if payload is None:
        raw = msg.get_payload()
        return raw if isinstance(raw, str) else ""
    charset = msg.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace")


def count_prose_chars(body):
    """Count non-quoted, non-patch prose characters."""
    total = 0
    in_diff = False
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith(("diff --git ", "--- a/", "+++ b/")):
            in_diff = True
            continue
        if in_diff:
            if not stripped or stripped.startswith(("@@", "+", "-", " ")):
                continue
            in_diff = False
        if stripped.startswith((">", "|>")):
            continue
        total += len(stripped)
    return total


def open_mbox(path):
    """Open .mbox or .mbox.gz, returning (mbox_obj, temp_path_to_cleanup)."""
    if path.suffix == ".gz":
        tmp = tempfile.NamedTemporaryFile(suffix=".mbox", delete=False)
        with gzip.open(path, "rb") as src, tmp:
            shutil.copyfileobj(src, tmp)
        return mailbox.mbox(tmp.name), Path(tmp.name)
    return mailbox.mbox(str(path)), None


def group_threads(mbox):
    """Group messages into threads using References/In-Reply-To, with Subject fallback."""
    id_to_root = {}
    subj_to_root = {}
    threads = defaultdict(list)

    for idx, key in enumerate(mbox.iterkeys()):
        msg = email.message_from_bytes(mbox.get_bytes(key))
        msg_id = (msg.get("Message-ID") or "").strip()
        refs = MSG_ID_RE.findall(msg.get("References") or "")
        in_reply = MSG_ID_RE.findall(msg.get("In-Reply-To") or "")
        all_refs = refs + [r for r in in_reply if r not in refs]
        norm_subj = normalize_subject(msg.get("Subject") or "")

        root = None
        for ref in all_refs:
            if ref in id_to_root:
                root = id_to_root[ref]
                break
        if root is None and norm_subj != "(no subject)" and norm_subj in subj_to_root:
            root = subj_to_root[norm_subj]
        if root is None:
            root = msg_id or f"thread-{idx}"

        if msg_id:
            id_to_root[msg_id] = root
        for ref in all_refs:
            id_to_root.setdefault(ref, root)
        if norm_subj != "(no subject)":
            subj_to_root.setdefault(norm_subj, root)

        threads[root].append(msg)

    return threads


def score_thread(msgs, boost_authors):
    authors = set()
    prose_chars = 0
    dates = []
    has_boost = False

    for msg in msgs:
        from_hdr = msg.get("From") or ""
        name, addr = email.utils.parseaddr(from_hdr)
        # Pipermail rewrites From to "list at domain (Author via list)"
        if name:
            clean_name = re.sub(r"\s+via\s+\S+$", "", name).strip()
            author_key = clean_name.lower()
        else:
            author_key = (addr or from_hdr).lower()
        if author_key:
            authors.add(author_key)
        if boost_authors and any(b in from_hdr.lower() for b in boost_authors):
            has_boost = True
        prose_chars += count_prose_chars(extract_body(msg))
        if date_hdr := msg.get("Date"):
            dates.append(date_hdr.strip())

    msg_count = len(msgs)
    unique_authors = len(authors)
    score = unique_authors * math.sqrt(msg_count) * math.log1p(prose_chars / 500.0)
    if has_boost:
        score *= 1.5

    subject = normalize_subject(msgs[0].get("Subject") or "")
    return {
        "score": score,
        "msg_count": msg_count,
        "unique_authors": unique_authors,
        "prose_chars": prose_chars,
        "subject": subject,
        "first_date": dates[0] if dates else "",
        "msgs": msgs,
    }


def export_thread(thread_info, out_path, topic, origin):
    chunks = []
    for msg in thread_info["msgs"]:
        hdrs = []
        for field in ("From", "Newsgroups", "Subject", "Date", "Message-ID"):
            if val := (msg.get(field) or "").strip():
                hdrs.append(f"{field}: {' '.join(val.split())}")
        body = clean_email_body(extract_body(msg))
        chunks.append("\n".join(hdrs) + "\n\n" + body)

    metadata = {
        "title": thread_info["subject"],
        "topic": topic,
        "author": f"{thread_info['unique_authors']} participants",
        "origin": origin,
    }
    header = "---\n" + yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True).strip() + "\n---\n"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(header + "\n<!-- horizontal-rule -->\n\n".join(chunks) + "\n", encoding="utf-8")
    print(f"Exported {len(chunks)} messages to {out_path}")


def main():
    parser = argparse.ArgumentParser(description="Rank threads in an .mbox(.gz) file by discussion impact.")
    parser.add_argument("mbox_path", type=Path, help="Path to .mbox or .mbox.gz file")
    parser.add_argument("--top", type=int, default=20, help="Number of top threads to show (default: 20)")
    parser.add_argument("--min-msgs", type=int, default=3, help="Minimum messages per thread (default: 3)")
    parser.add_argument("--boost-author", action="append", default=[], help="Boost threads with matching author substring")
    parser.add_argument("--export-rank", type=int, help="Export the Nth ranked thread (1-based) to src/<slug>.txt")
    parser.add_argument("--slug", help="Output slug for --export-rank")
    parser.add_argument("--topic", default="Compilers", help="Topic metadata for --export-rank")
    parser.add_argument("--origin", default="comp.compilers", help="Origin metadata for --export-rank")
    parser.add_argument("--output-dir", type=Path, default=Path("src"), help="Output directory for --export-rank (default: src)")
    args = parser.parse_args()

    mbox, tmp_path = open_mbox(args.mbox_path)
    try:
        threads = group_threads(mbox)
    finally:
        mbox.close()
        if tmp_path and tmp_path.exists():
            tmp_path.unlink()

    boost = [b.lower() for b in args.boost_author]
    ranked = [
        score_thread(msgs, boost)
        for msgs in threads.values()
        if len(msgs) >= args.min_msgs
    ]
    ranked.sort(key=lambda t: t["score"], reverse=True)

    if args.export_rank:
        idx = args.export_rank - 1
        if idx < 0 or idx >= len(ranked):
            raise SystemExit(f"Rank {args.export_rank} out of range (1..{len(ranked)})")
        chosen = ranked[idx]
        slug = args.slug or re.sub(r"[^a-z0-9]+", "-", chosen["subject"].lower()).strip("-") or "thread"
        export_thread(chosen, args.output_dir / f"{slug}.txt", args.topic, args.origin)
        return

    print(f"Found {len(ranked)} threads with >= {args.min_msgs} messages. Top {min(args.top, len(ranked))}:\n")
    for rank, t in enumerate(ranked[: args.top], start=1):
        print(
            f"{rank:2d}. [score={t['score']:6.1f} | msgs={t['msg_count']:2d} | authors={t['unique_authors']:2d} | prose={t['prose_chars']:6d}] "
            f"{t['subject']} ({t['first_date']})"
        )


if __name__ == "__main__":
    main()
