"""Replay labeled synthetic inputs. The upstream smoke check has its own runner."""
import difflib
import json
import unittest
from pathlib import Path

from biostat_audit import audit
from biostat_audit.audit import RULES

HERE = Path(__file__).parent


def patch(ext, before, after):
    return "".join(difflib.unified_diff(
        (before + "\n").splitlines(True), (after + "\n").splitlines(True),
        fromfile="a/unit." + ext, tofile="b/unit." + ext,
    )).encode()


def load(name):
    return json.loads((HERE / (name + ".json")).read_text(encoding="utf-8"))


class FixtureTests(unittest.TestCase):
    def expect(self, raw, rule, status):
        record = audit(raw)
        self.assertEqual(record["status"], status)
        rows = [(r["rule"], r["status"]) for r in record["observations"]]
        self.assertEqual(rows, [(rule, status)] if rule else [])

    def test_scope(self):
        cases = load("design")
        self.assertEqual(len(cases), 37)
        in_scope = [c for c in cases if c["rule"] in RULES]
        self.assertEqual(len(in_scope), 36)
        for label in ("review", "control"):
            self.assertCountEqual([c["rule"] for c in in_scope if c["label"] == label], RULES[:16])
        for case in in_scope:
            with self.subTest(case=case["id"]):
                control = case["label"] == "control"
                self.expect(case["diff"].encode(), "" if control else case["rule"],
                            "no_signal" if control else case["label"])

    def test_challenge(self):
        entries = load("challenge")
        self.assertEqual(len(entries), 20)
        for i, (ext, old, new, rule, status) in enumerate(entries):
            with self.subTest(index=i, rule=rule):
                self.expect(patch(ext, old, new), rule, status)
