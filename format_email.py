from dataclasses import dataclass, field
from html import escape
import re
import textwrap

BARE_URL_RE = re.compile(
    r'(?<![\w"\'=/])(https?://[^\s<>\[\]()]+(?:\([^\s<>\[\]()]*\)[^\s<>\[\]()]*)*)'
)

HEADER_RE = re.compile(
    r"^(From|Date|Sent|Subject|Newsgroups|Organization|Message-ID|Original-Message-ID|To|Cc|In-Reply-To|References|Reply-To|Sender|User-Agent|X-Mailer|MIME-Version|Content-Type|X-issue|Article):\s*(.*)$",
    re.IGNORECASE,
)
MBOX_FROM_RE = re.compile(r"^From \S+ .*\b\d{4}$")

LIST_ITEM_RE = re.compile(r"^ {0,12}(?:([-*]) {1,3}(?! )|(\+) (?! )|(?:\((\d+)\)|(\d+)[.)>]) )(.*)$")
QUOTE_RE = re.compile(r"^ ?(?:\|>|>|\| (?!.*\|)|\|(?=[A-Za-z0-9\"'(\[]|$)(?!.*\|)) ?(.*)$")
HR_LINE_RE = re.compile(r"^\s*(?:[-=_]{4,}|-{4,}\s*Original Message\s*-{4,})\s*$")
DIFF_START_RE = re.compile(
    r"^(?:diff --git |Index: |---\s+\S|@@\s+-\d+|new file mode \d+|deleted file mode \d+|index [0-9a-f]+\.\.[0-9a-f]+|\[\.\.\.\s+\d+\s+diff lines omitted\s+\.\.\.\]$)"
)
DIFF_OMITTED_RE = re.compile(r"^\[\.\.\.\s+\d+\s+diff lines omitted\s+\.\.\.\]$")
DIFF_CONT_RE = re.compile(
    r"^(?:diff |index |--- |\+\+\+ |@@ |new file mode |deleted file mode |old mode |new mode |similarity index |rename (?:from|to) |[+\- \\]|\[\.\.\.\s+\d+\s+diff lines omitted)"
)

BOX_DRAWING_RE = re.compile(r"[\u2500-\u257f]")
ASCII_DIAGRAM_RE = re.compile(
    r"(?:\+[-=]{2,}|[-=]{2,}\+|\|[-=]{2,}|[-=]{2,}\||<[-=]{2,}|[-=]{2,}>|/\s+\\|\\\s+/|\|\s+\|)"
)
DIFFSTAT_RE = re.compile(
    r"^\s*(?:\S+\s+\|\s+\d+\s*[+-]*|\d+\s+files?\s+changed,\s+.*|(?:create|delete)\s+mode\s+\d+\s+\S+)$"
)
MULTI_COL_RE = re.compile(r"[^\s.?!,):] {3,}\S")
HEX_ADDR_RE = re.compile(r"0x[0-9a-fA-F]{6,}")
DMESG_RE = re.compile(r"^\[\s*\d+\.\d+\]")
PSQL_PROMPT_RE = re.compile(r"^\s*[\w.-]+(?:=[#>]|[-('\"$]#)\s+\S")
PSQL_TABLE_SEP_RE = re.compile(r"^\s*(?:-\[\s*RECORD\s+\d+\s*\]-*)?-{2,}(?:\+-{2,})+\s*$")
PSQL_ONE_COL_SEP_RE = re.compile(r"^\s*-{3,}\s*$")
PSQL_ROW_COUNT_RE = re.compile(r"^\(\d+\s+rows?\)$")
EXPLAIN_LINE_RE = re.compile(
    r"(?:\(cost=\d+\.\d+\.\.\d+\.\d+|rows=\d+\s+width=\d+\)|\(actual time=\d+\.\d+|^\s*->\s+\S|^\s*(?:Planning|Execution)\s+[Tt]ime:\s+\d+|^\(\d+\s+rows?\)$|^\s+(?:Sort Key|Presorted Key|Group Key|Grouping Sets|Output|Filter|Join Filter|One-Time Filter|Hash Cond|Merge Cond|Index Cond|Recheck Cond|TID Cond|Order By|Function Call|Disabled(?: Nodes?)?|Buffers|I/O Timings|Buckets|Batches|Heap Fetches|Rows Removed by [\w ]+|Workers(?: Planned| Launched)?|InitPlan|SubPlan|CTE)\b|^(?:Disabled Planner Settings|Disabled Node Violations|Settings):)"
)
SQL_LINE_RE = re.compile(
    r"^\s*(?:SELECT\s+(?:\*|[\w.\"'`]+\s*(?:,|FROM\b)|[a-z_]\w*\s*\([^)]*\)(?:\s*(?:,|FROM\b|;|\s+AS\b)))|INSERT\s+INTO\s+|UPDATE\s+[\w.\"]+\s+SET\s+|DELETE\s+FROM\s+|CREATE\s+(?:OR\s+REPLACE\s+)?(?:TABLE|INDEX|UNIQUE\s+INDEX|VIEW|MATERIALIZED\s+VIEW|FUNCTION|PROCEDURE|TRIGGER|TYPE|SCHEMA|EXTENSION|DOMAIN|SEQUENCE|AGGREGATE|OPERATOR|ROLE|USER|POLICY|RULE|STATISTICS|PUBLICATION|SUBSCRIPTION)\b|ALTER\s+(?:TABLE|INDEX|SYSTEM|DATABASE|FUNCTION|VIEW|TYPE|SCHEMA|SEQUENCE|ROLE|USER)\b|DROP\s+(?:TABLE|INDEX|VIEW|MATERIALIZED\s+VIEW|FUNCTION|PROCEDURE|TRIGGER|TYPE|SCHEMA|EXTENSION)\b|EXPLAIN\s+(?:ANALYZE|VERBOSE|\(|SELECT|INSERT|UPDATE|DELETE|WITH)\b|WITH\s+(?:RECURSIVE\s+)?\w+\s+(?:AS\b|\()|VALUES\s*\(|\(\s*SELECT\s+|(?:UNION|INTERSECT|EXCEPT)(?:\s+ALL)?\s*$|DO\s+\$[A-Za-z_]*\$|SET\s+(?:LOCAL\s+|SESSION\s+)?[\w.]+\s*(?:=|TO)\s*\S|(?:BEGIN|COMMIT|ROLLBACK)(?:\s+(?:TRANSACTION|WORK))?\s*;)",
    re.IGNORECASE,
)
_DOLLAR_QUOTE_RE = re.compile(r"\$[A-Za-z_]*\$")
_SQL_UPPER_KW_RE = re.compile(
    r"^\s*(?:FROM|WHERE|AND|OR|GROUP\s+BY|ORDER\s+BY|HAVING|LIMIT|OFFSET|FETCH|FOR\s+(?:UPDATE|SHARE|NO\s+KEY|KEY)|WINDOW|(?:(?:INNER|LEFT|RIGHT|FULL|CROSS|NATURAL)\s+)?(?:OUTER\s+)?JOIN|ON|USING|UNION|INTERSECT|EXCEPT|RETURNING|INTO|VALUES|SET|AS|WHEN|THEN|ELSE|ELSIF|CASE|END(?:\s+(?:IF|LOOP|CASE))?|RETURNS|LANGUAGE\s+\w+|IMMUTABLE|STABLE|VOLATILE|STRICT|SECURITY\s+(?:DEFINER|INVOKER)|PARALLEL\s+(?:SAFE|UNSAFE|RESTRICTED)|COST\s+\d+|ROWS\s+\d+|DECLARE|BEGIN|PERFORM|RETURN|RAISE|IF|LOOP|WHILE|FOR|FOREACH|EXIT|CONTINUE|EXCEPTION|EXECUTE|OPEN|CLOSE|GET\s+DIAGNOSTICS|NULL\s*;)\b"
)
_SQL_LOWER_KW_RE = re.compile(
    r"^\s+(?:from|where|and|or|group\s+by|order\s+by|having|limit|offset|fetch|for\s+(?:update|share|no\s+key|key)|window|(?:(?:inner|left|right|full|cross|natural)\s+)?(?:outer\s+)?join|on|using|union|intersect|except|returning|into|values|set|as|when|then|else|elsif|case|end(?:\s+(?:if|loop|case))?|returns|language\s+\w+|immutable|stable|volatile|strict|security\s+(?:definer|invoker)|parallel\s+(?:safe|unsafe|restricted)|cost\s+\d+|rows\s+\d+|declare|begin|perform|return|raise|if|loop|while|for|foreach|exit|continue|exception|execute|open|close|get\s+diagnostics|null\s*;)\b",
    re.IGNORECASE,
)
_SQL_UNAMBIGUOUS_KW_RE = re.compile(
    r"^\s*(?:RETURNS\s+\w+|LANGUAGE\s+\w+|DECLARE\b|PERFORM\b|ELSIF\b|FOREACH\b|RETURNING\b|GROUP\s+BY\b|ORDER\s+BY\b|(?:INNER|LEFT|RIGHT|FULL|CROSS)\s+JOIN\b|\$[A-Za-z_]*\$)",
    re.IGNORECASE,
)
_PSQL_TAG_RE = re.compile(
    r"^(?:SET|RESET|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE|CREATE \w+(?: \w+)?|DROP \w+(?: \w+)?|ALTER \w+(?: \w+)?|INSERT \d+ \d+|UPDATE \d+|DELETE \d+|SELECT \d+|COPY \d+|MOVE \d+|FETCH \d+|VACUUM|ANALYZE|EXPLAIN|GRANT|REVOKE|TRUNCATE|COMMENT|DO)$"
)
_PG_MSG_RE = re.compile(r"^(?:DEBUG|INFO|NOTICE|WARNING|ERROR|FATAL|PANIC|DETAIL|HINT|CONTEXT|STATEMENT|QUERY|LINE \d+):\s+")
LOG_OR_DIAG_RE = re.compile(
    r"(?:^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?\b|^[\w./-]+:\d+(?::\d+)?:\s+(?:runtime error|fatal error|error|warning|note):|^[\w./-]+:\s*line\s+\d+:|^SUMMARY:\s+\w+Sanitizer:|^[a-z_]\w*\([^)]*\)\s*=\s*-?\d+\b|^\+\+\+\s+exited\s+with\s+\d+\s+\+\+\+|^GPL Ghostscript \d)"
)
SHELL_LINE_RE = re.compile(
    r"^\s*(?:(?:[A-Za-z_]\w*=(?:'[^']*'|\"[^\"]*\")\s+)+[A-Za-z_./~-]\S*|\(?(?:for\s+\w+\s+in\b.*;\s*do\b|while\s+.*;\s*do\b)|GS(?:<\d+>|>)[\s*])"
)
POSTSCRIPT_LINE_RE = re.compile(
    r"^\s*(?:/[A-Za-z_][\w.-]*\s+.*(?:\bdef\b|\{)|[a-z_]\w*\s+/[A-Za-z_][\w.-]*\s*\{|\}\s+(?:put|def|bind|if|ifelse|repeat|for)\b)"
)
INDENT_RE = re.compile(r"^( {4,})\S")
CODE_LINE_RE = re.compile(
    r"^\s*(?:[+-]\s*)?(?:#(?:include|define|ifdef|ifndef|endif)\b|struct\s+\w+\s*\{|\{\s*$|\}\s*;?\s*$|\$\s+\S|%\s+\S|[\w.-]+=[#>]\s+\S|\S+\s+\S*[/:~@\].0-9-]\$\s+\S|(?:for|while|if|switch)\s*\([^)]+\)\s*\{?\s*$|if\s+test\s+.*(?:;|then)|else\s*(?:if\s*\([^)]+\)\s*)?\{|\}\s*else\b|;.*$|[%@][A-Za-z0-9_.$]+\s*=|attributes\s+#\d+\s*=|entry:\s*$|(?:store|ret|br|call|tail\s+call|define|declare)\b.*(?:[%@]|align\s+\d|void\b|i\d+\b)|[A-Za-z_][\w:*&<> ]+\s+\w+\s*\([^)]*\)\s*\{.*\})"
)


