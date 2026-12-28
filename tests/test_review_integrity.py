"""Cross-feature regression tests for review identity, replay and scoring."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from biostat_audit import audit
from biostat_audit.policy import load_policy_bytes
from biostat_audit.verification import plan
from biostat_audit.verify import execute
from biostat_audit.waivers import baseline_document, load_baseline
from evaluation.labeled.score import load_rows, score
from .test_caller_replay import TEST, PRIOR, diff
from .test_fixtures import patch
from .test_verification import PAIR, WHOLE


MISSING = Path("examples/missing.diff").read_bytes()
PATH = "analysis/population.py"
GAP = b"--- a/data.txt\n+++ b/data.txt\n@@ -1 +1 @@\n-no\n+more\n"


def waiver(**kw):
    spec = dict(rule="BSA-06", path=PATH, reason="QC reference 42", expires="2099-12-31")
    spec.update(kw)
    return load_policy_bytes(json.dumps({"waivers": [spec]}).encode())


def ids(raw):
    return baseline_document(audit(raw)["observations"])["fingerprints"]


class Identity(unittest.TestCase):
    def test_changed_file_field_and_file_order(self):
        known = ids(MISSING)
        self.assertEqual(len(known[0]), 64)
        other = MISSING.replace(b"population.py", b"other.py")
        for raw in (other, MISSING.replace(b"score", b"age")):
            self.assertTrue(audit(raw, baseline=known)["attention_required"])
            self.assertNotEqual(ids(raw), known)
        row = audit(other + MISSING, baseline=known)
        self.assertEqual([o["file_index"] for o in row["observations"]], [1])
        self.assertEqual([o["file_index"] for o in row["suppressed"]], [2])
        self.assertNotIn(PATH, json.dumps(row))
        self.assertNotIn("dropna(", json.dumps(row))

    def test_duplicates_and_overlapping_approvals(self):
        extra = MISSING + b"@@ -10 +10 @@\n-eligible = frame\n+eligible = frame.dropna(subset=[\"score\"])\n"
        known = ids(MISSING)
        self.assertEqual(ids(extra), known * 2)
        scoped = waiver(path=None, fingerprint=known[0])
        for policy in ({"baseline": known}, scoped, dict(scoped, baseline=known)):
            result = audit(extra, **policy)
            self.assertEqual([row["new_line"] for row in result["observations"]], [10])
            self.assertEqual(len(result["suppressed"]), 1)
        self.assertFalse(audit(extra, baseline=ids(extra))["attention_required"])

    def test_v1_rejected_and_temporary_waiver_never_becomes_baseline(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "baseline.json"
            policy = Path(folder) / "policy.json"
            policy.write_text(json.dumps(waiver()))
            cli = [sys.executable, "-B", "-m", "biostat_audit", "examples/missing.diff", "--format", "json"]
            subprocess.run(cli + ["--policy", policy, "--write-baseline", path], check=True, capture_output=True)
            self.assertEqual(load_baseline(path), ())
            for data in (ids(MISSING), {"schema": "biostat-baseline/1", "fingerprints": ["e"*16]},
                         {"schema": "biostat-baseline/2", "fingerprints": ["g"*64]}):
                path.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    load_baseline(path)
            p = subprocess.run(cli + ["--baseline", path], capture_output=True)
            self.assertEqual((p.returncode, json.loads(p.stdout)["code"]), (2, "baseline"))
        with self.assertRaises(ValueError):
            waiver(fingerprint="e"*16)

    def test_expiry_redaction_and_waiver_reason_changes_policy_identity(self):
        a = audit(MISSING, **waiver())
        b = audit(MISSING, **waiver(reason="updated rationale"))
        self.assertNotEqual(a["policy_sha256"], b["policy_sha256"])
        expired = audit(MISSING, **waiver(expires="2026-12-28"), _today=date(2026, 12, 29))
        self.assertTrue(expired["attention_required"])
        self.assertNotIn(PATH, json.dumps(expired))
        self.assertNotIn("QC reference 42", json.dumps(expired))

    def test_unknowns_are_never_waived(self):
        raw = patch("R", "y <- mean(x)", "y <- mean(x, na.rm=unknown)")
        self.assertEqual(ids(raw), [])
        r = audit(raw, **waiver(rule="BSA-05", path="unit.R"))
        self.assertEqual((r["status"], r["suppressed"]), ("needs_context", []))

    def test_multiline_change_binds_values(self):
        before = "expect_equal(\n  x, y,\n  tolerance=0.01\n)"
        one, two = (patch("R", before, before.replace("0.01", v)) for v in ("0.1", "0.2"))
        self.assertTrue(ids(one))
        self.assertNotEqual(ids(one), ids(two))
        self.assertTrue(audit(two, baseline=ids(one))["attention_required"])


class Evidence(unittest.TestCase):
    def test_suppressed_rows_preserve_gap_and_caller_ownership(self):
        for policy in (waiver(), {"baseline": ids(MISSING)}):
            receipt, bundles = plan({"primary": (MISSING + GAP, None)}, policy=policy)
            self.assertEqual(receipt["passes"]["primary"]["parsed_hunks"], 1)
            self.assertTrue(receipt["attention_required"])
            self.assertIn("inspect_unparsed_hunks", receipt["next_actions"])
            inputs = {"primary": (diff(PRIOR, TEST) + MISSING, PAIR),
                      "whole": (diff(PRIOR, TEST, 50000) + MISSING, WHOLE)}
            receipt, _ = plan(inputs, policy=policy, blob_reader=lambda _: (PRIOR.encode(), TEST.encode()))
            self.assertEqual(receipt["caller_replay"]["restored"], 1)
            self.assertTrue(receipt["caller_replay"]["observations_and_callers_match"])
            self.assertIsNone(receipt["reviewer_decision"])

    def test_handoff_and_summary_show_suppression_without_copying_policy_text(self):
        from biostat_audit.reporting import summary
        from biostat_audit.verification import handoff_html, handoff
        from biostat_audit.sarif import sarif
        policy = waiver()
        report = audit(MISSING, **policy)
        self.assertIn("suppressed 1", summary(report))
        self.assertEqual(sarif(report)["runs"][0]["properties"]["suppressed_count"], 1)
        receipt, bundles = plan({"primary": (MISSING, None)}, policy=policy)
        self.assertEqual(receipt["passes"]["primary"]["suppressed"], 1)
        for page in (handoff_html(receipt, bundles), handoff(receipt, bundles), bundles["primary"]["report.html"]):
            self.assertIn(b"Suppressed findings", page)
            self.assertNotIn(b"QC reference 42", page)
            self.assertNotIn(PATH.encode(), page)

    def test_missing_html_requires_pinned_repair_and_preserves_original(self):
        with tempfile.TemporaryDirectory() as folder:
            src, dest = Path(folder)/"src", Path(folder)/"dest"
            args = ["examples/survival.diff"]
            receipt, code = execute(args + ["--out", str(src)])
            page = src / "REVIEW.html"
            data = page.read_bytes()
            self.assertEqual(sha256(data).hexdigest(), receipt["review_html_sha256"])
            page.unlink()
            check = args + ["--check", str(src)]
            stopped, status = execute(check)
            self.assertEqual((status, stopped["code"], stopped["original_differences"]), (2, "damaged", ["REVIEW.html"]))
            self.assertEqual(execute(check + ["--repair-to", str(dest)])[1], 2)
            repair = check + ["--repair-to", str(dest), "--receipt-sha256"]
            self.assertEqual(execute(repair + ["a"*64])[0]["code"], "receipt_digest")
            self.assertFalse(dest.exists())
            result, status = execute(repair + [receipt["receipt_sha256"]])
            self.assertEqual((status, result["operation"]), (code, "rebuilt"))
            self.assertFalse(page.exists())
            self.assertEqual((dest / page.name).read_bytes(), data)
            self.assertEqual(execute(args + ["--check", str(dest)])[0]["operation"], "verified")

    def test_receipt_without_html_digest_cannot_claim_current_verification(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)/"run"
            args = ["examples/missing.diff"]
            execute(args + ["--out", str(out)])
            path = out / "receipt.json"
            receipt = json.loads(path.read_bytes())
            del receipt["review_html_sha256"]
            path.write_text(json.dumps(receipt))
            result, code = execute(args + ["--check", str(out)])
            self.assertEqual((code, result["code"], result["evidence_verified"]), (2, "previous_verifier", False))


class Rules(unittest.TestCase):
    def test_other_test_and_tolerance_change_do_not_hide_deletion(self):
        before = ('test_that("A", {\n  expect_equal(a, b)\n})\n' + "# spacer\n"*9 +
                  'test_that("B", {\n  expect_equal(x, y, tolerance=0.1)\n})')
        after = before.replace("equal(a", "length(a").replace("0.1", "0.2")
        for n in (3, 9999):
            rows = audit(diff(before, after, n))["observations"]
            self.assertEqual(sorted(r["old_line"] for r in rows if r["status"] == "review"), [2, 14])

    def test_unrelated_edit_blocks_and_identical_survivor(self):
        for addition in ("expect_equal(c,d)", "expect_equal(a,b, tolerance=0.2)"):
            old = "expect_equal(a,b)\nrun()\nexpect_equal(a,b)\ncheck()"
            new = "run()\nexpect_equal(a,b)\n" + addition
            rows = audit(patch("R", old, new))["observations"]
            self.assertTrue(any(o["old_line"] == 1 and o["status"] == "review" for o in rows))

    def test_renamed_test_with_multiple_default_assertions_and_clipped_neighbours(self):
        from .test_r_edges import patch as cropped
        assertions = "  expect_equal(x, 2)\n  expect_equal(y, 3)"
        left = '  run()\n})\n\ntest_that("before", {\n  x <- 2\n' + assertions + '\n})\n\ntest_that("next", {\n  run()'
        right = left.replace("before", "after").replace(assertions, "  for (i in 1:2) {\n" + assertions + "\n  }")
        short = audit(cropped(left, right))
        complete = ['test_that("prior", {\n' + body + '\n})' for body in (left, right)]
        whole = audit(diff(*complete, n=100), strict_context=True)
        self.assertEqual(short["parsed_hunks"], 1)
        self.assertEqual(short["observations"], whole["observations"])
        self.assertEqual(whole["observations"], [])
        fewer = audit(cropped(left, right.replace("  expect_equal(y, 3)", "")))
        self.assertTrue(any(o["rule"] == "BSA-03" and o["status"] == "review" for o in fewer["observations"]))

    def test_summary_names_as_labels_or_quoted_variables_keep_specific_caller_work(self):
        from .test_cut_recovery import hunks
        a = '  field = option,\n  filter_join = active &\n    tally(var = key) == 1\n) %>%\n  mutate(n = 1)\n'
        b = ('  type = "fit",\n  value = list(\n    pre = NULL,\n    post = NULL,\n'
             '    args = list(p = rlang::expr(quantile))\n  )\n)\n')
        for old, new, tag in (
            (a, a.replace("tally", "{{ tally }}"), "injected-call"),
            (b, b.replace("post = NULL", "post = convert").replace("expr(quantile)", "expr(levels)"),
             "prediction-transform"),
        ):
            raw = hunks((old, new, "f <- function() {"), (old, new, "g <- function() {"))
            report = audit(raw)
            self.assertEqual([t["evidence"] for t in report["boundary_recovery"]], [tag, tag])
            self.assertEqual(report["unverified_callers"], 2)
            self.assertTrue(report["attention_required"])
        for name in ("var", "quantile"):
            self.assertEqual(audit(patch("R", f"{name}(x)", f"{name}(x, na.rm=TRUE)"))["status"], "review")

    def test_default_assertion_anchored_even_if_test_and_operands_change(self):
        before = 'test_that("first", {\n  expect_equal(\n    a,\n    b\n  )\n})'
        after = before.replace("first", "second").replace("    a,", "    fn(a),")
        self.assertEqual(audit(patch("R", before, after))["observations"], [])
        fewer = after.replace("expect_equal", "expect_named")
        self.assertEqual(audit(patch("R", before, fewer))["status"], "review")

    def test_r_summary_positional_binding(self):
        for name, args in (("sum", "x, TRUE"), ("min", "x, TRUE"), ("max", "x, TRUE"),
                           ("quantile", "x, 0.5"), ("var", "x, y"), ("mean", "x, 0.2")):
            with self.subTest(args=args, name=name):
                self.assertEqual(audit(patch("R", f"{name}(x)", f"{name}({args})"))["observations"], [])
        for name, args in (("quantile", "x, 0.5, TRUE"), ("quantile", "x, , TRUE"), ("mean", "x, , TRUE"), ("var", "x, y, TRUE"), ("sd", "x, TRUE"),
                           ("mean", "x, trim=0, TRUE"), ("median", "x=x, TRUE"), ("sum", "x, na.rm=TRUE")):
            with self.subTest(args=args, name=name):
                row, = audit(patch("R", f"{name}(x)", f"{name}({args})"))["observations"]
                self.assertEqual((row["rule"], row["status"]), ("BSA-05", "review"))


class Scoring(unittest.TestCase):
    def test_observation_order_cannot_change_score(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            row = {"id": "one", "synthetic": True, "patch": "change.diff", "labels": {"BSA-05": "review"}}
            changes = [("sum(x)", "sum(x, na.rm=TRUE)"), ("mean(y)", "mean(y, na.rm=cfg)")]
            for edits in (changes, changes[::-1]):
                (root / row["patch"]).write_bytes(patch("R", *("\n".join(side) for side in zip(*edits))))
                counts = score([row], root, scan=True)["per_rule"]["BSA-05"]
                self.assertEqual((counts["tp"], counts["fn"]), (1, 0))

    def test_sparse_unknown_and_quiet_are_distinct(self):
        row = dict(synthetic=True, labels={"BSA-05": "quiet", "BSA-06": "context"}, predicted={"BSA-05": "quiet"})
        result = score([row], Path("."))
        self.assertEqual(result["attention_rate"], 0)
        rules = result["per_rule"]
        self.assertEqual((rules["BSA-05"]["tn"], rules["BSA-06"]["indeterminate"], rules["BSA-07"]["assessed"]),
                         (1, 1, 0))
        changed = dict(row, predicted={"BSA-06": "review"})
        self.assertEqual(score([changed], Path("."))["per_rule"]["BSA-06"]["fp"], 0)
        self.assertEqual(score([dict(row, attention_required=True)], Path("."))["attention_rate"], 1)

    def test_reject_malformed_or_duplicate_cases_and_external_paths(self):
        row = dict(id="one", synthetic=True, labels={"BSA-05": "review"}, predicted={})
        for rows in ([row, row], [dict(row, labels={"BSA-99": "quiet"})],
                     [dict(row, predicted={"BSA-05": "unknown"})], [dict(row, synthetic=False)]):
            with self.assertRaises(ValueError):
                score(rows, Path("."))
        with self.assertRaises(ValueError):
            score([dict(row, patch="../external.diff")], Path("."), scan=True)
        with tempfile.TemporaryDirectory() as folder:
            labels = Path(folder) / "labels"
            labels.write_text('{"id":"one","labels":{},"labels":{}}')
            with self.assertRaises(ValueError):
                load_rows(labels)
