"""Regression and rejection controls for paired R blocks and verified context."""
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from tests.test_hunk_evidence import assisted
from tests.test_r_edges import patch


def image(prefix, right, gap=0):
    data = prefix.split("\n")+["# gap"]*gap
    return ("# header\n"*(48-len(data))+"setup()\n"+"\n".join(data)+"\n"+right+"\n").encode()


class PairedContext(unittest.TestCase):
    def recover(self, left, right, name, start=50):
        raw = patch(left, right, start)
        self.assertEqual(audit(raw, strict_context=True)["parsed_hunks"], 0)
        report = audit(raw)
        self.assertEqual((report["parsed_hunks"], report["recovered_hunks"]), (1, 1))
        self.assertEqual(report["boundary_recovery"][0]["method"], name)
        return report

    def reject(self, left, right, start=50):
        report = audit(patch(left, right, start))
        self.assertEqual((report["status"], report["parsed_hunks"]), ("needs_context", 0))
        self.assertEqual(report["observations"][0]["rule"], "coverage")

    def test_guard_and_new_tests_after_nested_close(self):
        a = "    expect_true(ok)\n  })\n)"
        added = ('\nskip_if_not_installed("pkg")\ntest_that("private_title", {\n  skip_on_cran()\n'
                 '  expect_equal(x, y, tolerance = 0.03)\n})')
        report = self.recover(a, a+added, "r-terminal-block")
        self.assertEqual([(o["rule"], o["new_line"]) for o in report["observations"]],
                         [("BSA-02", 53), ("BSA-02", 55), ("BSA-03", 56)])
        self.assertNotIn("private_title", json.dumps([report, markdown(report), sarif(report)]))
        for bad in (added[:-1], added.replace("test_that", "remote::test_that"),
                    added.replace("0.03", ""), added.replace('"pkg"', "pkg")):
            self.reject(a, a+bad)
        self.reject(a, a+added, 1)

    def test_title_edits_require_matching_assertions(self):
        a = 'test_that("first", {\n  expect_true(x)\n  expect_false(y)'
        b = a.replace("first", "second").replace("  expect_true", "  skip_on_cran()\n  expect_true")
        report = self.recover(a, b, "r-test-title", 1)
        self.assertEqual(report["observations"][0]["new_line"], 2)
        self.reject(a, b)
        for bad in ('custom::skip_on_cran()', 'skip_if_not_installed()', 'unknown()', 'x <-'):
            self.reject(a, b.replace("skip_on_cran()", bad), 1)
        self.reject(a, b.replace('"second"', "title()"), 1)
        self.reject(a, b.replace("expect_false(y)", "expect_false(z)"), 1)

    def test_changed_guard_after_shared_close(self):
        a = '})\ntest_that("old", {\n  skip_if_offline()\n  skip_if_not_installed("abc")'
        b = a.replace('"old"', '"new"').replace("  skip_if_offline()", "  skip_on_ci()\n  skip_if_offline()")
        report = self.recover(a, b, "r-test-title")
        self.assertEqual([o["rule"] for o in report["observations"]], ["BSA-02"])
        self.reject(a, b.replace("skip_if_offline", "other_fn"))

    def test_seed_scope_and_guards_in_moved_setup(self):
        calls = "  expect_true(a)\n  expect_true(b)"
        a = ('})\nset.seed(4)\ntest_that("one", {\n'+calls+'\n})\ntest_that("two", {\n'+calls)
        b = ('})\ntest_that("one", {\n  skip_on_ci()\n  set.seed(4)\n'+calls+
             '\n})\ntest_that("two", {\n  skip_on_cran()\n'+calls)
        report = self.recover(a, b, "r-test-setup")
        self.assertEqual([(o["rule"], o["old_line"], o["new_line"]) for o in report["observations"]],
                         [("BSA-02", None, 52), ("BSA-02", None, 58), ("BSA-07", 51, None)])
        self.assertIn("seed placement", markdown(report))
        self.reject(a, b.replace('"one"', '"other"'))

    def test_with_environment_and_seed_location(self):
        a = 'withr::with_environment(\n new.env(),\n test_that("a", {\n  set.seed(1)\n  go()'
        b = a.replace("seed(1)", "seed(2)")
        self.assertEqual(self.recover(a, b, "r-test-environment")["observations"][0]["new_line"], 53)
        self.reject(a, b.replace("new.env()", "other()"))

    def test_edited_end_then_a_complete_definition(self):
        a = "  if (ok) {\n    set.seed(1)\n  }\n}"
        b = a.replace("seed(1)", "seed(2)")+"\n\nother <- function(z) {\n  skip_on_ci()\n}"
        report = self.recover(a, b, "r-terminal-sequence")
        self.assertEqual([o["new_line"] for o in report["observations"]], [51, 56])
        self.reject(a, b[:-1])
        self.reject(a, b.replace("function(z)", "function(z, z)"))
        self.reject(a, b.replace("skip_on_ci()", "y <-"))

    def test_shared_literal_and_pipe_anchors(self):
        a = '"A",\n"B",\n"C",\n"D",'
        b = a.replace('"B",', '"B",\n"X",')
        self.recover(a, b, "r-literal-rows")
        self.reject(a, b.replace('"X"', 'do_it()'))
        a = "prepare()\nset.seed(2)\nx <-\n  get_df(x) |>\n  pkg::transform(x) |>"
        b = a.replace("seed(2)", "seed(3)")
        self.assertEqual(self.recover(a, b, "r-pipe-tail")["observations"][0]["new_line"], 51)
        self.reject(a, b.replace("transform", "join"))

    def test_prose_only_before_complete_if(self):
        a = '    is unavailable."\n  )\n}\nif (ready) {\n  run()\n}'
        b = a.replace("if (ready)", "param # force lookup\nif (ready)")
        self.recover(a, b, "r-string-end")
        for bad in ("param +", "run()", '"bad', "a <-"):
            self.reject(a, b.replace("param", bad))
        self.reject(a, b, 1)
        self.reject(a.replace("is unavailable", "x()"), b.replace("is unavailable", "x()"))

    def test_nested_function_call_and_branch(self):
        a = 'fit <- function(x, y) {\n  call(\n    a = 1,\n    b = 2,\n    c = 3,\n    d = 4'
        b = a.replace("  call(", "  skip_on_ci()\n  call(").replace("b = 2", "b = 6")
        self.assertEqual(self.recover(a, b, "r-function-chain")["observations"][0]["new_line"], 51)
        self.reject(a, b.replace("call(", "other("))
        self.reject(a, b.replace("b = 6", "b = "))
        a = "x <- f()\nif (x) {\n  if (flag) {\n    run()"
        b = a.replace("if (x)", "if (ok && x)")
        self.recover(a, b, "r-branch-chain")
        self.reject(a, b.replace("ok && x", "ok &&"))

    def test_lifecycle_call_requires_stable_family(self):
        a = 'if (ok) {\n  lifecycle::deprecate_soft(\n    "1",\n    "x",\n    "y"'
        b = a.replace("soft", "warn")
        self.recover(a, b, "r-lifecycle")
        self.reject(a, b.replace("warn", "unknown"))
        self.reject(a, b.replace("lifecycle", "private"))

    def test_null_handlers_only(self):
        a = "} else {\n  signal(x)\n},\n  quiet = function(e) NULL\n)\ninvisible(x)"
        b = a.replace(" NULL", " NULL,\n  resume = function(z) NULL")
        self.recover(a, b, "r-handlers")
        self.reject(a, b.replace("function(z) NULL", "function(z) skip()"))
        self.reject(a, b.replace("resume =", "quiet ="))

    def test_paired_method_header_and_nested_call(self):
        a = ("  end()\n},\nrun = function(x, y) {\n  inner <- function() {\n"
             "    .Call(\n      name,\n      x,\n      y,\n      value")
        b = a.replace("x, y", "x, z, y").replace("      y,", "      z,\n      y,")
        self.recover(a, b, "r-nested-method")
        self.reject(a, b.replace("x, z, y", "y, z, x"))
        self.reject(a, b.replace(".Call(", "other("))

    def test_snapshot_pipe_and_operand_change(self):
        a = "})\nexpect_snapshot(error = TRUE, {\n  evaluate(\n    ~ a %>% f(),\n    data\n  )"
        b = a.replace("%>%", "|>")
        self.recover(a, b, "r-snapshot-pipe")
        self.reject(a, b.replace("a |>", "b |>"))

    def test_terminal_multiple_definitions_preserve_guard(self):
        a = "  }\n  invisible(TRUE)\n}"
        b = a+'\n\nfirst <- function(x) {\n  f(x)\n}\nsecond <- function(y) {\n  skip_on_ci()\n}'
        obs, = self.recover(a, b, "r-terminal-block")["observations"]
        self.assertEqual((obs["rule"], obs["new_line"]), ("BSA-02", 58))
        self.reject(a, b.replace("f(x)", "f(x) +"))
        self.reject(a, b.replace("first <-", "first +"))

    def test_nested_guard_after_closed_arguments(self):
        a = "  x,\n  y\n)\n} else if (x) {\n  run()\n} else {\n  stop()"
        b = a.replace("if (x)", "if (ok && x)")
        self.recover(a, b, "r-branch-chain")
        self.reject(a, b.replace("ok && x", "ok &&"))
        self.reject(a, b.replace("run()", "skip()"))