# --- AST Node Definitions ---


@dataclass
class HeaderBlock:
    headers: list[list[str]]
    is_leading: bool = False


@dataclass
class QuoteBlock:
    children: list


@dataclass
class PreBlock:
    lines: list[str]
    lang: str | None = None


@dataclass
class DiffBlock:
    lines: list[str]


@dataclass
class HrBlock:
    pass


@dataclass
class ListItem:
    blocks: list = field(default_factory=list)


@dataclass
class ListBlock:
    ordered: bool
    items: list[ListItem]


@dataclass
class ParagraphBlock:
    lines: list[str]


# --- Text & Signal Helpers ---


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


def _list_match(line):
    """Match a list item and return (is_ordered, order_num, text) or None."""
    m = LIST_ITEM_RE.match(line)
    if not m:
        return None
    num_str = m.group(3) or m.group(4)
    if num_str is not None:
        num = int(num_str)
        if num > 20:
            return None
        return True, num, m.group(5)
    return False, None, m.group(5)


def _strip_quote_prefix(line):
    m = QUOTE_RE.match(line)
    return m.group(1) if m else None


_CONTROL_KW_RE = re.compile(r"^(?:else\s+if|if|while|for|switch|catch|synchronized)\s*\(")
_NUMBERED_LINE_RE = re.compile(r"^\s*\d+:\s+(.*)$")
_RISCV_REG = r"(?:x(?:[12]?\d|3[01])|a[0-7]|s(?:[0-9]|1[01])|t[0-6]|f(?:t\d+|a[0-7]|s\d+)|zero|ra|sp|gp|tp|fp)"
_MIPS_REG = r"\$(?:\d+|zero|at|v[01]|a[0-3]|t\d|s[0-8]|k[01]|gp|sp|fp|ra|f\d+)"
_SPARC_REG = r"%(?:[gilo][0-7]|f\d+|fp|sp|y)"
_PPC_REG = r"(?:f\d+|cr[0-7]|ctr|xer)"
_ASM_REG = (
    rf"(?:{_RISCV_REG}|{_MIPS_REG}|{_SPARC_REG}|{_PPC_REG}|[wxvdqsbh][0-9]+(?:\.\d*[bhsd])?|[wx]zr|lr|"
    r"%?(?:[re]?(?:ax|bx|cx|dx|si|di|bp|sp|ip)|r\d+[dwb]?|[xyz]mm\d+|[abcd][lh]))"
)
_ASM_OPERANDS = re.compile(rf"(?<![\w.]){_ASM_REG}(?![\w.])", re.I)
_ASM_INSN = re.compile(r"[a-z][\w.]*\s+([%$#\w.,:+*()\[\]!@ -]+?)(?:\s+(?://|;|#\s|!\s).*)?$", re.I)
_ASM_DIRECTIVE = re.compile(r"\.(?:globl|global|type|size|text|align|p2align|section|cfi_\w+)\b")
_FILE_MARKER = re.compile(r"={3,}\s+[\w./+-]+\.(\w+)\s+={3,}$")
_FILE_LANG = {"c": "c", "h": "c", "cc": "cpp", "cpp": "cpp", "hpp": "cpp",
              "rs": "rust", "hs": "haskell", "ll": "llvm", "s": "asm", "sh": "bash"}
_RUST_START = re.compile(r"(?:pub\s+)?(?:async\s+)?fn\s+\w+\s*\(|(?:let\s+(?:mut\s+)?\w+\s*[:=]|impl\b.*\{|use\s+\w+::)")
_CPP_START = re.compile(r"(?:template\s*<|(?:class|namespace)\s+\w+.*\{|.*\bstd::\w+.*[;{]$)")
_C_START = re.compile(r"(?:#\s*(?:define|include|ifn?def|endif)\b|[\w:*&<>]+(?:\s+[\w:*&<>]+)+\s*\([^;]*\)\s*\{$|(?:struct|enum)\s+\w+\s*\{)")
_SHELL_PROMPT = re.compile(r"\$\s+\S")
_SHELL_ARGS = re.compile(r"(?:[\w./+-]+\s+)?-{1,2}[A-Za-z][\w-]*(?:=|\s|$)")
_HS_EQUATION = re.compile(r"[a-z_]\w*(?:\s+[\w'()]+)*\s+=\s+\S")


def _assembly_line(line):
    if _ASM_DIRECTIVE.match(line):
        return True
    m = _ASM_INSN.fullmatch(line)
    if not m or not _ASM_OPERANDS.search(m[1]) or len(_STOPWORD_RE.findall(m[1])) >= 2:
        return False
    bare_words = [w for w in re.split(r"[\s,]+", m[1]) if re.fullmatch(r"[A-Za-z]{2,}", w)
                  and not _ASM_OPERANDS.fullmatch(w)]
    if len(bare_words) >= 3:
        return False
    if "," in m[1]:
        return any(_ASM_OPERANDS.fullmatch(part.strip()) for part in m[1].split(","))
    return bool(re.match(r"(?:push[qwl]?|pop[qwl]?|inc[qwl]?|dec[qwl]?|br|blr|jr|jalr|ret)\s", line, re.I))


