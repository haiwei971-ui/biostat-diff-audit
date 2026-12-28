"""Synthetic votes only. Preflight never consults an engine prediction."""
from pathlib import Path
import hashlib
import json
import os
from unittest.mock import patch
import subprocess
import sys
import tempfile
import unittest

from evaluation.review_status import PACKETS, check_packets, explain, inspect, load
from tests.test_blind_replay_1000 import vote


class ReviewStatus(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.key = {s: {s:"p"} for s in "ABC"}

    def send(self, role, **fields):
        file = self.folder / f"Harvey-1000-{role}-final.json"
        file.write_text(json.dumps({**vote(role), **fields}), encoding="utf-8")

    def status(self):
        return inspect(self.folder, self.key)

    def test_workflow_uses_final_returns_only(self):
        (self.folder/"Harvey-1000-A-draft.json").write_text("draft")
        (self.folder/"first.json").write_text("must never read predictions")
        self.assertEqual(self.status()["missing"], ["A","B"])
        self.send("A", reviewer="confidential")
        self.assertEqual(self.status()["missing"], ["B"])
        self.send("B",decisions=vote("B","BSA-02")["decisions"])
        self.assertEqual(self.status(),dict(state="awaiting_adjudication",disputed=1))
        self.send("C")
        self.assertEqual(self.status(),dict(state="ready_to_lock",cases=1,disputed=1,
                                            external_independence_check_required=True))
        self.assertEqual(len(list(self.folder.iterdir())),5)

    def test_verify_originals_without_opening_the_archive_or_predictions(self):
        expected = {}
        for index, name in enumerate(PACKETS):
            data = b"opaque synthetic bytes" + bytes([index])
            (self.folder / name).write_bytes(data)
            expected[name] = hashlib.sha256(data).hexdigest()
        with patch("evaluation.review_status.PACKETS", expected):
            result = check_packets(self.folder)
            self.assertEqual(result["state"], "packets_verified")
            self.assertIn("单独保管 ZIP", explain(result))
            a, b, coordinator = expected
            (self.folder / a).write_bytes((self.folder / b).read_bytes())
            (self.folder / coordinator).unlink()
            result = check_packets(self.folder)
            self.assertEqual(result, {"state": "invalid_material", "check": [a, coordinator]})
            self.assertNotIn(str(self.folder), explain(result))

    def test_ambiguous_downloads_block_stale_returns(self):
        self.send("A")
        self.send("B")
        for suffix in (" (1).json", "-copy.JSON", ".json.json"):
            copy = self.folder / ("Harvey-1000-A-final" + suffix)
            copy.write_text("second export")
            with self.assertRaises(ValueError):
                self.status()
            self.assertEqual(copy.read_text(), "second export")
            copy.unlink()

    def test_no_extraneous_fields_in_final_export(self):
        self.send("A", draft="sample")
        with self.assertRaises(ValueError):
            self.status()
        entry = vote("A")["decisions"][0]
        self.send("A", decisions=[dict(entry, unrelated=True)])
        with self.assertRaises(ValueError):
            self.status()

    def test_limits_and_local_guidance(self):
        self.send("A", reviewer="confidential")
        explanation = explain(self.status())
        self.assertIn("B", explanation)
        self.assertNotIn("confidential", explanation)
        with patch("evaluation.review_status.MAX_BYTES", 5), self.assertRaises(ValueError):
            self.status()
        self.send("B", decisions=vote("B","BSA-02")["decisions"])
        self.assertIn("1 处分歧", explain(self.status()))
        self.send("C")
        self.assertIn("未锁定", explain(self.status()))

    @unittest.skipUnless(os.name == "posix", "POSIX file types")
    def test_untrusted_return_must_be_a_regular_file(self):
        file = self.folder / "Harvey-1000-A-final.json"
        file.symlink_to(self.folder / "missing")
        with self.assertRaises(OSError):
            self.status()
        file.unlink()
        os.mkfifo(file)
        with self.assertRaises(OSError):
            self.status()

    def test_early_and_unnecessary_adjudication(self):
        self.send("C")
        with self.assertRaises(ValueError):
            self.status()
        self.send("A")
        self.send("B")
        with self.assertRaises(ValueError):
            self.status()

    def test_incomplete_reused_or_crossed_ballots(self):
        self.send("A", complete=False)
        with self.assertRaises(ValueError):
            self.status()
        self.send("A")
        for change in (dict(reviewer=" a "),dict(decisions=vote("A")["decisions"]),
                       dict(decisions=[]),dict(complete=False)):
            self.send("B",**change)
            with self.assertRaises(ValueError):
                self.status()

    def test_full_size_synthetic_round_and_exact_adjudication(self):
        # Only made-up keys and ballots. No study inputs or scanner predictions.
        self.key = {r:{f"{r}-{n}":str(n) for n in range(1000)} for r in "ABC"}
        def sample(r, n):
            rule = "BSA-01" if r == "B" and n % 10 == 0 else "BSA-03"
            return dict(token=f"{r}-{n}", label="review", rule=rule, seconds=2, reason="synthetic")
        for role in "AB":
            self.send(role, decisions=[sample(role, n) for n in range(1000)])
        self.assertEqual(self.status(), dict(state="awaiting_adjudication", disputed=100))
        third = [sample("C", n) for n in range(0,1000,10)]
        self.send("C", decisions=third[:-1])
        with self.assertRaises(ValueError):
            self.status()
        self.send("C", decisions=third)
        self.assertEqual(self.status(), dict(state="ready_to_lock", cases=1000, disputed=100,
                                             external_independence_check_required=True))

    def test_duplicate_fields_and_nonstandard_json(self):
        path = self.folder/"key.json"
        for text in ('{"x":{"label":1,"label":2}}','{"x":NaN}','{"x":Infinity}'):
            path.write_text(text)
            with self.assertRaises(ValueError):
                load(path)
        result = subprocess.run([sys.executable,"-B","-m","evaluation.review_status",str(self.folder)],
                                capture_output=True,check=False)
        self.assertEqual(result.returncode,2)
        self.assertEqual(json.loads(result.stdout),{"state":"invalid_material"})
        self.assertFalse(result.stderr)
