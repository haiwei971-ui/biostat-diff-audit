"""Regression controls for cross-hunk equivalence and verified R context."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from tests.test_r_context import combine, moved
from tests.test_r_edges import patch


def relocated(new=None, extra=""):
    block = 'test_that("private_title", {\n  model <- coxph(Surv(time, event) ~ group)\n})'
    first = "setup()\n" + block + "\nfinish()"
    second = "begin()\n" + (new or block) + "\nend()"
    return [("setup()\nfinish()" + extra, first + extra), (second, "begin()\nend()")]


def fit_merge():
    (a, b), (c, d) = moved()
    b = b.replace("  run()", "  tab <- survfit(Surv(days, flag) ~ group)\n  run()")
    c = c.replace("  private_fit", "  prior <- survfit(Surv(t, e) ~ arm)\n" * 2 + "  private_fit")
    # Both assignments are inside summary calls so the extractor sees
    # equivalent model scope keys, just as it would in a complete function.
    return [(a, b.replace("survfit(", "summary(survfit(").replace("~ group)\n", "~ group))\n")),
            (c.replace("survfit(", "summary(survfit(").replace("~ arm)\n", "~ arm))\n"), d)]


def fragment(opener="out <- tte_source(", gap=0):
    left = "  id = x,\n  date = !!day,\n  censor = 0,\n  order = x\n)\nfinish()"
    right = left.replace("order = x", "order = x,\n  flag = TRUE")
    raw = patch(left, right)
    prefix = "# context\n" * (48-gap) + opener + "\n" + "# gap\n" * gap
    return raw, (prefix + right + "\n").encode()


def assisted(raw, image):
    return audit(raw, after_image=image, after_sha256=hashlib.sha256(image).hexdigest())


class ContextEvidence(unittest.TestCase):
    def test_identical_test_moves(self):
        for reverse in (False, True):
            rep = audit(combine(relocated(), reverse=reverse))
            self.assertEqual(rep["observations"], [])
            self.assertEqual(len(rep["moved_tests"]), 1)
            self.assertIn("execution order", markdown(rep))
            self.assertNotIn("private_title", json.dumps([rep, sarif(rep), markdown(rep)]))

    def test_changed_ambiguous_and_separate_tests_keep_notes(self):
        raw = combine(relocated())
        for change in (raw.replace(b"~ group", b"~ age", 1),
                       raw.replace(b"private_title", b"second_title", 1),
                       raw.replace(b"+  model <-", b"+  model <- custom;", 1),
                       combine(relocated(), separate=(1,)),
                       combine(relocated(extra='\ntest_that("private_title", { ok() })'))):
            with self.subTest(change=change[-60:]):
                rep = audit(change)
                self.assertNotIn("moved_tests", rep)
                self.assertTrue(rep["needs_context"])

    def test_unknown_expression_is_not_silenced(self):
        raw = combine(relocated()).replace(b"Surv(time,", b"Surv(custom(time),")
        self.assertTrue(audit(raw)["needs_context"])

    def test_many_to_one_fit_keeps_candidates_and_qc(self):
        rep = audit(combine(fit_merge()))
        self.assertTrue(rep["needs_context"])
        self.assertEqual([o["rule"] for o in rep["observations"] if o["status"] == "needs_context"],
                         ["BSA-19", "BSA-17", "BSA-18"])
        for rec in rep["boundary_recovery"]:
            self.assertEqual(rec["ambiguous_model"]["old_lines"], [106, 107])
        self.assertIn("old lines 106, 107", markdown(rep))
        self.assertNotIn("private_fit", json.dumps(sarif(rep)))

    def test_ambiguous_fit_needs_a_separate_anchor(self):
        rep = audit(combine(fit_merge()).replace(b"private_fit", b"other", 1))
        self.assertTrue(rep["needs_context"])
        self.assertIn("scope", {o["rule"] for o in rep["observations"]})
        self.assertFalse(any("ambiguous_model" in h for h in rep["boundary_recovery"]))

    def test_identical_patch_can_have_different_callees(self):
        raw, source = fragment()
        other, other_source = fragment("out <- list(")
        self.assertEqual(raw, other)
        self.assertEqual([o["rule"] for o in audit(raw)["observations"]], ["scope"])
        report = assisted(raw, source)
        self.assertEqual([(o["rule"], o["new_line"]) for o in report["observations"]], [("BSA-17", 49)])
        self.assertEqual(assisted(raw, other_source)["status"], "no_signal")
        self.assertEqual(report["boundary_recovery"][0]["verified_prefix_lines"], 1)
        self.assertEqual(report["patch_sha256"], audit(raw)["patch_sha256"])
        self.assertNotEqual(report["policy_sha256"], audit(raw)["policy_sha256"])
        self.assertEqual(sarif(report)["runs"][0]["properties"]["after_sha256"], report["after_sha256"])

    def test_repeated_source_keys_stay_ambiguous(self):
        import difflib
        def source(value, flag):
            return ("out <- tte_source(\n  id = x,\n  date = !!day,\n  censor = " + value +
                    ",\n  flag = " + flag + "\n)\nfinish()\n")
        def files(flag, value):
            return ("# preamble\n" + source(value, flag) + "# gap\n" * 9 + source("0", flag))
        for value in ("0", "1"):
            old, new = files("TRUE", "0"), files("FALSE", value)
            raw = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                               "a/x.R", "b/x.R", n=3)).encode()
            rep = assisted(raw, new.encode())
            self.assertEqual([row["verified_prefix_lines"] for row in rep["boundary_recovery"]],
                             [1, 1] if value == "0" else [1])
            if value == "0":
                self.assertEqual([o["summary"] for o in rep["observations"]], ["Several possible call matches"]*2)
            else:
                self.assertIn("BSA-18", [o["rule"] for o in rep["observations"] if o["status"] == "review"])

    def test_digest_scope_and_window_limits(self):
        raw, source = fragment()
        for bad in (source.replace(b"flag = TRUE", b"flag = FALSE"), source[:-12], b"\0"+source):
            with self.assertRaises(ValueError):
                assisted(raw, bad)
        with self.assertRaises(ValueError):
            audit(raw, after_image=source, after_sha256="0"*64)
        with self.assertRaises(ValueError):
            assisted(raw+raw, source)
        with self.assertRaises(ValueError):
            assisted(raw.replace(b"+50,", b"+51,"), source)
        for patch_bytes, image in (fragment(gap=12), fragment("out <- private::tte_source("),
                                   fragment("out <- other(")):
            self.assertEqual(assisted(patch_bytes, image)["observations"][0]["rule"], "scope")

    def test_cli_pins_the_explicit_source(self):
        raw, source = fragment()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "private-data.R"
            path.write_bytes(source)
            args = [sys.executable, "-B", "-m", "biostat_audit", "--format", "json",
                    "--after-image", str(path), "--after-sha256"]
            good = subprocess.run(args+[hashlib.sha256(source).hexdigest()], input=raw, capture_output=True, check=True)
            self.assertEqual(json.loads(good.stdout)["observations"][0]["new_line"], 49)
            self.assertNotIn(b"private-data", good.stdout)
            bad = subprocess.run(args+["f"*64], input=raw, capture_output=True)
            self.assertEqual(bad.returncode, 2)
            self.assertEqual(json.loads(bad.stdout)["status"], "error")