def _passage_language(line):
    if _SHELL_PROMPT.match(line) or SHELL_LINE_RE.match(line):
        return "bash"
    if _LLVM_HINT_RE.match(line):
        return "llvm"
    if _RUST_START.match(line):
        return "rust"
    if _CPP_START.match(line):
        return "cpp"
    if _C_START.match(line):
        return "c"
    if re.match(r"(?:[a-z_][\w']*\s+::\s+\S|newtype\s+[A-Z]|deriving\s*\(|--\s*\|)", line):
        return "haskell"
    if _assembly_line(line):
        return "asm"
    return None


def _continues_passage(lang, line):
    if lang in ("asm", "bash"):
        if (_assembly_line(line) or _ASM_LABEL_RE.fullmatch(line)
                or re.fullmatch(r"(?:j[a-z]*|b(?:l|\.\w+)?|callq?)\s+[.\w$]+", line, re.I)
                or line in {"ret", "nop", "leave", "syscall"}):
            return True
        return lang == "bash" and (_SHELL_ARGS.match(line) or _SHELL_PROMPT.match(line)
                                   or SHELL_LINE_RE.match(line) or line in {"done", "fi"})
    if lang == "llvm":
        return _LLVM_HINT_RE.match(line) or CODE_LINE_RE.match(line) or _ASM_LABEL_RE.fullmatch(line)
    if lang == "haskell":
        return _HS_EQUATION.match(line) or line.startswith(("| ", "where ", "-- ")) or line == "where"
    return (line.endswith((";", "{", "}", "};", ",")) or line.startswith(("//", "/*", "*/"))
            or _C_START.match(line) or _CPP_START.match(line) or _RUST_START.match(line))


_ASM_LABEL_RE = re.compile(r"^\s*(?:[\w.$]+):\s*$")
_FILENAME_LABEL_RE = re.compile(
    r"^\s*[\w./-]+\.(?:c|h|cc|cpp|hpp|rs|go|py|java|js|ts|sh|sql):\s*$"
)


def _is_control_header(stripped):
    """Return True if stripped is a control-flow header like if/for/while(...) [{]."""
    m = _CONTROL_KW_RE.match(stripped)
    if not m:
        return False
    depth = 0
    in_quote = None
    escaped = False
    end_idx = -1
    for i in range(m.end() - 1, len(stripped)):
        ch = stripped[i]
        if escaped:
            escaped = False
            continue
        if in_quote:
            if ch == "\\":
                escaped = True
            elif ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"'):
            in_quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                end_idx = i
                break
    if end_idx == -1:
        return False
    rest = stripped[end_idx + 1:].strip()
    if not rest or rest == "{":
        return True
    if rest.startswith(("//", "/*")):
        return True
    if rest.startswith("{") and rest[1:].strip().startswith(("//", "/*")):
        return True
    return False


def _has_strong_pre_signal(line):
    """Return True if a single line has diagram, table, log, or code signals."""
    if not line.strip() or _list_match(line) is not None:
        return False
    if "\t" in line:
        return True
    if BOX_DRAWING_RE.search(line) or ASCII_DIAGRAM_RE.search(line) or DIFFSTAT_RE.match(line):
        return True
    if line.count("|") >= 2:
        return True
    if (
        MULTI_COL_RE.search(line)
        or DMESG_RE.match(line)
        or EXPLAIN_LINE_RE.search(line)
        or PSQL_PROMPT_RE.match(line)
        or SQL_LINE_RE.match(line)
        or LOG_OR_DIAG_RE.match(line)
        or SHELL_LINE_RE.match(line)
        or POSTSCRIPT_LINE_RE.match(line)
        or CODE_LINE_RE.match(line)
    ):
        return True
    stripped = line.strip()
    if _is_control_header(stripped):
        return True
    if re.match(r"^(?:[)}\]]+|return(?:\s+[^;]+)?|break|continue|goto\s+\w+|throw\s+[^;]+);\s*(?://.*|/\*.*\*/)?$", stripped):
        return True
    if "///<" in stripped:
        return True
    if stripped.startswith(("+", "-")) and len(stripped) > 1 and stripped[1] in (" ", "\t", "#", "{", "}"):
        return True
    if stripped.endswith("\\") and (stripped.startswith(("+", "-")) or ";" in stripped or "{" in stripped):
        return True
    no_comment = re.sub(r"\s+(?://.*|/\*.*\*/)$", "", stripped)
    if no_comment.endswith(";") and ("(" in no_comment or "=" in no_comment or "->" in no_comment or "[" in no_comment):
        return True
    num_m = _NUMBERED_LINE_RE.match(line)
    if num_m and _has_strong_pre_signal(num_m.group(1)):
        return True
    return False


_DECLARATION_HEAD = re.compile(r"(?:[\w:<>*&]+(?:\s*\[\s*\])*\s+)+[\w:~]+\s*\(")
_C_DELIMITERS = re.compile(r"""//.*|/\*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[(){};]""")
_BODY_OPENER = re.compile(r"^\s*\{(?:\s*$|.*\}\s*;?\s*$)")


_CODE_ENTER = 4
_CODE_STAY = 2
_PROSE_RUN = re.compile(r"\b[A-Za-z]{2,}(?:[ ,]+[A-Za-z]{2,}){3,}\b")
_CODE_EXPRESSION = re.compile(r"(?:\w\s*(?:->|::|==|!=|:=|\+=|=(?!=))\s*\S|\b\w+\([^()]*\)\s*;?$)")


def _code_score(raw, lang=None):
    line = raw.strip()
    if not line:
        return 0
    if _passage_language(line):
        return _CODE_ENTER
    if _DECLARATION_HEAD.match(line) and not _PROSE_RUN.search(line):
        return 3
    if _PROSE_RUN.search(line) and not line.startswith(("//", "/*", "-- ")):
        return 0
    score = int(raw[:1].isspace())
    if (_BODY_OPENER.match(line) or _CODE_EXPRESSION.search(line)
            or line.endswith((";", "{", "}", ")")) or re.match(r"throws\s+[A-Z]", line)):
        score += 2
    if lang and _continues_passage(lang, line):
        score = max(score, _CODE_STAY)
    return score


def _is_indented_prose(sublines):
    """Classify a contiguous blank-separated indented sub-block as prose vs code/data."""
    if not sublines:
        return False
    for l in sublines:
        if not re.match(r"^ {4,12}\S", l):
            return False
        if _has_strong_pre_signal(l) or _list_match(l) is not None or HR_LINE_RE.match(l):
            return False
        if HEADER_RE.match(l.lstrip()) or HEX_ADDR_RE.search(l):
            return False
    stripped = [l.strip() for l in sublines]
    if _DECLARATION_HEAD.match(stripped[0]) and any(_BODY_OPENER.match(s) for s in stripped[1:]):
        return False
    word_counts = [len(s.split()) for s in stripped]
    if len(sublines) == 1:
        s = stripped[0]
        return word_counts[0] >= 5 and (s[-1] in ".?!,:" or len(s) >= 45) and not re.search(r"[={}\[\]]", s)
    avg_words = sum(word_counts) / len(word_counts)
    max_len = max(len(s) for s in stripped)
    return avg_words >= 5.0 and max_len >= 45


_JOIN_PENALTY = 3.0
_STOPWORD_RE = re.compile(
    r"\b(?:[Tt]he|[Aa]n?|[Ii]s|are|was|of|to|[Ii]n|[Tt]hat|[Ii]t|[Ww]e|[Yy]ou|I|[Tt]his|and|or|[Bb]ut|[Ii]f|for"
    r"|with|as|on|at|by|be|not|can|would|should|will|from|[Ss]o|[Ww]hen|[Ww]hat|which|there|has|have|just|also)\b"
)
_CODE_LABEL_RE = re.compile(r"(?:case\s+.+|default|public|private|protected|[A-Za-z_]\w*):")
_CODE_TOKEN_RE = re.compile(r"(?:[%@][\w.\"]|\b0x[0-9a-fA-F]+|/\*|\*/|//|->|::|==|!=|[{}\[\];])")
_COMMENT_LINE_RE = re.compile(r"\s*(?://|/\*|;|#\s)")
_LABEL_CANDIDATE_RE = re.compile(r"[%.$]?[A-Za-z_][\w.$]*(?:\([^()]*\))?:")
_INTRO_WORD_RE = re.compile(
    r"(?:e\.g\.?|i\.e\.?|eg|ie|consider|given|pros|cons|never|note|see|like|becomes|gives|yields|into|then|thus"
    r"|where|output|result|before|after|versus|vs|example|instead|says|wrote|follows|below|above|here)"
)
_IR_INSTRUCTION_RE = re.compile(r"(?:%[\w.]+\s*=\s*[a-z]|(?:ret|br|switch|unreachable|resume|store|call)\b)")
_TYPE_HEAD_RE = re.compile(r"(?:else|do|try|(?:typedef\s+)?(?:struct|union|enum|class)\s+\w+.*|template\s*<.*)")


