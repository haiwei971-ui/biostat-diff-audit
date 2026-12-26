"""Synthetic checks for code at the start, middle and end of short R patches."""
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from tests.test_hunk_evidence import assisted
from tests.test_r_edges import patch


class PairedBoundaries(unittest.TestCase):
    def restored(self, before, after, name, start=50):
        raw = patch(before, after, start)
        self.assertEqual(audit(raw, strict_context=True)["parsed_hunks"], 0)
        report = audit(raw)
        self.assertEqual((report["parsed_hunks"], report["recovered_hunks"]), (1, 1))
        self.assertEqual(report["boundary_recovery"][0]["method"], name)
        return report

    def reject(self, before, after, start=50):
        result = audit(patch(before, after, start))
        self.assertEqual((result["parsed_hunks"], result["status"]), (0, "needs_context"))
        self.assertEqual(result["observations"][0]["rule"], "coverage")

    def test_skip_inserted_on_first_line(self):
        body = 'testthat::test_that("private_title", {\n  skip_if_not_installed("example")'
        for call in ("skip_on_cran()", "testthat::skip_on_ci()"):
            right = call+"\n\n"+body
            report = self.restored(body, right, "r-test-guards", 1)
            obs, = report["observations"]
            self.assertEqual((obs["rule"], obs["status"], obs["old_line"], obs["new_line"]),
                             ("BSA-02", "review", None, 1))
            self.assertNotIn("private_title", json.dumps([report, markdown(report), sarif(report)]))
            self.reject(body, right, 50)
            self.assertEqual(self.restored(right, body, "r-test-guards", 1)["status"], "no_signal")

    def test_version_edit_matches_complete_first_call(self):
        left = ('skip_if_not_installed("sample", minimum_version = "1.2")\n'
                'skip_if_not_installed("other")\n\ntest_that("example", {')
        right = left.replace("1.2", "2.0")
        report = self.restored(left, right, "r-test-guards", 1)
        full = audit(patch(left+"\n})", right+"\n})", 1), strict_context=True)
        self.assertEqual(report["observations"], full["observations"])
        self.assertEqual(report["observations"][0]["old_line"], 1)
        self.assertEqual(report["observations"][0]["new_line"], 1)

    def test_no_inferred_start_or_guard(self):
        body = 'test_that("check", {\n skip_on_cran()'
        for call in ("private::skip_on_cran()", "testthat:::skip_on_cran()", "if (a) skip_on_cran()",
                     "fake()", "skip_on_cran(", 'skip_if_not_installed("x", minimum_version = )',
                     "skip_on_ci() + foo()", "skip_on_ci()\n}"):
            with self.subTest(call=call):
                self.reject(body, call+"\n"+body, 1)
        self.reject(body, 'test_that("other", {\n skip_on_cran()', 1)
        self.reject(body, 'skip_on_ci()\n'+body.replace("check", "other"), 1)

    def test_changed_title_requires_two_shared_guards(self):
        left = '})\n\ntest_that("original", {\n skip_on_ci()\n skip_on_cran()'
        right = left.replace("original", "different")
        self.assertEqual(self.restored(left, right, "r-test-guards")["observations"], [])
        self.reject(left, right.replace("skip_on_ci()", "skip_on_bioc()"))
        self.reject(left, right.replace('"different"', "variable"))

    def test_nested_declaration_and_changed_inner_condition(self):
        left = "}\nf <- function(a, b, c) {\n  set.seed(2)\n  if (b) {\n    run()"
        right = left.replace("b, c", "b, c, x = 1").replace("seed(2)", "seed(9)")
        result = self.restored(left, right, "r-nested-function")
        self.assertEqual([o["rule"] for o in result["observations"]], ["BSA-07"])
        for v in ("b, b", "c, b", "y, z", "b =, c"):
            self.reject(left, right.replace("b, c, x = 1", v))
        self.reject(left, right.replace("if (b)", "if (c)"))
        self.reject(left, right.replace("f <-", "other <-"))

    def test_incomplete_rhs_must_be_shared_and_unchanged(self):
        before = "start(x)\nfinish(x)\n\n# next\nresult <-"
        after = before.replace("finish(x)", "finish(x)\nskip_on_ci()")
        rep = self.restored(before, after, "r-assignment-tail")
        self.assertEqual(rep["observations"][0]["new_line"], 52)
        self.reject(before, after.replace("result", "other"))
        self.reject(before, after.replace("skip_on_ci()", "value <-"))

    def test_token_preserving_wrapper_reflow(self):
        before = "end()\nsuppressWarnings(suppressMessages({\n  x <- work(y,\n    z)\n  check(x)"
        after = before.replace("work(y,", "work(\n   y,")
        self.assertEqual(self.restored(before, after, "r-wrapper-reflow")["status"], "no_signal")
        self.reject(before, after.replace("work(", "other("))

    def test_pipe_migration_requires_matching_operands(self):
        before = "output <-\n  x %>%\n  dplyr::mutate(\n    a = 1,\n    b = 2,"
        right = before.replace("%>%", "|>")
        self.restored(before, right, "r-pipe-migration")
        self.reject(before, right.replace("x |>", "y |>"))
        self.reject(before, right.replace("b = 2", "b = 3"))
        self.reject(before, right.replace("mutate", "filter"))

    def test_snapshot_pipeline_source(self):
        left = ('test_that("check", {\n  expect_snapshot(\n    read_data(x) |>\n'
                '    apply_method(\n      arg =\n        helper(')
        right = left.replace("read_data(x)", "read_other(x)")
        self.restored(left, right, "r-snapshot-pipe", 1)
        self.reject(left, right.replace("helper", "different"), 1)
        self.reject(left, right.replace("expect_snapshot", "expect_equal"), 1)

    def test_known_snapshot_options_and_stable_pipeline(self):
        before = "setup()\nexpect_error(\n  input(x) |>\n  step(\n    arg(),"
        after = before.replace("expect_error(", "expect_snapshot(\n error = TRUE,\n transform = strip_time,")
        self.restored(before, after, "r-snapshot-wrapper")
        self.reject(before, after.replace("TRUE", "FALSE"))
        self.reject(before, after.replace("strip_time", "helper(x)"))
        self.reject(before, after.replace("step(", "different("))

    def test_literal_vector_cannot_contain_hidden_calls(self):
        before = 'x,\nc(\n "one",\n "two",\n "three",\n "four",'
        after = before.replace('"two"', '"five",\n "two"')
        self.restored(before, after, "r-literal-vector")
        self.reject(before, after, 1)
        for bad in ('other', 'skip()', 'TRUE', "c('a')"):
            self.reject(before, after.replace('"five"', bad))

    def test_terminal_test_after_nested_close(self):
        left = " finish(x)\n  })\n})"
        right = left+'\n\ntest_that("new", {\n  skip_on_ci()\n})'
        report = self.restored(left, right, "r-terminal-block")
        self.assertEqual(report["observations"][0]["rule"], "BSA-02")
        self.reject(left, right[:-1])
        self.reject(left, right, 1)


