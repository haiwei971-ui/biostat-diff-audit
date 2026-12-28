"""Invented data only. No private predictions, sources or reviewer keys in CI."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from evaluation.pharma8 import coordinate as c, guard, pack


class RoundEight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.manifest, self.assignments = c.MANIFEST, c.ASSIGNMENTS
        self.key = {"manifest": "simulation"}
        for role in "ABC":
            self.key[role] = {role + i: i for i in c.CASES}
        self.answers = dict.fromkeys(c.RULES, "quiet")
        self.pin = c.write(self.folder/"key.json", self.key)
        process = patch.multiple(c, ASSIGNMENTS=self.pin, MANIFEST="simulation")
        process.start()
        self.addCleanup(process.stop)

    def document(self, role, ids=c.CASES):
        return dict(schema="P8-v1", manifest="simulation", role=role, complete=True, reviewer="demo-"+role,
                    decisions=[dict(token=role+i, labels=self.answers.copy(), seconds=1, reason="UI test")
                               for i in ids])

    def submit(self, doc):
        return c.write(self.folder / f"Harvey-P8-{doc['role']}-final.json", doc)

    def run_command(self, command, confirm=False, pin=None, source=None):
        return c.execute(Namespace(command=command, folder=self.folder, confirm_independence=confirm,
                                   lock_sha256=pin, predictions=source))

    def test_recorded_digest_consistency(self):
        # The R job verifies the full scanner at its original revision.
        # The current branch must still ship the same baseline and sample metadata.
        freeze = (guard.HERE/"freeze.json").read_bytes()
        self.assertEqual(guard.digest(freeze), guard.FREEZE)
        selection = json.loads((guard.HERE/"selection.json").read_bytes())
        self.assertEqual(selection["freeze_sha256"], guard.FREEZE)
        results = json.loads((guard.HERE/"results.json").read_bytes())
        self.assertEqual(self.manifest, selection["manifest_sha256"])
        self.assertEqual(self.assignments, selection["assignment_sha256"])
        self.assertEqual(results["cases"], 50)
        self.assertEqual(results["manifest_sha256"], selection["manifest_sha256"])
        self.assertEqual(results["predictions_sha256"], c.PREDICTIONS)
        self.assertEqual(set(pack.RULES), set(c.RULES))
        self.assertIsNone(results["human_metrics"])

    def test_unreturned_ballots_and_incomplete_inputs_stop(self):
        self.assertEqual(self.run_command("status")["missing"], ["A", "B"])
        self.submit(self.document("A"))
        self.assertEqual(self.run_command("status")["missing"], ["B"])
        with self.assertRaises(ValueError):
            self.run_command("score")
        for invalid in ("draft", "role", "empty", "duplicate", "missing", "timer", "invalid", "partial"):
            doc = self.document("B")
            first = doc["decisions"][0]
            if invalid == "draft":
                doc["complete"] = False
            if invalid == "role":
                doc["role"] = "A"
            if invalid == "empty":
                first["reason"] = "  "
            if invalid == "duplicate":
                doc["decisions"][1] = first
            if invalid == "missing":
                first["labels"].pop("BSA-01")
            if invalid == "timer":
                first["seconds"] = True
            if invalid == "invalid":
                first["labels"]["BSA-17"] = "pass"
            if invalid == "partial":
                doc["decisions"].pop()
            with self.subTest(invalid), self.assertRaises(ValueError):
                c.ballot(doc, "B", self.key["B"], set(c.CASES))

    def test_conflicts_and_write_once(self):
        doc = self.document("B")
        self.submit(self.document("A"))
        doc["reviewer"] = "DEMO-a"
        self.submit(doc)
        with self.assertRaises(ValueError):
            self.run_command("status")
        with self.assertRaises(FileExistsError):
            self.submit(doc)
        c.write(self.folder / "Harvey-P8-B-final (1).json", self.document("B"))
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            self.run_command("status")

    def test_lock_then_score_and_detect_drift(self):
        a, b = self.document("A"), self.document("B")
        for doc in (a, b):
            doc["decisions"][0]["labels"]["BSA-05"] = "review"
            doc["decisions"][1]["labels"]["BSA-07"] = "context"
        b["decisions"][2]["labels"]["BSA-13"] = "review"
        self.submit(a)
        self.submit(b)
        self.assertEqual(self.run_command("disputes")["disputed"], 1)
        request, _ = c.read(self.folder/"P8-disputes.json")
        self.assertEqual(request, dict(manifest="simulation", tokens=["C"+c.CASES[2]]))
        with self.assertRaises(ValueError):
            self.run_command("lock", True)
        third = self.document("C", [c.CASES[2]])
        third["decisions"][0]["labels"].update({"BSA-13": "review", "BSA-18": "context"})
        self.submit(third)
        with self.assertRaises(ValueError):
            self.run_command("lock")
        lock = self.run_command("lock", True)["lock_sha256"]
        actual, _ = c.read(self.folder/"P8-locked.json", lock)
        self.assertEqual(actual["labels"][c.CASES[2]]["BSA-18"], "quiet")
        self.assertEqual(actual["initial"]["rule_agreement"], 749)
        rows = []
        for j, case in enumerate(c.CASES):
            report = dict(attention=j in (0, 3), observations=(
                [dict(rule="BSA-05", status="review")] if j in (0, 3) else []), status="no_signal")
            rows.append(dict(id=case, short=report, whole=deepcopy(report)))
        file = self.folder / "simulated.json"
        prediction_pin = c.write(file, rows)
        with self.assertRaises(ValueError):
            self.run_command("score", pin=lock, source=file)
        with patch.object(c, "PREDICTIONS", prediction_pin):
            with self.assertRaises(ValueError):
                self.run_command("score", pin="0"*64, source=file)
            result = self.run_command("score", pin=lock, source=file)
            r = result["short"]
            self.assertEqual([r[k] for k in ("tp", "fn", "fp", "tn", "excluded")], [1, 1, 1, 46, 1])
            self.assertEqual((r["precision"], r["recall"], r["f1"]), (0.5, 0.5, 0.5))
            with (self.folder/"Harvey-P8-B-final.json").open("ab") as stream:
                stream.write(b" ")
            with self.assertRaisesRegex(ValueError, "changed"):
                self.run_command("score", pin=lock, source=file)

    def test_indeterminate_never_scores_as_negative(self):
        counts = c.rates(dict.fromkeys(c.CASES, "context"), dict.fromkeys(c.CASES, True))
        self.assertEqual((counts["assessed"], counts["excluded"], counts["fp"]), (0, 50, 0))
        for k in ("precision", "recall", "f1", "miss_rate", "false_positive_rate"):
            self.assertIsNone(counts[k])

    def test_escaped_reviewer_input(self):
        text = pack.render("A", "simulation", [["synthetic", "</script><img src='x'>"]])
        self.assertNotIn("<img", text)
        self.assertNotIn("__HASH__", text)
        self.assertIn("connect-src 'none'", text)
        self.assertNotIn("predictions.json", text)
        self.assertIn("disabled>导出终稿", text)
