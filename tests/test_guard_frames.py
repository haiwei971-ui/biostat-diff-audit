"""Synthetic positive and negative controls for cropped test and function boundaries."""
import hashlib
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from tests.test_r_edges import patch


def transfer(helper="dispatch", inside="emit(x)", invoked="dispatch(1)", heading=None):
    prior = f'''  setup()
  check()
  tryCatch(
    {invoked},
    warning = function(...) {{
      testthat::skip("private text")
    }}
  )
}}

after <- function() {{'''
    after = f'''  setup()
  check()
  {invoked}
}}

after <- function() {{'''
    old = f'''  }}
  # handler goes here
  prepare(x)
  {inside}
  finish()
}}
'''
    new = old.replace("  "+inside, f'''  tryCatch(
    {inside},
    warning = function(e) testthat::skip(sprintf("private %s", x))
  )''')
    chunks = patch(old, new, 100).splitlines(keepends=True)[2:]
    label = heading if heading is not None else helper+" <- function(x) {"
    chunks[0] = chunks[0].replace(b"+100,", b"+95,").replace(b"@@\n", b"@@ "+label.encode()+b"\n")
    return patch(prior, after) + b"".join(chunks)


class GuardFrames(unittest.TestCase):
    def test_appended_guards_after_edited_assertions(self):
        old = '  # setup\n  # comparisons\n  expect_equal(\n    before,\n    y\n  )\n})'
        new = old.replace("before", "after") + (
            '\n\ntest_that("one", {\n  skip_on_cran()\n  expect_true(ok)\n})'
            '\n\ntest_that("two", {\n  testthat::skip_if_not_installed("dependency")\n  run()\n})')
        report = audit(patch(old, new))
        self.assertEqual([(o["rule"], o["new_line"]) for o in report["observations"]],
                         [("BSA-02", 59), ("BSA-02", 64)])
        self.assertEqual(audit(patch(old, new), strict_context=True)["parsed_hunks"], 0)
        for bad in (new[:-1], new.replace("test_that", "vendor::test_that"),
                    new.replace('"dependency"', "unknown"), new.replace("run()", "x <-")):
            with self.subTest(bad=bad[-80:]):
                self.assertEqual(audit(patch(old, bad))["parsed_hunks"], 0)

    def test_describe_tree_and_isolated_assertion(self):
        for old in ('# intro\n\ndescribe("outer", {\n  it("nested", {\n    x <- list(\n      y = list(',
                    '  # comment\n  # )\n\n  expect_warning(\n    d %>%\n      mutate(k = x) %>%'):
            lines = old.split("\n")
            lines.insert(3, '  skip_if_not_installed("private_package")')
            raw = patch(old, "\n".join(lines))
            report = audit(raw)
            obs, = report["observations"]
            self.assertEqual((obs["rule"], obs["new_line"]), ("BSA-02", 53))
            self.assertNotIn("private_package", json.dumps([report, markdown(report), sarif(report)]))
            for bad in (b'other::skip_on_cran()', b'skip_if_not_installed()', b'skip_on_ci('):
                self.assertEqual(audit(raw.replace(b'skip_if_not_installed("private_package")', bad))
                                 ["parsed_hunks"], 0)

    def test_file_guard_and_verified_image(self):
        old = 'test_that("one", {\n  ran <- FALSE\n  run <- function() {'
        new = '# CI only\nskip_on_cran()\n\n'+old
        image = (new+'\n    TRUE\n  }\n})\n').encode()
        raw = patch(old, new, 1)
        assisted = audit(raw, after_image=image, after_sha256=hashlib.sha256(image).hexdigest())
        self.assertEqual(assisted["observations"], audit(raw)["observations"])
        obs, = assisted["observations"]
        self.assertEqual((obs["rule"], obs["new_line"]), ("BSA-02", 2))
        self.assertEqual(audit(patch(old, new))["parsed_hunks"], 0)

    def test_handler_transfer_stays_visible_outside_findings(self):
        out = audit(transfer())
        self.assertEqual(out["observations"], [])
        item, = [r for r in out["boundary_recovery"] if r.get("evidence") == "warning-handler-transfer"]
        self.assertEqual((item["old_line"], item["new_line"], item["supporting_hunks"]), (55, 100, [1]))
        self.assertFalse(item["caller_verified"])
        self.assertIn(item["qc_check"], markdown(out))
        self.assertIn(item, sarif(out)["runs"][0]["properties"]["boundary_recovery"])
        for secret in ("dispatch", "private", "emit("):
            self.assertNotIn(secret, json.dumps([out, markdown(out), sarif(out)]))

    def test_unrelated_or_ambiguous_handlers_do_not_cancel(self):
        raw = transfer()
        for bad in (transfer(helper="other"), transfer(heading=""), transfer(heading="dispatch <- function("),
                    raw.replace(b"+  dispatch(1)", b"+  dispatch(2)"),
                    raw.replace(b"+    warning", b"+    error"),
                    raw.replace(b"+    emit(x)", b"+    emit(z)"),
                    raw.replace(b"+95,", b"+94,"),
                    raw.replace(b"@@ -100,", b"--- a/other.R\n+++ b/other.R\n@@ -100,")):
            with self.subTest(bad=bad[-120:]):
                self.assertTrue(any(o["rule"] == "BSA-01" and o["status"] == "review"
                                    for o in audit(bad)["observations"]))

    def test_complete_suffix_preserves_real_facts(self):
        old = '  }\n  result\n}'
        new = old+'\n\nlater <- function(x) {\n  skip_on_ci()\n}'
        report = audit(patch(old, new))
        self.assertEqual([o["rule"] for o in report["observations"]], ["BSA-02"])
        for bad in (new[:-1], new.replace("function(x)", "function(x,x)"), new + "\nextra()"):
            self.assertEqual(audit(patch(old, bad))["parsed_hunks"], 0)

    def test_clipped_member_keeps_scope(self):
        old = '  a = NULL,\n  b = NULL,\n  c = NULL,\n  d = NULL,\n  e = NULL,\n  f = NULL,'
        new = old.replace("  d", "  option = NULL,\n  d")
        report = audit(patch(old, new))
        self.assertEqual(report["parsed_hunks"], 1)
        self.assertEqual(report["observations"][0]["rule"], "scope")
        for bad in ("x = ", "a = NULL", "tolerance = 1e-3", "x = fn("):
            self.assertEqual(audit(patch(old, new.replace("option = NULL", bad)))["parsed_hunks"], 0)

    def test_layer_tail_and_damaged_input(self):
        old = "  width = 2,\n  size = 3,\n  a = TRUE,\n  b = FALSE,\n  y = 4,\n  z = 5\n) +"
        new = old.replace("b = FALSE,", "b = TRUE,")
        result = audit(patch(old, new))
        self.assertEqual(result["parsed_hunks"], 1)
        self.assertTrue(result["needs_context"])
        self.assertEqual(audit(patch(old, new.replace("TRUE,", "x <-,", 1)))["parsed_hunks"], 0)

    def test_markup_is_data_and_never_hides_an_edited_literal(self):
        intro = '\n\ntest_that("example", {\n  page <- minimal_html(\''
        markup = '\n    <form>\n    <button>skip()</button>\n    </form>'
        prior = intro.replace("minimal_html(", 'minimal_html("title", ') + markup
        new = intro + markup
        one = patch(prior, new)
        two = patch(prior, new, 100)
        both = one + b"".join(two.splitlines(True)[2:])
        result = audit(both)
        self.assertEqual((result["parsed_hunks"], result["observations"]), (2, []))
        for bad in (new.replace("skip()", "skip_on_cran()"),
                    new.replace("minimal_html(", "other("), new.replace("('", "(x, '")):
            self.assertEqual(audit(patch(prior, bad))["parsed_hunks"], 0)
        end = "  </form>\n  ')\n\n  form <- x %>% first() %>% last()\n  expect_true(ok)\n})\n"
        migrated = end.replace("%>%", "|>")
        self.assertEqual(audit(patch(end, migrated))["parsed_hunks"], 1)
        self.assertEqual(audit(patch(end, migrated.replace("last()", "skip()")))["parsed_hunks"], 0)
