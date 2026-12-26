"""Controls for cropped assertions, paired edges and unmatched source delimiters."""
import json
import unittest

from biostat_audit import audit
from biostat_audit.sarif import sarif
from tests.test_hunk_evidence import assisted
from tests.test_r_edges import patch


class CroppedTolerance(unittest.TestCase):
    left = "  private_value,\n  reference,\n  ignore_attr = TRUE,\n  tolerance = 1e-4\n)\n})"
    right = left.replace("1e-4", "1e-3")

    def test_argument_and_verified_call_have_different_coordinates(self):
        raw = patch(self.left, self.right)
        report = audit(raw)
        self.assertTrue(report["needs_context"])
        self.assertEqual([(o["rule"], o["status"], o["new_line"], o["old_line"])
                          for o in report["observations"]],
                         [("scope", "needs_context", 53, 53), ("BSA-03", "review", 53, 53)])
        for opener in ("testthat::expect_equal(", "expect_equal("):
            image = ("# header\n"*48 + opener + "\n" + self.right + "\n").encode()
            verified = assisted(raw, image)
            self.assertEqual(verified["boundary_recovery"][0]["verified_prefix_lines"], 1)
            self.assertFalse(verified["needs_context"])
            obs, = verified["observations"]
            self.assertEqual((obs["rule"], obs["status"], obs["new_line"], obs["old_line"]),
                             ("BSA-03", "review", 49, 49))
            self.assertNotIn("private_value", json.dumps([report, sarif(verified)]))

    def test_never_certify_unrelated_functions_or_qualifiers(self):
        for prefix in ("other::expect_equal(", "fit(", "other::\nexpect_equal(", "obj$\nexpect_equal("):
            image = ("# header\n"*(48-prefix.count("\n")) + prefix + "\n" + self.right + "\n").encode()
            verified = assisted(patch(self.left, self.right), image)
            self.assertTrue(verified["needs_context"])
            self.assertNotIn("verified_prefix_lines", verified["boundary_recovery"][0])

    def test_unresolved_or_incomparable_changes(self):
        for right in (self.right.replace("reference", "different"), self.right.replace("1e-3", "option"),
                      self.right.replace("1e-3", "1e-6"), self.right.replace("  tolerance = 1e-3\n", "")):
            self.assertEqual(audit(patch(self.left, right))["status"], "needs_context")
        for field in ('note = "tolerance = 1e-4"', '# tolerance = 1e-4', 'values = list(tolerance = 1e-4)'):
            left = self.left.replace("tolerance = 1e-4", field)
            self.assertEqual(audit(patch(left, left.replace("1e-4", "1e-3")))["observations"], [])


