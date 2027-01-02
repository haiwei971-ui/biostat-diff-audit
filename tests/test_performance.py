"""Supplier metrics, operational export examples, review pairing and independent controls."""
import copy
import csv
from datetime import date
from decimal import Decimal as D
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from harvey_review.__main__ import execute, options
from harvey_review.analytics import analyze, completion, summary, trends
from harvey_review.dual import compare_reviews
from harvey_review.erp import day
from harvey_review.matching import reconcile_tables
from harvey_review.tables import load_tables, LAYOUT, TableError
from tests.test_three_way import fixture

ROOT = Path(__file__).resolve().parents[1] / "harvey_review"
CUT = date(2026, 12, 31)


def pilot():
    return load_tables({}, pilot=True)[0]


def evaluate(rows):
    return analyze(rows, reconcile_tables(rows), CUT)


class Metrics(unittest.TestCase):
    def test_snapshot(self):
        a = evaluate(pilot())
        self.assertEqual(a["delivery"], dict(scored=10, on_time=7, late=2, overdue=1, not_due=1,
                                             unknown=1, otd_pct="70.00"))
        self.assertEqual([r["otd_pct"] for r in a["suppliers"]], ["60.00", "100.00", "0.00"])
        self.assertEqual(a["trend_invoice_lines"], 10)
        self.assertEqual(len(a["trends"]), 7)

    def test_completion_is_first_full_date(self):
        due = date(2026, 1, 1)
        earlier = date(2025, 12, 25)
        rows = [(CUT, 1), (due, 2), (earlier, 1)]
        self.assertEqual(completion(due, CUT, 3, rows), ("on_time", due))
        self.assertEqual(completion(due, CUT, 4, rows), ("late", CUT))
        self.assertEqual(completion(due, CUT, 5, rows), ("overdue", None))
        self.assertEqual(completion(due, CUT, 5, []), ("overdue", None))
        self.assertEqual(completion(due, earlier, 1, []), ("not_due", None))
        self.assertEqual(completion(due, CUT, 1, [(None, 1)]), ("unknown", None))
        self.assertIsNone(summary(["not_due", "unknown"])["otd_pct"])

    def test_price_corruption_does_not_distort_delivery(self):
        rows = pilot()
        rows["invoices"][0]["item_id"] = "mismatch"
        data = evaluate(rows)
        self.assertEqual(data["delivery"]["scored"], 10)
        self.assertEqual(data["trend_invoice_lines"], 9)
        rows["receipts"][0]["item_id"] = "mismatch"
        self.assertEqual(evaluate(rows)["delivery"]["scored"], 9)

    def test_duplicate_document_and_order(self):
        rows = pilot()
        rows["receipts"].append(dict(rows["receipts"][0], row=201))
        self.assertEqual(evaluate(rows)["delivery"]["unknown"], 2)
        rows["orders"].append(dict(rows["orders"][0], row=301))
        self.assertEqual(evaluate(rows)["unassigned_groups"], 1)

    def test_reference_and_monthly_bases_stay_separate(self):
        eur, usd = evaluate(pilot())["costs"]
        self.assertEqual((eur["currency"], eur["net_reference"], eur["prev_higher"]), ("EUR", "-290", "380.00"))
        self.assertEqual((usd["lower"], usd["higher"], usd["net_reference"], usd["prev_lower"]),
                         ("355", "100", "255", "240.00"))
        self.assertEqual((eur["reference_lines"], usd["reference_lines"]), (3, 6))

    def test_no_inferred_baselines(self):
        rows = pilot()
        for order in rows["orders"]:
            order.pop("reference_unit_price")
        for invoice in rows["invoices"]:
            invoice.pop("invoice_date")
        data = evaluate(rows)
        self.assertEqual(data["trends"], [])
        self.assertEqual(data["undated_comparable_lines"], 10)
        self.assertTrue(all(not c["reference_lines"] for c in data["costs"]))

    def test_missing_month_currency_unit_supplier_item_and_zero(self):
        base = ("S","I","EA","USD")
        jan, feb, apr = date(2026,1,1), date(2026,2,1), date(2026,4,1)
        rows = [(*base, jan, D(2), D(0)), (*base, feb, D(3), D(6)), (*base, apr, D(2), D(2))]
        for key in [("Q","I","EA","USD"), ("S","X","EA","USD"), ("S","I","PC","USD"), ("S","I","EA","EUR")]:
            rows.append((*key, date(2026,3,1), D(1), D(3)))
        self.assertTrue(all(x["change_pct"] is None for x in trends(rows)))

    def test_weighted_year_transition(self):
        key = ("S","I","EA","USD")
        dec = date(2025,12,31)
        data = trends([(*key, dec, D(1), D(10)), (*key, dec, D(3), D(60)),
                       (*key, date(2026,1,1), D(10), D(140))])
        self.assertEqual(data[0]["avg_price"], "17.500000")
        self.assertEqual((data[1]["change_pct"],data[1]["prior_month_effect"]), ("-20.00","35.00"))

    def test_cutoff_protection(self):
        for cutoff in (None, date(2026,11,30)):
            with self.assertRaises(TableError):
                rows = pilot()
                analyze(rows, reconcile_tables(rows), cutoff)

    def test_date_input(self):
        self.assertEqual(day("61", True), date(1900,3,1))
        self.assertEqual(day("0", True, True), date(1904,1,1))
        self.assertEqual(day("29.02.2024"), day("20240229"))
        for raw in ("60","60.5","999999999","NaN"):
            with self.assertRaises(ValueError):
                day(raw, True)
        for raw in ("11/12/2026","2025-02-29","01/01/01","2026-01-01T19:30:00"):
            with self.assertRaises(ValueError):
                day(raw)


