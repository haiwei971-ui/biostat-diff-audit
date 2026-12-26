"""Synthetic boundary pairs and adversarial controls for short R diffs."""
import difflib
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif


def patch(before, after, start=50):
    # Keep distant edits in the same test hunk, with nontrivial coordinates.
    rows = list(difflib.unified_diff((before + "\n").splitlines(True), (after + "\n").splitlines(True),
                                     "a/analysis.R", "b/analysis.R", n=100))
    rows[2] = rows[2].replace("-1,", f"-{start},").replace("+1,", f"+{start},")
    return "".join(rows).encode()


class PairedR(unittest.TestCase):
    def recover(self, before, after, method):
        raw = patch(before, after)
        strict = audit(raw, strict_context=True)
        self.assertEqual((strict["parsed_hunks"], strict["status"]), (0, "needs_context"))
        report = audit(raw)
        self.assertEqual(report["patch_sha256"], strict["patch_sha256"])
        self.assertEqual((report["parsed_hunks"], report["recovered_hunks"]), (1, 1))
        self.assertEqual(report["boundary_recovery"][0]["method"], method)
        self.assertNotIn("coverage", [o["rule"] for o in report["observations"]])
        return report

    def reject(self, before, after, start=50):
        report = audit(patch(before, after, start))
        self.assertEqual((report["parsed_hunks"], report["recovered_hunks"]), (0, 0))
        self.assertEqual([(o["rule"], o["status"]) for o in report["observations"]],
                         [("coverage", "needs_context")])

    def test_cropped_formals_and_real_body_edits(self):
        before = "  a,\n  b = FALSE,\n  mode = 1) {\n  set.seed(7)\n  run()\n  print(x)"
        after = before.replace("mode = 1", "mode = 1,\n  keep = TRUE").replace("seed(7)", "seed(8)")
        rep = self.recover(before, after, "r-formals")
        self.assertEqual([(o["rule"], o["status"], o["old_line"], o["new_line"])
                          for o in rep["observations"]], [("BSA-07", "review", 53, 54)])
        self.assertEqual(self.recover(after, before, "r-formals")["observations"][0]["old_line"], 54)
        self.reject(before, after, 1)

    def test_formals_must_be_complete_and_distinct(self):
        before = "  a,\n  b = 2,\n  c = 1) {\n  run()\n  print(x)"
        for value in ("c =", "b = 1", "c = 1,", "c = f(]", "c = 1 d = 2", "c = 1\n  d = 2"):
            with self.subTest(value=value):
                self.reject(before, before.replace("c = 1", value))

    def test_unseen_call_requests_scope_and_preserves_nested_findings(self):
        before = '  a = "private_label",\n  b = c(1, 2),\n  value = mean(x, na.rm = FALSE)\n)\nnext_step()'
        rep = self.recover(before, before.replace("FALSE", "TRUE"), "r-arguments")
        self.assertEqual([(o["rule"], o["status"], o["new_line"]) for o in rep["observations"]],
                         [("scope", "needs_context", 52), ("BSA-05", "review", 52)])
        self.assertTrue(rep["needs_context"])
        self.assertEqual(rep["status"], "review")
        md = markdown(rep)
        self.assertIn("Inspect the enclosing", md)
        results = sarif(rep)["runs"][0]["results"]
        self.assertEqual([(r["ruleId"], r["level"]) for r in results],
                         [("scope", "note"), ("BSA-05", "warning")])
        self.assertNotIn("private_label", json.dumps([rep, md, results]))

    def test_argument_tail_whitespace_and_nested_parent(self):
        before = "    x,\n    y,\n    NULL,\n    z\n  ),\n  next_call("
        self.assertEqual(self.recover(before, before.replace("NULL", "  NULL"),
                                      "r-arguments")["observations"], [])
        before = "    x = 1,\n    y = 2\n  ),\n  value = 1\n)\nend()"
        rep = self.recover(before, before.replace("value = 1", "value = 2"), "r-arguments")
        self.assertEqual(rep["status"], "needs_context")
        self.assertEqual(rep["observations"][0]["rule"], "scope")
        self.reject(before, before.replace("value = 1", "value ="))
        self.reject(before, before.replace("value = 1", "value = 2,"))
        self.reject(before, before.replace("value = 1", "value = 2\n  ]"))

    def test_namespace_boundary_preserves_test_scope_and_skip(self):
        before = 'x <- 1\n\ntest_that("private_label", {\n  check(x)\n  out <- expect_silent(\n    f(\n      x,'
        after = before.replace("test_that", "testthat::test_that").replace(
            "expect_silent", "testthat::expect_silent").replace("check(x)", "skip_on_ci()")
        rep = self.recover(before, after, "r-namespace")
        self.assertEqual([(o["rule"], o["new_line"]) for o in rep["observations"]], [("BSA-02", 53)])
        self.assertNotIn("private_label", json.dumps(rep))
        for bad in ("other::expect_silent", "testthat:::expect_silent", "testthat::expect_equal"):
            self.reject(before, after.replace("testthat::expect_silent", bad))
        self.reject(before, after.replace("private_label", "different"))
        self.reject(before, after.replace("out <-", "other <-"))
        self.reject(before, after.replace("    f(", "    g("))

    def test_model_namespace_requires_the_same_arguments_and_target(self):
        before = "  )\n  fit <- coxph(\n    formula = model,\n    data = d,\n    ties = method"
        after = before.replace("coxph", "survival::coxph")
        rep = self.recover(before, after, "r-namespace")
        self.assertIn("BSA-19", [o["rule"] for o in rep["observations"]])
        self.assertEqual(rep["status"], "needs_context")
        self.reject(before, after.replace("data = d", "data = other"))
        self.reject(before, after.replace("survival::", "untrusted::"))

    def test_test_sequence_with_an_edited_pipe_into_a_cropped_call(self):
        before = ('  )\n  x <- data %>%\n    clean()\n})\n\ntest_that("next", {\n'
                  '  tab <- group(\n    sample\n  ) %>%\n    present(\n      x = 1,\n      y = 2,')
        after = before.replace("%>%", "|>")
        rep = self.recover(before, after, "r-test-sequence")
        self.assertEqual(rep["observations"], [])
        self.reject(before, after.replace("y = 2", "y = 3"))
        self.reject(before, after.replace(") |>", ") |> broken("))
        self.reject(before.replace("y = 2,", "y ="), after.replace("y = 2,", "y ="))

    def test_test_sequence_with_pipe_on_the_leading_close(self):
        before = ('  x = 1,\n  y = 2\n) %>%\n  build()\n})\n\ntest_that("next", {\n'
                  '  check(x)\n  y <- show(\n    a,')
        after = before.replace("%>%", "|>").replace("check(x)", "skip()")
        rep = self.recover(before, after, "r-test-sequence")
        self.assertEqual(rep["observations"][0]["rule"], "BSA-01")
        self.reject(before, after.replace("build()", "other()"))
        self.reject(before, after.replace("next", "different"))

    def test_function_split_and_join_keep_real_edits(self):
        before = "one <- function(x,\n    a,\n    b = 2) {\n  set.seed(5)\n  tab <- list(\n    f("
        after = before.replace("b = 2) {", "b = 3) {\n  run()\n}\ntwo <- function(x) {").replace("(5)", "(6)")
        for left, right in ((before, after), (after, before)):
            rep = self.recover(left, right, "r-function-split")
            self.assertTrue(rep["needs_context"])
            self.assertEqual([o["rule"] for o in rep["observations"]], ["scope", "BSA-07"])
        self.reject(before, after.replace("two <- function(x)", "if (x)"))
        self.reject(before, after.replace("two <- function(x)", "two <- function(x, x)"))
        self.reject(before, after.replace("  run()\n}", "  run()"))

    def test_split_with_visible_function_end(self):
        before = "  )\n  }\n  run()\n}\n\ntwo <- function(x) {\n  skip()\n}"
        after = "  )\n  }\n  finish()\n}"
        # The first closing brace aligns in this diff, leaving no trailing
        # context. An additional shared blank line anchors the last one.
        self.reject(after, before)
        before = before[:-1] + "\n}"
        after = after[:-1] + "\n}"
        rep = self.recover(after, before, "r-function-split")
        self.assertEqual([(o["rule"], o["new_line"]) for o in rep["observations"]],
                         [("scope", 53), ("BSA-01", 56)])
        self.reject(after, before.replace("two <- function(x)", "if (ok)"))
