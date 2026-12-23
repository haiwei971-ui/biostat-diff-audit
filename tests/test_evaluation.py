"""Offline evaluation checks. No external sources are fetched in CI."""
import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from evaluation.adjudicate import adjudicate
from evaluation.coverage import expand
from evaluation.evaluate import HERE, evaluate, read, summarize, synthetic
from tests.test_fixtures import patch


class EvaluationTests(unittest.TestCase):
    def test_consistent_results(self):
        results = read(HERE / "metrics.json")
        rows = list(evaluate(synthetic()))
        self.assertEqual(results["synthetic"], summarize(rows))
        with (HERE / "results.csv").open(newline="") as f:
            saved = list(csv.DictReader(f))
        self.assertEqual(len(saved), 130)
        self.assertEqual([r["patch_sha256"] for r in saved],
                         [r["patch_sha256"] for r in rows] +
                         [r["patch_sha256"] for r in read(HERE / "public.json")])
        self.assertEqual([r["id"] for r in read(HERE / "file-coverage.json")],
                         [r["id"] for r in read(HERE / "public.json")])

    def test_context_is_checked(self):
        body = "@@ -2 +2 @@\n-old\n+new\n@@ -4 +4 @@\n-a\n+b"
        self.assertEqual(expand(body, "x\nnew\ny\nb\n"), "@@ -1,4 +1,4 @@\n x\n-old\n+new\n y\n-a\n+b")
        with self.assertRaises(ValueError):
            expand(body, "x\nold\ny\nb\n")

    def test_unresolved_disagreements_prevent_scoring(self):
        raw = patch("R", "set.seed(7)", "set.seed(9)")
        digest = hashlib.sha256(raw).hexdigest()

        def vote(who, label):
            return dict(reviewer=who, decisions=[dict(sha256=digest, rule="BSA-07", label=label, seconds=30)])

        first, second, third = vote("a", "review"), vote("b", "no_signal"), vote("c", "review")
        with tempfile.TemporaryDirectory() as t:
            folder = Path(t)
            path = folder / (digest + ".diff")
            path.write_bytes(raw)
            for labels in [(first, first), (first, second), (first, second, first)]:
                with self.assertRaises(ValueError):
                    adjudicate(folder, *labels)
            result = adjudicate(folder, first, second, third)
            self.assertEqual(result["disagreements"], 1)
            self.assertEqual(result["metrics"]["total"]["tp"], 1)
            self.assertEqual(result["seconds_by_round"], [30, 30, 30])
            path.write_bytes(raw + b"\n")
            with self.assertRaisesRegex(ValueError, "digest"):
                adjudicate(folder, first, second, third)