class Exports(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def paths(self, profile):
        return {k: ROOT / "examples" / profile / (k+".csv") for k in LAYOUT}

    def override(self, profile, role, old, new):
        paths = self.paths(profile)
        raw = paths[role].read_text()
        self.assertIn(old, raw)
        paths[role] = self.root / (role + ".csv")
        paths[role].write_text(raw.replace(old, new))
        return load_tables(paths, profile=profile)[0]

    def test_paired_erp_profiles_xlsx_and_csv(self):
        for profile, basis in (("sap", "posting"), ("oracle", "transaction")):
            paths = self.paths(profile)
            csv_data = load_tables(paths, profile=profile)[0]
            book = self.root/"erp.xlsx"
            book.write_bytes(fixture({k: list(csv.reader(p.read_text().splitlines())) for k,p in paths.items()}))
            xlsx = load_tables({"workbook":book}, profile=profile)[0]
            self.assertEqual(csv_data,xlsx)
            r = evaluate(xlsx)
            self.assertEqual(r["delivery"]["otd_pct"],"50.00")
            self.assertEqual(r["receipt_date_basis"], basis)
            self.assertEqual(D(r["costs"][0]["net_reference"]),40)
            self.assertEqual(D(r["costs"][0]["prev_lower"]),15)

    def test_sap_pricing_and_blocked_movements(self):
        for role, old, new in [("orders","PEINH","other"),("orders","1250,100","1250,0"),
                               ("orders","100,EA","100,BOX"),("receipts",",101,",",102,"),
                               ("invoices","2025,1,20","unknown,1,20")]:
            with self.assertRaises(TableError):
                self.override("sap",role,old,new)
        with self.assertRaises(TableError):
            self.override("oracle","receipts","RECEIVE","RETURN TO VENDOR")

    def test_original_line_amount_survives_repeating_unit_price(self):
        data = self.override("sap", "invoices", "30,360,", "30,361,")
        result = reconcile_tables(data)["by_currency"]["EUR"]
        self.assertEqual(D(result["billed"]),611)
        self.assertEqual(D(result["above"]),1)

    def test_sap_document_year_matters(self):
        rows = self.override("sap","receipts","55003,2025","55002,2026")
        self.assertNotIn("M05",reconcile_tables(rows)["counts"])

    def test_different_entities_fail(self):
        with self.assertRaises(TableError):
            self.override("sap","orders","EBELN,EBELP","BUKRS,EBELP")
        paths = self.paths("sap")
        raw = paths["orders"].read_text().splitlines()
        paths["orders"] = self.root/"orders.csv"
        paths["orders"].write_text("\n".join(f"{code},{line}" for code,line in zip(["BUKRS","EU","US"],raw)))
        with self.assertRaisesRegex(TableError, "Multiple purchasing"):
            load_tables(paths,profile="sap")

    def test_profile_selection_and_as_of_replay(self):
        args = ["--erp","oracle","--as-of","2025-12-31"]
        for key, path in self.paths("oracle").items():
            args.extend(["--"+key,str(path)])
        dest = self.root / "data"
        created, rc = execute(options(args+["--out",str(dest)]))
        self.assertEqual(rc,1)
        check = args+["--check",str(dest),"--review-sha256",created["review_sha256"]]
        self.assertEqual(execute(options(check))[1],1)
        check[3]="2026-01-01"
        self.assertEqual(execute(options(check))[1],2)
        for f in dest.iterdir():
            for value in [b"SUP-R",b"SUTURE-4", b"4500000010",b"55002"]:
                self.assertNotIn(value,f.read_bytes())


class Pairing(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.out = self.root/"run"
        self.result, rc = execute(options(["--pilot","--out",str(self.out)]))
        self.assertEqual(rc,1)
        self.assertEqual(self.result["task_count"],7)
        self.args = ["--pilot","--check",str(self.out),"--review-sha256",self.result["review_sha256"]]
        self.blank = json.loads((self.out/"notes.blank.json").read_bytes())
        self.left = copy.deepcopy(self.blank)
        self.left["reviewer"] = "R-A"
        for entry in self.left["entries"]:
            entry.update(status="documented", outcome="confirmed", reason="Private detail", reference="R-999")
        self.right = dict(copy.deepcopy(self.left), reviewer="R-B")

    def compare(self):
        return compare_reviews(json.dumps(self.left).encode(), json.dumps(self.right).encode(), self.blank)

    def test_distinct_codes_and_full_binding(self):
        for code in ("", "R-A", "r-a", " Ｒ-Ａ ", "R - A"):
            self.right["reviewer"] = code
            with self.assertRaises(ValueError):
                self.compare()
        self.right.update(reviewer="R-B",review_sha256="0"*64)
        with self.assertRaises(ValueError):
            self.compare()

    def test_agreement_cannot_approve(self):
        result = self.compare()
        self.assertEqual((result["counts"]["confirmed"],result["outstanding"]), (7,0))
        self.assertIsNone(result["reviewer_decision"])
        for state, outcome in [("open","confirmed"), ("documented",""), ("documented","approved")]:
            self.right["entries"][0].update(status=state, outcome=outcome)
            with self.assertRaises(ValueError):
                self.compare()

    def test_conflict_pending_followup_and_no_notes_in_report(self):
        rows = self.right["entries"]
        rows[0]["outcome"]="cleared"
        rows[1].update(status="follow_up",outcome="",owner="AP",due="2027-03-03")
        rows[2].update(status="open",outcome="")
        rows[3]["outcome"]=self.left["entries"][3]["outcome"]="cleared"
        a,b,dest = (self.root/n for n in ("a.json","b.json","paired"))
        a.write_text(json.dumps(self.left))
        b.write_text(json.dumps(self.right))
        args = self.args+["--answers",str(a),"--second-answers",str(b),"--handoff",str(dest)]
        result, rc = execute(options(args))
        self.assertEqual((rc,result["outstanding"]), (1,3))
        self.assertEqual(result["dual"]["counts"],dict(conflict=1,follow_up=1,pending=1,cleared=1,confirmed=3))
        for f in dest.iterdir():
            for token in ("Private detail","R-999","R-B"):
                self.assertNotIn(token,f.read_text())
        self.assertEqual(execute(options(args))[1],2)
        self.assertEqual(execute(options(self.args))[1],1)

    def test_derived_file_changes_stop_replay(self):
        for name in ("delivery.csv","management.html","suppliers.csv","trends.csv","costs.csv"):
            f=self.out/name
            original=f.read_bytes()
            f.write_bytes(original+b" ")
            self.assertEqual(execute(options(self.args))[1],2)
            f.write_bytes(original)
