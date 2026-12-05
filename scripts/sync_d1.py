"""Incrementally sync search/messages.json to Cloudflare D1 by diffing content_hash."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "search" / "messages.json"
TERMS_PATH = ROOT / "search" / "terms.json"
DIFF_SQL_PATH = ROOT / "search" / "diff.sql"
MAX_STMT_BYTES = 32_000
MAX_DELETE_CLAUSES = 40


def sql_quote(value):
    escaped = value.replace("\x00", "").replace("'", "''")
    escaped = re.sub(
        r"\b(BEGIN|COMMIT)\b",
        lambda m: f"{m.group(0)[:3]}' || '{m.group(0)[3:]}",
        escaped,
        flags=re.IGNORECASE,
    )
    return "'" + escaped + "'"


def wrangler_env():
    env = os.environ.copy()
    env.setdefault("XDG_CONFIG_HOME", str(ROOT / ".wrangler"))
    return env


def query_remote(db_name, target_flag, env, sql):
    cmd = ["wrangler", "d1", "execute", db_name, target_flag, "--json", "--command", sql]
    proc = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        if "no such column: content_hash" in err or "no such table:" in err:
            init_target = "init-db-remote" if target_flag == "--remote" else "init-db"
            print(
                f"D1 schema is out of date (missing content_hash, messages or terms). "
                f"Run `make {init_target}` once first.",
                file=sys.stderr,
            )
        else:
            print(err, file=sys.stderr)
        sys.exit(proc.returncode)
    return json.loads(proc.stdout)[0]["results"]


def fetch_remote_hashes(db_name, target_flag, env):
    """Query D1 for (slug, msg_num, content_hash) of all currently stored messages."""
    rows = query_remote(db_name, target_flag, env, "SELECT slug, msg_num, content_hash FROM messages")
    return {(row["slug"], int(row["msg_num"])): row["content_hash"] for row in rows}


def fetch_remote_terms(db_name, target_flag, env):
    rows = query_remote(db_name, target_flag, env, "SELECT term, doc_count FROM terms")
    return {row["term"]: int(row["doc_count"]) for row in rows}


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


def build_terms_diff_sql(to_delete, to_upsert):
    """Build batched DELETE and UPSERT statements for the fuzzy-match vocabulary."""
    lines = []

    def flush(template, items):
        if items:
            lines.append(template.format(", ".join(items)))
            items.clear()

    deletes = []
    delete_bytes = 0
    for term in to_delete:
        quoted = sql_quote(term)
        if deletes and delete_bytes + len(quoted) + 64 > MAX_STMT_BYTES:
            flush("DELETE FROM terms WHERE term IN ({});", deletes)
            delete_bytes = 0
        deletes.append(quoted)
        delete_bytes += len(quoted.encode("utf-8")) + 2
    flush("DELETE FROM terms WHERE term IN ({});", deletes)

    upsert = (
        "INSERT INTO terms (term, doc_count) VALUES {} "
        "ON CONFLICT(term) DO UPDATE SET doc_count=excluded.doc_count;"
    )
    rows = []
    row_bytes = 0
    for term, count in to_upsert:
        row = f"({sql_quote(term)}, {count})"
        if rows and row_bytes + len(row) + 128 > MAX_STMT_BYTES:
            flush(upsert, rows)
            row_bytes = 0
        rows.append(row)
        row_bytes += len(row.encode("utf-8")) + 2
    flush(upsert, rows)

    return lines


def build_diff_sql(to_delete, to_upsert, terms_to_delete=(), terms_to_upsert=()):
    """Build batched DELETE and UPSERT SQL statements for D1."""
    lines = []

    if to_delete:
        by_slug = {}
        for slug, msg_num in to_delete:
            by_slug.setdefault(slug, []).append(str(msg_num))

        batch = []
        batch_bytes = 0

        def flush_deletes():
            nonlocal batch_bytes
            if not batch:
                return
            lines.append("DELETE FROM messages WHERE " + " OR ".join(batch) + ";")
            batch.clear()
            batch_bytes = 0

        for slug, nums in by_slug.items():
            prefix = f"(slug = {sql_quote(slug)} AND msg_num IN ("
            suffix = "))"
            overhead = len(prefix.encode("utf-8")) + len(suffix.encode("utf-8")) + 4
            i = 0
            while i < len(nums):
                if batch and (
                    len(batch) >= MAX_DELETE_CLAUSES
                    or batch_bytes + overhead + len(nums[i]) > MAX_STMT_BYTES
                ):
                    flush_deletes()
                chunk = []
                chunk_bytes = overhead
                while i < len(nums):
                    item = nums[i]
                    item_bytes = len(item) + (2 if chunk else 0)
                    if chunk and batch_bytes + chunk_bytes + item_bytes > MAX_STMT_BYTES:
                        break
                    chunk.append(item)
                    chunk_bytes += item_bytes
                    i += 1
                if len(chunk) == 1:
                    clause = f"(slug = {sql_quote(slug)} AND msg_num = {chunk[0]})"
                else:
                    clause = f"{prefix}{', '.join(chunk)}{suffix}"
                batch.append(clause)
                batch_bytes += len(clause.encode("utf-8")) + 4
        flush_deletes()

    if to_upsert:
        cols = "(slug, msg_num, title, topic, author, origin, msg_author, msg_date, body, content_hash)"
        on_conflict = (
            " ON CONFLICT(slug, msg_num) DO UPDATE SET "
            "title=excluded.title, topic=excluded.topic, author=excluded.author, "
            "origin=excluded.origin, msg_author=excluded.msg_author, "
            "msg_date=excluded.msg_date, body=excluded.body, "
            "content_hash=excluded.content_hash"
        )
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

        def flush_upserts():
            if not batch:
                return
            values = ",\n".join(batch)
            lines.append(f"INSERT INTO messages {cols} VALUES\n{values}{on_conflict};")
            batch.clear()

        for msg in to_upsert:
            row_sql = format_row(msg, msg["body"])
            row_bytes = len(row_sql.encode("utf-8"))
            if row_bytes > MAX_STMT_BYTES:
                flush_upserts()
                batch_bytes = 0
                overhead = len(format_row(msg, "").encode("utf-8")) + len(on_conflict.encode("utf-8")) + 128
                body_chunks = chunk_sql_text(msg["body"], max(1024, MAX_STMT_BYTES - overhead))
                lines.append(f"INSERT INTO messages {cols} VALUES\n{format_row(msg, body_chunks[0])}{on_conflict};")
                where = f"slug = {sql_quote(msg['slug'])} AND msg_num = {msg['msg_num']}"
                for chunk in body_chunks[1:]:
                    lines.append(f"UPDATE messages SET body = body || {sql_quote(chunk)} WHERE {where};")
                continue
            if batch and batch_bytes + row_bytes > MAX_STMT_BYTES:
                flush_upserts()
                batch_bytes = 0
            batch.append(row_sql)
            batch_bytes += row_bytes
        flush_upserts()

    lines.extend(build_terms_diff_sql(terms_to_delete, terms_to_upsert))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--local", action="store_true", help="Sync local D1 (default)")
    target.add_argument("--remote", action="store_true", help="Sync remote D1")
    parser.add_argument("--db", default="archive-search", help="D1 database name")
    args = parser.parse_args()

    target_flag = "--remote" if args.remote else "--local"
    env = wrangler_env()

    local_messages = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    local_keys = {(m["slug"], int(m["msg_num"])) for m in local_messages}
    existing = fetch_remote_hashes(args.db, target_flag, env)

    to_delete = sorted(key for key in existing if key not in local_keys)
    to_upsert = [
        m for m in local_messages
        if existing.get((m["slug"], int(m["msg_num"]))) != m["content_hash"]
    ]

    local_terms = json.loads(TERMS_PATH.read_text(encoding="utf-8"))
    existing_terms = fetch_remote_terms(args.db, target_flag, env)
    terms_to_delete = sorted(term for term in existing_terms if term not in local_terms)
    terms_to_upsert = [
        (term, count) for term, count in local_terms.items()
        if existing_terms.get(term) != count
    ]

    if not (to_delete or to_upsert or terms_to_delete or terms_to_upsert):
        print(f"D1 is up to date (0 changes across {len(local_messages)} messages).")
        return

    print(
        f"Syncing D1 ({target_flag.lstrip('-')}): "
        f"{len(to_upsert)} upserted, {len(to_delete)} deleted, "
        f"{len(local_messages) - len(to_upsert)} unchanged; "
        f"terms: {len(terms_to_upsert)} upserted, {len(terms_to_delete)} deleted."
    )
    DIFF_SQL_PATH.write_text(
        build_diff_sql(to_delete, to_upsert, terms_to_delete, terms_to_upsert),
        encoding="utf-8",
    )

    cmd = ["wrangler", "d1", "execute", args.db, target_flag, f"--file={DIFF_SQL_PATH}", "-y"]
    proc = subprocess.run(cmd, cwd=ROOT, env=env)
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
