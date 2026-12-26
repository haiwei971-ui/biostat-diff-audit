"""Tests for admiral TTE sources, coxph fitting options, and SARIF 2.1.0 output."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

from biostat_audit import audit
from biostat_audit.sarif import SARIF_SCHEMA, TOOL_VERSION, sarif
from tests.test_fixtures import patch

ROOT = Path(__file__).resolve().parents[1]


class AdmiralAndCoxphOptionTests(unittest.TestCase):
    def check(self, old, new, expected):
        rec = audit(patch("R", old, new))
        self.assertEqual(rec["parsed_hunks"], 1)
        self.assertEqual([(o["rule"], o["status"]) for o in rec["observations"]], expected)
        return rec

    def test_admiral_tte_source_censor_date_and_filter(self):
        old_ev = 'ev <- event_source(dataset_name = "adsl", filter = DTHFL == "Y", date = DTHDT, censor = 0)'
        self.check(old_ev, old_ev.replace("event_source(", "admiral::event_source("), [])
        self.check(old_ev, old_ev.replace("censor = 0", "censor = 1"), [("BSA-18", "review")])
        self.check(old_ev, old_ev.replace("date = DTHDT", "date = LSTALVDT"), [("BSA-17", "review")])
        self.check(old_ev, old_ev.replace('DTHFL == "Y"', 'DTHFL == "N"'), [("BSA-18", "review")])
        self.check(old_ev, old_ev.replace("censor = 0", "censor = !!cnsr_val"), [("BSA-18", "needs_context")])
        self.check('other::event_source(censor = 0)', 'other::event_source(censor = 1)', [])

    def test_censor_and_tte_source_unchanged_controls(self):
        src = 'cs <- censor_source(dataset_name = "adsl", date = LSTALVDT, censor = 1)'
        self.check(src, src.replace("adsl", "adsl_v2"), [])
        self.check('ts <- tte_source(dataset_name = "ae", censor = 0)',
                   'ts <- tte_source(dataset_name = "ae", censor = 2)', [("BSA-18", "review")])

    def test_coxph_fitting_options(self):
        base = "mod <- coxph(Surv(time, status) ~ arm, data = d, ties = \"efron\")"
        self.check(base, base.replace("coxph(", "survival::coxph("), [])
        self.check(base, base.replace('"efron"', '"breslow"'), [("BSA-19", "review")])
        self.check(base, base.replace('ties = "efron"', 'ties = "exact", weights = wt'), [("BSA-19", "review")])
        self.check(base, base.replace('ties = "efron"', 'subset = SAFFL == "Y"'), [("BSA-19", "review")])
        self.check(base, base.replace('ties = "efron"', 'na.action = na.exclude'), [("BSA-19", "review")])
        self.check(base, "mod <- coxph(Surv(time, status) ~ arm, data = d)", [("BSA-19", "needs_context")])
        self.check("mod <- coxph(Surv(time, status) ~ arm, data = d)",
                   "mod <- survival::coxph(Surv(time, status) ~ arm, data = d)", [])


class SarifOutputTests(unittest.TestCase):
    def test_sarif_redacts_paths_by_default_and_supports_opt_in(self):
        raw = patch("R", "Surv(AVAL, CNSR == 0)", "Surv(AVAL, CNSR == 1)").replace(
            b"unit.R", b"programs/PRIVATE_ADTTE.R"
        )
        rep = audit(raw)
        doc = sarif(rep)
        self.assertEqual(doc["$schema"], SARIF_SCHEMA)
        self.assertEqual(doc["version"], "2.1.0")
        run = doc["runs"][0]
        self.assertEqual(run["tool"]["driver"]["version"], TOOL_VERSION)
        ids = {rule["id"] for rule in run["tool"]["driver"]["rules"]}
        self.assertEqual(ids, set(rep["rules"]) | {"scope", "coverage"})
        self.assertEqual(len(rep["rules"]), 19)
        self.assertEqual(len(run["results"]), 1)
        res = run["results"][0]
        self.assertEqual(res["ruleId"], "BSA-18")
        self.assertEqual(res["level"], "warning")
        self.assertEqual(res["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], "file-1")
        self.assertEqual(res["locations"][0]["physicalLocation"]["region"]["startLine"], 1)
        self.assertIn("primaryLocationLineHash", res["partialFingerprints"])
        self.assertNotIn("PRIVATE_ADTTE", json.dumps(doc))
        self.assertNotIn("CNSR", json.dumps(doc))
        self.assertEqual(run["properties"]["patch_sha256"], rep["patch_sha256"])
        self.assertIsNone(run["properties"]["reviewer_decision"])

        with_paths = sarif(rep, file_uris={1: "programs/PRIVATE_ADTTE.R"})
        self.assertEqual(
            with_paths["runs"][0]["results"][0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"],
            "programs/PRIVATE_ADTTE.R",
        )

    def test_uri_encoding_and_ambiguous_paths(self):
        raw = patch("R", "set.seed(1)", "set.seed(2)")
        report = audit(raw)
        doc = sarif(report, file_uris={1: "src/a b#1%?.R"})
        location = doc["runs"][0]["results"][0]["locations"][0]["physicalLocation"]
        self.assertEqual(location["artifactLocation"]["uri"], "src/a%20b%231%25%3F.R")
        for bad in ("a/../b.R", "/file.R", "file:///test.R", "a\\file.R", "C:/file.R", "./file.R"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sarif(report, file_uris={1: bad})
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "biostat_audit", "--sarif-paths", "--format", "sarif"],
            input=raw.replace(b"unit.R", b"../secret.R"), capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["status"], "error")
        self.assertNotIn(b"secret", proc.stdout + proc.stderr)

    def test_fingerprint_tracks_path_instead_of_patch_order(self):
        raw = patch("R", "set.seed(1)", "set.seed(2)")
        other = raw.replace(b"unit.R", b"second.R")

        def fingerprints(data):
            return [x["partialFingerprints"] for x in sarif(audit(data))["runs"][0]["results"]]

        self.assertNotEqual(fingerprints(raw), fingerprints(other))
        self.assertEqual(fingerprints(other + raw), fingerprints(other) + fingerprints(raw))

    def test_cli_sarif_mode(self):
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "biostat_audit", str(ROOT / "examples/survival.diff"), "--format", "sarif"],
            capture_output=True, text=True, check=True,
        )
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["version"], "2.1.0")
        rules = {r["ruleId"] for r in doc["runs"][0]["results"]}
        self.assertEqual(rules, {"BSA-17", "BSA-18", "BSA-19"})
        self.assertTrue(all(
            r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "file-1"
            for r in doc["runs"][0]["results"]
        ))

        proc_paths = subprocess.run(
            [sys.executable, "-B", "-m", "biostat_audit", str(ROOT / "examples/survival.diff"),
             "--format", "sarif", "--sarif-paths"],
            capture_output=True, text=True, check=True,
        )
        doc_paths = json.loads(proc_paths.stdout)
        self.assertTrue(all(
            r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] != "file-1"
            for r in doc_paths["runs"][0]["results"]
        ))
