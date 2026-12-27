"""Run the isolated entry point with temporary job files and a synthetic workspace."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tests.test_fixtures import patch
from tests.test_cut_recovery import hunks

ROOT = Path(__file__).resolve().parents[1]


class Action(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work = self.root / "sample checkout"
        self.work.mkdir()
        self.summary = self.root / "summary.md"
        self.output = self.root / "outputs"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("BSA_", "GIT_"))}
        self.env.update(GITHUB_WORKSPACE=str(self.work), RUNNER_TEMP=str(self.root),
                        GITHUB_OUTPUT=str(self.output), GITHUB_STEP_SUMMARY=str(self.summary),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.raw = (ROOT / "examples/survival.diff").read_bytes()
        (self.work / "input example.diff").write_bytes(self.raw)

    def invoke(self, fail=False, **settings):
        p = subprocess.run([sys.executable, "-I", "-B", ROOT / "action_runner.py"],
                           env={**self.env, **settings}, cwd=self.work, capture_output=True, text=True)
        self.assertEqual(p.returncode, 2 if fail else 0, p.stdout + p.stderr)
        if fail:
            self.assertFalse(self.output.exists())
            self.assertFalse(self.summary.exists())
            return
        values = dict(line.split("=", 1) for line in self.output.read_text().splitlines())
        report = json.loads(Path(values["report-json"]).read_text())
        content = Path(values["report-markdown"]).read_text()
        self.assertEqual(content, self.summary.read_text())
        self.assertIn(report["patch_sha256"], content)
        self.assertEqual(report["patch_sha256"], values["patch-sha256"])
        self.assertEqual(values["status"], report["status"])
        self.assertEqual(values["needs-context"], str(report["needs_context"]).lower())
        self.assertEqual(values["observation-count"], str(len(report["observations"])))
        self.assertEqual(values["unverified-callers"], str(report["unverified_callers"]))
        expected = report["status"] != "no_signal" or report["unverified_callers"] > 0
        self.assertEqual(values["attention-required"], str(expected).lower())
        self.assertIs(report["attention_required"], expected)
        self.assertIn("Attention required · " + ("yes" if expected else "no"), content)
        self.assertIn("QC checklist", content)
        sarif_doc = json.loads(Path(values["report-sarif"]).read_text())
        self.assertEqual(sarif_doc["version"], "2.1.0")
        self.assertIs(sarif_doc["runs"][0]["properties"]["attention_required"], expected)
        self.assertEqual(len(sarif_doc["runs"][0]["results"]), len(report["observations"]))
        html = Path(values["report-html"]).read_text()
        self.assertEqual(html.count("<article"), len(report["observations"]) + report["unverified_callers"])
        self.assertIn(report["patch_sha256"], html)
        files = [Path(values["report-" + key]) for key in ("json", "markdown", "sarif", "html")]
        sums = Path(values["report-checksums"]).read_text().splitlines()
        self.assertEqual(sums, [hashlib.sha256(f.read_bytes()).hexdigest() + "  " + f.name for f in files])
        return report, sarif_doc

    def test_pin_matches_exact_bytes_or_returns_no_output(self):
        for digest in ("z" * 64, "0" * 64):
            self.invoke(fail=True, BSA_PATCH="input example.diff", BSA_PATCH_SHA256=digest)
        self.invoke(BSA_PATCH="input example.diff", BSA_PATCH_SHA256=hashlib.sha256(self.raw).hexdigest())

    def test_no_observation_with_outstanding_work(self):
        old = "    fit = m,\n    value = a,\n    args = b,\n    opt = TRUE,\n    x = 1,\n    y = 2)"
        new = old.replace("    opt", "    .options.future = list(seed = TRUE),\n    opt")
        (self.work / "rng.diff").write_bytes(hunks((old, new, "fit <- function(")))
        report, _ = self.invoke(BSA_PATCH="rng.diff")
        self.assertEqual((report["status"], report["observations"], report["unverified_callers"]),
                         ("no_signal", [], 1))
        self.assertIn("attention-required=true", self.output.read_text())
        self.assertIn("RNG streams", self.summary.read_text())

    def test_no_signals_or_pending_tasks(self):
        raw = b"--- a/example.R\n+++ b/example.R\n@@ -1 +1 @@\n-x <- 1\n+x <- 2\n"
        (self.work / "quiet.diff").write_bytes(raw)
        self.invoke(BSA_PATCH="quiet.diff")
        self.assertIn("attention-required=false", self.output.read_text())

    def test_patch_report_and_import_isolation(self):
        (self.work / "biostat_audit.py").write_text("raise RuntimeError('unexpected import')")
        report, sarif_doc = self.invoke(BSA_PATCH="input example.diff", BSA_PRESET="cdisc")
        self.assertEqual(report["preset"], "cdisc")
        self.assertEqual(report["patch_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(len(report["observations"]), 3)
        self.assertEqual(
            sarif_doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
            "file-1",
        )

    def test_cropped_call_preserves_scope_in_all_reports(self):
        raw = (b"--- a/review.R\n+++ b/review.R\n@@ -10,5 +10,5 @@\n"
               b"   a,\n   b,\n-  value = 1\n+  value = 2\n )\n end()\n")
        (self.work / "partial.diff").write_bytes(raw)
        report, doc = self.invoke(BSA_PATCH="partial.diff")
        self.assertEqual((report["parsed_hunks"], report["recovered_hunks"]), (1, 1))
        self.assertEqual(report["status"], "needs_context")
        self.assertEqual(report["observations"][0]["rule"], "scope")
        self.assertEqual(doc["runs"][0]["results"][0]["ruleId"], "scope")
        self.assertIn("r-arguments", self.summary.read_text())
        self.assertIn("scope", self.summary.read_text())

    def test_git_report(self):
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=qc@example.invalid", *args],
                           cwd=self.work, env=self.env, check=True, capture_output=True)
        git("init", "-q")
        for value in (0,1):
            (self.work / "analysis.R").write_text(f"y <- Surv(t, CNSR == {value})\n")
            git("add", "analysis.R")
            git("commit", "-qm", "sample")
        report, sarif_doc = self.invoke(BSA_BASE="HEAD~1", BSA_HEAD="HEAD", BSA_STRICT="true", BSA_SARIF_PATHS="true")
        self.assertEqual(report["context_mode"], "strict")
        self.assertEqual(report["observations"][0]["rule"], "BSA-18")
        self.assertIn("base_commit", report["comparison"])
        self.assertEqual(
            sarif_doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
            "analysis.R",
        )

    def test_whole_file_output_agrees_across_formats(self):
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=qc@example.invalid", *args],
                           cwd=self.work, env=self.env, check=True, capture_output=True)
        git("init", "-q")
        for value in (1, 2):
            (self.work / "analysis.R").write_text(
                "# heading\n" * 25 + f"set.seed({value})\n" + "# ending\n" * 25)
            git("add", "analysis.R")
            git("commit", "-qm", "sample")
        report, doc = self.invoke(BSA_BASE="HEAD~1", BSA_WHOLE_FILE="true")
        self.assertTrue(report["comparison"]["whole_file"])
        self.assertFalse(report["comparison"]["function_context"])
        self.assertEqual(report["context_mode"], "strict")
        self.assertIn("whole-file context", self.summary.read_text())
        self.assertEqual(report["observations"][0]["new_line"], 26)
        props = doc["runs"][0]["properties"]
        for field in ("comparison", "patch_sha256", "policy_sha256", "context_mode",
                      "hunks", "parsed_hunks", "recovered_hunks", "needs_context"):
            self.assertEqual(report[field], props[field])

    def test_bad_inputs_never_publish_a_pass(self):
        (self.work / "bad").write_bytes(b"bad")
        outside = self.root / "outside.diff"
        outside.write_bytes(self.raw)
        (self.work / "link.diff").symlink_to(outside)
        for path in ("", "bad", "missing", "link.diff", "../outside.diff", str(outside)):
            with self.subTest(path=path):
                self.invoke(True, BSA_PATCH=path)
        self.invoke(True, BSA_PATCH="input example.diff", BSA_BASE="HEAD")
        self.invoke(True, BSA_PATCH="input example.diff", BSA_STRICT="invalid")
        self.invoke(True, BSA_PATCH="input example.diff", BSA_PRESET="invalid")
        self.invoke(True, BSA_PATCH="input example.diff", BSA_WHOLE_FILE="true")
        self.invoke(True, BSA_PATCH="input example.diff", BSA_WHOLE_FILE="1")
        self.invoke(True, BSA_PATCH="input example.diff", BSA_SARIF_PATHS="invalid")

    def test_context_does_not_fail_advisory_mode(self):
        (self.work / "example").write_bytes(patch("R", "Surv(t,e)", "Surv(t, factor(e))"))
        report, _ = self.invoke(BSA_PATCH="example")
        self.assertEqual(report["status"], "needs_context")
