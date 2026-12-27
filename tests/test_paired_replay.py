"""Synthetic controls for recovered tests, declarations, UI code and caller checks."""
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from tests.test_r_edges import patch
from tests.test_r_peers import series


class ShortTests(unittest.TestCase):
    def test_file_guard_before_nested_call(self):
        before = ('skip_if_not_installed("pkg")\n\ntest_that("private_title", {\n'
                  '  testthat::skip_if_not_installed("dep", "1.0")\n\n'
                  '  set.seed(8)\n  out <- suppressWarnings(pkg::fit(')
        after = "skip_on_ci()\n"+before.replace("testthat::", "")
        raw = patch(before, after, 1)
        result = audit(raw)
        obs, = result["observations"]
        self.assertEqual((obs["rule"], obs["new_line"], obs["old_line"]), ("BSA-02", 1, None))
        self.assertEqual(result["boundary_recovery"][0]["method"], "r-test-preamble")
        self.assertEqual(audit(raw, strict_context=True)["parsed_hunks"], 0)
        self.assertNotIn("private_title", json.dumps(result))
        for bad in ("other::skip_on_ci()", "if (ok) skip_on_ci()", "skip_on_ci() +"):
            self.assertEqual(audit(patch(before, after.replace("skip_on_ci()", bad), 1))["parsed_hunks"], 0)

    def test_dependency_and_tolerance_in_inserted_tests(self):
        before = '    run(x),\n    "ok"\n  )\n})'
        after = before[:-2]+('  skip_if_not_installed("dep")\n})\n\ntest_that("private_title", {\n'
                            '  expect_equal(x, y, tolerance = 0.2)\n})')
        result = audit(patch(before, after))
        self.assertEqual([(o["rule"], o["status"], o["new_line"]) for o in result["observations"]],
                         [("BSA-02", "review", 53), ("BSA-03", "needs_context", 57)])
        self.assertEqual(result["boundary_recovery"][0]["method"], "r-terminal-sequence")
        # The same patch with the unchanged close aligned to the later test.
        raw = patch(before, after).replace(b" })\n+", b"+})\n+")
        aligned = audit(raw[:-4]+b" })\n")
        self.assertEqual(aligned["boundary_recovery"][0]["method"], "r-test-extension")
        self.assertEqual(aligned["observations"], result["observations"])
        for bad in ('other::test_that("private_title"', 'test_that(label()'):
            self.assertEqual(audit(patch(before, after.replace('test_that("private_title"', bad)))["parsed_hunks"], 0)

    def test_renumbered_tests_require_shared_body(self):
        a = '  )\n})\n# old\ntest_that("Group 2", {\n  tbl <- data.frame(\n    x = 1,\n    y = 2,'
        b = a.replace("Group 2", "Group 42")
        result = audit(patch(a, b))
        self.assertEqual(result["boundary_recovery"][0]["method"], "r-test-series")
        for bad in [b.replace("x = 1", "x = 5"), b.replace("data.frame", "eval"), b.replace('"Group 42"', "title")]:
            self.assertEqual(audit(patch(a, bad))["parsed_hunks"], 0)

    def test_repeated_guards_keep_candidates_in_first_key_order(self):
        def change(title, dep="new"):
            a = ('\ntest_that("'+title+'", {\n  skip_on_ci()\n  skip_if_not_installed("old")\n'
                 '  skip_if(!available())\n\n  result <- build(x) %>%')
            return a, a.replace('"old"', '"'+dep+'"')
        first, second = change("private_title"), change("other")
        result = audit(series(first, second, first))
        a, b, c = result["observations"]
        self.assertEqual([r["status"] for r in (a, b, c)], ["needs_context", "needs_context", "review"])
        self.assertEqual([r["new_line"] for r in (a, b, c)], [53, 83, 68])
        for idx in (0, 2):
            self.assertEqual(result["boundary_recovery"][idx]["candidate_old_lines"], [53, 83])
        self.assertIn("repeated test titles", markdown(result))
        self.assertNotIn("private_title", json.dumps([result, markdown(result), sarif(result)]))
        for raw in (series(first, second), series(first, first, split=(1,)),
                    series(first, change("private_title", "other"))):
            self.assertEqual([r["status"] for r in audit(raw)["observations"]], ["review"]*2)