def _code_affinity(raw):
    """Signed evidence that a paragraph line belongs to adjacent code."""
    s = raw.strip()
    if re.fullmatch(r"[. ]+", s):
        return 0.0
    if s.startswith(("//", "/*", "*/", "* ")):
        return 0.5
    is_label = _CODE_LABEL_RE.fullmatch(s) and not _STOPWORD_RE.fullmatch(s[:-1])
    if not re.search(r"[;{}]", s) and (s.rstrip(")\"'").endswith((".", "?", "!")) or (
            s.endswith(":") and not s.endswith("::") and not is_label)):
        return -10.0
    score = _code_score(raw)
    stopwords = len(_STOPWORD_RE.findall(s))
    code_tokens = _CODE_TOKEN_RE.search(s)
    if stopwords >= 2 and score < _CODE_ENTER:
        return -2.0 if code_tokens and stopwords == 2 else -6.5 if code_tokens else -8.0
    if score >= _CODE_STAY:
        return score - 1.0
    if stopwords:
        return 0.0 if code_tokens else -4.0
    if _TYPE_HEAD_RE.fullmatch(s):
        return 1.0
    if re.search(r"\b__\w+", s) or _C_HINT_RE.search(s) or re.search(r"\w\(", s):
        return 1.0
    return 0.5 if code_tokens else -3.5


def _is_code_label(s, following):
    name = s[:-1]
    if (not _LABEL_CANDIDATE_RE.fullmatch(s) or _STOPWORD_RE.fullmatch(name) or _INTRO_WORD_RE.fullmatch(name)
            or re.fullmatch(r"[A-Z][a-z]+", name) or not following):
        return False
    if any(_continues_passage("asm", n.strip()) or _LLVM_HINT_RE.match(n) or _IR_INSTRUCTION_RE.match(n.strip())
           for n in following):
        return True
    nxt = following[0]
    return bool(re.search(r"[_.$\d]", s) and nxt[:1].isspace() and _code_score(nxt) >= _CODE_STAY)


def _merged_code_lang(lines, langs):
    known = [lang for lang in langs if lang]
    specific = next((lang for lang in known if lang != "text"), None)
    return specific or _detect_code_language(lines) or (known[0] if known else None)


@dataclass(eq=False)
class _Span:
    block: object
    start: int
    end: int
    role: str


def _is_wrap_continuation(prev, cur, lenient=False):
    """Return True if unquoted cur is the re-wrapped tail of quoted line prev."""
    if not cur.strip() or not prev.strip():
        return False
    if prev.rstrip().endswith("<"):
        return True
    if (cur[:1].isspace() or "\t" in prev or prev.rstrip().endswith((".", "?", "!", ":", ">", ")", ";", "{", "}"))
            or re.fullmatch(r"[<\[][\w. ]*[>\]]", cur.strip()) or _list_match(cur) is not None
            or HEADER_RE.match(cur) or HR_LINE_RE.match(cur) or cur.startswith("```")):
        return False
    width = 68 if lenient else 78
    return len(prev.rstrip()) + 1 + len(cur.split()[0]) >= width


def _unclosed_dollar_quote(lines):
    """Return the active PostgreSQL dollar-quote delimiter (e.g. '$$'), or None."""
    active = None
    for line in lines:
        for m in _DOLLAR_QUOTE_RE.finditer(line):
            tag = m.group(0)
            if active is None:
                active = tag
            elif tag == active:
                active = None
    return active


def _is_sql_continuation(cur):
    """Return True if cur looks like a continuation line of a SQL/PLpgSQL statement."""
    if _SQL_UPPER_KW_RE.match(cur) or _SQL_UNAMBIGUOUS_KW_RE.match(cur):
        return True
    if _SQL_LOWER_KW_RE.match(cur) and not cur.rstrip().endswith((".", "?", "!")):
        return True
    if re.match(r"^\s*--\s+\S", cur):
        return True
    return False


def _split_signature(lines):
    """Split a trailing '-- ' Usenet/email signature if it is short."""
    for idx in range(len(lines) - 1, -1, -1):
        if lines[idx].rstrip() == "--" or lines[idx] == "-- ":
            tail = lines[idx + 1:]
            if len(tail) <= 15:
                return lines[:idx], tail
            break
    return lines, []


# --- Recursive Descent Parser with Lookahead ---


