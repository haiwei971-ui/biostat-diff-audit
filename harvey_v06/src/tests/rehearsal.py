"""Exercise four ERP imports, recovery and a deliberately incomplete dossier using the packaged app."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile

from .packaged import launch, APP
from .test_import import sample, as_book
from .enterprise import expect


def run():
    rows=[]
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)
        for profile in ("sap","oracle"):
            for fmt in ("CSV","XLSX"):
                vault=root/(profile+fmt+"-archive")
                vault.mkdir()
                db=root/(profile+fmt)
                with launch(db,"--archive",str(vault),"--no-demo") as (api,key):
                    api("setup",dict(name="operator",key=key,password=secrets.token_urlsafe(20)))
                    p=sample(profile)
                    if fmt=="XLSX":
                        p=as_book(p)
                    hints=api("inspect",p)
                    p.update(mapping={k:v["hints"] for k,v in hints.items()},
                             context={"year":"2025"},control={"EUR":"610"})
                    pre=api("check",p)
                    row=api("import",dict(p,pin=pre["pin"]))
                    expect(api("check",p)["plan"]["kind"]=="duplicate","Duplicate import not recognized")
                    result=api("batch",row)
                    r=result["report"]
                    cost=r["analytics"]["costs"][0]
                    delivery=r["analytics"]["delivery"]
                    total=r["control"]["totals"][0]
                    expect(total["currency"]=="EUR" and Decimal(total["gross"])==610 and total["difference"]=="0",
                           "Unexpected invoice reconciliation")
                    expect((delivery["scored"],delivery["on_time"],delivery["late"])==(2,1,1),"Unexpected delivery counts")
                    expect(Decimal(cost["net_reference"])==40 and Decimal(cost["net_month"])==15,"Price effects differ")
                    expect(result["versioning"]["readiness"]["blockers"]=={"pending":1,"unsigned":1},"Unreviewed lines cleared")
                    rows.append(dict(erp=profile,format=fmt,currency="EUR",invoiced=610,reference_delta=40,
                                     prior_month_effect=15,on_time=1,scored=2,held=True))
                    api("logout")
        # Last case is the Oracle workbook. Keep every private byte inside the disposable workspace.
        cli=[sys.executable,"-I",str(APP),"--data",str(db),"--archive",str(vault)]
        def command(*args,code=0):
            r=subprocess.run(cli+list(map(str,args)),capture_output=True,timeout=45)
            expect(r.returncode==code,f"Unexpected exit from {args[0]}: {r.returncode}")
            return json.loads(r.stdout) if r.stdout else None
        copy=root/"offline.db"
        receipt=command("--backup",copy)
        form=root/"dossier"
        command("--pilot-init",form)
        command("--restore-drill",copy,"--digest","0"*64,code=2)
        drill=command("--restore-drill",copy,"--digest",receipt["sha256"],"--out",form/"drill.json")
        expect(receipt["audit"]==drill["audit"] and drill["sessions"]==0,"Restored state mismatch")
        first=command("--pilot-review",form,code=1)
        final=command("--pilot-review",form,"--pin",first["dossier_sha256"],"--out",root/"pending.html",code=1)
        expect(final["status"]=="hold" and {"local_only","batch_blockers","evidence_incomplete"}<=set(final["issues"]),
               "Pending pilot was accepted")
        expect("restore_mismatch" not in final["issues"] and "snapshot_changed" not in final["issues"],
               "Fixture receipt not synchronized")
        return dict(erp=rows,restore=drill["status"],audit_consistent=True,sessions=drill["sessions"],
                    status=final["status"],outstanding=len([t for t in final["results"] if t["gaps"]]),approval=None)


if __name__=="__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(run(),indent=2))
