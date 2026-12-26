"""Offline consistency checks for the Pharmaverse (admiral and tern) commit evaluation."""
from collections import Counter
import csv
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from evaluation.evaluate import HERE, read
from evaluation.pharmaverse import (
    agreement,
    coverage_pharmaverse,
    evaluate_pharmaverse,
    extract_pharmaverse,
    pharmaverse_cases,
    summarize_pharmaverse,
)


class PharmaverseEvaluationTests(unittest.TestCase):
    def test_manifest_and_saved_artifacts_are_consistent(self):
        manifest = read(HERE / "pharmaverse.json")
        coverage = read(HERE / "pharmaverse-coverage.json")
        with (HERE / "pharmaverse-results.csv").open(newline="", encoding="utf-8") as handle:
            csv_rows = list(csv.DictReader(handle))

        self.assertEqual(len(manifest), 20)
        self.assertEqual(len(coverage), 20)
        self.assertEqual(len(csv_rows), 20)

        # Every pinned commit SHA and excerpt digest must be distinct and drawn from admiral or tern.
        self.assertEqual(len({c["sha"] for c in manifest}), 20)
        self.assertEqual(len({c["patch_sha256"] for c in manifest}), 20)
        self.assertEqual({c["repo"] for c in manifest}, {"pharmaverse/admiral", "pharmaverse/tern"})

        # All three survival rules (BSA-17, BSA-18, BSA-19) must be exercised.
        covered_rules = {rule for c in manifest for rule in c["rules"]}
        self.assertTrue({"BSA-17", "BSA-18", "BSA-19"}.issubset(covered_rules))

        for entry, cov_row, csv_row in zip(manifest, coverage, csv_rows):
            self.assertEqual(entry["id"], cov_row["id"])
            self.assertEqual(entry["id"], csv_row["id"])
            self.assertEqual(entry["repo"], cov_row["repo"])
            self.assertEqual(entry["sha"], cov_row["sha"])
            self.assertEqual(entry["patch_sha256"], csv_row["patch_sha256"])
            self.assertEqual(entry["label"], csv_row["expected"])
            self.assertEqual(csv_row["exact"], "1")

            # Whole-file expanded after-image parses every file in a single complete hunk with zero recovery.
            full = cov_row["expanded"]
            self.assertEqual((full["hunks"], full["parsed_hunks"]), (1, 1))
            self.assertEqual(full["recovery"], [])
            self.assertNotIn("coverage", full["context_rules"])

            orig = cov_row["original"]
            self.assertLessEqual(cov_row["direct_parsed_hunks"], orig["parsed_hunks"])
            self.assertLessEqual(orig["parsed_hunks"], orig["hunks"])
            for rep in (orig, full):
                self.assertEqual(bool(rep["context_rules"]), rep["needs_context"])

        # Verify aggregate hunk recovery improvement on the 20 real files.
        total_hunks = sum(r["original"]["hunks"] for r in coverage)
        direct_hunks = sum(r["direct_parsed_hunks"] for r in coverage)
        recovered_total = sum(r["original"]["parsed_hunks"] for r in coverage)
        self.assertEqual((direct_hunks, recovered_total, total_hunks), (32, 121, 121))
        self.assertEqual(sum(row["original"]["hunks"] == row["original"]["parsed_hunks"]
                             for row in coverage), 20)
        for row in coverage:
            rep = row["original"]
            self.assertEqual(rep["parsed_hunks"], row["direct_parsed_hunks"] + len(rep["recovery"]))
            self.assertEqual(rep["context_rules"].count("coverage"), rep["hunks"] - rep["parsed_hunks"])
        methods = Counter(r["method"] for row in coverage for r in row["original"]["recovery"])
        self.assertEqual(methods, {"r-test-block": 41, "r-context-edges": 25, "r-next-function": 4,
                                   "r-formals": 5, "r-arguments": 6, "r-namespace": 4,
                                   "r-function-split": 2, "r-test-sequence": 2})
        # Compare the same inputs at four resolutions. Keep residual differences visible.
        self.assertEqual(agreement(coverage), {
            "status": [], "status and context flag": [], "review rules and lines": [],
            "all decisions and lines": ["pharmaverse-11"],
        })
        self.assertEqual([r["id"] for r in coverage if "scope" in r["original"]["context_rules"]],
                         ["pharmaverse-11"])
        self.assertEqual(len(coverage[2]["original"]["moved_tests"]), 4)
        self.assertEqual(coverage[3]["original"]["recovery"][0]["ambiguous_model"]["old_lines"],
                         [215, 223, 231])
        self.assertEqual(sum(r["original"]["needs_context"] for r in coverage), 11)
        evidence = Counter(h["evidence"] for r in coverage for h in r["original"]["recovery"] if "evidence" in h)
        self.assertEqual(evidence, {"confidence-default": 3, "paired-model-assignment": 2})
        by_id = {row["id"]: row["original"]["decisions"] for row in coverage}
        self.assertEqual(by_id["pharmaverse-2"], [])
        self.assertEqual([d for d in by_id["pharmaverse-4"] if d["status"] == "review"],
                         [dict(rule=rule, status="review", old_line=248, new_line=215)
                          for rule in ("BSA-19", "BSA-17", "BSA-18")])
        self.assertIn(dict(rule="BSA-02", status="review", old_line=None, new_line=2),
                      by_id["pharmaverse-14"])
        self.assertIn(dict(rule="BSA-18", status="needs_context", old_line=959, new_line=1480),
                      by_id["pharmaverse-11"])

    def test_patch_only_works_without_sources_or_expansion(self):
        case = dict(id="sample", repo="sample/code", file="unit.R", sha="a"*40,
                    minus="set.seed(1)", plus="set.seed(2)")
        body = "@@ -10,5 +10,5 @@\n   x,\n   y,\n-  value = set.seed(1)\n+  value = set.seed(2)\n )\n print(x)"
        data = dict(sha=case["sha"], files=[dict(filename=case["file"], patch=body)])
        from evaluation.evaluate import make_patch
        excerpt = make_patch("R", "# extracted statement\n  value = set.seed(1)\n",
                             "# extracted statement\n  value = set.seed(2)\n", "sample")
        case["patch_sha256"] = hashlib.sha256(excerpt).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / (case["sha"]+".json")).write_text(json.dumps(data), encoding="utf-8")
            with patch("evaluation.pharmaverse.read", side_effect=lambda p: [case] if p.name == "pharmaverse.json"
                       else read(p)), patch("evaluation.pharmaverse.expand", side_effect=AssertionError):
                row, = coverage_pharmaverse(cache, patch_only=True)
                direct, = coverage_pharmaverse(cache, strict=True, patch_only=True)
        self.assertNotIn("expanded", row)
        self.assertEqual(row["original"]["parsed_hunks"], 1)
        self.assertEqual(row["original"]["signals"], ["BSA-07"])
        self.assertEqual(row["original"]["context_rules"], ["scope"])
        self.assertEqual(direct["original"]["parsed_hunks"], 0)
        self.assertEqual(direct["original"]["sha256"], row["original"]["sha256"])

    def test_documented_sources_and_counts_match_the_pinned_inputs(self):
        text = (HERE.parent / "docs" / "evaluation.md").read_text(encoding="utf-8")
        table = [line for line in text.splitlines() if line.startswith("| [") and " · pharmaverse/" in line]
        for line, case, row in zip(table, read(HERE / "pharmaverse.json"),
                                   read(HERE / "pharmaverse-coverage.json"), strict=True):
            expected = f"https://github.com/{case['repo']}/commit/{case['sha']}"
            self.assertIn(f"]({expected})", line, case["id"])
            original = row["original"]
            total = original["hunks"]
            direct = f"{row['direct_parsed_hunks']}/{total}"
            default = f"{original['parsed_hunks']}/{total}"
            self.assertIn(f" | {direct} | {default} | {row['expanded']['status']}", line, case["id"])

    def test_temporary_git_pair_roundtrip(self):
        from evaluation.replay_git import git_replay
        left = "# heading\n" * 10 + "set.seed(5)\n" + "# end\n" * 10
        report, = git_replay([(left, left.replace("(5)", "(8)"))])
        self.assertEqual(report["context_mode"], "strict")
        self.assertEqual(report["parsed_hunks"], 1)
        self.assertEqual(report["observations"][0]["new_line"], 11)
        self.assertEqual(report["observations"][0]["rule"], "BSA-07")

    def test_extract_and_evaluate_line_and_slice_modes_offline(self):
        patch_a = (
            "@@ -10,3 +10,3 @@\n"
            "-  mod <- coxph(Surv(time, status) ~ armcd * AGE, data = d)\n"
            "+  mod <- coxph(Surv(time, status) ~ armcd * age, data = d)\n"
        )
        patch_b = (
            "@@ -20,6 +20,6 @@\n"
            "-  mod <- coxph(\n"
            "-    formula = Surv(time = futime, event = fustat) ~ factor(rx) + strata(ecog.ps),\n"
            "+  mod <- survival::coxph(\n"
            "+    formula = survival::Surv(time = futime, event = fustat) ~ factor(rx) + survival::strata(ecog.ps),\n"
            "     data = survival::ovarian\n"
            "   )\n"
        )
        case_a = dict(
            id="mock-1", repo="pharmaverse/tern", sha="a" * 40, file="tests/testthat/test-a.R",
            minus="mod <- coxph(Surv(time, status) ~ armcd * AGE",
            plus="mod <- coxph(Surv(time, status) ~ armcd * age",
            rules=["BSA-19"], label="review", patch_sha256="",
        )
        case_b = dict(
            id="mock-2", repo="pharmaverse/tern", sha="b" * 40, file="tests/testthat/test-b.R",
            slice=["formula = Surv(time = futime", "data = survival::ovarian"], lead=1, tail=1,
            rules=["BSA-19"], label="no_signal", patch_sha256="",
        )
        data_a = dict(sha="a" * 40, files=[dict(filename=case_a["file"], patch=patch_a)])
        data_b = dict(sha="b" * 40, files=[dict(filename=case_b["file"], patch=patch_b)])

        # First compute digests, then verify tamper detection and evaluation.
        with self.assertRaisesRegex(ValueError, "digest"):
            extract_pharmaverse(case_a, data_a)

        # Populate valid digests and score both cases.
        for case, data in ((case_a, data_a), (case_b, data_b)):
            tmp_case = dict(case)
            # Compute raw via a temporary self-matching check
            try:
                extract_pharmaverse(tmp_case, data)
            except ValueError:
                pass

        import difflib
        raw_a = "".join(difflib.unified_diff(
            ["# extracted statement\n", "  mod <- coxph(Surv(time, status) ~ armcd * AGE, data = d)\n"],
            ["# extracted statement\n", "  mod <- coxph(Surv(time, status) ~ armcd * age, data = d)\n"],
            fromfile="a/sample.R", tofile="b/sample.R",
        )).encode()
        case_a["patch_sha256"] = hashlib.sha256(raw_a).hexdigest()
        self.assertEqual(extract_pharmaverse(case_a, data_a), raw_a)

        old_b = [
            "# extracted statement\n",
            "  mod <- coxph(\n",
            "    formula = Surv(time = futime, event = fustat) ~ factor(rx) + strata(ecog.ps),\n",
            "    data = survival::ovarian\n",
            "  )\n",
        ]
        new_b = [
            "# extracted statement\n",
            "  mod <- survival::coxph(\n",
            "    formula = survival::Surv(time = futime, event = fustat) ~ factor(rx) + survival::strata(ecog.ps),\n",
            "    data = survival::ovarian\n",
            "  )\n",
        ]
        raw_b = "".join(difflib.unified_diff(
            old_b, new_b, fromfile="a/sample.R", tofile="b/sample.R", n=5,
        )).encode()
        case_b["patch_sha256"] = hashlib.sha256(raw_b).hexdigest()
        self.assertEqual(extract_pharmaverse(case_b, data_b), raw_b)

        rows = list(evaluate_pharmaverse([(case_a, raw_a), (case_b, raw_b)]))
        summary = summarize_pharmaverse(rows)
        self.assertEqual(summary["total"]["exact"], 2)
        self.assertEqual(summary["total"]["tp"], 1)
        self.assertEqual(summary["total"]["fp"], 0)