class EmailParser:
    """Recursive descent parser for plain-text email/Usenet threads."""

    def __init__(self, lines):
        self.lines = lines
        self.pos = 0
        self.n = len(lines)

    def eof(self):
        return self.pos >= self.n

    def peek(self, offset=0):
        idx = self.pos + offset
        return self.lines[idx] if 0 <= idx < self.n else None

    def advance(self):
        line = self.lines[self.pos]
        self.pos += 1
        return line

    def skip_blank_lines(self):
        while not self.eof() and not self.peek().strip():
            self.advance()

    # --- Lookahead Predicates ---

    def _next_nonblank_offset(self, start_offset=0):
        off = start_offset
        while (line := self.peek(off)) is not None:
            if line.strip():
                return off
            off += 1
        return None

    def _looks_like_header_block(self, offset=0):
        off = offset
        if self.peek(off) is not None and MBOX_FROM_RE.match(self.peek(off)):
            off += 1
        count = 0
        while (line := self.peek(off)) is not None and line.strip():
            if HEADER_RE.match(line):
                count += 1
            elif count > 0 and line[0] in (" ", "\t"):
                if HEADER_RE.match(line.lstrip()):
                    count += 1
            else:
                break
            off += 1
        return count >= 2

    def _is_diff_line_strict(self, line):
        """Return True if a line is an unambiguous +/-/@@/header diff line."""
        if line is None:
            return False
        if DIFF_START_RE.match(line) or DIFF_OMITTED_RE.match(line):
            return True
        if line.startswith(("+", "-")) and not line.startswith(("++", "--")):
            # Exclude normal prose bullets ('- item') unless it's code/tab/comment
            if len(line) > 1 and line[1] == " " and _list_match(line) is not None:
                return False
            return len(line) > 1 and line[1] in ("\t", " ", "*", "#", "{", "}", "/", "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m", "n", "o", "p", "q", "r", "s", "t", "u", "v", "w", "x", "y", "z", "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z", "_")
        return False

    def _is_diff_start(self, offset=0):
        line = self.peek(offset)
        if line is None:
            return False
        if DIFF_START_RE.match(line):
            if line.startswith("--- "):
                nxt = self.peek(offset + 1)
                return nxt is not None and (nxt.startswith("+++ ") or DIFF_OMITTED_RE.match(nxt))
            return True
        # Headless unified diff: +/- line with another +/- or @@ or omitted-diff within 6 lines
        if self._is_diff_line_strict(line):
            for k in range(1, 7):
                nxt = self.peek(offset + k)
                if nxt is None:
                    break
                if self._is_diff_line_strict(nxt) or DIFF_OMITTED_RE.match(nxt):
                    return True
        return False

    def _is_dmesg_continuation(self, prev_line, cur_line):
        """Lookahead: keep wrapped continuation lines inside dmesg <pre> blocks."""
        if not prev_line or not cur_line.strip():
            return False
        if not DMESG_RE.match(prev_line) or DMESG_RE.match(cur_line):
            return False
        if _strip_quote_prefix(cur_line) is not None or HR_LINE_RE.match(cur_line):
            return False
        # Confirm dmesg or code continues right after the wrapped line.
        nxt = self.peek(1)
        return nxt is not None and (DMESG_RE.match(nxt) or not nxt.strip())

    def _c_function_end(self):
        first = self.peek().lstrip()
        if not (_DECLARATION_HEAD.match(first) and _C_HINT_RE.match(first)):
            return None
        parens = braces = 0
        in_comment = False
        parameters_seen = False
        for idx in range(self.pos, self.n):
            raw = self.lines[idx]
            if (HEADER_RE.match(raw) or HR_LINE_RE.match(raw) or DIFF_START_RE.match(raw)
                    or raw.lstrip().startswith("```")):
                return None
            if _strip_quote_prefix(raw) is not None and not (parens and re.match(r"^\s*>[= ]*[-+\d]", raw)):
                return None
            offset = 0
            while offset < len(raw):
                if in_comment:
                    close = raw.find("*/", offset)
                    if close < 0:
                        break
                    offset = close + 2
                    in_comment = False
                match = _C_DELIMITERS.search(raw, offset)
                if not match:
                    break
                token = match[0]
                offset = match.end()
                if token == "/*":
                    in_comment = True
                elif token == "(":
                    parens += 1
                    parameters_seen = True
                elif token == ")":
                    parens -= 1
                    if parens < 0:
                        return None
                elif token == "{":
                    if not braces and (parens or not parameters_seen):
                        return None
                    braces += 1
                elif token == "}":
                    braces -= 1
                    if braces == 0:
                        return idx + 1
                    if braces < 0:
                        return None
                elif token == ";" and not braces:
                    return None
            if not braces and not parens:
                next_line = self._next_nonblank_offset(idx - self.pos + 1)
                if next_line is None or not self.peek(next_line).lstrip().startswith("{"):
                    return None
        return None

    def _code_passage(self):
        first = self.peek().strip()
        marker = _FILE_MARKER.fullmatch(first)
        if marker:
            for end in range(self.pos + 1, self.n):
                line = self.lines[end]
                if re.fullmatch(r"={3,}\s+end\s+={3,}", line.strip(), re.I):
                    return end + 1, _FILE_LANG.get(marker[1].lower(), "text")
                if _FILE_MARKER.fullmatch(line.strip()) or _strip_quote_prefix(line) is not None:
                    break
            return None

        function_end = self._c_function_end()
        if function_end is not None:
            return function_end, "c"

        lang = _passage_language(first)
        if not lang and _ASM_LABEL_RE.fullmatch(first) and _assembly_line((self.peek(1) or "").strip()):
            lang = "asm"
        first_score = _code_score(self.peek(), lang)
        if not lang and first_score < _CODE_ENTER:
            neighbor = self.peek(1) or ""
            if (first_score < _CODE_STAY or _strip_quote_prefix(neighbor) is not None
                    or first_score + min(_CODE_STAY, _code_score(neighbor)) < _CODE_ENTER):
                return None

        end = self.pos + 1
        for idx in range(end, self.n):
            raw = self.lines[idx]
            line = raw.strip()
            if not line:
                continue
            if (HEADER_RE.match(raw) or _list_match(raw) or raw.lstrip().startswith("```")
                    or HR_LINE_RE.match(raw) or DIFF_START_RE.match(raw)):
                break
            if _strip_quote_prefix(raw) is not None and not (lang == "haskell" and line.startswith("| ") and "=" in line):
                break
            if lang in ("asm", "bash") and _ASM_LABEL_RE.fullmatch(line):
                following = self.lines[idx + 1].strip() if idx + 1 < self.n else ""
                if not (_assembly_line(following) or following in {"ret", "nop"}):
                    break
            score = _code_score(raw, lang)
            if idx > end:
                neighbor = self.peek(idx + 1 - self.pos) or ""
                if score < _CODE_STAY or score + min(_CODE_STAY, _code_score(neighbor)) < _CODE_ENTER:
                    break
            if score < _CODE_STAY:
                following = self.lines[idx + 1].strip() if idx + 1 < self.n else ""
                if not (score == 1 and following in {"}", "};", ")"}):
                    break
            end = idx + 1
        if end > self.pos + 1 or lang == "asm":
            lines = self.lines[self.pos:end]
            return end, lang or _detect_code_language(lines) or "text"
        return None

    def _is_pre_start(self, offset=0):
        line = self.peek(offset)
        if line is None or not line.strip() or _list_match(line) is not None:
            return False
        if line.startswith("    ") or _has_strong_pre_signal(line):
            return True
        nxt = self.peek(offset + 1)
        # Lookahead: bare '$' shell prompt followed by a command on the next line
        if line.strip() == "$" and nxt is not None and nxt.strip():
            return True
        # Lookahead: C function signature followed by an opening '{' on the next line
        if nxt is not None and re.match(r"^\s*\{\s*$", nxt):
            if re.match(r"^\s*[A-Za-z_][\w:*&<> ]+\s+\w+\s*\([^)]*\)\s*(?:/\*.*\*/)?$", line):
                return True
        # Lookahead: block opener like 'gpio_keys {', '&gpio {', or 'static const struct ... = {'
        # followed by an indented body or '}'/'};'
        if re.match(r"^\s*(?:(?:&|[\w-]+:\s*)?[\w,@.-]+|(?:static|const|struct|enum|union|typedef)\b.*|.*=\s*)\{\s*$", line):
            nb_off = self._next_nonblank_offset(offset + 1)
            if nb_off is not None:
                nb = self.peek(nb_off)
                if nb.startswith(("    ", "\t")) or re.match(r"^\s*\};?\s*$", nb):
                    return True
        # Lookahead: psql multi-column table header (e.g. ' col1 | col2') before '---+---' separator
        if nxt is not None and "|" in line and PSQL_TABLE_SEP_RE.match(nxt):
            return True
        # Lookahead: psql 1-column table header (e.g. ' pg_typeof') before '---' separator and '(N rows)'
        if nxt is not None and line.startswith(" ") and PSQL_ONE_COL_SEP_RE.match(nxt):
            for k in range(offset + 2, min(offset + 25, self.n - self.pos)):
                peek_k = self.peek(k)
                if not peek_k.strip():
                    break
                if PSQL_ROW_COUNT_RE.match(peek_k.strip()):
                    return True
        # Lookahead: COSTS-OFF EXPLAIN root node (e.g. ' Sort' / ' Append') before EXPLAIN child lines
        if nxt is not None and line.startswith(" ") and EXPLAIN_LINE_RE.search(nxt):
            return True
        # Lookahead: SQL '-- ' comment directly preceding SQL/preformatted code
        if nxt is not None and re.match(r"^\s*--\s+\S", line) and (SQL_LINE_RE.match(nxt) or _has_strong_pre_signal(nxt)):
            return True
        # Lookahead: C/C++/Java '//' or '/*' comment directly preceding code
        if re.match(r"^\s*(?://|/\*)", line):
            nb_off = self._next_nonblank_offset(offset + 1)
            while nb_off is not None and re.match(r"^\s*(?://|/\*|\*)", self.peek(nb_off)):
                nb_off = self._next_nonblank_offset(nb_off + 1)
            if nb_off is not None and _has_strong_pre_signal(self.peek(nb_off)):
                return True
        # Lookahead: C/C++ call/signature (e.g. 'foo(...)', 'Create(', or 'static struct ... *foo(arg,')
        # followed by an indented body or continuation
        if nxt is not None and nxt.startswith(("    ", "\t")):
            if re.match(r"^\s*(?:[A-Za-z_][\w:*&<>\s]*[\s*&]+)?[A-Za-z_]\w*\s*\([^)]*(?:\)|,)?\s*$", line):
                return True
        # Lookahead: numbered code line with an unclosed function call (e.g. '322: dev_err(ctrl->device,')
        num_m = _NUMBERED_LINE_RE.match(line)
        if num_m and nxt is not None and _NUMBERED_LINE_RE.match(nxt):
            body = num_m.group(1)
            if re.search(r"\b[A-Za-z_]\w*\(", body) and body.count("(") > body.count(")"):
                return True
        # Lookahead: standalone filename label (e.g. 'fabrics.c:') directly before a code block
        if _FILENAME_LABEL_RE.match(line) and self._is_pre_start(offset + 1):
            return True
        return False

    def _has_closing_dollar_quote(self, offset, tag):
        """Return True if dollar-quote tag closes within the current message section."""
        limit = min(self.pos + offset + 100, self.n)
        for idx in range(self.pos + offset, limit):
            line = self.lines[idx]
            if _strip_quote_prefix(line) is not None or HEADER_RE.match(line) or DIFF_START_RE.match(line):
                return False
            if tag in line:
                return True
        return False

    def _has_upcoming_row_count(self):
        """Return True if '(N rows)' follows within the next non-blank lines."""
        limit = min(self.pos + 25, self.n)
        for idx in range(self.pos, limit):
            line = self.lines[idx].strip()
            if not line:
                return False
            if PSQL_ROW_COUNT_RE.match(line):
                return True
        return False

    # --- Grammar Rules ---

    def parse_message(self):
        """Parse leading headers, body AST, and optional trailing signature."""
        while not self.eof() and (not self.peek().strip() or self.peek().startswith("# source:")):
            self.advance()

        leading_hdrs = []
        if self.peek() is not None and (HEADER_RE.match(self.peek()) or MBOX_FROM_RE.match(self.peek())):
            leading_hdrs = self.parse_header_block().headers
            self.skip_blank_lines()

        body_lines, sig_lines = _split_signature(self.lines[self.pos:])
        body_parser = EmailParser(body_lines)
        blocks = body_parser.parse_blocks()
        if leading_hdrs:
            blocks.insert(0, HeaderBlock(headers=leading_hdrs, is_leading=True))
        return blocks, sig_lines

    def parse_blocks(self):
        """Parse a sequence of blocks until EOF."""
        blocks = []
        while not self.eof():
            self.skip_blank_lines()
            if self.eof():
                break
            line = self.peek()

            start = self.pos
            role = "fixed"
            if self._looks_like_header_block():
                parsed = [self.parse_header_block()]
            elif _strip_quote_prefix(line) is not None:
                parsed = [self.parse_quote_block()]
            elif line.lstrip().startswith("```"):
                parsed = [self.parse_fenced_code()]
            elif self._is_diff_start():
                parsed = [self.parse_diff_block()]
            elif HR_LINE_RE.match(line):
                self.advance()
                parsed = [HrBlock()]
            elif _list_match(line) is not None:
                parsed = [self.parse_list()]
            elif passage := self._code_passage():
                end, lang = passage
                parsed = [PreBlock(self.lines[self.pos:end], lang)]
                self.pos = end
                role = "anchor"
            elif self._is_pre_start():
                parsed = self.parse_pre_or_indented_prose()
                if len(parsed) == 1 and isinstance(parsed[0], PreBlock):
                    role = "anchor"
                elif isinstance(parsed[-1], ParagraphBlock) and len(parsed) == 1 and all(
                        l.strip() for l in self.lines[start:self.pos]):
                    role = "para"
            else:
                parsed = [self.parse_paragraph()]
                role = "para"
            blocks.extend(_Span(b, start, self.pos, role) for b in parsed)
        return self._absorb_code_neighbors(blocks)

    def _absorb_code_neighbors(self, spans):
        """Viterbi pass letting paragraph lines join neighboring code blocks."""
        out = []
        group = []
        for span in spans:
            if span.role == "fixed":
                out.extend(self._decode_group(group))
                group = []
                out.append(span.block)
            else:
                group.append(span)
        out.extend(self._decode_group(group))
        return out

    def _line_affinity(self, idx):
        line = self.lines[idx]
        following = []
        for nxt in self.lines[idx + 1:idx + 4]:
            if not nxt.strip():
                break
            following.append(nxt)
        if _is_code_label(line.strip(), following):
            return 2.0
        return _code_affinity(line)

    def _decode_group(self, group):
        if not any(s.role == "anchor" for s in group):
            return [s.block for s in group]
        items = [(idx, span) for span in group for idx in range(span.start, span.end)
                 if self.lines[idx].strip()]
        emissions = [(0.0, self._line_affinity(idx)) if span.role == "para"
                     else (float("-inf"), 0.0) for idx, span in items]
        scores = list(emissions[0])
        back = []
        for k in range(1, len(items)):
            penalty = _JOIN_PENALTY if items[k][0] == items[k - 1][0] + 1 else 0.0
            step, nxt = [], []
            for state in (0, 1):
                stay, switch = scores[state], scores[1 - state] - penalty
                step.append(state if stay >= switch else 1 - state)
                nxt.append(max(stay, switch) + emissions[k][state])
            back.append(step)
            scores = nxt
        labels = [0 if scores[0] >= scores[1] else 1]
        for step in reversed(back):
            labels.append(step[labels[-1]])
        labels.reverse()

        runs = []
        for lab, (idx, span) in zip(labels, items):
            if runs:
                prev_lab, run = runs[-1]
                prev_idx, prev_span = run[-1]
                opens_with_comment = idx == span.start and _COMMENT_LINE_RE.match(self.lines[idx])
                if lab == prev_lab and (span is prev_span or (lab and (
                        "para" in (span.role, prev_span.role) or idx == prev_idx + 1 or opens_with_comment))):
                    run.append((idx, span))
                    continue
            runs.append((lab, [(idx, span)]))

        out = []
        for lab, run in runs:
            run_spans = list(dict.fromkeys(span for _, span in run))
            anchors = [s for s in run_spans if s.role == "anchor"]
            if lab and anchors:
                if len(run_spans) == 1:
                    out.append(anchors[0].block)
                else:
                    lines = self.lines[run[0][0]:run[-1][0] + 1]
                    out.append(PreBlock(lines, _merged_code_lang(lines, [s.block.lang for s in anchors])))
                continue
            for span in run_spans:
                own = [idx for idx, s in run if s is span]
                if len(own) == span.end - span.start:
                    out.append(span.block)
                else:
                    out.append(ParagraphBlock([self.lines[i].strip() for i in own]))
        return out

    def parse_header_block(self):
        hdrs = []
        if not self.eof() and MBOX_FROM_RE.match(self.peek()):
            self.advance()
        while not self.eof() and self.peek().strip():
            line = self.peek()
            m = HEADER_RE.match(line)
            if m:
                hdrs.append([m.group(1), m.group(2).strip()])
                self.advance()
            elif hdrs and line[0] in (" ", "\t"):
                sub_m = HEADER_RE.match(line.lstrip())
                if sub_m:
                    hdrs.append([sub_m.group(1), sub_m.group(2).strip()])
                else:
                    hdrs[-1][1] = f"{hdrs[-1][1]} {line.strip()}".strip()
                self.advance()
            else:
                break
        return HeaderBlock(headers=hdrs)

    @staticmethod
    def _merge_wrapped_quote_orphans(inner):
        """Rejoin short unquoted orphan words caused by hard-wrapping '> > ...' lines."""
        out = []
        i = 0
        n = len(inner)
        while i < n:
            if (
                out
                and i + 1 < n
                and _strip_quote_prefix(out[-1]) is not None
                and _strip_quote_prefix(inner[i]) is None
                and _strip_quote_prefix(inner[i + 1]) is not None
                and inner[i].strip()
                and len(out[-1]) >= 60
                and len(inner[i]) < 40
                and not inner[i].lstrip().startswith(("-", "*", "+", "#"))
                and not re.match(r"^(?:Yes|No|Agreed|Done|Fixed|Thanks)[.!]?$", inner[i].strip(), re.I)
            ):
                first_word = inner[i].split()[0]
                if len(out[-1]) + 1 + len(first_word) >= 68:
                    out[-1] = out[-1].rstrip() + " " + inner[i].strip()
                    i += 1
                    continue
            out.append(inner[i])
            i += 1
        return out

    def parse_quote_block(self):
        inner = []
        while not self.eof():
            q = _strip_quote_prefix(self.peek())
            if q is None:
                prev = self.lines[self.pos - 1]
                lenient = _strip_quote_prefix(self.peek(1) or "") is not None or _strip_quote_prefix(prev) is None
                if not _is_wrap_continuation(prev, self.peek(), lenient):
                    break
                inner[-1] = f"{inner[-1].rstrip()} {self.advance().strip()}"
                continue
            inner.append(q)
            self.advance()
        inner = self._merge_wrapped_quote_orphans(inner)
        return QuoteBlock(children=EmailParser(inner).parse_blocks())

    def parse_fenced_code(self):
        self.advance()  # opening ```
        fence_lines = []
        while not self.eof() and not self.peek().lstrip().startswith("```"):
            fence_lines.append(self.advance())
        if not self.eof() and self.peek().lstrip().startswith("```"):
            self.advance()
        return PreBlock(lines=fence_lines)

    def parse_diff_block(self):
        diff_lines = []
        while not self.eof():
            cur = self.peek()
            if not cur.strip():
                nb_off = self._next_nonblank_offset()
                if nb_off is not None and (
                    DIFF_CONT_RE.match(self.peek(nb_off))
                    or DIFF_START_RE.match(self.peek(nb_off))
                    or (
                        self.peek(nb_off).startswith(" ")
                        and self._is_diff_start(nb_off)
                    )
                ):
                    diff_lines.append(self.advance())
                    continue
                break
            if DIFF_CONT_RE.match(cur) or DIFF_START_RE.match(cur):
                diff_lines.append(self.advance())
            elif (
                diff_lines
                and DIFF_OMITTED_RE.match(diff_lines[-1])
                and (
                    (self.peek(1) is not None and (DIFF_CONT_RE.match(self.peek(1)) or self._is_diff_start(1)))
                    or (self.peek(1) == "" and self.peek(2) is not None and self.peek(2).startswith(" "))
                )
            ):
                # Keep wrapped line immediately following '[... N diff lines omitted ...]'
                diff_lines.append(self.advance())
            else:
                break
        return DiffBlock(lines=diff_lines)

    def parse_list(self):
        first = _list_match(self.peek())
        is_ordered = first[0]
        items = []

        while not self.eof():
            lm = _list_match(self.peek())
            if not lm or lm[0] != is_ordered:
                break
            para = [lm[2].strip()]
            self.advance()

            # Consume wrapped continuation lines of the current list item
            while not self.eof():
                nxt = self.peek()
                if not nxt.strip():
                    break
                if (
                    _list_match(nxt) is not None
                    or _strip_quote_prefix(nxt) is not None
                    or self._code_passage()
                    or _has_strong_pre_signal(nxt)
                    or HR_LINE_RE.match(nxt)
                ):
                    break
                para.append(self.advance().strip())

            item_blocks = [ParagraphBlock(lines=para)]

            # Lookahead across blank lines (and optional indented sub-blocks) for the next item
            nb_off = self._next_nonblank_offset()
            if nb_off is not None:
                nxt_lm = _list_match(self.peek(nb_off))
                if nxt_lm and nxt_lm[0] == is_ordered:
                    self.skip_blank_lines()
                    items.append(ListItem(blocks=item_blocks))
                    continue

            items.append(ListItem(blocks=item_blocks))
            break

        if (
            not is_ordered
            and len(items) == 1
            and len(items[0].blocks[0].lines) == 1
            and re.match(r"^[A-Z][A-Za-z.-]*(?:\s+[A-Z][A-Za-z.-]*){0,2}$", items[0].blocks[0].lines[0])
        ):
            return ParagraphBlock(lines=[f"- {items[0].blocks[0].lines[0]}"])

        return ListBlock(ordered=is_ordered, items=items)

    def parse_pre_or_indented_prose(self):
        """Consume a preformatted/indented region using lookahead, then classify sub-blocks."""
        first = self.peek()
        # Single indented prose line flowing directly into unindented prose
        if (
            first.strip() != "$"
            and not _has_strong_pre_signal(first)
            and self.peek(1) is not None
            and self.peek(1).strip()
            and _strip_quote_prefix(self.peek(1)) is None
            and not self._is_pre_start(1)
            and not HR_LINE_RE.match(self.peek(1))
            and _list_match(self.peek(1)) is None
        ):
            return [self.parse_paragraph()]

        raw_lines = []
        while not self.eof():
            cur = self.peek()
            has_sql = any(SQL_LINE_RE.match(l) or PSQL_PROMPT_RE.match(l) for l in raw_lines)
            dollar_tag = _unclosed_dollar_quote(raw_lines) if has_sql else None
            if not cur.strip():
                nb_off = self._next_nonblank_offset()
                if (
                    nb_off is not None
                    and _strip_quote_prefix(self.peek(nb_off)) is None
                    and (
                        self._is_pre_start(nb_off)
                        or (dollar_tag and self._has_closing_dollar_quote(nb_off, dollar_tag))
                    )
                ):
                    raw_lines.append("")
                    self.advance()
                    continue
                break
            if _strip_quote_prefix(cur) is not None:
                break
            open_parens = sum(l.count("(") - l.count(")") for l in raw_lines)
            has_psql_table = any(PSQL_TABLE_SEP_RE.match(l) for l in raw_lines)
            has_one_col_table = (
                any(PSQL_ONE_COL_SEP_RE.match(l) for l in raw_lines)
                and not any(PSQL_ROW_COUNT_RE.match(l.strip()) for l in raw_lines)
                and self._has_upcoming_row_count()
            )
            if (
                self._is_pre_start()
                or HR_LINE_RE.match(cur)
                or open_parens > 0
                or (dollar_tag is not None and not HEADER_RE.match(cur) and not DIFF_START_RE.match(cur))
                or (cur.strip() == "..." and self._is_pre_start(1))
                or (raw_lines and raw_lines[-1].strip() == "$")
                or (raw_lines and raw_lines[-1].rstrip().endswith(","))
                or (raw_lines and self._is_dmesg_continuation(raw_lines[-1], cur))
                or (any(POSTSCRIPT_LINE_RE.match(l) for l in raw_lines) and not cur.strip().endswith("."))
                or (any(l.startswith("GPL Ghostscript ") for l in raw_lines) and ":" in cur)
                or (has_sql and _is_sql_continuation(cur))
                or (any(PSQL_PROMPT_RE.match(l) for l in raw_lines) and (_PSQL_TAG_RE.match(cur.strip()) or _PG_MSG_RE.match(cur.strip())))
                or (has_psql_table and ("|" in cur or PSQL_ROW_COUNT_RE.match(cur.strip()) or PSQL_TABLE_SEP_RE.match(cur)))
                or has_one_col_table
            ):
                raw_lines.append(self.advance())
            else:
                break

        # If the indented region begins with RFC headers (e.g. a forwarded RISKS/email),
        # de-indent and parse it recursively as a QuoteBlock.
        nonblank = [l for l in raw_lines if l.strip()]
        if nonblank and all(l.startswith("    ") for l in nonblank):
            min_indent = min(len(l) - len(l.lstrip(" ")) for l in nonblank)
            if min_indent >= 4:
                deindented = [l[min_indent:] if len(l) >= min_indent else "" for l in raw_lines]
                if EmailParser(deindented)._looks_like_header_block():
                    return [QuoteBlock(children=EmailParser(deindented).parse_blocks())]

        result = self._classify_pre_region(raw_lines)
        # If the region ended with an indented prose line that wraps directly into
        # unindented prose (no blank line), merge the continuation into that paragraph.
        if (
            result
            and isinstance(result[-1], ParagraphBlock)
            and not self.eof()
            and self.peek().strip()
            and _strip_quote_prefix(self.peek()) is None
            and not self._is_pre_start()
            and not HR_LINE_RE.match(self.peek())
            and _list_match(self.peek()) is None
            and not self._looks_like_header_block()
            and not self._is_diff_start()
        ):
            result[-1].lines.extend(self.parse_paragraph().lines)
        return result

    def _classify_pre_region(self, lines):
        """Split a collected pre/indented region on blank lines into prose vs <pre>."""
        subblocks = []
        cur = []
        for l in lines:
            if not l.strip():
                if cur:
                    subblocks.append(cur)
                    cur = []
            else:
                cur.append(l)
        if cur:
            subblocks.append(cur)

        if not subblocks:
            return []

        kinds = [_is_indented_prose(sb) for sb in subblocks]
        if not any(kinds):
            return [PreBlock(lines=lines)]

        result = []
        pre_acc = []
        for sb, is_prose in zip(subblocks, kinds):
            if is_prose:
                if pre_acc:
                    result.append(PreBlock(lines=pre_acc))
                    pre_acc = []
                result.append(ParagraphBlock(lines=[l.strip() for l in sb]))
            else:
                if pre_acc:
                    pre_acc.append("")
                pre_acc.extend(sb)
        if pre_acc:
            result.append(PreBlock(lines=pre_acc))
        return result

    def parse_paragraph(self):
        para_lines = [self.advance().strip()]
        while not self.eof():
            cur = self.peek()
            if not cur.strip():
                break
            if (
                _strip_quote_prefix(cur) is not None
                or cur.lstrip().startswith("```")
                or self._code_passage()
                or self._is_pre_start()
                or HR_LINE_RE.match(cur)
                or self._looks_like_header_block()
                or _list_match(cur) is not None
                or self._is_diff_start()
            ):
                break
            para_lines.append(self.advance().strip())
        return ParagraphBlock(lines=para_lines)