class ShortMargins(unittest.TestCase):
    def test_ui_string_tail_is_opaque_and_unchanged(self):
        a = ('  });\n  ",\n  ns("fixed"),\n  ns("private_name"),\n  ns("fixed")\n )\n)')
        b = a.replace("private_name", "updated")
        item, = audit(patch(a, b))["boundary_recovery"]
        self.assertEqual(item["method"], "r-widget-bindings")
        for bad in (b.replace("updated", "x\\n"), b.replace('ns("updated")', "skip_on_ci()"),
                    b.replace("});", "skip_on_ci()")):
            self.assertEqual(audit(patch(a, bad))["parsed_hunks"], 0)

    def test_cropped_formals_and_invalid_operand(self):
        a = "f <- function(x,\n  y = TRUE,\n  z = 2,\n  w = 3,\n  other = 1,"
        b = a.replace("  z", "  option = FALSE,\n  z")
        self.assertEqual(audit(patch(a, b))["parsed_hunks"], 1)
        for bad in ("y = FALSE", "option =", "option = run("):
            self.assertEqual(audit(patch(a, b.replace("option = FALSE", bad)))["parsed_hunks"], 0)

    def test_reordered_formals_cannot_anchor_open_definition(self):
        a = "}\nchoose <- function(x, y, z) {\n  set.seed(2)\n  run()"
        b = a.replace("y, z", "y, z, flag = TRUE").replace("seed(2)", "seed(4)")
        obs, = audit(patch(a, b))["observations"]
        self.assertEqual((obs["rule"], obs["old_line"], obs["new_line"]), ("BSA-07", 52, 52))
        self.assertEqual(audit(patch(a, b.replace("y, z", "z, y")))["parsed_hunks"], 0)

    def test_balanced_neighbors_and_missing_closers(self):
        a = 'config <- list(\n  "key-a" = option,\n  "key-b" = 1,\n  "key-c" = TRUE,\n  "key-d" = 2'
        b = a.replace('  "key-c"', '  "new-key" = !option,\n  "key-c"')
        self.assertEqual(audit(patch(a, b))["parsed_hunks"], 1)
        self.assertEqual(audit(patch(a, b.replace("!option", "(!option")))["parsed_hunks"], 0)


class CallerChecks(unittest.TestCase):
    def manual(self, raw, evidence):
        result = audit(raw)
        item, = [v for v in result["boundary_recovery"] if v.get("evidence") == evidence]
        self.assertIs(item["caller_verified"], False)
        self.assertIn(item["qc_check"], markdown(result))
        self.assertIn("caller unverified", markdown(result))
        self.assertIn(item, sarif(result)["runs"][0]["properties"]["boundary_recovery"])
        self.assertNotIn("after_sha256", result)
        return item

    def test_stylesheet_must_match_script(self):
        a = ('  version = utils::packageVersion("ui"),\n  package = "ui",\n  src = "private_name",\n'
             '  style = "private_name.css",\n  script = "private_name.js"\n )\n}')
        b = a.replace("style =", "stylesheet =")
        self.manual(patch(a, b), "widget-style")
        self.assertTrue(audit(patch(a, b.replace("private_name.css", "other.css")))["needs_context"])

    def test_literal_names_retain_review_of_omitted_call(self):
        a = ' "alpha",\n "beta",\n "gamma",\n "delta"\n )\n)'
        b = a.replace('"delta"', '"delta",\n "private_name"')
        self.manual(patch(a, b), "literal-name")
        for name in ('"beta"', 'dynamic_name', '"bad path"'):
            self.assertTrue(audit(patch(a, b.replace('"private_name"', name)))["needs_context"])

    def test_forwarded_dots_keep_rule_facts(self):
        a = " x,\n first = first,\n second = second,\n option = option\n )\n } else {\n  other("
        b = a.replace("option = option", "option = option,\n ...")
        self.manual(patch(a, b), "dots-forwarding")
        self.assertTrue(audit(patch(a, b.replace("option = option", "option = different")))["needs_context"])
        report = audit(patch(a, b.replace("option = option", "option = mean(x, na.rm = TRUE)")))
        self.assertIn("BSA-05", [o["rule"] for o in report["observations"]])
        self.assertFalse(any("qc_check" in p for p in report["boundary_recovery"]))

    def test_alias_without_other_edits_retains_scope(self):
        a = " first = first,\n second = second,\n legacy = value,\n last = last\n )\n return(result)"
        self.assertTrue(audit(patch(a, a.replace("legacy", "value")))["needs_context"])
