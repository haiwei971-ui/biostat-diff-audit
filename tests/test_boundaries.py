"""Exercise default-context fragments without a source checkout."""
import difflib
import json
import subprocess
import sys
import unittest

from biostat_audit import audit


def fragment(ext, old, new, start=50):
    lines = list(difflib.unified_diff((old + "\n").splitlines(True), (new + "\n").splitlines(True),
                                      "a/case." + ext, "b/case." + ext, n=3))
    assert lines[2].startswith("@@ -1,") and " +1," in lines[2]
    lines[2] = lines[2].replace("-1,", f"-{start},").replace("+1,", f"+{start},")
    return "".join(lines).encode()


class Boundaries(unittest.TestCase):
    def recovered(self, raw, kind, expected):
        strict = audit(raw, strict_context=True)
        self.assertEqual((strict["parsed_hunks"], strict["status"]), (0, "needs_context"))
        rec = audit(raw)
        self.assertEqual((rec["hunks"], rec["parsed_hunks"], rec["recovered_hunks"]), (1, 1, 1))
        self.assertEqual(rec["boundary_recovery"][0]["method"], kind)
        self.assertEqual(rec["patch_sha256"], strict["patch_sha256"])
        self.assertNotEqual(rec["policy_sha256"], strict["policy_sha256"])
        self.assertEqual([(o["rule"], o["status"], o["new_line"]) for o in rec["observations"]], expected)
        return rec

    def unresolved(self, raw):
        report = audit(raw)
        self.assertEqual(report["parsed_hunks"], 0)
        self.assertEqual(report["status"], "needs_context")
        self.assertEqual(report["observations"][0]["rule"], "coverage")

    def test_python_dedent_after_inherited_block(self):
        old = "        mode = 1\n        more = 2\n\n    g = np.random.default_rng(7)\n    x = f(g)\n    return x"
        rec = self.recovered(fragment("py", old, old.replace("(7)", "(8)")), "python-indent",
                             [("BSA-08", "review", 53)])
        self.assertEqual(rec["observations"][0]["old_line"], 53)
        self.unresolved(fragment("py", old, old.replace("(7)", "(8)"), start=1))
        self.unresolved(fragment("py", old, old.replace("(7)", "(8")))

    def test_python_literal_continuation_before_function(self):
        old = "      (1, 2),\n      (3, 4),])\ndef check(i):\n    x = df\n    return x"
        new = old.replace("x = df", "x = df.dropna()")
        self.recovered(fragment("py", old, new), "python-literals", [("BSA-06", "review", 53)])
        self.recovered(fragment("py", old, old.replace("    x", "    counter = 1\n    x")),
                       "python-literals", [])
        for prefix in ("      (a(2), 3),", "      (1, 2],", "      '''(", "      (1, 2),\\"):
            with self.subTest(prefix=prefix):
                self.unresolved(fragment("py", old.replace("      (1, 2),", prefix),
                                        new.replace("      (1, 2),", prefix)))

    def test_python_next_definition(self):
        old = "    x = 1\n    y = 2\n    z = 3\n    assert_allclose(x,y,atol=a)\n\n\ndef next_check():"
        new = old.replace("atol=a", "atol=b")
        self.recovered(fragment("py", old, new), "python-next-def", [("BSA-04", "needs_context", 53)])
        self.unresolved(fragment("py", old, new.replace("atol=b)", "atol=b")))
        self.unresolved(fragment("py", old.replace("def next_check():", "def next_check("),
                                new.replace("def next_check():", "def next_check(")))

    def test_r_new_test_and_unchanged_suffix(self):
        for tail in ("  check({", "  expect_equal(\n    fn(x),", "  output <- x"):
            old = '})\n\ntest_that("example", {\n  x <- 1\n  check(x)\n' + tail
            new = old.replace("  x <- 1", "  skip_on_cran()\n  x <- 1")
            with self.subTest(tail=tail):
                self.recovered(fragment("R", old, new), "r-test-block", [("BSA-02", "review", 53)])

    def test_r_old_and_new_share_test_scope(self):
        old = '\ntestthat::test_that("check", {\n  x <- 1\n  set.seed(7)\n  y <- runif(2)\n  test(y)'
        self.recovered(fragment("R", old, old.replace("(7)", "(8)")), "r-test-block",
                       [("BSA-07", "review", 53)])
        self.recovered(fragment("R", old, old.replace("  set.seed(7)\n", "")), "r-test-block",
                       [("BSA-07", "review", None)])
        self.recovered(fragment("R", old, old.replace("set.seed(7)", "skip_if(flag)")), "r-test-block",
                       [("BSA-01", "needs_context", 53), ("BSA-07", "review", None)])

    def test_never_balance_a_changed_r_call(self):
        old = '})\n\ntest_that("a", {\n  check(x)\n  f(1)\n  g(2)'
        for changed in ("skip(", "skip())", "f(]", "{", "x <-", "f('unfinished", "x <- r\"--{bad}-\""):
            with self.subTest(changed=changed):
                self.unresolved(fragment("R", old, old.replace("check(x)", changed)))
        self.unresolved(fragment("R", old, old.replace('test_that("a", {', 'test_that("b", {')))
        self.unresolved(fragment("R", old.replace("check(x)", "bad("), old))

    def test_no_fallback_on_non_test_fragment_or_interior_syntax_error(self):
        old = 'f({\n  x <- 1\n  y <- 2\n  f(y)\n  z <- 3'
        self.unresolved(fragment("R", old, old.replace("f(y)", "skip()")))
        old = "    if ok:\n        x = 1\n    z = 2\n    g = f(x)\n    return g"
        self.unresolved(fragment("py", old, old.replace("g = f(x)", "g = )")))

    def test_cli_modes_and_mixed_files(self):
        old = '})\n\ntest_that("SENSITIVE", {\n  x <- 1\n  f(x)\n  g(x)'
        raw = fragment("R", old, old.replace("x <- 1", "skip()"))
        raw += fragment("py", "x = 1\na = 2", "x = 1\na = 3")
        raw += fragment("py", "x = 1\na = 2", "x = 1\na = f(")
        for options, counts in [([], (2, 1)), (["--strict-context"], (1, 0))]:
            proc = subprocess.run([sys.executable, "-B", "-m", "biostat_audit", "--format", "json", *options],
                                  input=raw, capture_output=True, check=True)
            rec = json.loads(proc.stdout)
            self.assertEqual((rec["parsed_hunks"], rec["recovered_hunks"]), counts)
            self.assertTrue(rec["needs_context"])
            self.assertNotIn(b"SENSITIVE", proc.stdout)
