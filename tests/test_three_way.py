"""Exercise export formats and review evidence with artificial transactions only."""
import copy
import csv
from contextlib import redirect_stderr
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from harvey_review.__main__ import options, execute
from harvey_review.matching import REASONS, ledger, reconcile_tables
from harvey_review.picker import choose
from harvey_review.tables import LAYOUT, TableError, load_tables

ROOT = Path(__file__).resolve().parents[1] / "harvey_review"
SAMPLES = {role: ROOT / (role + ".csv") for role in LAYOUT}


def fixture(sheets, *, formula=False, doctype=False, merge=False, macro=False, external=False):
    """Minimal OOXML reader fixtures. Exercise shared strings, inline text and numbers."""
    target = BytesIO()
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    links, books, shared = [], [], []
    with ZipFile(target, "w", ZIP_DEFLATED) as z:
        for number, (title, records) in enumerate(sheets.items(), 1):
            part = f"worksheets/sheet{number}.xml"
            mode = 'TargetMode="External"' if external else ""
            links.append(f'<Relationship Id="s{number}" Target="{part}" Type="{rel}/worksheet" {mode}/>')
            books.append(f'<sheet name="{title}" sheetId="{number}" r:id="s{number}"/>')
            rows = []
            for i, row in enumerate(records, 1):
                cells = []
                for j, value in enumerate(row):
                    if not value:
                        continue
                    ref = f"{chr(65+j)}{i}"
                    value = escape(value)
                    if formula and ref == "B2":
                        cell = '<f>1+2</f><v>3</v>'
                        kind = "n"
                    elif i == 1:
                        cell, kind = f"<v>{len(shared)}</v>", "s"
                        shared.append(f"<si><t>{value}</t></si>")
                    elif value.isdigit() and not value.startswith("0"):
                        cell, kind = f"<v>{value}</v>", "n"
                    else:
                        cell, kind = f"<is><t>{value}</t></is>", "inlineStr"
                    cells.append(f'<c r="{ref}" t="{kind}">{cell}</c>')
                rows.append(f'<row r="{i}">{"".join(cells)}</row>')
            tail = '<mergeCells/>' if merge else ''
            z.writestr("xl/" + part, f'<worksheet xmlns="{ns}"><sheetData>{"".join(rows)}</sheetData>{tail}</worksheet>')
        if macro:
            z.writestr("xl/vbaProject.bin", b"dummy")
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships>' + "".join(links) + '</Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">{"".join(shared)}</sst>')
        start = '<!DOCTYPE workbook>' if doctype else ''
        z.writestr("xl/workbook.xml", start + f'<workbook xmlns="{ns}" xmlns:r="{rel}">'
                   f'<sheets>{"".join(books)}</sheets></workbook>')
    return target.getvalue()


class ImportChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.book = self.root / "three.xlsx"
        self.files = {k: self.root / p.name for k, p in SAMPLES.items()}
        self.sheets = {}
        for k, p in SAMPLES.items():
            self.files[k].write_bytes(p.read_bytes())
            self.sheets[k] = list(csv.reader(p.read_text().splitlines()))
        self.base = [a for k, p in self.files.items() for a in ["--" + k, str(p)]]
        self.run = self.root / "run"

    def test_formats_match(self):
        csv_data, _ = load_tables(self.files)
        for titles in [("Orders", "Receipts", "Invoices"), ("采购订单", "入库单", "发票")]:
            self.book.write_bytes(fixture(dict(zip(titles, self.sheets.values()))))
            data, sources = load_tables({"workbook": self.book})
            self.assertEqual(csv_data, data)
            self.assertEqual(sources["workbook"]["format"], "xlsx")
            self.assertEqual(reconcile_tables(csv_data), reconcile_tables(data))
        self.book.write_bytes(fixture({"Sheet1": self.sheets["receipts"]}))
        self.assertEqual(load_tables(dict(self.files, receipts=self.book))[0], csv_data)

    def test_decimal_comma_explicit_only(self):
        f = self.files["orders"]
        f.write_text(f.read_text().replace(",", ";").replace(";10;USD", ";10,125;USD"))
        with self.assertRaises(TableError):
            load_tables(self.files)
        result = reconcile_tables(load_tables(self.files, decimal_comma=True)[0])
        self.assertEqual(result["groups"][0]["variance"]["net"], "27.500")
        f.write_text(f.read_text().replace("10,125", "1.010,125"))
        with self.assertRaises(TableError):
            load_tables(self.files, decimal_comma=True)

    def test_header_aliases_and_delimiters(self):
        data = load_tables(self.files)[0]
        rows = self.sheets["orders"]
        rows[0] = "采购单号,订单行号,供应商编码,物料编码,数量,单价,币种,单位".split(",")
        for sep in [";", "\t", ","]:
            txt = "\n".join(sep.join(reversed(r)) for r in rows)
            self.files["orders"].write_bytes(txt.encode("utf-8-sig"))
            self.assertEqual(data, load_tables(self.files)[0])

    def test_bad_headers_and_records_do_not_leak(self):
        path = self.files["invoices"]
        original = path.read_text()
        for bad in ["", "invalid", original.replace("invoice_qty", "unknown"),
                    original.replace("invoice_qty", "invoice_qty,quantity"),
                    original.replace(",70,", ",SECRET,"),
                    original.replace(",70,", ",-70,"), original.replace(",70,", ",0,"),
                    original.replace(",70,", ",1E10,"), original.replace(",70,", ",NaN,"),
                    original.replace("CATH-A", '"line\nbreak"')]:
            path.write_text(bad)
            info, rc = execute(options(self.base + ["--out", str(self.run)]))
            self.assertEqual((rc, info["stage"]), (2, "import"))
            self.assertNotIn("SECRET", str(info))
            self.assertFalse(self.run.exists())

    def test_unsupported_excel_is_rejected(self):
        for keyword in ("formula", "doctype", "macro", "merge", "external"):
            self.book.write_bytes(fixture(self.sheets, **{keyword: True}))
            with self.assertRaises(TableError):
                load_tables({"workbook": self.book})
        for raw in [b"bad", fixture({"Other": self.sheets["orders"]}),
                    fixture(dict(self.sheets, PO=self.sheets["orders"]))]:
            self.book.write_bytes(raw)
            with self.assertRaises(TableError):
                load_tables({"workbook": self.book})

    def test_conflicting_modes(self):
        for args in [[], ["--orders", "test.csv"], self.base+["--demo"],
                     self.base+["--workbook", "file.xlsx"], self.base+["--purchases", "x.csv"],
                     ["--decimal-comma", "--workbook", "x.xlsx"]]:
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                options([*args, "--out", "report"])

    def test_empty_file_vs_no_receipts(self):
        for role in ("receipts", "invoices", "orders"):
            self.files[role].write_text(",".join(self.sheets[role][0]) + "\n")
            if role != "orders":
                result = reconcile_tables(load_tables(self.files)[0])
                self.assertEqual(result["counts"]["M03"], 7)
                self.assertEqual(result["comparable_rows"], 0)
        with self.assertRaises(TableError):
            load_tables(self.files)

    def test_notes_replay_source_integrity_and_redaction(self):
        self.book.write_bytes(fixture(self.sheets))
        args = ["--workbook", str(self.book)]
        created, code = execute(options(args + ["--out", str(self.run)]))
        self.assertEqual((created["task_count"], code), (7, 1))
        for p in self.run.iterdir():
            for secret in (b"CATH-A", b"P100", b"V01", b"I001", b"three.xlsx"):
                self.assertNotIn(secret, p.read_bytes())
        check = args + ["--check", str(self.run), "--review-sha256", created["review_sha256"]]
        notes = json.loads((self.run/"notes.blank.json").read_bytes())
        answers = self.root / "notes.json"
        notes["reviewer"] = "R2"
        item = notes["entries"][0]
        item.update(status="follow_up", reason="Check split", reference="QC02")
        for owner, due, rc in [("", "", 2), ("AP", "", 2), ("", "2027-02-28", 2),
                               ("AP", "2027-02-29", 2), ("AP", "2028-02-29", 1)]:
            item.update(owner=owner, due=due)
            answers.write_text(json.dumps(notes))
            result, code = execute(options(check + ["--answers", str(answers)]))
            self.assertEqual(code, rc)
        self.assertEqual(result["outstanding"], 7)
        for item in notes["entries"]:
            item.update(status="documented", outcome="confirmed", reason="Checked", reference="QC03")
        answers.write_text(json.dumps(notes))
        result, code = execute(options(check + ["--answers", str(answers)]))
        self.assertEqual((result["outstanding"], code, result["reviewer_decision"]), (0, 1, None))
        self.book.write_bytes(self.book.read_bytes() + b" ")
        self.assertEqual(execute(options(check))[1], 2)

    def test_ledger_tampering_and_role_bound_bytes(self):
        result, rc = execute(options(self.base + ["--out", str(self.run)]))
        self.assertEqual(rc, 1)
        check = self.base + ["--check", str(self.run), "--review-sha256", result["review_sha256"]]
        self.assertEqual(execute(options(check))[1], 1)
        for path in [*self.files.values(), self.run / "matches.csv"]:
            raw = path.read_bytes()
            path.write_bytes(raw + b"\n")
            self.assertEqual(execute(options(check))[1], 2)
            path.write_bytes(raw)

    def test_overflow_cannot_produce_a_partial_report(self):
        with patch("harvey_review.worklist.MAX_ITEMS", 6):
            result, rc = execute(options(self.base + ["--out", str(self.run)]))
        self.assertEqual((result["stage"], rc), ("tasks", 2))
        self.assertIn("2,000", result["message"])
        self.assertFalse(self.run.exists())

    def test_file_picker_selection_and_cancel(self):
        m, d = Mock(), Mock()
        m.askyesnocancel.return_value = None
        self.assertIsNone(choose(d, m))
        m.askyesnocancel.side_effect = [False, True, True]
        d.askopenfilename.side_effect = ["a.csv", "b.xlsx", "c.tsv", "x.xlsx"]
        d.askdirectory.return_value = str(self.root)
        self.assertEqual(choose(d, m)[:-2], ["--orders","a.csv","--receipts","b.xlsx","--invoices","c.tsv",
                                              "--decimal-comma"])
        self.assertEqual(choose(d, m)[:-2], ["--workbook", "x.xlsx"])