# --- HTML Renderer ---


_DTS_HINT_RE = re.compile(
    r"(?:\bcompatible\s*=|<\s*&[\w-]+|\b(?:pinctrl-\d+|gpios|reg|interrupts|clocks|status)\s*=)"
)
_HASKELL_HINT_RE = re.compile(
    r"(?:^\s*--\s*\||(?<![\w:])::\s*(?:\[?[A-Z]\w*|forall\b)|\b(?:newtype|deriving)\b)"
)
_JAVA_HINT_RE = re.compile(
    r"(?:\bSystem\.(?:out|err)\.|^\s*import\s+java\.|\bpublic\s+static\s+void\s+main\b|\b(?:BigInteger|BigDecimal|SecureRandom|ArrayList|HashMap|StringBuilder)\b|\b(?:byte|int|long|short|char|double|float|String|boolean)\s*\[\s*\]\s+\w+|^\s*throws\s+[A-Z]\w*\b|\bboolean\b|\bnew\s+[A-Z]\w*\s*\()"
)
_LLVM_HINT_RE = re.compile(
    r"(?:^\s*;\s*Function Attrs:|^\s*attributes\s+#\d+\s*=\s*\{|^\s*(?:define|declare)\s+(?:[\w.*<>]+\s+)*@[A-Za-z0-9_.$]+\s*\(|^\s*target\s+(?:datalayout|triple)\s*=|^\s*source_filename\s*=|^\s*[%@][A-Za-z0-9_.$]+\s*=\s*(?:(?:tail\s+|musttail\s+|notail\s+)?call|invoke|load|store|alloca|getelementptr|bitcast|inttoptr|ptrtoint|trunc|zext|sext|fptrunc|fpext|fptoui|fptosi|uitofp|sitofp|addrspacecast|icmp|fcmp|phi|select|extractvalue|insertvalue|extractelement|insertelement|shufflevector|add|sub|mul|udiv|sdiv|fdiv|urem|srem|frem|shl|lshr|ashr|and|or|xor|atomicrmw|cmpxchg|landingpad|catchpad|cleanuppad|va_arg|freeze|type\b|(?:internal|private|external|common|weak|weak_odr|linkonce|linkonce_odr|available_externally|appending|extern_weak|thread_local|unnamed_addr|local_unnamed_addr|constant|global|alias)\b)|^\s*(?:tail\s+|musttail\s+|notail\s+)?(?:call|invoke)\s+(?:[\w.*<>]+\s+)+@[A-Za-z0-9_.$]+\s*\(|^\s*!\d+\s*=\s*(?:!|distinct\s+!|metadata\s+!)|^\s*(?:ret|br|store)\s+(?:void\b|label\b|i\d+\b|ptr\b))"
)
_C_HINT_RE = re.compile(
    r"(?:^\s*#(?:include|define|ifdef|ifndef|endif)\b|\b(?:struct|typedef|static|extern|inline|const|volatile|unsigned|signed|float|double|void|int|char|long|short|size_t|uint\d+_t|int\d+_t|return|sizeof)\b)"
)
_NON_C_RE = re.compile(
    r"(?:^\s*(?:[$%]\s+|[\w.-]+(?:=[#>]|[-('\"$]#)\s+|SELECT\b|INSERT\b|UPDATE\b|DELETE\b|CREATE\b|EXPLAIN\b|DO\s+\$|def\s+\w+|import\s+\w+|from\s+\w+\s+import|fn\s+\w+|let\s+(?:mut\s+)?\w+|func\s+\w+|package\s+\w+|diff\s+--git|@@\s+[-+]))",
    re.IGNORECASE,
)


