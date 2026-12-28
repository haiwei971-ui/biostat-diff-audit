"""Positive and negative controls for clipping at R expression boundaries."""
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from tests.test_hunk_evidence import assisted
from tests.test_r_edges import patch


class PairedSequences(unittest.TestCase):
    def restored(self, left, right, method, start=50):
        raw = patch(left, right, start)
        self.assertEqual(audit(raw, strict_context=True)["parsed_hunks"], 0)
        report = audit(raw)
        self.assertEqual((report["parsed_hunks"], report["recovered_hunks"]), (1, 1))
        self.assertEqual(report["boundary_recovery"][0]["method"], method)
        return report["observations"]

    def reject(self, left, right, start=50):
        report = audit(patch(left, right, start))
        self.assertEqual((report["parsed_hunks"], report["status"]), (0, "needs_context"))
        self.assertEqual(report["observations"][0]["rule"], "coverage")

    def test_terminal_conditional_preserves_missing_baseline(self):
        left = "  }\n}\n"
        right = left+"\nif (ok) {\n  model <- survival::Surv(time, status) ~ arm\n}"
        obs = self.restored(left, right, "r-terminal-block")
        self.assertEqual([(o["rule"], o["new_line"], o["status"]) for o in obs],
                         [(f"BSA-{k}", 54, "needs_context") for k in (17, 18, 19)])
        for bad in ("if () { x }", "if (x &&) { run() }", "if (x) { a <- }",
                    "if (x) { run() }\nleak()", "if (x) { run( }"):
            self.reject(left, left+"\n"+bad)
        self.reject(left, right, 1)

    def test_terminal_whitespace_only(self):
        for left in ('  "x", NA\n  )', '  invisible(x)\n}'):
            self.assertEqual(self.restored(left+"\n", left, "r-terminal-block"), [])
            self.reject(left, left+"\nunit()")

    def test_insert_complete_test_and_align_previous_close(self):
        old = '  setup()\n  expect_equal(a, b)\n})\n'
        new = ('  setup()\n  expect_identical(a, b)\n})\n'
               'test_that("new test", {\n  expect_equal(y, z, tolerance = 0.3)\n})\n')
        obs = self.restored(old, new, "r-adjacent-tests")
        # The inserted test cannot explain a removed assertion in its neighbour.
        self.assertEqual([(o["rule"], o["old_line"], o["new_line"], o["status"]) for o in obs],
                         [("BSA-03", None, 54, "needs_context"), ("BSA-03", 51, None, "review")])
        for bad in ("helper", "other::test_that", "testthat:::test_that"):
            self.reject(old, new.replace("test_that", bad))
        self.reject(old, new.replace('"new test"', 'foo()'))
        self.reject(old, new.replace("0.3", ""))

    def test_nested_example_requires_both_titles(self):
        a = 'testthat::describe("a", {\n  testthat::it("b", {\n    check()'
        b = a.replace("  testthat", "  skip_on_ci()\n  testthat")
        self.assertEqual(self.restored(a, b, "r-test-groups", 1)[0]["rule"], "BSA-02")
        self.reject(a, b.replace('"b"', '"z"'), 1)

    def test_member_list(self):
        a = "  run = function(z) {\n    set.seed(1)\n  },"
        b = a.replace("seed(1)", "seed(2)")
        self.assertEqual(self.restored(a, b, "r-method-list")[0]["rule"], "BSA-07")
        self.reject(a, b.replace("run =", "different ="))
        self.reject(a, b.replace("seed(2)", "seed(2) +"))
        a = "  private$start()\n  work()\n},\n# next"
        b = "  private$start()\n  run()\n},\nnext_item = function(x) {\n  skip_if_not(x)\n},\n# next"
        self.assertEqual(self.restored(a, b, "r-method-list")[0]["rule"], "BSA-01")
        for bad in ("helper(x)", "function(x, x)", "function(x = )"):
            self.reject(a, b.replace("function(x)", bad))

    def test_closed_members_with_cropped_parens(self):
        a = ")\nself$first()\nprivate$second()\n},"
        b = ")\nprivate$second()\nself$first()\n},"
        self.assertEqual(self.restored(a, b, "r-method-list"), [])
        self.reject(a, b.replace("self$", "other$"))
        a = "break\n}\n}\n}\n)\n)"
        b = "break\n}\n}\n},\nstart = function(x) {\n  skip_if_not(x)\n}\n)\n)"
        self.assertEqual(self.restored(a, b, "r-method-list")[0]["new_line"], 55)
        self.reject(a, b.replace("start =", "start <-"))

    def test_row_width_and_literal_type(self):
        a = '"a", "b",\n"d", NA,'
        b = a.replace('"d"', '"x", "z",\n"d"')
        self.assertEqual(self.restored(a, b, "r-literal-rows"), [])
        for value in ("f()", "a", '"q", NA', 'NA + 1'):
            self.reject(a, b.replace('"z"', value))
        self.reject(a, b, 1)

    def test_clipped_call_comment_requires_unchanged_tokens(self):
        a = "widget(\n kind = 1,\n x\n)\n),"
        b = a.replace("1,", "1, # note")
        self.assertEqual(self.restored(a, b, "r-commented-call"), [])
        self.reject(a, b.replace("kind = 1", "kind = 2"))

    def test_guard_reordering_above_with_options(self):
        a = 'skip_on_ci()\nskip_on_cran()\nwithr::with_options(\n list(a = 1),'
        b = a.replace("skip_on_ci()\nskip_on_cran()", "skip_on_cran()\nskip_on_ci()")
        self.restored(a, b, "r-guard-options", 1)
        self.reject(a, b.replace("skip_on_cran", "custom::skip_on_cran"), 1)
        self.reject(a, b, 50)

    def test_call_in_condition_or_callback(self):
        a = "if (ready) {\n  display(\n    x = 1,\n    a,\n    b"
        b = a.replace("x = 1", "x = 2")
        self.restored(a, b, "r-conditional-call")
        self.reject(a, b.replace("display", "filter"))
        a = "init()\nx <- suppressWarnings(pkg::run(\n  par = 2,\n  fn = function(x) {\n    x"
        b = a.replace("par = 2", "par = 3")
        self.restored(a, b, "r-callback")
        self.reject(a, b.replace("pkg::", "other::"))
        self.reject(a, b.replace("par = 3", "par = "))

    def test_following_branch_and_declarations(self):
        a = "if (x) {\n  go()\n} else if (!y) {\n  work()"
        b = a.replace("!y", "!y && ok")
        self.restored(a, b, "r-conditional-branch")
        self.reject(a, b.replace("&& ok", "&&"))
        a = "}\nf <- function(a, b) {\n  set.seed(1)\n  run()"
        b = a.replace("a, b", "a, b, c = TRUE").replace("seed(1)", "seed(3)")
        self.assertEqual(self.restored(a, b, "r-declarations")[0]["new_line"], 52)
        for bad in ("b, a", "a, a", "u, b"):
            self.reject(a, b.replace("a, b", bad))

    def test_shared_trailing_pipe(self):
        a = "helper()\n)\nset.seed(1)\nx <- run(\n  f() |>"
        b = a.replace("seed(1)", "seed(9)")
        self.assertEqual(self.restored(a, b, "r-pipe-tail")[0]["rule"], "BSA-07")
        self.reject(a, b.replace("f()", "f"))