class ThreeWay(unittest.TestCase):
    def setUp(self):
        self.tables = load_tables(SAMPLES)[0]

    def test_split_orders_and_separate_currencies(self):
        r = reconcile_tables(self.tables)
        self.assertEqual((r["rows"],r["matched_rows"],r["price_reviews"],r["excluded_rows"]), (8,1,1,6))
        self.assertEqual(r["by_currency"]["USD"], dict(rows=1,billed="1040",above="70",below="30",
                         net="40",excluded_lines=4,excluded_billed="1100"))
        self.assertEqual(r["by_currency"]["EUR"]["billed"], "800")
        self.assertEqual([line["delta"] for line in r["groups"][0]["variance"]["lines"]], ["70", "-30"])
        self.assertEqual(r["groups"][0]["rules"], ["M15", "M16"])
        self.assertEqual([g["rules"] for g in r["groups"][2:]],
                         [["M11","M13"],["M09"],["M06"],["M04"],["M10"],["M01"]])
        for role, records in self.tables.items():
            actual = sorted(i for g in r["groups"] for i in g["rows"][role])
            self.assertEqual(actual, [x["row"] for x in records])
        self.assertEqual(len(list(csv.reader(StringIO(ledger(r).decode("utf-8-sig"))))), 9)

    def test_all_exclusions_and_missing_keys(self):
        seen = set(reconcile_tables(self.tables)["counts"])
        for role, field, value, rule in [
            ("receipts","supplier_id","other","M07"), ("invoices","item_id","other","M08"),
            ("invoices","po_line","","M17"), ("invoices","po_line","1","M01"),
            ("receipts","po_id","missing","M03"), ("invoices","invoice_qty",1,"M12"),
            ("invoices","invoice_qty",1,"M14"), ("receipts","receipt_id","r02","M05"),
            ("orders","po_id","p101","M02")]:
            data = copy.deepcopy(self.tables)
            data[role][2 if rule == "M03" else 0][field] = value
            result = reconcile_tables(data)
            seen.update(result["counts"])
            issue = next(g for g in result["groups"] if rule in g["rules"])
            self.assertIsNone(issue["variance"])
            self.assertEqual(issue["status"], "excluded")
        self.assertEqual(seen, set(REASONS))

    def test_duplicate_across_orders_is_excluded_everywhere(self):
        first, _, third = self.tables["invoices"][:3]
        third.update(invoice_id=first["invoice_id"], supplier_id=first["supplier_id"])
        r = reconcile_tables(self.tables)
        self.assertTrue(all("M06" in g["rules"] and not g["comparable"] for g in r["groups"][:2]))

    def test_offsetting_price_lines_remain_visible(self):
        self.tables["invoices"][0]["invoice_qty"] = 50
        self.tables["invoices"][1]["invoice_qty"] = 50
        g = reconcile_tables(self.tables)["groups"][0]
        self.assertEqual((g["variance"]["net"],g["status"],g["rules"]), ("0","price_review",["M15","M16"]))
