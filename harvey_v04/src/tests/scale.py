"""Boundary case. All purchases have the same amount and arrive on time."""
from tempfile import TemporaryDirectory
from time import perf_counter
from .test_import import doc
from harvey_console.service import App
import secrets


def main():
    n=10000
    line="po_id,po_line,supplier_id,item_id,"
    fields={
        "orders":("po_qty,po_unit_price,po_currency,po_uom,promised_date", "1,3,USD,EA,2026-09-12"),
        "receipts":("receipt_id,receipt_line,received_qty,receipt_uom,receipt_date","GR{},1,1,EA,2026-09-12"),
        "invoices":("invoice_id,invoice_line,invoice_qty,invoice_unit_price,invoice_currency,invoice_uom,invoice_date",
                    "IN{},1,1,3,USD,EA,2026-09-12")}
    p=dict(profile="standard",cutoff="2026-09-30",label="capacity",uploads={})
    for key,(header,tail) in fields.items():
        csv=line+header+"\n"+"".join(f"P{i},1,S{i%100},I{i%41},"+tail.format(i)+"\n" for i in range(n))
        p["uploads"][key]=doc(csv.encode())
    with TemporaryDirectory() as root:
        app=App(root+"/case.db")
        _,session=app.run("setup",dict(name="admin",password=secrets.token_urlsafe(),key=app.bootstrap))
        start=perf_counter()
        headers=app.run("inspect",p,session)[0]
        p["mapping"]={k:v["hints"] for k,v in headers.items()}
        checked=app.run("check",p,session)[0]
        assert checked["delivery"]["on_time"]==n and checked["tasks"]==checked["alerts"]==0
        saved=app.run("import",dict(p,pin=checked["pin"]),session)[0]
        data=app.run("batch",saved,session)[0]
        assert data["report"]["purchasing"]["by_currency"]["USD"]["billed"]=="30000"
        assert len(data["report"]["analytics"]["suppliers"])==100
        print(f"Scale OK: 3 x {n} rows, 100 suppliers, USD 30000, ingest through readback {perf_counter()-start:.2f}s")


if __name__=="__main__":
    main()