def _detect_code_language(lines):
    """Heuristically detect the language of a PreBlock."""
    text = "\n".join(lines)
    if not text.strip():
        return None
    if BOX_DRAWING_RE.search(text) or ASCII_DIAGRAM_RE.search(text):
        return None
    if any(DMESG_RE.match(l.lstrip()) or _NON_C_RE.match(l) for l in lines):
        return None
    # Skip unified/context diffs
    diff_lines = sum(1 for l in lines if l.startswith(("+", "-")) and not l.startswith(("++", "--")))
    if diff_lines >= 2:
        return None

    if any(_DTS_HINT_RE.search(l) for l in lines) and "{" in text and "}" in text:
        return "dts"

    if any(_HASKELL_HINT_RE.search(l) for l in lines):
        return "haskell"

    if any(SHELL_LINE_RE.match(l) or re.match(r"^\s*\$\s+\S", l) for l in lines):
        return "bash"

    if any(_LLVM_HINT_RE.search(l) for l in lines):
        return "llvm"

    has_braces = "{" in text and "}" in text
    semicolons = sum(1 for l in lines if l.rstrip().endswith(";"))
    if (
        any(_JAVA_HINT_RE.search(l) for l in lines)
        and "#include" not in text
        and "std::" not in text
        and "->" not in text
        and (has_braces or semicolons >= 2)
    ):
        return "java"

    has_c_kw = any(_C_HINT_RE.search(l) for l in lines)
    ir_sigils = re.search(r"(?<![\w)\]])[%@][A-Za-z_.\d]", re.sub(r'"(?:\\.|[^"\\])*"', '""', text))
    if has_c_kw and not ir_sigils and (has_braces or semicolons >= 2 or "#include" in text):
        return "c"
    return None