class VerifiedScope(unittest.TestCase):
    def prefix(self, start, body):
        return ("# header\n"*(47-start.count("\n"))+"setup()\n"+start+"\n"+body+"\n").encode()

    def test_attribute_option_remains_visible_in_qc(self):
        left = "  foo(x),\n  enabled = TRUE\n )\n)"
        right = left.replace("\n )\n", "\n ),\n ignore_attr = TRUE\n")
        raw = patch(left, right)
        self.assertEqual(audit(raw)["observations"][0]["rule"], "scope")
        old = "testthat::expect_equal(\n ref,\n bind("
        result = assisted(raw, self.prefix(old, right))
        self.assertEqual(result["observations"], [])
        item, = result["boundary_recovery"]
        self.assertEqual((item["evidence"], item["verified_prefix_lines"]), ("verified-comparison-option", 3))
        self.assertIn("compare attributes", markdown(result))
        self.assertEqual(sarif(result)["runs"][0]["properties"]["boundary_recovery"], [item])
        for bad in ("private::expect_equal(", "private::\nexpect_equal(", "helper(", "obj$expect_equal("):
            source = self.prefix(old.replace("testthat::expect_equal(", bad), right)
            self.assertTrue(assisted(raw, source)["needs_context"])
        source = self.prefix(old+"\n# gap"*11, right)
        self.assertTrue(assisted(raw, source)["needs_context"])
        self.assertEqual(assisted(patch(right, left), self.prefix(old, left))["observations"], [])

    def test_single_verified_function_split_preserves_reviews(self):
        left = "  )\n  }\n  run()\n}\n\n# end"
        right = "  )\n  }\n  finish()\n}\n\nsecond <- function(x) {\n  skip_on_ci()\n}\n\n# end"
        raw = patch(left, right)
        self.assertEqual([o["rule"] for o in audit(raw)["observations"]], ["scope", "BSA-02"])
        src = "first <- function(x) {\n  if (x) {\n  call("
        result = assisted(raw, self.prefix(src, right))
        self.assertEqual(result["boundary_recovery"][0]["evidence"], "verified-function-boundaries")
        self.assertEqual([o["rule"] for o in result["observations"]], ["BSA-02"])
        for bad in ("second <- function(x) {", "if (x) {"):
            image = self.prefix(src.replace("first <- function(x) {", bad), right)
            self.assertTrue(assisted(raw, image)["needs_context"])
