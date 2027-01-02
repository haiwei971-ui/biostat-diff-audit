"""Two frozen accounts review the same pinned queue. Unpaired votes remain private."""
import io
import json
from zipfile import ZipFile, ZIP_DEFLATED
from .core.analytics import exports, csv_export
from .core.matching import ledger
from .core.management import management
from . import flow,readiness,ledger as book
from .core.worklist import canonical
from .importer import digest


def comparison(db,batch,report,viewer):
    return flow.compare(db,batch["id"],report,viewer)


def actions(db, batch):
    return {r["alert"]:dict(r) for r in db.execute("SELECT * FROM actions WHERE batch=?", (batch["id"],))}


def bundle(db, batch, report):
    check=readiness.snapshot(db,batch,report)
    paired = comparison(db, batch, report, None)
    decisions = [dict(task=k, original=v["original"], comparison=v["status"], arbiter=(v["decision"] or {}).get("actor","")) for k,v in paired["items"].items()]
    data = {"decisions.csv":csv_export(decisions, ["task","original","comparison","arbiter"]), "report.json":canonical(report), "review.json":canonical(paired),
            "acknowledgements.json":canonical(actions(db,batch)),
            "matches.csv":ledger(report["purchasing"]),
            "management.html":management(report,batch["pin"],paired,check).replace(b'lang="en"', b'lang="zh"',1),
            **exports(report["analytics"],report["purchasing"])}
    data["readiness.json"]=canonical(check)
    data["history.json"]=canonical(flow.history(db,batch["id"]))
    data["version.json"]=canonical(book.info(db,batch["id"]))
    data["control.json"]=canonical(report["control"])
    data["reconciliation.csv"]=csv_export(report["control"]["lines"],["currency","unit","gross"])
    data["suppliers.csv"]=csv_export(report["analytics"]["suppliers"],["supplier","stable","lines"])
    head=db.execute("SELECT seq,hash FROM events ORDER BY seq DESC LIMIT 1").fetchone()
    data["audit-tip.json"]=canonical(dict(count=head[0],head=head[1]))
    data["batch.json"] = canonical({k: batch[k] for k in batch.keys() if k!="report"})
    data["SHA256SUMS"] = "".join(f"{digest(raw)}  {k}\n" for k,raw in data.items()).encode()
    stream = io.BytesIO()
    with ZipFile(stream,"w",ZIP_DEFLATED) as z:
        for name, raw in data.items():
            z.writestr(name, raw)
    return stream.getvalue()
