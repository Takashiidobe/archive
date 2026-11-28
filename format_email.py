import re
from html import escape

BARE_URL_RE = re.compile(
    r'(?<![\w"\'=/])(https?://[^\s<>\[\]()]+(?:\([^\s<>\[\]()]*\)[^\s<>\[\]()]*)*)'
)

HEADER_RE = re.compile(
    r"^(From|Date|Sent|Subject|Newsgroups|Organization|Message-ID|Original-Message-ID|To|Cc|In-Reply-To|References|Reply-To|Sender|X-issue|Article):\s*(.*)$",
    re.IGNORECASE,
)

LIST_ITEM_RE = re.compile(r"^ {0,12}(?:([-*+]) (?! )|(\d+)[.)>] )(.*)$")
QUOTE_RE = re.compile(r"^ ?(?:\|>|>|\| (?!.*\|))( ?.*)$")
HR_LINE_RE = re.compile(r"^\s*(?:[-=_]{4,}|-{4,}\s*Original Message\s*-{4,})\s*$")
DIFF_START_RE = re.compile(r"^(?:diff --git |Index: |---\s+\S)")
DIFF_CONT_RE = re.compile(r"^(?:diff |index |--- |\+\+\+ |@@ |[+\- \\])")

BOX_DRAWING_RE = re.compile(r"[\u2500-\u257f]")
ASCII_DIAGRAM_RE = re.compile(
    r"(?:\+[-=]{2,}|[-=]{2,}\+|\|[-=]{2,}|[-=]{2,}\||<[-=]{2,}|[-=]{2,}>|/\s+\\|\\\s+/|\|\s+\|)"
)
DIFFSTAT_RE = re.compile(r"^\s*\S+\s+\|\s+\d+\s*[+-]*\s*$")
MULTI_COL_RE = re.compile(r"[^\s.?!,):] {3,}\S")
CODE_LINE_RE = re.compile(
    r"^\s*(?:[+-]\s*)?(?:#(?:include|define|ifdef|ifndef|endif)\b|struct\s+\w+\s*\{|\{\s*$|\}\s*;?\s*$|\$\s+\S|\S+\s+\S*[/:~@\]]\$\s+\S|(?:for|while|if|switch)\s*\([^)]+\)\s*\{?\s*$|else\s*(?:if\s*\([^)]+\)\s*)?\{|\}\s*else\b|;.*$|[%@][A-Za-z0-9_.$]+\s*=|attributes\s+#\d+\s*=|entry:\s*$|(?:store|ret|br|call|tail\s+call|define|declare)\b.*(?:[%@]|align\s+\d|void\b|i\d+\b)|[A-Za-z_][\w:*&<> ]+\s+\w+\s*\([^)]*\)\s*\{.*\})"
)


def linkify_and_escape(text):
    """Escape HTML and turn bare http(s) URLs into clickable links."""
    parts = []
    last = 0
    for m in BARE_URL_RE.finditer(text):
        url = m.group(1).rstrip(".,;:!?")
        parts.append(escape(text[last:m.start(1)]))
        escaped_url = escape(url, quote=True)
        parts.append(f'<a href="{escaped_url}">{escape(url)}</a>')
        last = m.start(1) + len(url)
    parts.append(escape(text[last:]))
    return "".join(parts)


def _has_strong_pre_signal(line):
    """Return True if a line has non-indentation diagram/table/code signals."""
    if not line.strip() or LIST_ITEM_RE.match(line):
        return False
    if "\t" in line:
        return True
    if BOX_DRAWING_RE.search(line) or ASCII_DIAGRAM_RE.search(line) or DIFFSTAT_RE.match(line):
        return True
    if line.count("|") >= 2:
        return True
    if MULTI_COL_RE.search(line):
        return True
    if CODE_LINE_RE.match(line):
        return True
    stripped = line.strip()
    if stripped.startswith(("+", "-")) and len(stripped) > 1 and stripped[1] in (" ", "\t", "#", "{", "}"):
        return True
    if stripped.endswith("\\") and (stripped.startswith(("+", "-")) or ";" in stripped or "{" in stripped):
        return True
    if stripped.endswith(";") and ("(" in stripped or "=" in stripped or "->" in stripped):
        return True
    return False


def _is_pre_line(line):
    """Return True if a single line has strong plain-text diagram/table/code signals."""
    if not line.strip() or LIST_ITEM_RE.match(line):
        return False
    return line.startswith("    ") or _has_strong_pre_signal(line)


def _strip_quote_prefix(line):
    m = QUOTE_RE.match(line)
    return m.group(1) if m else None


