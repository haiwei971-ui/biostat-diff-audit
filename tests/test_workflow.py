"""Exercise the public review workflow with synthetic changes only."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from biostat_audit import audit
from biostat_audit.patch import InvalidDiff
from biostat_audit.reporting import write_bundle
from biostat_audit.report_html import html_report
from tests.test_cut_recovery import hunks

ROOT = Path(__file__).resolve().parents[1]
RAW = (ROOT / "examples/survival.diff").read_bytes()
QUIET = b"--- a/f.R\n+++ b/f.R\n@@ -1 +1 @@\n-x <- 1\n+x <- 2\n"


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.bundle = self.folder / "qc run"

    def run_cli(self, *flags, data=RAW, code=0, stderr=False):
        result = subprocess.run([sys.executable, "-B", "-m", "biostat_audit", *flags], input=data,
                                cwd=ROOT, capture_output=True, timeout=12)
        self.assertEqual(result.returncode, code, result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        if not stderr:
            self.assertFalse(result.stderr)
        return result.stdout.decode(), result.stderr.decode()

    def test_bundle_matches_one_scan_and_rejects_overwrite(self):
        out, _ = self.run_cli("--report-dir", self.bundle, "--fail-on", "review", code=1)
        self.assertIn("review 3", out)
        self.assertIn("Saved report.html", out)
        self.assertNotIn(str(self.folder), out)
        result = {p.name: p.read_bytes() for p in self.bundle.iterdir()}
        self.assertEqual(set(result), {"report.html", "report.json", "qc.md", "report.sarif", "SHA256SUMS"})
        if os.name == "posix":
            for p in (self.bundle, *self.bundle.iterdir()):
                self.assertEqual(p.stat().st_mode & 0o077, 0)
        lines = result["SHA256SUMS"].decode().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertEqual(set(lines), {hashlib.sha256(b).hexdigest()+"  "+name
                                      for name, b in result.items() if name != "SHA256SUMS"})
        report = json.loads(result["report.json"])
        self.assertIn(report["created_utc"].encode(), result["report.html"])
        for name in ("report.html", "qc.md", "report.sarif"):
            self.assertIn(report["patch_sha256"].encode(), result[name])
            self.assertNotIn(b"model.R", result[name])
        out, _ = self.run_cli("--format", "json", "--report-dir", self.bundle, code=2)
        self.assertEqual(json.loads(out)["code"], "report_dir")
        self.assertEqual(result, {p.name: p.read_bytes() for p in self.bundle.iterdir()})

    def test_interrupted_write_leaves_no_manifest(self):
        with patch("biostat_audit.reporting.html_report", side_effect=OSError), self.assertRaises(OSError):
            write_bundle(self.bundle, audit(RAW), "test", {})
        self.assertFalse(self.bundle.exists())

    @unittest.skipUnless(os.name == "posix", "POSIX symlink")
    def test_no_report_through_existing_link(self):
        self.bundle.symlink_to(self.folder, target_is_directory=True)
        self.run_cli("--report-dir", self.bundle, code=2)
        self.assertEqual(list(self.folder.iterdir()), [self.bundle])

    def test_exact_digest_before_output(self):
        digest = hashlib.sha256(RAW).hexdigest()
        out, _ = self.run_cli("--format", "json", "--patch-sha256", digest.upper(), "--report-dir", self.bundle)
        self.assertEqual(json.loads(out), json.loads((self.bundle / "report.json").read_bytes()))
        missing = self.folder / "absent"
        for value in (digest, digest[:-1], "z"*64, ""):
            out, _ = self.run_cli("--format", "json", "--patch-sha256", value, "--report-dir", missing,
                                  data=RAW.replace(b"\n", b"\r\n"), code=2)
            self.assertEqual(json.loads(out)["code"], "patch_digest")
            self.assertFalse(missing.exists())

    def test_index_is_separate_from_sarif_paths(self):
        out, err = self.run_cli("--local-index", "--format", "sarif", "--report-dir", self.bundle, stderr=True)
        self.assertIn("# file 1\tmodel.R", err)
        self.assertIn("file-1", out)
        self.assertNotIn("model.R", out)
        self.assertEqual(json.loads(out), json.loads((self.bundle / "report.sarif").read_bytes()))
        out, _ = self.run_cli("--sarif-paths", "--format", "sarif")
        self.assertIn("model.R", out)
        self.run_cli("--sarif-p", "--format", "sarif", code=2, stderr=True)

    def test_invalid_sarif_path_aborts_whole_bundle_without_local_output(self):
        out, _ = self.run_cli("--local-index", "--sarif-paths", "--format", "json",
                              "--report-dir", self.bundle, data=RAW.replace(b"model.R", b"../private.R"), code=2)
        self.assertEqual(json.loads(out)["code"], "sarif_paths")
        self.assertFalse(self.bundle.exists())
        self.assertNotIn("private.R", out)

    def test_actionable_errors_omit_private_details(self):
        secret = self.folder / "private-subject"
        for data, flags, reason in [
                (b"\xef\xbb\xbf", [], "empty_patch"), (b" \n", [], "empty_patch"),
                (b"x"*2_000_001, [], "patch_limit"), (b"\xff", [], "patch_format"),
                (b"private-subject", [], "patch_format"), (RAW, [secret], "input_file"),
                (RAW, ["--policy", secret], "policy"),
                (RAW, ["--after-image", secret, "--after-sha256", "0"*64], "source")]:
            out, _ = self.run_cli("--format", "json", *flags, data=data, code=2)
            self.assertEqual(json.loads(out)["code"], reason)
            self.assertNotIn("private-subject", out)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "Requires named pipes")
    def test_named_pipe_as_file_never_waits_for_a_writer(self):
        pipe = self.folder / "pipe"
        os.mkfifo(pipe)
        for flags in ([pipe], ["--policy", pipe], ["--after-image", pipe, "--after-sha256", "0"*64]):
            self.run_cli(*flags, code=2)

    def test_invalid_headers_never_produce_clean_reports(self):
        for raw in (b"\xef\xbb\xbf", QUIET.replace(b"+1 @@", b"+2147483648 @@"),
                    QUIET.replace(b"+1 @@", b"+00000000001 @@"),
                    QUIET.replace(b"+1 @@", "+１ @@".encode()), QUIET.replace(b"b/f.R", b"b/"),
                    QUIET.replace(b"b/f.R", b'"b/\\777.R"'),
                    b'diff --git a/f.R b/new.R\nrename from f.R\nrename to "new\\nlog.R"\n',
                    b'diff --git "a/f.R" "b/new\\033.R"\nold mode 100644\nnew mode 100755\n'):
            with self.assertRaises(InvalidDiff):
                audit(raw)

    def test_quiet_pending_caller_changes_only_attention_exit(self):
        old = "    fit = m,\n    value = a,\n    args = b,\n    opt = TRUE,\n    x = 1,\n    y = 2)"
        new = old.replace("    opt", "    .options.future = list(seed = TRUE),\n    opt")
        data = hunks((old, new, "fit <- function("))
        self.assertEqual(data, (ROOT / "examples/caller.diff").read_bytes())
        out, _ = self.run_cli("--fail-on", "review", "--format", "summary", data=data)
        self.assertIn("review 0 | context 0 | unverified callers 1", out)
        html, _ = self.run_cli("--fail-on", "attention", "--format", "html", data=data, code=1)
        self.assertIn("Caller unverified", html)
        self.assertIn("RNG streams", html)
        self.assertIn("Hunk 1", html)
        self.assertEqual(html.count("<article"), 1)

    def test_coverage_and_clean_results(self):
        data = QUIET.replace(b"x <- 2", b"y <- foo(")
        out, _ = self.run_cli("--fail-on", "review", "--format", "summary", data=data)
        self.assertIn("parsed 0/1", out)
        html, _ = self.run_cli("--fail-on", "attention", "--format", "html", data=data, code=1)
        self.assertIn("Incomplete coverage", html)
        out, _ = self.run_cli("--fail-on", "attention", "--format", "summary", data=QUIET)
        self.assertIn("No automatic approval", out)

    def test_html_stays_utf8_when_console_encoding_is_ascii(self):
        with patch.dict(os.environ, {"PYTHONIOENCODING": "ascii"}):
            out, _ = self.run_cli("--format", "html")
        self.assertIn("Harvey · Changes need review", out)

    def test_escaped_offline_html(self):
        report = audit(RAW)
        report["observations"][0]["summary"] = '<script id="x">alert(1)</script>'
        html = html_report(report)
        self.assertIn("&lt;script", html)
        self.assertIn("default-src 'none'", html)
        self.assertIn("Changes are not saved", html)
        for item in ("<script", "src=", "model.R", "coxph(", "CNSR ==", "http:", "https:"):
            self.assertNotIn(item, html)
        self.assertEqual(html.count("<article"), 3)
        for row in report["observations"]:
            self.assertIn(row["rule"], html)
