"""Waivers/baseline, name inference, widened BSA-05 and deletion symmetry."""
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from biostat_audit import audit
from biostat_audit.policy import load_policy_bytes
from biostat_audit.waivers import baseline_document, fingerprint, load_baseline
from tests.test_fixtures import patch

MISSING_OLD = "eligible = frame"
MISSING_NEW = 'eligible = frame.dropna(subset=["score"])'


def rules(rec):
    return [(o["rule"], o["status"]) for o in rec["observations"]]


class Waivers(unittest.TestCase):
    def waiver(self, **kw):
        base = dict(rule="BSA-06", path=None, fingerprint=None,
                    reason="SAP section 9.2", expires="2027-01-01")
        base.update(kw)
        return base

    def test_path_waiver_suppresses_and_reports(self):
        rec = audit(patch("py", MISSING_OLD, MISSING_NEW),
                    waivers=(self.waiver(path="unit.py"),), _today=date(2026, 12, 28))
        self.assertEqual(rec["observations"], [])
        self.assertEqual(len(rec["suppressed"]), 1)
        self.assertEqual(rec["suppressed"][0]["suppressed_by"], "waiver")
        self.assertFalse(rec["attention_required"])

    def test_expired_waiver_does_not_apply_and_is_reported(self):
        rec = audit(patch("py", MISSING_OLD, MISSING_NEW),
                    waivers=(self.waiver(path="unit.py", expires="2026-01-01"),),
                    _today=date(2026, 12, 28))
        self.assertEqual(rules(rec), [("BSA-06", "review")])
        self.assertEqual(len(rec["expired_waivers"]), 1)

    def test_fingerprint_waiver_and_baseline(self):
        first = audit(patch("py", MISSING_OLD, MISSING_NEW))
        fp = fingerprint(first["observations"][0])
        rec = audit(patch("py", MISSING_OLD, MISSING_NEW),
                    waivers=(self.waiver(fingerprint=fp),), _today=date(2026, 12, 28))
        self.assertEqual(rec["observations"], [])
        rec = audit(patch("py", MISSING_OLD, MISSING_NEW), baseline=(fp,))
        self.assertEqual(rec["observations"], [])
        self.assertEqual(rec["suppressed"][0]["suppressed_by"], "baseline")

    def test_policy_waiver_validation(self):
        good = load_policy_bytes(json.dumps({"waivers": [
            {"rule": "BSA-06", "path": "a/b.py", "reason": "ok",
             "expires": "2027-06-30"}]}).encode())
        self.assertEqual(good["waivers"][0]["rule"], "BSA-06")
        for bad in ({"waivers": [{"rule": "BSA-06", "reason": "x", "expires": "2027-01-01"}]},
                    {"waivers": [{"rule": "BSA-99", "path": "a.py", "reason": "x",
                                  "expires": "2027-01-01"}]},
                    {"waivers": [{"rule": "BSA-06", "path": "a.py", "reason": "",
                                  "expires": "2027-01-01"}]},
                    {"waivers": [{"rule": "BSA-06", "path": "a.py", "reason": "x",
                                  "expires": "soon"}]}):
            with self.assertRaises(ValueError):
                load_policy_bytes(json.dumps(bad).encode())

    def test_baseline_round_trip_via_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "baseline.json"
            run = subprocess.run(
                [sys.executable, "-B", "-m", "biostat_audit", "examples/missing.diff",
                 "--write-baseline", str(base), "--format", "summary"],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            prints = load_baseline(base)
            self.assertEqual(len(prints), 1)
            run = subprocess.run(
                [sys.executable, "-B", "-m", "biostat_audit", "examples/missing.diff",
                 "--baseline", str(base), "--format", "json", "--fail-on", "attention"],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["observations"], [])


class Inference(unittest.TestCase):
    def test_reader_assignment_frame_and_denominator(self):
        old = "adsl = pd.read_csv('adsl.csv')\nn_total = len(adsl)"
        new = "adsl = pd.read_csv('adsl.csv')\nn_total = adsl['USUBJID'].nunique()"
        self.assertEqual(rules(audit(patch("py", old, new))), [("BSA-12", "review")])

    def test_dataset_name_frame_dropna(self):
        rec = audit(patch("py", "x = adsl", 'x = adsl.dropna(subset=["AVAL"])'))
        self.assertEqual(rules(rec), [("BSA-06", "review")])

    def test_population_flag_fill(self):
        old = "x = adsl['SAFFL']"
        new = "x = adsl['SAFFL'].fillna(0)"
        self.assertIn(("BSA-15", "review"), rules(audit(patch("py", old, new))))

    def test_r_filter_and_denominator_names(self):
        rec = audit(patch("R", "analysis_set <- SAFFL == 'Y'",
                          "analysis_set <- SAFFL == 'Y' & FASFL == 'Y'"))
        self.assertEqual(rules(rec), [("BSA-11", "review")])
        rec = audit(patch("R", "n_total <- nrow(adsl)",
                          "n_total <- length(unique(adsl$USUBJID))"))
        self.assertEqual(rules(rec), [("BSA-12", "review")])


class WidenedRules(unittest.TestCase):
    def test_na_rm_family(self):
        for fn in ("sum", "sd", "median", "quantile", "var"):
            rec = audit(patch("R", f"y <- {fn}(x)", f"y <- {fn}(x, na.rm = TRUE)"))
            self.assertEqual(rules(rec), [("BSA-05", "review")], fn)

    def test_na_omit_and_complete_cases(self):
        rec = audit(patch("R", "y <- x", "y <- na.omit(x)"))
        self.assertEqual(rules(rec), [("BSA-05", "review")])
        rec = audit(patch("R", "keep <- TRUE", "keep <- complete.cases(x)"))
        self.assertIn(("BSA-05", "review"), rules(rec))

    def test_deleted_assertion_and_filter(self):
        rec = audit(patch("R", "expect_equal(a, b)\nx <- 1", "x <- 1"))
        self.assertEqual(rules(rec), [("BSA-03", "review")])
        rec = audit(patch("R", "keep <- a & b\nx <- 1", "x <- 1"))
        self.assertEqual(rules(rec), [("BSA-11", "review")])

    def test_tolerance_removal_falls_back_to_default(self):
        rec = audit(patch("R", "expect_equal(a, b, tolerance = 1e-6)",
                          "expect_equal(a, b)"))
        self.assertEqual(rules(rec), [("BSA-03", "review")])
        self.assertIn("default", rec["observations"][0]["summary"])


if __name__ == "__main__":
    unittest.main()