class SourceEvidence(unittest.TestCase):
    def test_unresolved_join_requires_unique_identical_call(self):
        join = "  dplyr::full_join(left, right, by = keys)"
        a = "}\n}\n\nfinish()\n}"
        b = "}\n}\n\nif (other) {\n  mean(x, na.rm = TRUE)\n"+join+"\n  }\n\nfinish()\n}"
        prefix = "if (flag) {\n"+join+"\n} else {\n  use(x)"
        raw = patch(a, b)
        base = audit(raw)
        self.assertEqual([(o["rule"], o["old_line"]) for o in base["observations"]],
                         [("BSA-05", None), ("BSA-13", None)])
        result = assisted(raw, image(prefix, b))
        self.assertEqual(result["observations"], base["observations"])
        obs = result["observations"][1]
        self.assertEqual((obs["status"], obs["old_line"], obs["new_line"]), ("needs_context", None, 55))
        item, = result["boundary_recovery"]
        self.assertEqual((item["evidence"], item["unchanged_old_line"], item["new_line"]), ("verified-unchanged-join", 47, 55))
        self.assertIn("old line 47", markdown(result))
        self.assertEqual(sarif(result)["runs"][0]["properties"]["boundary_recovery"], [item])
        for bad in (join+"\n"+prefix, prefix.replace("keys", "different"), prefix.replace("dplyr", "other"),
                    prefix.replace("full_join", "left_join"), prefix+"\n# gap"*9):
            rejected = assisted(raw, image(bad, b))
            self.assertEqual(rejected["observations"], base["observations"])
            self.assertNotIn("unchanged_old_line", rejected["boundary_recovery"][0])

    def test_case_when_prefix_and_dynamic_fallback(self):
        a = '  x == "a" ~ "one",\n  x == "b" ~ "two",\n  TRUE ~ "other"\n)\nres'
        b = a.replace("  TRUE", '  x == "c" ~ "three",\n  TRUE')
        prefix = "res <- dplyr::case_when("
        raw = patch(a, b)
        self.assertTrue(audit(raw)["needs_context"])
        result = assisted(raw, image(prefix, b))
        self.assertFalse(result["needs_context"])
        self.assertIn("category assignments", markdown(result))
        for bad in ("res <- other::case_when(", "res <- dplyr::other(", "private::\n"+prefix):
            self.assertTrue(assisted(raw, image(bad, b))["needs_context"])
        dynamic = b.replace('"three"', "calc()")
        self.assertTrue(assisted(patch(a, dynamic), image(prefix, dynamic))["needs_context"])

    def test_verify_forwarding_and_reject_foreign_qualifier(self):
        a = " x,\n a = a,\n b = b,\n c = c\n ),\n level = level,\n mode = mode,"
        b = a.replace("c = c", "c = c,\n d = d")
        raw = patch(a, b)
        self.assertTrue(audit(raw)["needs_context"])
        good = assisted(raw, image("insight::get_parameters(", b))
        self.assertEqual(good["observations"], [])
        self.assertIn("forwarded arguments", markdown(good))
        for bad in ("private::get_parameters(", "insight::get_parameters(\n x = 1,", "list("):
            self.assertTrue(assisted(raw, image(bad, b))["needs_context"])
        self.assertEqual(audit(patch(a, b.replace("d = d", "d = other")))["parsed_hunks"], 0)

    def test_snapshot_control_requires_same_operands(self):
        a = " a = a,\n b = b,\n c = c,\n control = obj\n )\n })"
        b = a.replace("control = obj", "control = settings()")
        prefix = "expect_snapshot({\n  out <- pkg::fit(\n  data,"
        raw = patch(a, b)
        self.assertTrue(audit(raw)["needs_context"])
        result = assisted(raw, image(prefix, b))
        self.assertFalse(result["needs_context"])
        self.assertIn("control settings", markdown(result))
        for bad in ("other({", "pkg::expect_snapshot({"):
            self.assertTrue(assisted(raw, image(prefix.replace("expect_snapshot({", bad), b))["needs_context"])

    def test_only_literal_strings_can_bridge_a_vector_gap(self):
        first = '"a", "b", "c",\n"d", "e", "f"\n),\ntype = c(\n"a", "b", "c",\n"v", "w", "z",'
        last = '"g", "h", "i",\n"j", "k", "l"\n),\nstringsAsFactors = FALSE\n)'
        a = patch(first, first.replace('"d"', '"z"').replace('c(\n"a"', 'c(\n"b"'))
        b = patch(last, last.replace('"j"', '"y"'), 58)
        raw = a+b"".join(b.splitlines(True)[2:])
        def result(gap):
            body = first.replace('"d"', '"z"').replace('c(\n"a"', 'c(\n"b"')+"\n"+gap+"\n"+last.replace('"j"', '"y"')
            return assisted(raw, image("df <- data.frame(a = c(", body))
        self.assertTrue(audit(raw)["needs_context"])
        good = result('"s",\n"t",')
        self.assertFalse(good["needs_context"])
        self.assertIn("literal vectors", markdown(good))
        for gap in ('"s",\nvariable,', 'f(),\n"t",', '"s"\n"t",'):
            self.assertTrue(result(gap)["needs_context"])
