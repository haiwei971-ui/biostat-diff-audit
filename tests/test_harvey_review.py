"""Only synthetic code and purchasing data. No human votes or patient information."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from biostat_audit.patch import parse
from harvey_review import worklist
from harvey_review.__main__ import execute, options
from harvey_review.purchasing import reconcile
from harvey_review.test_delta import compare
from harvey_review.build import build

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "harvey_review/purchases.csv"
HEADER, ROW, *_ = SAMPLE.read_text().splitlines()


def csv_rows(*rows):
    return ("\n".join([HEADER, *rows]) + "\n").encode()


class Purchasing(unittest.TestCase):
    def test_currency_and_quantity_boundaries(self):
        r = reconcile(SAMPLE.read_bytes())
        self.assertEqual((r["rows"], r["comparable_rows"], r["excluded_rows"], r["flagged_rows"]), (8, 3, 5, 7))
        self.assertEqual(r["by_currency"], {
            "EUR": dict(rows=1, billed="70", above="0", below="10"),
            "USD": dict(rows=2, billed="1145", above="100", below="0")})
        self.assertEqual(r["flags"][0]["price_variance"], "100")
        self.assertEqual(r["flags"][-1]["price_variance"], "-10")
        self.assertEqual(r["flags"][2]["rules"], ["PO-03"])
        self.assertEqual(r["flags"][3]["rules"], ["PO-04"])
        self.assertEqual([i["row"] for i in r["flags"] if "PO-01" in i["rules"]], [6, 7])

    def test_partial_and_excess(self):
        for qty, expected in [("10,20,11", ["PO-06"]), ("10,9,11", ["PO-05", "PO-06"]),
                              ("10,9,9", ["PO-09"]), ("10,0,1", ["PO-05"])]:
            data = reconcile(csv_rows(ROW.replace("100,100,100", qty)))
            self.assertEqual(data["flags"][0]["rules"], expected)
            self.assertEqual(data["by_currency"], {})

    def test_decimal_and_duplicate_exclusion(self):
        row = ROW.replace("10,11,USD", "0.100001,0.100002,USD")
        self.assertEqual(reconcile(csv_rows(row))["by_currency"]["USD"]["above"], "0.000100")
        for changed, reason in [(row.replace("I01", "I02"), "PO-02"),
                                (row.replace("P01", "P02").replace("S1", "s1"), "PO-01")]:
            result = reconcile(csv_rows(row, changed))
            self.assertEqual(result["by_currency"], {})
            self.assertEqual([f["rules"] for f in result["flags"]], [[reason], [reason]])

    def test_reject_bad_fields(self):
        for raw in [b"", HEADER.encode(), csv_rows(""), csv_rows(ROW + ",misc"), csv_rows(ROW.replace("USD","$")),
                    csv_rows(ROW.replace("S1", '"s\n1"')), csv_rows(ROW.replace("I01","")),
                    *[csv_rows(ROW.replace("10,11,USD", f"10,{v},USD"))
                      for v in ("NaN", "1e8", "-2", ".5", "0.0000001")]]:
            with self.assertRaises(ValueError):
                reconcile(raw)


class Workbench(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run = self.root / "report"
        self.sample = self.root / "purchases.csv"
        self.sample.write_bytes(SAMPLE.read_bytes())
        self.args = ["--purchases", str(self.sample)]

    def start(self):
        result, rc = execute(options(self.args + ["--out", str(self.run)]))
        self.assertEqual(rc, 1)
        self.check = self.args + ["--check", str(self.run), "--review-sha256", result["review_sha256"]]
        return result

    def test_creation_replay_redaction_and_no_overwrite(self):
        self.assertEqual(self.start()["task_count"], 7)
        self.assertEqual(execute(options(self.check))[1], 1)
        self.assertEqual(execute(options(self.args + ["--out", str(self.run)]))[1], 2)
        for f in self.run.iterdir():
            self.assertNotIn("I01", f.read_text(encoding="utf8"))
        self.assertEqual(execute(options(self.check[:-1]+["0"*64]))[1], 2)
        (self.run / "index.html").write_bytes(b"edited")
        self.assertEqual(execute(options(self.check))[1], 2)

    def test_replay_requires_exact_purchase_bytes(self):
        self.start()
        self.sample.write_bytes(self.sample.read_bytes().replace(b"I01", b"I99"))
        self.assertEqual(execute(options(self.check))[1], 2)

    def test_note_binding_and_no_approval(self):
        self.start()
        template = json.loads((self.run / "notes.blank.json").read_bytes())
        answer = self.root / "answers.json"
        def check(v):
            answer.write_text(json.dumps(v))
            return execute(options(self.check + ["--answers", str(answer)]))
        doc = copy.deepcopy(template)
        doc["entries"][0].update(status="follow_up", reason="Investigate", reference="QC-11",
                                 owner="AP-02", due="2027-02-01")
        self.assertEqual(check(doc)[1], 2)
        doc["reviewer"] = "R1"
        result, rc = check(doc)
        self.assertEqual(rc, 1)
        self.assertEqual(result["notes"]["follow_up"], 1)
        self.assertIsNone(result["reviewer_decision"])
        self.assertNotIn("Investigate", str(result))
        for key, val in [("status", "approved"), ("reason", "   "), ("reference", ""), ("id", "T0002")]:
            bad = copy.deepcopy(doc)
            bad["entries"][0][key] = val
            self.assertEqual(check(bad)[1], 2)
        for update in [dict(review_sha256="a"*64), dict(entries=doc["entries"][1:]), dict(extra=True)]:
            self.assertEqual(check(dict(doc, **update))[1], 2)
        with self.assertRaises(ValueError):
            worklist.check_notes(b'{"schema":"a","schema":"b"}', template)

    def test_no_risk_and_no_automatic_signoff(self):
        self.sample.write_bytes(csv_rows(ROW.replace("10,11,USD","10,10,USD")))
        result, rc = execute(options(self.args + ["--out", str(self.run)]))
        self.assertEqual((rc, result["task_count"], result["reviewer_decision"]), (0, 0, None))

    def test_missing_code_engine_stops_without_output(self):
        with patch("harvey_review.__main__.code_pass", side_effect=ImportError):
            result, rc = execute(options(["--demo", "--out", str(self.run)]))
        self.assertEqual((rc, result["stage"]), (2, "code"))
        self.assertFalse(self.run.exists())

    def test_build_rejects_unknown_source(self):
        (self.root/"ai_diff_audit").mkdir()
        (self.root/"ai_diff_audit/__init__.py").write_bytes(b"unexpected")
        with self.assertRaises(ValueError):
            build(self.root, self.root/"tool.pyz")
        self.assertFalse((self.root/"tool.pyz").exists())

    def test_markup_cannot_break_out(self):
        data = worklist.page(dict(tasks=[dict(id="T0001", title="</script><img id=bad>")]), "0"*64)
        self.assertNotIn(b"<img id=bad>", data)
        self.assertIn(b"connect-src 'none'", data)

    def test_visible_python_changes(self):
        from difflib import unified_diff
        a = "def test_total():\n    total = 0\n    assert total == 42\n"
        for new, rule in [
            (a.replace("    assert", "    if total == 0:\n        return\n    assert"), "PY-01"),
            (a.replace("== 42", "== 42 or True"), "PY-02"),
            (a.replace("total == 42", "(\n        total >= 0\n    )"), "PY-03"),
            (a.replace("    assert total == 42\n", "\ndef test_other():\n    assert True\n"), "PY-04"),
            (a.replace("test_total", "check_total"), "PY-05"),
            (a.replace("== 42", "== 43"), None)]:
            raw = "".join(unified_diff(a.splitlines(True), new.splitlines(True), "a/t.py", "b/t.py")).encode()
            self.assertEqual([x[0] for h in parse(raw) for x in compare(h)], [rule] if rule else [])
