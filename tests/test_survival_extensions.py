"""Regression and adversarial tests for Batch 1 upgrades:
- survdiff formula and rho/subset/na.action checks (BSA-19)
- admiral event_source / censor_source implicit default censor polarity (BSA-18)
- policy and sarif-paths parity across root Action and verify Action
- caller_context open reason codes and top-level offline REVIEW.html
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch as mock_patch

from biostat_audit import audit, caller_context as context
from biostat_audit.verification import digest, plan
from biostat_audit.verify import execute
from tests.test_caller_replay import NAME, PAIR, PRIOR, TEST, WHOLE, diff
from tests.test_fixtures import patch
from tests.test_r_context import combine, moved

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "survival.diff"
CALLER = ROOT / "examples" / "caller.diff"


class SurvivalBatch1Tests(unittest.TestCase):
    def check(self, old, new, expected):
        rec = audit(patch("R", old, new))
        self.assertEqual(rec["parsed_hunks"], 1)
        self.assertEqual([(o["rule"], o["status"]) for o in rec["observations"]], expected)
        return rec

    def test_survdiff_formula_and_options(self):
        base = "fit <- survdiff(Surv(time, status) ~ arm + strata(region), data = d, rho = 0)"
        self.check(base, base.replace("survdiff(", "survival::survdiff("), [])
        self.check(base, base.replace(" + strata(region)", ""), [("BSA-19", "review")])
        self.check(base, base.replace("rho = 0", "rho = 1"), [("BSA-19", "review")])
        self.check(base, base.replace("rho = 0", 'subset = SAFFL == "Y"'), [("BSA-19", "review")])
        self.check(base, base.replace("rho = 0", "na.action = na.exclude"), [("BSA-19", "review")])
        self.check(base, "fit <- survdiff(Surv(time, status) ~ arm + strata(region), data = d)",
                   [("BSA-19", "needs_context")])
        self.check(base, base.replace("rho = 0", "rho = !!weight_power"), [("BSA-19", "needs_context")])
        # Time-only edit inside survdiff response is reported once under BSA-17, not duplicated by BSA-19.
        self.check("fit <- survdiff(Surv(AVAL, status) ~ arm, data = d)",
                   "fit <- survdiff(Surv(ADY, status) ~ arm, data = d)", [("BSA-17", "review")])
        self.check("other::survdiff(Surv(time, status) ~ arm, rho = 0)",
                   "other::survdiff(Surv(time, status) ~ arm2, rho = 1)", [])

    def test_survdiff_split_function_pairing(self):
        raw = (combine(moved(option="1"))
               .replace(b"coxph(", b"survdiff(")
               .replace(b"ties = method", b"rho = 0")
               .replace(b"ties = 1", b"rho = 1"))
        rep = audit(raw)
        self.assertEqual([r["evidence"] for r in rep["boundary_recovery"]],
                         ["paired-model-assignment"] * 2)
        self.assertEqual(sum(o["rule"] == "BSA-19" and o["status"] == "review"
                             for o in rep["observations"]), 2)

    def test_implicit_tte_source_censor_defaults(self):
        # Switching event_source <-> censor_source reverses implicit censor coding (0 <-> 1).
        self.check('ev <- event_source(dataset_name = "adsl", date = DTHDT)',
                   'ev <- censor_source(dataset_name = "adsl", date = DTHDT)',
                   [("BSA-18", "review")])
        self.check('cs <- admiral::censor_source(dataset_name = "adsl", date = LSTALVDT)',
                   'cs <- admiral::event_source(dataset_name = "adsl", date = LSTALVDT)',
                   [("BSA-18", "review")])
        # Unassigned sources inside list(...) also pair cleanly.
        self.check('srcs <- list(event_source(dataset_name = "adsl", date = DTHDT))',
                   'srcs <- list(censor_source(dataset_name = "adsl", date = DTHDT))',
                   [("BSA-18", "review")])
        # Implicit default <-> non-default explicit value triggers BSA-18 review.
        self.check('ev <- event_source(dataset_name = "adsl", date = DTHDT)',
                   'ev <- event_source(dataset_name = "adsl", date = DTHDT, censor = 1)',
                   [("BSA-18", "review")])
        self.check('cs <- censor_source(dataset_name = "adsl", date = LSTALVDT, censor = 0)',
                   'cs <- censor_source(dataset_name = "adsl", date = LSTALVDT)',
                   [("BSA-18", "review")])
        # Making the documented default explicit (or removing redundant default) stays quiet.
        self.check('ev <- event_source(dataset_name = "adsl", date = DTHDT)',
                   'ev <- event_source(dataset_name = "adsl", date = DTHDT, censor = 0)', [])
        self.check('cs <- censor_source(dataset_name = "adsl", date = LSTALVDT, censor = 1L)',
                   'cs <- censor_source(dataset_name = "adsl", date = LSTALVDT)', [])
        # Editing date in a multi-source list does not emit spurious BSA-18 noise.
        old_list = ('srcs <- list(\n'
                    '  event_source(dataset_name = "adsl", date = DTHDT),\n'
                    '  censor_source(dataset_name = "adsl", date = LSTALVDT)\n'
                    ')')
        self.check(old_list, old_list.replace("LSTALVDT", "EOSDT"), [("BSA-17", "review")])
        # Single-sided new or deleted event_source without explicit censor does not emit duplicate BSA-18 noise.
        self.check("x <- 1", 'x <- 1\nev <- event_source(dataset_name = "adsl", date = DTHDT)',
                   [("BSA-17", "needs_context")])
        self.check('x <- 1\nev <- event_source(dataset_name = "adsl", date = DTHDT)', "x <- 1",
                   [("BSA-17", "needs_context")])


class ActionParityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.work = self.root / "checkout"
        self.work.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("BSA_", "GIT_"))}
        self.env.update(GITHUB_WORKSPACE=str(self.work), RUNNER_TEMP=str(self.root),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def test_root_action_supports_policy_and_rejects_symlinks(self):
        (self.work / "write.diff").write_bytes(patch("R", "x <- 1", 'write.csv(df, "vault/out.csv")'))
        (self.work / "cfg").mkdir()
        real_policy = self.work / "cfg/policy.json"
        real_policy.write_text(json.dumps({"protected_roots": ["vault"]}), encoding="utf-8")
        out_file = self.root / "out-1"
        sum_file = self.root / "sum-1"
        p = subprocess.run(
            [sys.executable, "-I", "-B", ROOT / "action_runner.py"],
            env={**self.env, "GITHUB_OUTPUT": str(out_file), "GITHUB_STEP_SUMMARY": str(sum_file),
                 "BSA_PATCH": "write.diff", "BSA_POLICY": "cfg/policy.json"},
            cwd=self.work, capture_output=True, text=True,
        )
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        values = dict(line.split("=", 1) for line in out_file.read_text().splitlines())
        report = json.loads(Path(values["report-json"]).read_text())
        self.assertEqual([(o["rule"], o["status"]) for o in report["observations"]], [("BSA-10", "review")])

        # Even an intra-workspace symlink or directory symlink must be rejected.
        (self.work / "linked-policy.json").symlink_to(real_policy)
        (self.work / "linked-dir").symlink_to(self.work / "cfg", target_is_directory=True)
        outside = self.root / "outside-policy.json"
        outside.write_text(json.dumps({"protected_roots": ["vault"]}), encoding="utf-8")
        for idx, bad in enumerate(("linked-policy.json", "linked-dir/policy.json",
                                   "../outside-policy.json", str(outside), "missing.json")):
            bad_out = self.root / f"bad-out-{idx}"
            bad_sum = self.root / f"bad-sum-{idx}"
            res = subprocess.run(
                [sys.executable, "-I", "-B", ROOT / "action_runner.py"],
                env={**self.env, "GITHUB_OUTPUT": str(bad_out), "GITHUB_STEP_SUMMARY": str(bad_sum),
                     "BSA_PATCH": "write.diff", "BSA_POLICY": bad},
                cwd=self.work, capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 2, bad)
            self.assertFalse(bad_out.exists())

    def test_both_actions_pin_base_policy_and_reject_non_regular_entries(self):
        from action_runner import build
        from biostat_audit.repository import policy_blob, resolve_commit

        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=qc@example.invalid", *args],
                           cwd=self.work, env=self.env, check=True, capture_output=True)

        git("init", "-q", "--template=")
        policy = self.work / "policy.json"
        policy.write_text('{"protected_roots": ["locked_data"]}')
        (self.work / "large.json").write_bytes(b" " * 65537)
        (self.work / "link.json").symlink_to(policy.name)
        program = self.work / "source.R"
        program.write_text("x <- 1\n")
        git("add", ".")
        git("commit", "-qm", "base")
        program.write_text('write.csv(df, "locked_data/table.csv")\n')
        policy.write_text("invalid head policy\n")
        git("add", ".")
        git("commit", "-qm", "head")
        policy.write_text("invalid workspace policy\n")
        base = resolve_commit(self.work, "HEAD~1")
        for bad in ("link.json", "large.json", "../policy.json", "missing.json", ":policy.json"):
            with self.assertRaises(ValueError):
                policy_blob(self.work, base, bad)
        out = self.root / "out"
        env = dict(self.env, BSA_BASE="HEAD~1", BSA_HEAD="HEAD", BSA_POLICY=policy.name,
                   GITHUB_OUTPUT=str(out), GITHUB_STEP_SUMMARY=str(self.root / "summary"))
        report, _ = build(env)
        self.assertEqual(report["comparison"]["base_commit"], base)
        self.assertIn(("BSA-10", "review"), [(o["rule"], o["status"]) for o in report["observations"]])
        p = subprocess.run([sys.executable, "-I", "-B", ROOT / "verify/runner.py"], env=env,
                           cwd=self.work, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        values = dict(line.split("=", 1) for line in out.read_text().splitlines())
        review = Path(values["review-dir"])
        sealed = json.loads((review / "primary/report.json").read_bytes())
        self.assertEqual(sealed["comparison"]["base_commit"], base)
        self.assertEqual(report["observations"], sealed["observations"])
        self.assertEqual(report["policy_sha256"], sealed["policy_sha256"])

    def test_verify_action_policy_sarif_paths_and_review_html(self):
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=qc@example.invalid", *args],
                           cwd=self.work, env=self.env, check=True, capture_output=True)

        git("init", "-q", "--template=")
        policy_file = self.work / "biostat-policy.json"
        policy_file.write_text(json.dumps({"protected_roots": ["locked_data"]}), encoding="utf-8")
        src = self.work / "secret_prog.R"
        src.write_text("x <- 1\n", encoding="utf-8")
        git("add", "biostat-policy.json", "secret_prog.R")
        git("commit", "-qm", "base")
        src.write_text('write.csv(df, "locked_data/adsl.csv")\n', encoding="utf-8")
        git("add", "secret_prog.R")
        git("commit", "-qm", "head")

        for mode in ("false", "true"):
            out_file = self.root / f"verify-out-{mode}"
            sum_file = self.root / f"verify-sum-{mode}"
            res = subprocess.run(
                [sys.executable, "-I", "-B", ROOT / "verify/runner.py"],
                env={**self.env, "GITHUB_OUTPUT": str(out_file), "GITHUB_STEP_SUMMARY": str(sum_file),
                     "BSA_BASE": "HEAD~1", "BSA_HEAD": "HEAD", "BSA_POLICY": "biostat-policy.json",
                     "BSA_SARIF_PATHS": mode},
                cwd=self.work, capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            values = dict(line.split("=", 1) for line in out_file.read_text().splitlines())
            review_dir = Path(values["review-dir"])
            review_html = Path(values["review-html"])
            report_sarif = Path(values["report-sarif"])
            self.assertEqual(review_html, review_dir / "REVIEW.html")
            self.assertTrue(review_html.is_file())
            self.assertNotIn("secret_prog.R", review_html.read_text(encoding="utf-8"))
            # Sealed primary/report.sarif inside review-dir always stays redacted as file-<N>.
            sealed_doc = json.loads((review_dir / "primary/report.sarif").read_text(encoding="utf-8"))
            self.assertEqual(
                sealed_doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                "file-1",
            )
            emitted_doc = json.loads(report_sarif.read_text(encoding="utf-8"))
            expected_uri = "secret_prog.R" if mode == "true" else "file-1"
            self.assertEqual(
                emitted_doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
                expected_uri,
            )
            if mode == "true":
                self.assertFalse(report_sarif.resolve().is_relative_to(review_dir.resolve()))
            # Independent --check on review-dir must still pass with zero layout errors.
            checked, code = execute(["--repo", str(self.work), "--base", "HEAD~1", "--head", "HEAD",
                                     "--policy", str(policy_file), "--check", str(review_dir),
                                     "--receipt-sha256", values["receipt-sha256"]])
            self.assertEqual((code, checked["operation"]), (1, "verified"))

        # Reject invalid sarif-paths flag or symlinked policy in verify/runner.py.
        (self.work / "link.json").symlink_to(policy_file)
        for idx, extra in enumerate(({"BSA_SARIF_PATHS": "yes"}, {"BSA_POLICY": "link.json"})):
            bad_out = self.root / f"verify-bad-{idx}"
            res = subprocess.run(
                [sys.executable, "-I", "-B", ROOT / "verify/runner.py"],
                env={**self.env, "GITHUB_OUTPUT": str(bad_out),
                     "GITHUB_STEP_SUMMARY": str(self.root / f"verify-bad-sum-{idx}"),
                     "BSA_BASE": "HEAD~1", **extra},
                cwd=self.work, capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 2)
            self.assertFalse(bad_out.exists())


class CallerDiagnosticsAndReviewHtmlTests(unittest.TestCase):
    def test_open_caller_reasons_are_recorded_without_leaking_source(self):
        # 1. unsupported_method
        raw = CALLER.read_bytes()
        full = raw.replace(b"@@ -20,6 +20,7 @@ fit <- function(\n",
                           b"@@ -1,25 +1,26 @@\n" + b" # context\n" * 18 + b" fit <- invoke(\n")
        r, files = plan(dict(primary=(raw, PAIR), whole=(full, WHOLE)),
                        blob_reader=lambda _: self.fail("Unexpected Git lookup"))
        row, = json.loads(files["primary"]["callers.json"])
        self.assertEqual((row["status"], row["reason"]), ("open", "unsupported_method"))
        self.assertIn(b"(`unsupported_method`)", (files["primary"]["qc.md"] + b"\n" +
                      (lambda: __import__("biostat_audit.verification", fromlist=["handoff"]).handoff(r, files))()))

        # 2. task_limit_exceeded (restored row omits 'reason', open row records 'task_limit_exceeded')
        p = diff(PRIOR, TEST) + diff(PRIOR, TEST, name="two.R")
        w = diff(PRIOR, TEST, 50000) + diff(PRIOR, TEST, 50000, "two.R")
        with mock_patch.object(context, "MAX_TASKS", 1):
            _, multi_files = plan(dict(primary=(p, PAIR), whole=(w, WHOLE)),
                                  blob_reader=lambda _: (PRIOR.encode(), TEST.encode()))
        rows = json.loads(multi_files["primary"]["callers.json"])
        self.assertNotIn("reason", rows[0])
        self.assertEqual((rows[1]["status"], rows[1]["reason"]), ("open", "task_limit_exceeded"))

        # 3. window_or_replay_rejected
        with mock_patch.object(context, "MAX_PADDING", 0):
            _, padded_files = plan(dict(primary=(diff(PRIOR, TEST), PAIR),
                                        whole=(diff(PRIOR, TEST, 50000), WHOLE)),
                                   blob_reader=lambda _: (PRIOR.encode(), TEST.encode()))
        row, = json.loads(padded_files["primary"]["callers.json"])
        self.assertEqual((row["status"], row["reason"]), ("open", "window_or_replay_rejected"))

        # 4. incomplete_pass_coverage
        broken = b"--- a/broken.R\n+++ b/broken.R\n@@ -1 +1 @@\n-x <- (\n+x <- 1\n"
        _, gap_files = plan(dict(primary=(diff(PRIOR, TEST) + broken, PAIR),
                                 whole=(diff(PRIOR, TEST, 50000) + broken, WHOLE)),
                            blob_reader=lambda _: self.fail("Unexpected Git lookup"))
        row, = json.loads(gap_files["primary"]["callers.json"])
        self.assertEqual((row["status"], row["reason"]), ("open", "incomplete_pass_coverage"))

    def test_review_html_csp_links_damage_detection_and_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "evidence"
            rebuilt = root / "rebuilt"
            res, code = execute([str(SAMPLE), "--out", str(out)])
            self.assertEqual((code, res["operation"]), (1, "created"))
            html_path = out / "REVIEW.html"
            self.assertTrue(html_path.is_file())
            original_html = html_path.read_bytes()
            text = original_html.decode("utf-8")
            self.assertIn("default-src 'none'", text)
            self.assertIn('href="primary/report.html"', text)
            self.assertIn('href="primary/qc.md"', text)
            self.assertIn('href="REVIEW.md"', text)
            self.assertIn(res["review_sha256"], text)
            for forbidden in ("<script", "http:", "https:", "model.R", "CNSR", "coxph("):
                self.assertNotIn(forbidden, text)

            # Tampering with REVIEW.html is caught by --check and repaired by --repair-to.
            html_path.write_text("<html>modified</html>", encoding="utf-8")
            damaged, d_code = execute([str(SAMPLE), "--check", str(out), "--receipt-sha256", res["receipt_sha256"]])
            self.assertEqual((d_code, damaged["code"], damaged["original_differences"]),
                             (2, "damaged", ["REVIEW.html"]))
            rep, r_code = execute([str(SAMPLE), "--check", str(out), "--receipt-sha256", res["receipt_sha256"],
                                   "--repair-to", str(rebuilt)])
            self.assertEqual((r_code, rep["operation"]), (1, "rebuilt"))
            self.assertEqual((rebuilt / "REVIEW.html").read_bytes(), original_html)
            self.assertEqual(html_path.read_text(encoding="utf-8"), "<html>modified</html>")
            ok, ok_code = execute([str(SAMPLE), "--check", str(rebuilt), "--receipt-sha256", res["receipt_sha256"]])
            self.assertEqual((ok_code, ok["operation"]), (1, "verified"))


if __name__ == "__main__":
    unittest.main()
