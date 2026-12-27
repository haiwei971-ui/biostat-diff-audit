"""Verify comparison semantics with invented reports and no real case labels."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from evaluation.regression500 import aggregate, transitions, verify_first


def row(number, short, strict):
    return {"id": number, "original": {"observations": short}, "expanded": {"observations": strict}}


class RegressionComparisons(unittest.TestCase):
    def test_paired_denominator_counts_empty_pairs_and_regressions_separately(self):
        before = [row(1, [], []), row(2, ["a"], []), row(3, ["b"], ["b"]), row(4, [], [])]
        after = [row(1, [], []), row(2, [], []), row(3, [], ["b"]), row(4, ["a"], [])]
        self.assertEqual(transitions(before, after, "original"),
                         dict(kept=1, gained=1, lost=2, first_active=2, matched_on_first_active=1))
        for changed in (after[::-1], after[:-1], [row(1, [], ["x"])] + after[1:]):
            with self.assertRaises(ValueError):
                transitions(before, changed, "original")

    def test_reject_empty_replay_or_substituted_predictions(self):
        with self.assertRaisesRegex(ValueError, "whole-file reference"):
            aggregate([])
        with TemporaryDirectory() as root:
            path = Path(root) / "stub.json"
            path.write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError, "Wrong first predictions"):
                verify_first(path)
