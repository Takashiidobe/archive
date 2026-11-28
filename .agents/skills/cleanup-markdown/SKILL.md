---
name: cleanup-markdown
description: >-
  Scan generated HTML posts in dist/posts/ against src/*.txt to find broken
  email/Markdown formatting (accidental <pre> splits, broken list continuations,
  mid-thread unparsed headers, collapsed ASCII diagrams) and fix them in
  format_email.py.
---

# Cleanup Markdown & Email Formatting

Use this skill to systematically find and fix formatting regressions across all
`src/*.txt` transcripts rendered by `format_email.py` into `dist/posts/*.html`.

## Workflow

1. **Ensure the build is up to date**
   ```sh
   make build
   ```

2. **Run the formatting audit script**
   ```sh
   .venv/bin/python3 .agents/skills/cleanup-markdown/scripts/audit_formatting.py
   ```
   Pass `--limit 20` (default) or `--category <name>` to focus on a specific issue type:
   - `single_line_pre`: 1-line `<pre class="post-pre">` sandwiched between `<p>`/`<li>`/`<blockquote>` (often an indented prose or list continuation line).
   - `unparsed_headers`: `<p>` containing `From:` + `Date:`/`Subject:` mid-thread (threads missing `<!-- horizontal-rule -->`).
   - `collapsed_diagram`: `<p>` or `<li>` containing ASCII-art/table signals (`+--`, `|   |`, `--->`, multiple `|`).
   - `short_ol_split`: `<ol>` with a single `<li>` or suspicious numeric wrap.

3. **Inspect flagged examples**
   For each high-count category, read the flagged lines in both `src/<slug>.txt` and
   `dist/posts/<slug>.html` to distinguish true bugs from intentional formatting
   (e.g., an indented sign-off like `\t\tLinus` or a 1-line shell command).

4. **Fix the root cause in `format_email.py` (or `styleless.css`)**
   Keep fixes general and heuristic-based—avoid per-file special cases.

5. **Mark posts as reviewed ("good enough")**
   Once a post looks clean (or remaining flags are false positives), mark it so future audits skip it:
   ```sh
   .venv/bin/python3 .agents/skills/cleanup-markdown/scripts/audit_formatting.py --mark-reviewed <slug> [<slug2> ...]
   ```
   This records slugs in `.agents/skills/cleanup-markdown/reviewed.txt`. Pass `--include-reviewed` to audit everything again.

6. **Rebuild and re-audit**
   ```sh
   make build && .venv/bin/python3 .agents/skills/cleanup-markdown/scripts/audit_formatting.py
   ```
   Confirm the targeted anomaly count drops without introducing new regressions.