class VerifiedSettings(unittest.TestCase):
    def check(self, prefix, left, right, expected=None):
        image = ("# prior\n"*(47-prefix.count("\n"))+"setup()\n"+prefix+"\n"+right+"\n").encode()
        raw = patch(left, right)
        self.assertIn("scope", [o["rule"] for o in audit(raw)["observations"]])
        result = assisted(raw, image)
        item, = result["boundary_recovery"]
        if not expected:
            self.assertIn("scope", [o["rule"] for o in result["observations"]])
            self.assertNotIn("verified_prefix_lines", item)
            return
        self.assertEqual(item["evidence"], expected)
        self.assertEqual(item["verified_prefix_lines"], prefix.count("\n")+1)
        self.assertEqual(sarif(result)["runs"][0]["properties"]["boundary_recovery"], [item])
        self.assertNotIn("private_input", json.dumps([result, markdown(result), sarif(result)]))
        self.assertNotIn("scope", [o["rule"] for o in result["observations"]])
        return result

    def test_known_frame_option_and_unchanged_columns(self):
        a = "  private_input = x,\n  b = y,\n  d = z\n)\nfinish()"
        b = a.replace("d = z", "d = z,\n  stringsAsFactors = FALSE")
        result = self.check("df <- data.frame(", a, b, "verified-frame-option")
        self.assertIn("stringsAsFactors", markdown(result))
        self.check("df <- data.frame(", a, b.replace("d = z", "d = new_value"))
        self.check("df <- data.frame(", a, b.replace("FALSE", "getOption(x)"))
        for prefix in ("private::data.frame(", "private::\ndata.frame(", "obj$data.frame(",
                       "data.frame("+"\n# gap"*12):
            self.check(prefix, a, b)

    def test_nested_registration_and_changed_setting(self):
        prefix = 'parsnip::set_encoding(\n model = "private_input", eng = "e", mode = "m",\n options = list('
        a = "   a = x,\n   b = y,\n   flag = TRUE\n  )\n)"
        b = a.replace("TRUE", "FALSE")
        result = self.check(prefix, a, b, "verified-registration-list")
        self.assertIn("registration settings", markdown(result))
        for bad in ("private::set_encoding", "helper", "base::set_pred"):
            self.check(prefix.replace("parsnip::set_encoding", bad), a, b)
        self.check(prefix.replace("options = list", "value = list"), a, b)