def _parse_headers(lines):
    """Extract leading RFC-style email headers and return (headers, remaining_lines)."""
    idx = 0
    while idx < len(lines) and (not lines[idx].strip() or lines[idx].startswith("# source:")):
        idx += 1

    headers = []
    scan = idx
    while scan < len(lines):
        line = lines[scan]
        if not line.strip():
            break
        m = HEADER_RE.match(line)
        if m:
            headers.append([m.group(1), m.group(2).strip()])
            scan += 1
        elif headers and line[0] in (" ", "\t"):
            headers[-1][1] = f"{headers[-1][1]} {line.strip()}".strip()
            scan += 1
        else:
            break

    if not headers:
        return [], lines[idx:]

    while scan < len(lines) and not lines[scan].strip():
        scan += 1
    return headers, lines[scan:]


def _split_signature(lines):
    """Split a trailing '-- ' Usenet/email signature if it is short."""
    for idx in range(len(lines) - 1, -1, -1):
        if lines[idx].rstrip() == "--" or lines[idx] == "-- ":
            tail = lines[idx + 1:]
            if len(tail) <= 15:
                return lines[:idx], tail
            break
    return lines, []


def _render_list(lines, start):
    """Render a contiguous bullet or numbered list starting at `start`."""
    first = LIST_ITEM_RE.match(lines[start])
    is_ordered = first.group(2) is not None
    tag = "ol" if is_ordered else "ul"
    items = []
    i = start

    while i < len(lines):
        m = LIST_ITEM_RE.match(lines[i])
        if not m or (m.group(2) is not None) != is_ordered:
            break
        if is_ordered and int(m.group(2)) > 20:
            break
        item_lines = [m.group(3).strip()]
        i += 1
        while i < len(lines):
            nxt = lines[i]
            if not nxt.strip():
                # Peek past a single blank line to see if the list continues.
                if i + 1 < len(lines) and LIST_ITEM_RE.match(lines[i + 1]):
                    nxt_m = LIST_ITEM_RE.match(lines[i + 1])
                    if (nxt_m.group(2) is not None) == is_ordered:
                        i += 1
                        break
                break
            if (
                LIST_ITEM_RE.match(nxt)
                or _strip_quote_prefix(nxt) is not None
                or _has_strong_pre_signal(nxt)
            ):
                break
            item_lines.append(nxt.strip())
            i += 1
        items.append(f"<li>{linkify_and_escape(' '.join(item_lines))}</li>")

    return f"<{tag}>\n" + "\n".join(items) + f"\n</{tag}>", i


def _looks_like_header_block(lines, start):
    """Return True if `lines[start:]` begins with 2+ consecutive email header lines."""
    count = 0
    i = start
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            break
        if HEADER_RE.match(line):
            count += 1
            i += 1
        elif count > 0 and line[0] in (" ", "\t"):
            i += 1
        else:
            break
    return count >= 2