def _format_pre_block(blk):
    """Detect a PreBlock's language and dedent recognized code."""
    lang = blk.lang or _detect_code_language(blk.lines)
    if not lang:
        return blk
    if blk.lang or lang == "c":
        return PreBlock(textwrap.dedent("\n".join(blk.lines)).split("\n"), lang)
    return PreBlock(blk.lines, lang)


def _diff_summary(lines):
    """Build a concise <summary> label for a DiffBlock."""
    files = []
    for l in lines:
        if l.startswith("diff --git "):
            parts = l.split()
            if len(parts) >= 4:
                name = parts[3].removeprefix("b/")
                if name not in files:
                    files.append(name)
        elif l.startswith("+++ "):
            name = l[4:].split("\t", 1)[0].strip().removeprefix("b/")
            if name and name != "/dev/null" and name not in files:
                files.append(name)
    added = sum(1 for l in lines if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in lines if l.startswith("-") and not l.startswith("---"))
    if len(files) == 1:
        head = f"Diff: {files[0]}"
    elif len(files) > 1:
        head = f"Diff: {len(files)} files"
    else:
        head = "Diff"
    return f"{head} (+{added}/-{removed}, {len(lines)} lines)"


def _render_blocks(blocks):
    """Render AST blocks into HTML."""
    out = []
    for blk in blocks:
        if isinstance(blk, HeaderBlock):
            if out and not blk.is_leading:
                out.append("<hr>")
            items = "".join(
                f"<dt>{escape(k)}</dt><dd>{linkify_and_escape(v)}</dd>"
                for k, v in blk.headers
            )
            out.append(f'<dl class="msg-headers">{items}</dl>')
        elif isinstance(blk, QuoteBlock):
            inner_html = _render_blocks(blk.children)
            plain_words = len(re.sub(r"<[^>]+>", " ", inner_html).split())
            if plain_words >= 75 or ("<blockquote>" in inner_html and plain_words >= 40):
                out.append(
                    f'<details class="post-quote">\n'
                    f'<summary>Quoted text ({plain_words} words)</summary>\n'
                    f'<blockquote>\n{inner_html}\n</blockquote>\n'
                    f'</details>'
                )
            else:
                out.append(f"<blockquote>\n{inner_html}\n</blockquote>")
        elif isinstance(blk, DiffBlock):
            summary = escape(_diff_summary(blk.lines))
            body = escape(chr(10).join(blk.lines), quote=False)
            out.append(f'<details class="post-diff">\n<summary>{summary}</summary>\n<pre class="post-pre">{body}</pre>\n</details>')
        elif isinstance(blk, PreBlock):
            diffstat_count = sum(1 for l in blk.lines if DIFFSTAT_RE.match(l))
            if len(blk.lines) >= 8 and diffstat_count >= 6 and diffstat_count * 2 >= len(blk.lines):
                summary = escape(f"Diffstat ({diffstat_count} files)")
                body = escape(chr(10).join(blk.lines), quote=False)
                out.append(f'<details class="post-diff">\n<summary>{summary}</summary>\n<pre class="post-pre">{body}</pre>\n</details>')
            else:
                blk = _format_pre_block(blk)
                lang_attr = f' data-lang="{escape(blk.lang)}"' if blk.lang else ""
                out.append(f'<pre class="post-pre"{lang_attr}>{escape(chr(10).join(blk.lines), quote=False)}</pre>')
        elif isinstance(blk, HrBlock):
            out.append('<hr class="msg-sep">')
        elif isinstance(blk, ListBlock):
            tag = "ol" if blk.ordered else "ul"
            li_html = "\n".join(
                f"<li>{linkify_and_escape(' '.join(item.blocks[0].lines))}</li>"
                for item in blk.items
            )
            out.append(f"<{tag}>\n{li_html}\n</{tag}>")
        elif isinstance(blk, ParagraphBlock):
            out.append(f"<p>{linkify_and_escape(' '.join(blk.lines))}</p>")
    return "\n".join(out)


def format_email_message(raw_post):
    """Format a plain-text email/Usenet message into readable HTML."""
    normalized = raw_post.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    blocks, sig_lines = EmailParser(normalized.splitlines()).parse_message()

    parts = []
    rendered_body = _render_blocks(blocks)
    if rendered_body:
        parts.append(rendered_body)

    if sig_lines:
        sig_html = "<br>".join(linkify_and_escape(line.rstrip()) for line in sig_lines)
        parts.append(f'<div class="post-sig">-- <br>{sig_html}</div>')

    return "\n".join(parts)
