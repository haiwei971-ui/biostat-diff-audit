import base64
import csv
import copy
from datetime import date
from pathlib import Path
import unittest
from harvey_console.importer import demo, ingest, pin, alerts
from harvey_console.core.tables import TableError, LAYOUT
from harvey_console.core.analytics import completion
from .fixtures import fixture

EXAMPLES=Path(__file__).resolve().parents[2]/"examples"


def doc(data,fmt="csv"):
    return {"format":fmt,"data":base64.b64encode(data).decode()}


def sample(profile):
    return dict(profile=profile,cutoff="2025-12-31",label=profile,
                uploads={k:doc((EXAMPLES/profile/(k+".csv")).read_bytes()) for k in LAYOUT})


def mapped(data):
    h=ingest(data,preview=True)
    data["mapping"]={k:v["hints"] for k,v in h.items()}
    return data


def as_book(data,**options):
    sheets={k:list(csv.reader(base64.b64decode(v["data"]).decode().splitlines()))
            for k,v in data["uploads"].items()}
    return dict(data,uploads={"workbook":doc(fixture(sheets,**options),"xlsx")})


def edit(p,k,old,new):
    raw=base64.b64decode(p["uploads"][k]["data"])
    assert old.encode() in raw
    p["uploads"][k]=doc(raw.replace(old.encode(),new.encode()))


class Imports(unittest.TestCase):
    def test_pilot_baseline(self):
        r=ingest(mapped(demo()))
        self.assertEqual(r["analytics"]["delivery"],dict(scored=10,on_time=7,late=2,overdue=1,
                         not_due=1,unknown=1,otd_pct="70.00"))
        self.assertEqual(len(r["tasks"]),7)
        self.assertEqual({x["currency"]:x["net_reference"] for x in r["analytics"]["costs"]},
                         {"USD":"255","EUR":"-290"})
        self.assertEqual(len(r["alerts"]),5)
        self.assertEqual(r["alerts"][0]["kind"],"overdue")
        self.assertEqual([v["kind"] for v in r["alerts"]].count("delivery"),1)

    def test_sap_oracle_csv_xlsx(self):
        for profile in ("oracle","sap"):
            for xlsx in (False,True):
                with self.subTest(profile=profile,xlsx=xlsx):
                    p=sample(profile)
                    r=ingest(mapped(as_book(p) if xlsx else p))
                    a=r["analytics"]
                    self.assertEqual(a["delivery"]["otd_pct"],"50.00")
                    c=a["costs"][0]
                    self.assertEqual((float(c["compared_spend"]),float(c["net_reference"]),float(c["net_month"])),
                                     (610,40,15))
                    self.assertEqual(a["receipt_date_basis"],"posting" if profile=="sap" else "transaction")
                    self.assertNotIn("SUP-R",str(r))

    def test_custom_mapping(self):
        p=demo()
        edit(p,"orders","supplier_id","企业编码")
        mapped(p)
        with self.assertRaises(TableError):
            ingest(p)
        p["mapping"]["orders"]["supplier_id"]="企业编码"
        a=ingest(p)
        self.assertEqual(len(a["tasks"]),7)
        self.assertEqual(pin(a),pin(ingest(copy.deepcopy(p))))
        p["mapping"]["orders"]["item_id"]="企业编码"
        with self.assertRaises(TableError):
            ingest(p)

    def test_controls(self):
        for role,field in (("orders","price_unit_qty"),("invoices","invoice_year"),("receipts","movement")):
            p=mapped(sample("sap"))
            del p["mapping"][role][field]
            with self.assertRaises(TableError):
                ingest(p)
        p=mapped(sample("oracle"))
        edit(p,"receipts","RECEIVE","RETURN")
        with self.assertRaises(TableError):
            ingest(p)

    def test_cutoff_and_scope(self):
        p=demo()
        with self.assertRaises(TableError):
            ingest(dict(p,cutoff="2026-11-01"))
        lines=base64.b64decode(p["uploads"]["orders"]["data"]).splitlines()
        p["uploads"]["orders"]=doc(b"\n".join(x+(b",entity_id" if n==0 else b",X" if n==1 else b",Y")
                                                      for n,x in enumerate(lines)))
        mapped(p)
        with self.assertRaises(TableError):
            ingest(p)
        del p["mapping"]["orders"]["entity_id"]
        with self.assertRaises(TableError):
            ingest(p)

    def test_mapping_drift_and_ambiguity(self):
        p=mapped(demo())
        edit(p,"orders","po_qty","新数量")
        with self.assertRaises(TableError):
            ingest(p)
        edit(p,"orders","新数量","Po.Id")
        with self.assertRaises(TableError):
            ingest(p,preview=True)

    def test_workbook_rejections(self):
        for key in ["formula","external","macro","doctype","merge"]:
            with self.subTest(key=key), self.assertRaises(TableError):
                ingest(as_book(demo(),**{key:True}))

    def test_sample_size_and_price_control(self):
        p=demo()
        a=ingest(dict(p,rules=dict(minimum=50,rise=100,target=99)))
        self.assertEqual([x["kind"] for x in a["alerts"]],["overdue","quality","quality"])
        b=ingest(dict(p,rules=dict(minimum=5,rise=17,target=60)))
        self.assertEqual([x["kind"] for x in b["alerts"]],["overdue","price","quality","quality"])
        with self.assertRaises(TableError):
            ingest(dict(p,rules=dict(minimum=0,rise=0,target=120)))

    def test_split_cutoff(self):
        d=date.fromisoformat
        parts=[(d("2026-11-01"),5),(d("2026-11-03"),5)]
        self.assertEqual(completion(d("2026-11-02"),d("2026-11-02"),10,parts)[0],"overdue")
        self.assertEqual(completion(d("2026-11-02"),d("2026-11-03"),10,parts)[0],"late")

    def test_numeric_precision_and_bounds(self):
        p=demo()
        edit(p,"orders","100,10,USD","100,1.0000001,USD")
        with self.assertRaises(TableError):
            ingest(p)
        p=demo()
        p["uploads"]["invoices"]=doc(b"id\n"+b"1\n"*10101)
        with self.assertRaises(TableError):
            ingest(p)
