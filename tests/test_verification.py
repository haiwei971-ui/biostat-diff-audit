"""Bounded replay and human handoff. All sources and review tasks here are synthetic."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from biostat_audit import audit
from biostat_audit.reporting import write_bundle
from biostat_audit.sarif import sarif
from biostat_audit.verification import digest, check_scan, render, VerificationError
from biostat_audit.verify import execute
from biostat_audit.repository import diff_commits

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "survival.diff"
CALLER = ROOT / "examples" / "caller.diff"
CLEAN = b"--- a/private.R\n+++ b/private.R\n@@ -1 +1 @@\n-x <- 1\n+x <- 2\n"
OVERLAP = CLEAN + b"@@ -1 +1 @@\n-x <- 1\n+x <- 2\n"
PAIR = dict(base_commit="a"*40, head_commit="b"*40, function_context=True)
WHOLE = dict(PAIR, function_context=False, whole_file=True)


class Evidence(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.out = self.tmp / "qc"
        self.new = self.tmp / "copy"

    def call(self, *args, expected=1):
        result, status = execute(list(map(str, args)))
        self.assertEqual(status, expected, result)
        self.assertIs(result["evidence_verified"], expected != 2)
        self.assertIs(result["attention_required"], bool(expected))
        self.assertIsNone(result["reviewer_decision"])
        for secret in ("private.R", str(self.tmp), "model.R", "CNSR"):
            self.assertNotIn(secret, json.dumps(result))
        return result

    def create(self):
        receipt = self.call(SAMPLE, "--out", self.out)
        self.assertEqual(receipt["operation"], "created")
        self.assertEqual(receipt["receipt_sha256"], digest((self.out / "receipt.json").read_bytes()))
        return receipt["receipt_sha256"]

    def test_patch_only_and_no_suppression_of_callers(self):
        result = self.call(CALLER, "--out", self.out)
        self.assertEqual(result["scope"], "patch_only")
        self.assertEqual(result["passes"]["primary"]["status"], "no_signal")
        self.assertIsNone(result["observations_match"])
        self.assertIn("check_callers", result["next_actions"])
        self.assertEqual(self.call(CALLER, "--check", self.out), {**result, "operation": "verified"})

    def test_no_flag_and_stdin(self):
        result = subprocess.run([sys.executable, "-B", "-m", "biostat_audit.verify", "-", "--out", self.out],
                                input=CLEAN, capture_output=True, timeout=10, check=True)
        self.assertEqual(json.loads(result.stdout)["next_actions"], [])
        self.assertFalse(result.stderr)
        self.assertNotIn(b"private.R", result.stdout)

    def test_recomputed_receipt_rejects_modified_content_even_without_pin(self):
        pin = self.create()
        path = self.out / "receipt.json"
        data = json.loads(path.read_bytes())
        data["attention_required"] = False
        path.write_text(json.dumps(data, indent=2) + "\n")
        self.assertEqual(self.call(SAMPLE, "--check", self.out, expected=2)["code"], "replay_mismatch")
        r = self.call(SAMPLE, "--check", self.out, "--receipt-sha256", pin, "--repair-to", self.new, expected=2)
        self.assertEqual(r["code"], "receipt_digest")
        self.assertFalse(self.new.exists())

    def test_changed_source_or_policy_cannot_trigger_repair(self):
        pin = self.create()
        (self.out / "primary/qc.md").unlink()
        flags = ("--check", self.out, "--receipt-sha256", pin, "--repair-to", self.new)
        for source in [(CALLER,), (SAMPLE, "--preset", "cdisc")]:
            self.assertEqual(self.call(*source, *flags, expected=2)["code"], "replay_mismatch")
        self.assertFalse(self.new.exists())

    def test_rebuild_known_derivatives_only_and_keep_originals(self):
        pin = self.create()
        folder = self.out / "primary"
        report = folder / "report.json"
        original = report.read_bytes()
        report.write_bytes(b'{"status":"no_signal"}')
        (folder / "SHA256SUMS").write_text(digest(report.read_bytes()) + "  report.json\n")
        (folder / "report.html").unlink()
        (folder / "qc.md").write_text("private annotations")
        check = (SAMPLE, "--check", self.out)
        stopped = self.call(*check, expected=2)
        self.assertEqual(stopped["code"], "damaged")
        self.assertEqual(set(stopped["original_differences"]),
                         {"primary/report.json", "primary/qc.md", "primary/report.html", "primary/SHA256SUMS"})
        self.call(*check, "--repair-to", self.new, expected=2)
        self.assertFalse(self.new.exists())
        checked = (*check, "--receipt-sha256", pin.upper())
        for dest in (self.out, self.tmp, folder / "nested"):
            self.call(*checked, "--repair-to", dest, expected=2)
        r = self.call(*checked, "--repair-to", self.new)
        self.assertEqual(r["operation"], "rebuilt")
        self.assertEqual(r["receipt_sha256"], pin)
        self.assertEqual((self.new / "primary/report.json").read_bytes(), original)
        self.assertFalse((folder / "report.html").exists())
        self.assertEqual((folder / "qc.md").read_text(), "private annotations")
        self.assertEqual(self.call(SAMPLE, "--check", self.new, "--receipt-sha256", pin)["operation"], "verified")

    def test_good_run_never_creates_repair_copy(self):
        pin = self.create()
        r = self.call(SAMPLE, "--check", self.out, "--receipt-sha256", pin, "--repair-to", self.new)
        self.assertEqual(r["operation"], "verified")
        self.assertFalse(self.new.exists())
        self.call(SAMPLE, "--out", self.out, expected=2)

    def test_unexpected_extra_content_blocks_rebuild(self):
        pin = self.create()
        (self.out / "primary/notes").write_text("personal")
        result = self.call(SAMPLE, "--check", self.out, "--receipt-sha256", pin, "--repair-to", self.new, expected=2)
        self.assertEqual(result["code"], "unsafe_layout")
        self.assertFalse(self.new.exists())

    @unittest.skipUnless(os.name == "posix", "POSIX links and pipes")
    def test_links_and_pipes_are_never_consumed_as_reports(self):
        pin = self.create()
        path = self.out / "primary/report.html"
        path.unlink()
        for kind in ("link", "pipe"):
            if kind == "link":
                path.symlink_to(SAMPLE)
            else:
                os.mkfifo(path)
            r = self.call(SAMPLE, "--check", self.out, "--receipt-sha256", pin, "--repair-to", self.new, expected=2)
            self.assertEqual(r["code"], "unsafe_layout")
            self.assertFalse(self.new.exists())
            path.unlink()
        (self.out / "primary").rename(self.new)
        (self.out / "primary").symlink_to(self.new, target_is_directory=True)
        self.call(SAMPLE, "--check", self.out, expected=2)

    def test_receipt_bounded_and_malformed(self):
        self.create()
        for raw in (b"x"*16_385, b"null", b'{"created_utc":"yesterday"}', b"[]", b"\xff"):
            (self.out / "receipt.json").write_bytes(raw)
            self.assertEqual(self.call(SAMPLE, "--check", self.out, expected=2)["code"], "receipt_invalid")

    def test_faulty_flags_cannot_authorize_handoff(self):
        raw = CALLER.read_bytes()
        report = audit(raw)
        for changes in (dict(attention_required=False), dict(reviewer_decision="approved"),
                        dict(unverified_callers=0), dict(parsed_hunks=3), dict(patch_sha256="f"*64)):
            with self.assertRaises(VerificationError):
                check_scan(raw, {**report, **changes})

    def test_report_disagreement_cannot_be_sealed(self):
        report = audit(SAMPLE.read_bytes())
        doc = sarif(report)
        doc["runs"][0]["results"].pop()
        with patch("biostat_audit.verification.sarif", return_value=doc), self.assertRaises(VerificationError):
            render(report)
        with patch("biostat_audit.reporting.html_report", return_value="<html/>"):
            self.assertEqual(self.call(SAMPLE, "--out", self.out, expected=2)["code"], "contract_failed")
            self.assertFalse(self.out.exists())

    def test_failed_readback_never_marks_completion(self):
        with patch("biostat_audit.reporting.read_local", return_value=b"incomplete"):
            self.call(SAMPLE, "--out", self.out, expected=2)
            self.assertFalse((self.out / "receipt.json").exists())
            with self.assertRaises(OSError):
                write_bundle(self.new, audit(CLEAN), "test", {})
            self.assertFalse(self.new.exists())

    def test_overlap_retries_once_only_for_trusted_git(self):
        steps = [(OVERLAP, PAIR), (CLEAN, dict(PAIR, function_context=False)), (CLEAN, WHOLE)]
        with patch("biostat_audit.verify.diff_commits", side_effect=steps) as git:
            r = self.call("--repo", self.tmp, "--base", "HEAD~1", "--out", self.out)
            self.assertEqual(git.call_count, 3)
            self.assertEqual(git.call_args_list[1].args[1:], ("a"*40, "b"*40))
            self.assertEqual(git.call_args_list[1].kwargs, dict(unified_only=True))
            self.assertEqual(r["context_retry"]["discarded_sha256"], digest(OVERLAP))
            self.assertEqual(r["passes"]["primary"]["patch_sha256"], digest(CLEAN))
            self.assertEqual(r["next_actions"], ["inspect_context_retry"])
            self.assertIn("overlapping", (self.out / "REVIEW.md").read_text())
        src = self.tmp / "input"
        src.write_bytes(OVERLAP)
        with patch("biostat_audit.verify.diff_commits") as git:
            self.call(src, "--out", self.new, expected=2)
            git.assert_not_called()
        bad = [(OVERLAP, PAIR), (OVERLAP, dict(PAIR)), (CLEAN, WHOLE)]
        with patch("biostat_audit.verify.diff_commits", side_effect=bad) as git:
            self.call("--repo", self.tmp, "--base", "a", "--out", self.new, expected=2)
            self.assertEqual(git.call_count, 3)
            self.assertFalse(self.new.exists())

    def test_reject_changed_edits_files_and_moved_head(self):
        for source, pair, code in ((CLEAN.replace(b"2", b"3"), WHOLE, "different_edits"),
                                   (CLEAN.replace(b"private", b"else"), WHOLE, "different_files"),
                                   (CLEAN, dict(WHOLE, head_commit="c"*40), "different_commits")):
            with patch("biostat_audit.verify.diff_commits", side_effect=[(CLEAN, PAIR), (source, pair)]):
                r = self.call("--repo", self.tmp, "--base", "a", "--out", self.out, expected=2)
                self.assertEqual(r["code"], code)
                self.assertFalse(self.out.exists())

    def test_either_scan_can_require_a_human(self):
        raw = SAMPLE.read_bytes()
        quiet = audit(raw)
        quiet.update(status="no_signal", attention_required=False, observations=[])
        for first in (True, False):
            target = self.out if first else self.new
            other = audit(raw)
            with patch("biostat_audit.verify.diff_commits", side_effect=[(raw, PAIR), (raw, WHOLE)]), \
                    patch("biostat_audit.verification.audit", side_effect=[
                        other if first else quiet, dict(quiet if first else other, context_mode="strict")]):
                r = self.call("--repo", self.tmp, "--base", "a", "--out", target)
            self.assertFalse(r["observations_match"])
            self.assertIn("review_findings", r["next_actions"])
            self.assertIn("compare_observations", r["next_actions"])

    def test_args_and_pin_fail_closed(self):
        for args in ([], [SAMPLE, "--head", "head"], [SAMPLE, "--base", "main"], [SAMPLE, "--patch-sha256", "5"*64],
                     [SAMPLE, "--repo", self.tmp, "--base", "main"], [SAMPLE, "--receipt-sha256", "0"*64]):
            self.call(*args, "--out", self.out, expected=2)
            self.assertFalse(self.out.exists())

    def test_git_and_isolated_action(self):
        repo = self.tmp / "local checkout"
        repo.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("BSA_", "GIT_"))}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GITHUB_WORKSPACE=str(repo), RUNNER_TEMP=str(self.tmp), BSA_BASE="HEAD~1",
                   BSA_PRESET="cdisc", BSA_HEAD="HEAD")
        def git(*args):
            return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=a@example.invalid", *args],
                                  cwd=repo, env=env, capture_output=True, timeout=10, check=True).stdout.strip().decode()
        git("init", "-q", "--template=")
        src = repo / "private.R"
        for value in (0, 1):
            src.write_text(f"fit <- Surv(t, CNSR == {value})\n")
            git("add", "private.R")
            git("commit", "-q", "-m", "Synthetic revision")
        src.write_text("uncommitted\n")
        (repo / "biostat_audit.py").write_text("raise RuntimeError('unexpected import')")
        flags = ("--repo", repo, "--base", "HEAD~1", "--preset", "cdisc")
        with patch("biostat_audit.verify.diff_commits", wraps=diff_commits) as get_diff:
            r = self.call(*flags, "--out", self.out)
            self.assertEqual(get_diff.call_args_list[1].args[1:], (git("rev-parse", "HEAD~1"), git("rev-parse", "HEAD")))
        self.assertTrue(r["observations_match"])
        self.assertEqual(r["passes"]["whole"]["review"], 1)
        self.assertEqual(self.call(*flags, "--check", self.out)["operation"], "verified")
        (self.out / "whole/report.sarif").unlink()
        rebuilt = self.call(*flags, "--check", self.out, "--receipt-sha256", r["receipt_sha256"],
                            "--repair-to", self.new)
        self.assertEqual(rebuilt["original_differences"], ["whole/report.sarif"])
        for gate, expected in [("false", 0), ("true", 1), ("invalid", 2)]:
            summary = self.tmp / ("summary-" + gate)
            output = self.tmp / ("outputs-" + gate)
            env.update(GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(summary), BSA_GATE=gate)
            p = subprocess.run([sys.executable, "-I", "-B", ROOT / "verify/runner.py"], capture_output=True,
                               cwd=repo, env=env, timeout=20)
            self.assertEqual(p.returncode, expected, p.stderr)
            self.assertFalse(p.stderr)
            if expected == 2:
                self.assertFalse(output.exists())
                continue
            values = dict(line.split("=", 1) for line in output.read_text().splitlines())
            self.assertEqual(values["attention-required"], "true")
            self.assertEqual(values["observations-match"], "true")
            self.assertEqual(values["receipt-sha256"], digest((Path(values["review-dir"]) / "receipt.json").read_bytes()))
            self.assertIn("Human review required", summary.read_text())
            self.assertNotIn("private.R", summary.read_text())
        self.assertEqual(src.read_text(), "uncommitted\n")

    def test_human_summary_is_part_of_replay(self):
        pin = self.create()
        path = self.out / "REVIEW.md"
        self.assertIn("Patch only", path.read_text())
        self.assertIn("Human review required", path.read_text())
        (self.out / ".DS_Store").write_bytes(b"desktop metadata")
        self.call(SAMPLE, "--check", self.out)
        path.write_text("Approved")
        r = self.call(SAMPLE, "--check", self.out, "--receipt-sha256", pin, "--repair-to", self.new)
        self.assertEqual(r["original_differences"], ["REVIEW.md"])
        self.assertEqual(digest((self.new / "REVIEW.md").read_bytes()), r["review_sha256"])
        self.assertEqual(path.read_text(), "Approved")

    def test_changed_clock_replay_uses_receipt_time(self):
        from datetime import datetime, timezone
        pin = self.create()
        with patch("biostat_audit.audit.datetime") as clock:
            clock.now.return_value = datetime(2035, 1, 1, tzinfo=timezone.utc)
            r = self.call(SAMPLE, "--check", self.out, "--receipt-sha256", pin)
            self.assertEqual(r["receipt_sha256"], pin)
            clock.now.assert_called_once()
