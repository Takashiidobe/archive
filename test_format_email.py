import unittest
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

    def test_declaration_lines_join_function_body(self):
        head = ["static inline char", "__attribute__ ((unused))",
                "compare_and_swap (volatile long int *p, long int oldval, long int newval)"]
        body = ["{", "  char ret;", "", "  return ret;", "}"]
        blocks = EmailParser(["Why can't it fail?", "", *head, *body, "",
                              "It will fail if *p is not same as oldval."]).parse_blocks()
        self.assertEqual(blocks, [ParagraphBlock(["Why can't it fail?"]), PreBlock(head + body, "c"),
                                  ParagraphBlock(["It will fail if *p is not same as oldval."])])

        listing = ["static inline int", "example (int *p)", *body]
        blocks = EmailParser(["Here is the implementation:", *listing,
                              "This should fix the issue."]).parse_blocks()
        self.assertEqual(blocks, [ParagraphBlock(["Here is the implementation:"]), PreBlock(listing, "c"),
                                  ParagraphBlock(["This should fix the issue."])])

    def test_code_line_bridges_blocks(self):
        listing = ["_EXTERN_INLINE int", "_test_and_set (int *p, int v) __THROW", "{", "  int r, t;", "",
                   "  __asm__ __volatile__", '    (".set      push\\n\\t"', '     "nop\\n"',
                   '     : "=&r" (r), "=&r" (t), "=m" (*p)', '     : "m" (*p), "r" (v));', "  return r;", "}"]
        blocks = EmailParser(["Here is the patched version:", "", *listing]).parse_blocks()
        self.assertEqual(blocks, [ParagraphBlock(["Here is the patched version:"]), PreBlock(listing, "c")])

    def test_weak_code_lines_need_a_neighbor(self):
        for lines in (["typedef struct Foo", "", "is what the header declares."],
                      ["In contrast, a", "{", "    x = 1;", "}"]):
            with self.subTest(lines=lines):
                blocks = EmailParser(lines).parse_blocks()
                self.assertIsInstance(blocks[0], ParagraphBlock)

    def test_adjacent_code_blocks_merge(self):
        listing = ["   for (int i = 0; i < N; i++) {", "     i8* addr = a;",
                   "     if (invariant_cond_usually_false) {",
                   "        // very, very rare block e.g. 1 in 100 million",
                   "        addr = a + 1;", "     }", "     *addr = 0", "   }"]
        blocks = EmailParser(["Here is an example.", "", *listing, "", "Back to prose."]).parse_blocks()
        self.assertEqual(blocks[1:], [PreBlock(listing, blocks[1].lang), ParagraphBlock(["Back to prose."])])

    def test_labels_start_code_blocks(self):
        for label, body in (("streq:", ["        stp     x29, x30, [sp, -16]!", "        mov     x29, sp",
                                        "        bl      strcmp"]),
                            ("return.block:", ["  ret void"]),
                            ("exit:", ["  %s = phi i64 [ %sum0, %entry ], [ %sum2, %loop ]",
                                       "  store i64 %s, i32* %a, align 4", "  ret void"])):
            with self.subTest(label=label):
                blocks = EmailParser(["Before.", "", label, *body]).parse_blocks()
                self.assertEqual(blocks[1].lines, [label, *body])
        for intro in ("consider:", "Example:", "to:"):
            with self.subTest(intro=intro):
                blocks = EmailParser([intro, "\tint i1 = 1; short i2 = 2;", "\tfunc(&i1);  func(&i2);"]).parse_blocks()
                self.assertEqual(blocks[0], ParagraphBlock([intro]))

    def test_assembly_across_architectures(self):
        samples = {
            "x86": ["movl (%rdi), %eax", "addl %esi, %eax", "cvtsi2ss %eax, %xmm0"],
            "aarch64": ["stp x29, x30, [sp, -16]!", "ldr w8, [x0]", "scvtf s0, w8"],
            "riscv": ["lw a0, 0(a0)", "fcvt.s.w fa0, a0", "ret"],
            "mips": ["lw $2, 0($4)", "mtc1 $2, $f0", "cvt.s.w $f0, $f0"],
            "sparc": ["ld [%i0], %l0", "st %l0, [%fp+2043]", "ld [%fp+2043], %f0", "fitos %f0, %f1"],
            "ppc": ["lwz r3, 0(r3)", "stw r3, -8(r1)", "lfs f1, -8(r1)"],
        }
        for arch, lines in samples.items():
            with self.subTest(arch=arch):
                blocks = EmailParser(["This is the assembly:", "", *lines,
                                      "The value is first loaded into an integer register."]).parse_blocks()
                self.assertEqual(blocks[1], PreBlock(lines, "asm"))

    def test_dollar_amounts_and_type_names_stay_prose(self):
        for line in ("each.  $10,000 of value is thus being protected.",
                     "costs $169, but the license allows making two backup copies",
                     "it would probably be a good idea to split it into separate f32, f64, f16",
                     "observers identifying information like static MAC Addresses, IP",
                     "some random victim  ... or, $100,000 per"):
            with self.subTest(line=line):
                self.assertEqual(EmailParser(["Prose before.", line]).parse_blocks(),
                                 [ParagraphBlock(["Prose before.", line])])

    def test_rewrapped_quote_continuations(self):
        lines = ["> Personally I don't think adding a new address space to express the idea",
                 "that loads and stores may successfully dereference address zero is the best",
                 "design.", "",
                 ">> > My understanding is we only want to disable  the optimizations",
                 "regarding", ">> > undefined behavior", "",
                 "> On Sat, Apr 28, 2018 at 1:12 PM Sanjoy Das via cfe-dev <",
                 "cfe-dev at lists.llvm.org> wrote:", "",
                 "> A short quoted line.", "My reply follows directly."]
        self.assertEqual(EmailParser(lines).parse_blocks(), [
            QuoteBlock([ParagraphBlock([" ".join([lines[0][2:], lines[1], lines[2]])])]),
            QuoteBlock([QuoteBlock([QuoteBlock([ParagraphBlock(
                ["My understanding is we only want to disable  the optimizations regarding",
                 "undefined behavior"])])])]),
            QuoteBlock([ParagraphBlock([f"{lines[8][2:]} {lines[9]}"])]),
            QuoteBlock([ParagraphBlock(["A short quoted line."])]),
            ParagraphBlock(["My reply follows directly."]),
        ])
        for quoted, reply in (("> It is hard to evaluate a proposal like this one without that.", "Right."),
                              ("> --- glibc-2.2.4/linuxthreads/sysdeps/mips/pt-machine.h\tMon Feb  4 2002", "Ditto"),
                              ("> All it adds is more complexity than the triggered event warrants", "    ^^^^ here")):
            with self.subTest(reply=reply):
                quote, *rest = EmailParser([quoted, reply]).parse_blocks()
                self.assertNotIn(reply.strip(), repr(quote))
                self.assertEqual(len(rest), 1)

    def test_comment_after_blank_line_continues_code(self):
        ir = ["%0 = extractvalue %struct.S.coerce %s.coerce, 0",
              "store i32 addrspace(1)* %0, i32 addrspace(1) %2, align 8", "",
              "%3 = load i32*, i32* addrspace(5)* %s.sroa.0, align 8, !tbaa !2", "",
              ";GVN pass currently introduces no-op ptrotoint/inttoptr for load.",
              "%3 = ptrtoint i32 addrspace(1)* %0 to i64", "%4 = inttoptr i64 %3 to i32*"]
        c = ["int x = load(p);", "store(q, x);", "",
             "// GVN currently introduces a no-op cast for the load.", "long y = (long)p;", "int *z = (int *)y;"]
        for listing in (ir, c):
            with self.subTest(first=listing[0]):
                blocks = EmailParser(["Consider:", "", *listing, "", "Implementation"]).parse_blocks()
                self.assertEqual([b.lines for b in blocks], [["Consider:"], listing, ["Implementation"]])

    def test_psql_repl_plpgsql_and_tables(self):
        session = [
            "postgres=# SET track_functions = 'all';",
            "",
            "postgres=#   CREATE FUNCTION force_flush_wrapper()",
            "  RETURNS void",
            "  LANGUAGE plpgsql",
            "  AS $$",
            "  BEGIN",
            "      PERFORM pg_stat_force_next_flush();",
            "  END",
            "  $$;",
            "",
            "postgres=# SELECT force_flush_wrapper();",
            "postgres=#  SELECT funcname, calls",
            "  FROM pg_stat_user_functions",
            "  WHERE funcid = 'force_flush_wrapper()'::regprocedure;",
            "      funcname       | calls",
            "---------------------+-------",
            " force_flush_wrapper |     0",
            "(1 row)",
        ]
        blocks = EmailParser(["Example:", "", *session, "", "We got 0 instead of 2."]).parse_blocks()
        self.assertEqual(blocks, [
            ParagraphBlock(["Example:"]),
            PreBlock(session),
            ParagraphBlock(["We got 0 instead of 2."]),
        ])

        query_and_table = [
            "SELECT seq_scan, seq_tup_read",
            "FROM pg_stat_xact_user_tables",
            "WHERE relname = 'xact_flush_rel';",
            "",
            " seq_scan | seq_tup_read",
            "----------+--------------",
            "        0 |            0",
        ]
        blocks = EmailParser([*query_and_table, "", "Back to prose."]).parse_blocks()
        self.assertEqual(blocks, [PreBlock(query_and_table), ParagraphBlock(["Back to prose."])])

        one_col = [
            " pg_typeof",
            "-----------",
            " matrix",
            "(1 row)",
        ]
        blocks = EmailParser(["Output:", *one_col, "Done."]).parse_blocks()
        self.assertEqual(blocks, [ParagraphBlock(["Output:"]), PreBlock(one_col), ParagraphBlock(["Done."])])

        do_block = [
            "DO $$",
            "DECLARE",
            "  x int;",
            "",
            "BEGIN",
            "  PERFORM 1;",
            "END",
            "$$;",
        ]
        blocks = EmailParser([*do_block, "", "Select the option from the menu."]).parse_blocks()
        self.assertEqual(blocks, [
            PreBlock(do_block),
            ParagraphBlock(["Select the option from the menu."]),
        ])
