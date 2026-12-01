import unittest
from unittest.mock import patch
import textwrap
from pathlib import Path

from format_email import EmailParser, ParagraphBlock, PreBlock, QuoteBlock, format_email_message


class CodePassageTests(unittest.TestCase):
    def test_compiler_transcript(self):
        source = Path(__file__).parent / "src/arm-neon-vector-types-aapcs-and-compiler-portability.txt"
        text = source.read_text().split("=== comp.c ===", 1)[1].split("Isn't that", 1)[0]
        listing, rest = ("=== comp.c ===" + text).strip().split("=== end ===\n\n", 1)
        listing += "=== end ==="
        prose, session = rest.split("\n\n", 1)
        original = [PreBlock(listing.splitlines(), "c"), ParagraphBlock([prose]),
                    PreBlock(session.splitlines(), "bash")]
        lines = ("=== comp.c ===" + text).splitlines()
        self.assertEqual(EmailParser(lines).parse_blocks(), original)
        self.assertEqual(EmailParser(["> > " + l for l in lines]).parse_blocks(),
                         [QuoteBlock([QuoteBlock(original)])])

    def test_indented_method_declarations(self):
        source = Path(__file__).parent / "src/aead-design-trade-offs-ccm-gcm-and-safe-encryption-apis.txt"
        excerpt = source.read_text().split("You wrap this magic up in a trivial interface:", 1)[1]
        listing = excerpt.split("You can find my Java code", 1)[0].strip("\n")
        for sample in (listing, listing.split("\n\n")[0]):
            prose = "      This paragraph mentions a byte array and explains how the interface works."
            html = format_email_message(sample + "\n\n" + prose)
            self.assertEqual(html, f'<pre class="post-pre" data-lang="java">{textwrap.dedent(sample)}</pre>\n<p>{prose.strip()}</p>')

    def test_wrapped_function_body(self):
        listing = [
            "double angle(double", "y, double x)", "", "", "{ // }",
            "    //", "deal with infinities", "", "    if (x", "> 0.0)",
            '        trace("}");', "    /* {", "    } */",
            "    return π", "- atan(y / x);", "}",
        ]
        blocks = EmailParser(listing + ["Back to prose."]).parse_blocks()
        self.assertEqual(blocks, [PreBlock(listing, "c"), ParagraphBlock(["Back to prose."])])
        quoted = EmailParser(["> " + line for line in listing]).parse_blocks()
        self.assertEqual(quoted, [QuoteBlock([PreBlock(listing, "c")])])

    def test_format_recognized_c(self):
        code = "int f() {\nreturn 1;\n}"
        with patch("format_email._clang_format_c", return_value="int f() { return 1; }") as formatter:
            for sample in [code, "=== comp.c ===\n" + code + "\n=== end ==="]:
                self.assertIn("int f() { return 1; }", format_email_message(sample))
                formatter.assert_called_with(code)
            formatter.reset_mock()
            pseudo = "double f(double x) {\n    if (|x|== +∞) return x;\n}"
            self.assertIn(pseudo, format_email_message(pseudo))
            formatter.assert_not_called()

    def test_prose_boundaries(self):
        prose = ["Note:", "push the changes, then reply.", "That register is x0."]
        self.assertEqual(EmailParser(prose).parse_blocks(), [ParagraphBlock(prose)])
        listing = ["add x0, x1, x2", "ret"]
        self.assertEqual(EmailParser(listing + prose).parse_blocks(),
                         [PreBlock(listing, "asm"), ParagraphBlock(prose)])

    def test_code_mode_transitions(self):
        lines = ["    alpha = 1", "    beta = 2", "    save(beta)",
                 "    This sentence explains the result.", "> the quoted reply",
                 "    next_value = 3", "    save(next_value)"]
        blocks = EmailParser(lines).parse_blocks()
        self.assertEqual(blocks, [
            PreBlock(lines[:3], "text"), ParagraphBlock([lines[3].strip()]),
            QuoteBlock([ParagraphBlock(["the quoted reply"])]), PreBlock(lines[5:], "text"),
        ])

    def test_unmarked_passages(self):
        samples = {
            "c": "int f(int x) {\n  return x;\n}",
            "cpp": "template <typename T>\nT f(T x) {\n  return x;\n}",
            "rust": "fn main() {\n    println!(\"hi\");\n}",
            "haskell": "double :: Int -> Int\ndouble x = x + x",
            "llvm": "define i32 @f(i32 %x) {\nentry:\n  ret i32 %x\n}",
            "bash": "$ clang -c\nfoo.c -o foo.o",
        }
        for lang, snippet in [*samples.items(), *(("asm", body) for body in (
            "swap:\nslliw a3,a0,24\nret", "loop:\naddq %rcx, %rax\nret",
            "loop:\nldr x0, [x1, #8]\nret"))]:
            with self.subTest(snippet=snippet):
                lines = snippet.splitlines()
                blocks = EmailParser(["Before.", *lines, "After."]).parse_blocks()
                self.assertEqual(blocks, [ParagraphBlock(["Before."]), PreBlock(lines, lang),
                                          ParagraphBlock(["After."])])