def _format_blocks(lines):
    """Convert message body lines into HTML blocks, keeping diagrams/code in <pre>."""
    out = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        # 0. Mid-thread email header block (in files without <!-- horizontal-rule -->)
        if _looks_like_header_block(lines, i):
            hdrs = []
            while i < n and lines[i].strip():
                m = HEADER_RE.match(lines[i])
                if m:
                    hdrs.append([m.group(1), m.group(2).strip()])
                elif hdrs and lines[i][0] in (" ", "\t"):
                    hdrs[-1][1] = f"{hdrs[-1][1]} {lines[i].strip()}".strip()
                else:
                    break
                i += 1
            if hdrs:
                if out:
                    out.append("<hr>")
                header_items = "".join(
                    f"<dt>{escape(k)}</dt><dd>{linkify_and_escape(v)}</dd>"
                    for k, v in hdrs
                )
                out.append(f'<dl class="msg-headers">{header_items}</dl>')
                continue

        # 1. Quoted block (> ... or |> ...)
        if _strip_quote_prefix(line) is not None:
            inner = []
            while i < n:
                q = _strip_quote_prefix(lines[i])
                if q is not None:
                    inner.append(q)
                    i += 1
                else:
                    break
            out.append(f"<blockquote>\n{_format_blocks(inner)}\n</blockquote>")
            continue

        # 1b. Markdown-style fenced code block (``` ... ```)
        if line.lstrip().startswith("```"):
            fence_lines = []
            i += 1
            while i < n and not lines[i].lstrip().startswith("```"):
                fence_lines.append(lines[i])
                i += 1
            if i < n and lines[i].lstrip().startswith("```"):
                i += 1
            out.append(f'<pre class="post-pre">{escape(chr(10).join(fence_lines), quote=False)}</pre>')
            continue

        # 2. Diff / Patch block
        if DIFF_START_RE.match(line) and (
            not line.startswith("--- ")
            or (i + 1 < n and lines[i + 1].startswith("+++ "))
        ):
            diff_lines = []
            while i < n:
                cur = lines[i]
                if not cur.strip():
                    if i + 1 < n and DIFF_CONT_RE.match(lines[i + 1]):
                        diff_lines.append(cur)
                        i += 1
                        continue
                    break
                if DIFF_CONT_RE.match(cur) or DIFF_START_RE.match(cur):
                    diff_lines.append(cur)
                    i += 1
                else:
                    break
            out.append(f'<pre class="post-pre">{escape(chr(10).join(diff_lines), quote=False)}</pre>')
            continue

        # 3. Preformatted block (diagrams, ASCII tables, code, indented blocks)
        # A single 4-space-indented line without strong signals that flows into unindented prose
        # is a paragraph/quote indent (e.g. ">       When OS/360...\n>25 years ago..."), not <pre>.
        is_prose_indent_only = (
            _is_pre_line(line)
            and not _has_strong_pre_signal(line)
            and i + 1 < n
            and lines[i + 1].strip()
            and _strip_quote_prefix(lines[i + 1]) is None
            and not _is_pre_line(lines[i + 1])
            and not HR_LINE_RE.match(lines[i + 1])
            and not LIST_ITEM_RE.match(lines[i + 1])
        )
        if _is_pre_line(line) and not is_prose_indent_only:
            pre_lines = []
            while i < n:
                cur = lines[i]
                if not cur.strip():
                    # Keep blank lines inside a preformatted block if preformatting continues.
                    j = i + 1
                    while j < n and not lines[j].strip():
                        j += 1
                    if j < n and _strip_quote_prefix(lines[j]) is None and _is_pre_line(lines[j]):
                        pre_lines.append("")
                        i += 1
                        continue
                    break
                if _strip_quote_prefix(cur) is not None:
                    break
                open_parens = sum(l.count("(") - l.count(")") for l in pre_lines)
                if _is_pre_line(cur) or HR_LINE_RE.match(cur) or open_parens > 0 or pre_lines[-1].rstrip().endswith(","):
                    pre_lines.append(cur)
                    i += 1
                else:
                    break
            out.append(f'<pre class="post-pre">{escape(chr(10).join(pre_lines), quote=False)}</pre>')
            continue

        # 4. Standalone horizontal divider
        if HR_LINE_RE.match(line):
            out.append('<hr class="msg-sep">')
            i += 1
            continue

        # 5. Bullet or numbered list (only start numbered lists at small indices so wrapped numbers like '377.' don't trigger)
        list_m = LIST_ITEM_RE.match(line)
        if list_m and (list_m.group(2) is None or int(list_m.group(2)) <= 20):
            list_html, i = _render_list(lines, i)
            out.append(list_html)
            continue

        # 6. Flowing prose paragraph (always consume at least the current line)
        para_lines = [line.strip()]
        i += 1
        while i < n:
            cur = lines[i]
            if not cur.strip():
                break
            cur_list = LIST_ITEM_RE.match(cur)
            if (
                _strip_quote_prefix(cur) is not None
                or cur.lstrip().startswith("```")
                or _is_pre_line(cur)
                or HR_LINE_RE.match(cur)
                or _looks_like_header_block(lines, i)
                or (cur_list and (cur_list.group(2) is None or int(cur_list.group(2)) <= 20))
                or (DIFF_START_RE.match(cur) and (not cur.startswith("--- ") or (i + 1 < n and lines[i + 1].startswith("+++ "))))
            ):
                break
            para_lines.append(cur.strip())
            i += 1
        out.append(f"<p>{linkify_and_escape(' '.join(para_lines))}</p>")

    return "\n".join(out)


def format_email_message(raw_post):
    """Format a plain-text email/Usenet message into readable HTML."""
    normalized = raw_post.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    lines = normalized.splitlines()

    headers, body_lines = _parse_headers(lines)
    body_lines, sig_lines = _split_signature(body_lines)

    parts = []
    if headers:
        header_items = "".join(
            f"<dt>{escape(k)}</dt><dd>{linkify_and_escape(v)}</dd>"
            for k, v in headers
        )
        parts.append(f'<dl class="msg-headers">{header_items}</dl>')

    body_html = _format_blocks(body_lines)
    if body_html:
        parts.append(body_html)

    if sig_lines:
        sig_html = "<br>".join(linkify_and_escape(line.rstrip()) for line in sig_lines)
        parts.append(f'<div class="post-sig">-- <br>{sig_html}</div>')

    return "\n".join(parts)
