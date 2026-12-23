"""Synthetic fragments for R identifiers and raw character constants."""
import difflib
import unittest

from biostat_audit import audit
from biostat_audit.r_rules import tokenize
from tests.test_fixtures import patch


class RQuotingTests(unittest.TestCase):
    def check(self, old, new, expected=()):
        raw = "".join(difflib.unified_diff(
            (old + "\n").splitlines(True), (new + "\n").splitlines(True),
            fromfile="a/test.R", tofile="b/test.R", n=max(len(old), len(new)),
        )).encode()
        report = audit(raw)
        self.assertEqual((report["parsed_hunks"], report["hunks"]), (1, 1))
        self.assertEqual([(r["rule"], r["status"]) for r in report["observations"]], list(expected))
        return report

    def test_quoted_column_and_roxygen_comment(self):
        block = "  x <- table$`F value`[1]\n  x"
        self.check("#' set.seed(77)\n" + block, block)
        self.check("keep <- x$`F value` > 1", "keep <- x$`F value` > 2", [("BSA-11", "review")])

    def test_opaque_names_and_escaped_backticks(self):
        self.check("x <- 0", r"x <- tbl$`quoted\` # skip() unbalanced } `")
        self.check("x <- 1", "x <- list(`--arg` = 2, `<key>` = 3)$`--arg`")
        self.check("other::skip()", "`other`::`skip`()")
        self.check("x <- 0", "x <- list(`)`=1, `(`=2, `,`=3)")

    def test_simple_quoted_function_argument_and_receiver(self):
        self.check("mean(x, na.rm=FALSE)", "`base`::`mean`(x, `na.rm`=TRUE)", [("BSA-05", "review")])
        self.check("set.seed(17)", "`set.seed`(17)")
        self.check("x <- 1", "`testthat`::`skip`()", [("BSA-01", "review")])
        self.check("x <- 1", "object$`skip`()")

    def test_custom_delimiters_and_false_terminators(self):
        for prefix in ("r", "R"):
            for left, right in ("()", "[]", "{}"):
                for quote in ("'", '"'):
                    for dashes in ("", "-", "---"):
                        opener = prefix + quote + dashes + left
                        closer = right + dashes + quote
                        body = "text " + right + dashes + "-" + quote + " # ' skip() \n} `X` [ "
                        with self.subTest(start=opener):
                            rec = self.check("pass()", "s <- " + opener + body + closer + "\nskip_on_ci()",
                                             [("BSA-02", "review")])
                            self.assertEqual(rec["observations"][0]["new_line"], 3)

    def test_raw_syntax_inside_ordinary_strings_and_comments(self):
        self.check("x <- 1", """x <- 'r"--{unclosed skip()'
# R"[ ] skip()
y <- "r'{"
z <- `r"--{sample`""")

    def test_preserve_outer_test_scope_and_real_call(self):
        old = '''test_that("label", {
  skip_on_ci()
  x <- r"--{quoted "word", # skip()
  }--"
  expect_equal(x, x)
})'''
        new = old.replace("  skip_on_ci()\n", "")
        self.check(old, new)
        # Default three-line context loses the closing brace. Do not certify that fragment.
        partial = audit(patch("R", old, new))
        self.assertEqual((partial["parsed_hunks"], partial["status"]), (0, "needs_context"))
        self.check(old, old.replace("  expect_equal", "  skip()\n  expect_equal"), [("BSA-01", "review")])

    def test_raw_literal_as_argument(self):
        self.check("p.adjust(p, 'BH')", 'p.adjust(p, r"(fdr)")')
        self.check("p.adjust(p, 'BH')", 'p.adjust(p, R"--[none]--")', [("BSA-16", "review")])
        self.check("x <- NULL", 'write.csv(x, r"{inputs/result.csv}")', [("BSA-10", "review")])

    def test_truncated_and_mismatched_fragments_stay_unparsed(self):
        for text in ('r"--{missing}-"', 'R"(oops]"', "r'(bad)\"", 'r"bad"', 'r"()',
                     '`oops', '``', '`x\\`', 'f(r"(x)"', 'x <- {`field name`', 'r"{x}" )'):
            with self.subTest(text=text):
                with self.assertRaises(SyntaxError):
                    tokenize(text)
                for before, after in [("x <- 1", text), (text, "x <- 1")]:
                    report = audit(patch("R", before, after))
                    self.assertEqual(report["parsed_hunks"], 0)
                    self.assertEqual(report["status"], "needs_context")
                    self.assertEqual(report["observations"][0]["rule"], "coverage")

    def test_unresolved_skip_survives_successful_tokenization(self):
        old = '''test_that("availability", {
  x <- list(`a name` = r"---{skip() }--" }---")
  skip_on_ci()
})'''
        new = old.replace("skip_on_ci()", "skip_if_not(available())")
        report = self.check(old, new, [("BSA-01", "needs_context")])
        self.assertTrue(report["needs_context"])
        self.assertEqual(report["observations"][0]["new_line"], 3)

    def test_long_literal_keeps_source_coordinates(self):
        body = ')}-" # skip()' * 1500
        new = 'x <- R"--{' + body + '}--"\nset.seed(2)'
        old = new.replace("set.seed(2)", "set.seed(1)")
        report = self.check(old, new, [("BSA-07", "review")])
        self.assertEqual(report["observations"][0]["old_line"], 2)
        self.assertNotIn(body, str(report))
