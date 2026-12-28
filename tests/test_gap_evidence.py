"""Synthetic controls for endpoint diagnostics and verified gap delivery."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from evaluation import verify_evidence
from biostat_audit import audit, coverage
from biostat_audit.patch import parse
from biostat_audit.verification import plan, handoff
from biostat_audit.verify import execute
from .test_verification import CALLER, PAIR, WHOLE


FILE = b"--- a/private.R\n+++ b/private.R\n"
SIGNATURE = FILE + (b"@@ -1,4 +1,4 @@\n f <- function(x,\n"
                    b"- label = NA_character_ {\n+ label = NA_character_) {\n  x\n }\n")
CONTEXT = FILE + b"@@ -1,2 +1,2 @@\n flag <- 1\n-x <- 1\n+x <- 2\n"


def both(first, whole=None):
    return plan(dict(primary=(first, PAIR), whole=(first if whole is None else whole, WHOLE)))


class Acceptance(unittest.TestCase):
    def test_version_or_metric_drift_stops_acceptance(self):
        record = Path(verify_evidence.__file__).with_name(verify_evidence.RECORD)
        baseline = json.loads(record.read_bytes())
        totals = baseline["totals"]
        changed = dict(baseline, totals={**totals, "observations_and_callers_match": totals["observations_and_callers_match"]-1})
        reduced = dict(baseline, totals={**totals, "observations_and_callers_match_after_replay": 999})
        for stats, expected in [(baseline, 0), (reduced, 1),
                                (dict(baseline, totals={**totals, "short_observations_match": 999}), 1),
                                (dict(baseline, observations_sha256="changed"), 1), (dict(baseline, git="changed"), 1),
                                (dict(baseline, pairs=0), 1), (dict(baseline, manifest_sha256="changed"), 1),
                                (changed, 1), (dict(baseline, totals={**totals, "stopped": 1}), 1)]:
            with patch.object(verify_evidence, "replay", return_value=stats), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(verify_evidence.main(["unused", "--check"]), expected)
        self.assertEqual(record.read_bytes(), (json.dumps(baseline, sort_keys=True, indent=2)+"\n").encode())


class Endpoints(unittest.TestCase):
    def test_r_lexical_contrasts(self):
        cases = [
            ('x <- f("}", `(`) # )', "balanced"),
            ('x <- r"---({ ] { )---"', "balanced"),
            ('x <- a %in% b %% c %>% f()', "balanced"),
            ('x <- a %)% b', "unknown"),
            ('x <- "unterminated', "unknown"),
            ('(' * 101 + ')' * 101, "unknown"),
            ('x <- f(1,\n2', "unclosed"),
            ('x <- f(1,\n2}', "crossed"),
            ('x <- 1\n)', "extra_close"),
        ]
        for code, state in cases:
            with self.subTest(state=state, code=code):
                self.assertEqual(coverage.endpoint("r", code)["state"], state)
        self.assertEqual(coverage.endpoint("r", "# prefix\nf(\n}"),
                         dict(state="crossed", line=3, opening_line=2))

    def test_both_endpoints_or_neither(self):
        h, = parse(SIGNATURE)
        self.assertEqual(coverage.inspect(h)["direction"], "base_only")
        h.new = "x <- ]"
        self.assertEqual(coverage.inspect(h)["direction"], "both")
        h.new = 'x <- "'
        self.assertEqual(coverage.inspect(h)["direction"], "undetermined")
        h.old = h.new = "a <-"
        self.assertEqual(coverage.inspect(h)["direction"], "undetermined")

    def test_python_never_executes_code_or_includes_exception_text(self):
        h, = parse(SIGNATURE)
        h.language, h.old, h.new = "py", 'raise RuntimeError("secret")', "secret = )"
        self.assertEqual(coverage.inspect(h), dict(direction="head_only", base=dict(state="ast_parsed"),
                                                  head=dict(state="syntax_error", line=1)))

    def test_created_deleted_and_blank_context(self):
        for raw in [b"--- /dev/null\n+++ b/new.R\n@@ -0,0 +1 @@\n+\n",
                    b"--- a/old.R\n+++ /dev/null\n@@ -1 +0,0 @@\n-\n",
                    FILE + b"@@ -1 +1,2 @@\n \n+x\n",
                    FILE + b"@@ -1,2 +1 @@\n-x\n \n",
                    FILE + b"@@ -1 +1 @@\n-\n+\n"]:
            h, = parse(raw)
            self.assertTrue(coverage.compatible([h], [h]))
            self.assertNotIn("different_context", both(raw)[0]["next_actions"])
        full, = parse(FILE + b"@@ -1,2 +1,3 @@\n a\n+x\n b\n")
        short, = parse(FILE + b"@@ -1,0 +2 @@\n+x\n")
        self.assertTrue(coverage.compatible([short], [full]))
        short.old_start = 2
        self.assertFalse(coverage.compatible([short], [full]))
        short.old_start = 5
        self.assertFalse(coverage.compatible([short], [full]))

    def test_changed_context_stops_before_writing_receipt(self):
        changed = CONTEXT.replace(b"flag <- 1", b"flag <- 0")
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "run"
            for a, b in ((CONTEXT, changed), (changed, CONTEXT)):
                with patch("biostat_audit.verify.diff_commits", side_effect=[(a, PAIR), (b, WHOLE)]):
                    result, code = execute(["--repo", d, "--base", "HEAD~1", "--out", str(output)])
                self.assertEqual((code, result["code"]), (2, "different_context"))
                self.assertFalse(result["evidence_verified"])
                self.assertFalse(output.exists())

    def test_reject_offset_or_split_whole_hunks(self):
        h, = parse(CONTEXT)
        shifted, = parse(CONTEXT.replace(b"-1,2 +1,2", b"-2,2 +2,2"))
        self.assertFalse(coverage.compatible([shifted], [shifted]))
        self.assertFalse(coverage.compatible([h], [h, h]))
        self.assertFalse(coverage.compatible([h], []))

    def test_partial_gap_never_infers_an_endpoint(self):
        result, files = plan({"primary": (SIGNATURE, None)})
        self.assertIsNone(result["caller_checks_match"])
        self.assertIsNone(result["observations_and_callers_match"])
        row, = json.loads(files["primary"]["gaps.json"])
        self.assertEqual(row["direction"], "patch_only")
        self.assertNotIn("base", row)
        self.assertNotIn("head", row)
        self.assertIn(b"Obtain both complete revisions", handoff(result, files))

    def test_matching_observations_do_not_imply_matching_caller_checks(self):
        raw = CALLER.read_bytes()
        full = raw.replace(b"@@ -20,6 +20,7 @@ fit <- function(\n",
                           b"@@ -1,25 +1,26 @@\n" + b" # context\n"*18 + b" fit <- invoke(\n")
        result, files = both(raw, full)
        self.assertTrue(result["observations_match"])
        self.assertFalse(result["caller_checks_match"])
        self.assertFalse(result["observations_and_callers_match"])
        self.assertEqual(result["next_actions"], ["check_callers"])
        self.assertIn(b"Caller checks **differ**", handoff(result, files))
        self.assertNotIn("gaps.json", files["primary"])

    def test_same_source_in_reverse_preserves_both_file_and_edit_positions(self):
        reverse = SIGNATURE.replace(b"- label = NA_character_ {\n+ label = NA_character_) {",
                                    b"- label = NA_character_) {\n+ label = NA_character_ {")
        for data, side, direction, anchor in ((SIGNATURE, "base", "base_only", "old_line"),
                                               (reverse, "head", "head_only", "new_line")):
            result, files = both(data)
            self.assertIn("inspect_unparsed_hunks", result["next_actions"])
            self.assertIsNone(result["reviewer_decision"])
            self.assertTrue(result["observations_and_callers_match"])
            for name in ("primary", "whole"):
                self.assertEqual(result["passes"][name]["gap_directions"], {direction: 1})
                blob = files[name]["gaps.json"]
                row, = json.loads(blob)
                self.assertEqual(row[side], dict(state="unclosed", line=1))
                self.assertEqual(row["anchors"][0][anchor], 2)
                self.assertEqual(row["hunk_index"], 1)
                self.assertIn(sha256(blob).hexdigest() + "  gaps.json\n", files[name]["SHA256SUMS"].decode())
            for text in ("private.R", "NA_character_", "label ="):
                self.assertNotIn(text, blob.decode() + handoff(result, files).decode() + json.dumps(result))

    def test_multiple_anchors_in_one_hunk_are_never_collapsed(self):
        raw = FILE + (b"@@ -1,14 +1,10 @@\n f <- function(x) {\n if (x) {\n  x\n }\n }\n-}\n-}\n"
                      b" g <- function(y) {\n if (y) {\n  y\n }\n }\n-}\n-}\n")
        result, files = both(raw)
        self.assertEqual(result["passes"]["whole"]["gap_directions"], dict(base_only=1))
        row, = json.loads(files["whole"]["gaps.json"])
        self.assertEqual([a["old_line"] for a in row["anchors"]], [6, 13])
        self.assertIn(b"#1 old L6, #2 old L13", handoff(result, files))

    def test_skipped_hunks_only_and_original_report_unchanged(self):
        raw = CONTEXT + SIGNATURE + FILE.replace(b".R", b".dat") + b"@@ -1 +1 @@\n-a\n+b\n"
        result, files = both(raw)
        indexed = json.loads(files["primary"]["gaps.json"])
        self.assertEqual([(g["file_index"], g["hunk_index"], g["direction"]) for g in indexed],
                         [(2, 2, "base_only"), (3, 3, "unsupported")])
        report = audit(raw)
        report["created_utc"] = result["created_utc"]
        self.assertEqual(json.loads(files["primary"]["report.json"]), {**report, "comparison": PAIR})
        deleted = b"--- a/old.R\n+++ /dev/null\n@@ -1 +0,0 @@\n-x <- 1\n"
        r, bundles = both(deleted)
        self.assertTrue(r["attention_required"])
        self.assertNotIn("gaps.json", bundles["primary"])

    def test_large_gap_set_is_not_truncated_in_json_or_copied_to_receipt(self):
        raw = b"".join(FILE.replace(b"private.R", f"private{i}.dat".encode()) + b"@@ -1 +1 @@\n-a\n+b\n"
                       for i in range(120))
        result, files = both(raw)
        self.assertLess(len(json.dumps(result, indent=2)), 16384)
        self.assertEqual(len(json.loads(files["primary"]["gaps.json"])), 120)
        self.assertIn(b"108 more hunks", handoff(result, files))

    def test_gap_replay_and_repair_preserve_originals(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            patchfile, run, new = root/"case.diff", root/"run", root/"rebuilt"
            patchfile.write_bytes(SIGNATURE)
            result, code = execute([str(patchfile), "--out", str(run)])
            self.assertEqual(code, 1)
            original = run/"primary/gaps.json"
            data = original.read_bytes()
            original.write_bytes(b"[]\n")
            flags = [str(patchfile), "--check", str(run), "--receipt-sha256", result["receipt_sha256"]]
            failed, code = execute(flags)
            self.assertEqual((code, failed["original_differences"]), (2, ["primary/gaps.json"]))
            rebuilt, code = execute(flags + ["--repair-to", str(new)])
            self.assertEqual((code, rebuilt["operation"]), (1, "rebuilt"))
            self.assertEqual((new/"primary/gaps.json").read_bytes(), data)
            self.assertEqual(original.read_bytes(), b"[]\n")
            flags[2] = str(new)
            self.assertEqual(execute(flags)[0]["operation"], "verified")

    def test_old_receipt_requires_original_verifier(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            data = json.dumps(dict(schema="biostat-verification/1", created_utc="2026-01-01T00:00:00+00:00")).encode()
            (run/"receipt.json").write_bytes(data)
            dest = run/"copy"
            result, code = execute([str(CALLER), "--check", d, "--receipt-sha256", sha256(data).hexdigest(),
                                    "--repair-to", str(dest)])
            self.assertEqual((code, result["code"]), (2, "previous_schema"))
            self.assertFalse(dest.exists())