class ExtendedEdges(unittest.TestCase):
    def recovered(self, before, after, method):
        raw = patch(before, after)
        self.assertEqual(audit(raw, strict_context=True)["parsed_hunks"], 0)
        report = audit(raw)
        self.assertEqual(report["parsed_hunks"], 1)
        self.assertEqual(report["boundary_recovery"][0]["method"], method)
        return report

    def reject(self, before, after):
        self.assertEqual(audit(patch(before, after))["parsed_hunks"], 0)

    def test_terminal_function_and_test(self):
        before = "  finish(x)\n}"
        more = "\n\nrun <- function(a) {\n  skip_on_cran()\n}"
        r = self.recovered(before, before + more, "r-terminal-block")
        self.assertEqual(r["observations"][0]["new_line"], 54)
        self.reject(before, before + more[:-1])
        self.reject(before, before + more.replace("(a)", "(a, a)"))
        self.reject(before, before + "\nrun()")
        before = "   12\n  )\n})"
        test = '\n\ntest_that("other", {\n  check(x)\n})'
        self.recovered(before+test, before, "r-terminal-block")
        self.reject(before+test.replace('"other"', "title"), before)
        self.reject(before+test[:-1], before)

    def test_function_reflow_and_nested_defaults(self):
        head = "}\n\nmake <- function(...,\n  mode = NULL) {\n  run()"
        right = head.replace("(...,", "(\n  ...,").replace("NULL)", "NULL\n)")
        self.recovered(head, right, "r-signature")
        self.reject(head, right.replace("make", "other"))
        head = "make <- function(x,\n  label = NULL,\n  y = TRUE,\n  flags =\n    list(a = 1,"
        self.recovered(head, head.replace("NULL", "list(x)"), "r-signature")
        self.reject(head, head.replace("NULL", "list(x)").replace("flags", "other"))

    def test_shared_formals_body(self):
        before = " one = NULL,\n two = 3) {\n  set.seed(5)\n  use(x)"
        report = self.recovered(before, before.replace("(5)", "(9)"), "r-body")
        self.assertEqual(report["observations"][0]["rule"], "BSA-07")
        self.reject(before, before.replace("(5)", "(9"))

    def test_literal_middle_and_constructor(self):
        raw = ' a = "x",\n b = "y",\n c = "z",\n d = "q",'
        report = self.recovered(raw, raw.replace('"z"', '"other"'), "r-literal-fields")
        self.assertTrue(report["needs_context"])
        self.reject(raw, raw.replace('"z"', "unknown"))
        self.reject(raw, raw.replace('c =', 'b ='))
        vector = 'c(\n  "one",\n  "two",\n  "three"\n)\n) {\n  run()'
        self.recovered(vector, vector.replace("three", "four"), "r-literal-fields")
        self.reject(vector, vector.replace('"three"', 'other'))

    def test_shared_pipe_only(self):
        before = "# shared\n  z = qnorm(x)\n) |>\n  mutate(x = y) |>"
        report = self.recovered(before, before.replace("qnorm", "stats::qnorm"), "r-pipe-tail")
        self.assertTrue(report["needs_context"])
        self.reject(before, before.replace("qnorm", "other::qnorm"))
        self.reject(before, before.replace("z =", "y ="))
        self.reject(before, before.replace("qnorm(x)", "qnorm("))

    def test_repeated_pipelines(self):
        part = 'dplyr::filter(tag == "a") |>\n  dplyr::pull(x)'
        before = part + ",\n  other$data |>\n  " + part.replace('"a"', '"b"') + "\n)"
        after = before.replace('"b"', '"c"')
        report = self.recovered(before, after, "r-paired-pipes")
        self.assertEqual([o["rule"] for o in report["observations"]], ["scope", "BSA-11"])
        self.reject(before, after.replace("dplyr::filter", "other::filter"))
        self.reject(before, after.replace('"c"', ""))
        self.reject(before, after.replace("pull(x)", "mean(x)"))

    def test_block_argument(self):
        left = "x = list(a = 1),\nexpr = {\n run()\n finish()\n}\n)\n})"
        right = left.replace(" finish()\n}\n)", "  }\n  )\n clean(\n  x\n)")
        self.recovered(left, right, "r-block-argument")
        self.reject(left, right.replace("expr", "y"))


class DelimiterDiagnostics(unittest.TestCase):
    def test_exposed_opening_at_changed_line_on_each_side(self):
        good = "pre()\nif (ok) {\n if (run && (a || b))\n  stop()\n}"
        bad = good.replace("b))", "b)")
        for strict in (False, True):
            for a, b, side, expected in [(bad, good, "prior", (52, None)), (good, bad, "target", (None, 52))]:
                report = audit(patch(a, b), strict_context=strict)
                self.assertEqual((report["parsed_hunks"], report["status"]), (0, "needs_context"))
                obs, = report["observations"]
                self.assertEqual((obs["old_line"], obs["new_line"]), expected)
                self.assertIn(side, obs["summary"])
                self.assertEqual(obs["rule"], "coverage")
                self.assertNotIn("stop()", json.dumps(report))

    def test_open_at_end_and_ambiguous_failure(self):
        prior = 'begin()\nx <- -c(\nfinish()'
        result = audit(patch(prior, prior.replace("-c(", "1")))
        self.assertEqual(result["observations"][0]["old_line"], 51)
        for after in ('f(', 'f("', 'f(]'):
            result = audit(patch(prior, prior.replace("-c(", after)))
            self.assertNotIn("parenthesis", result["observations"][0]["summary"])
