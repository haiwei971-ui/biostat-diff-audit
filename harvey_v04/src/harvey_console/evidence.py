"""Two frozen accounts review the same pinned queue. Unpaired votes remain private."""
import io
import json
from zipfile import ZipFile, ZIP_DEFLATED
from .core.analytics import exports, csv_export
from .core.matching import ledger
from .core.management import management
from .core.dual import compare_reviews
from .core.worklist import blank, canonical
from .importer import digest


def comparison(db, batch, report, viewer):
    team = db.execute("SELECT a,b FROM pairs WHERE batch=?", (batch["id"],)).fetchone()
    template = blank(report, batch["pin"])
    team = list(team) if team else []
    votes = {(r["name"],r["task"]): dict(**json.loads(r["entry"]), at=r["created"])
             for r in db.execute("SELECT * FROM votes WHERE batch=?", (batch["id"],))}
    docs, visible = [], {}
    for who in team or ["unassigned.1","unassigned.2"]:
        form = blank(report, batch["pin"])
        form["reviewer"] = who
        for entry in form["entries"]:
            vote = votes.get((who,entry["id"]))
            if vote:
                entry.update({k: vote[k] for k in entry})
        docs.append(canonical(form))
    dual = compare_reviews(*docs, template)
    # Never expose a partial vote, including follow-up status, through derived totals or hashes.
    for item in dual["items"]:
        key = item["task"]
        paired = len(team)==2 and all((name,key) in votes for name in team)
        rows = {name:votes[name,key] for name in team if (name,key) in votes and (paired or name == viewer)}
        visible[key] = {"status":item["comparison"] if paired else "pending","votes":rows}
    counts = dict.fromkeys(dual["counts"], 0)
    for obj in visible.values():
        counts[obj["status"]] += 1
    return dict(team=team, items=visible, counts=counts,
                outstanding=sum(counts[k] for k in ("conflict","follow_up","pending")))


def actions(db, batch):
    return {r["alert"]:dict(r) for r in db.execute("SELECT * FROM actions WHERE batch=?", (batch["id"],))}


def bundle(db, batch, report):
    paired = comparison(db, batch, report, None)
    decisions = [dict(task=k, comparison=v["status"]) for k,v in paired["items"].items()]
    data = {"decisions.csv":csv_export(decisions, ["task","comparison"]), "report.json":canonical(report), "review.json":canonical(paired),
            "acknowledgements.json":canonical(actions(db,batch)),
            "matches.csv":ledger(report["purchasing"]),
            "management.html":management(report,batch["pin"],paired).replace(b'lang="en"', b'lang="zh"',1),
            **exports(report["analytics"],report["purchasing"])}
    data["batch.json"] = canonical({k: batch[k] for k in batch.keys() if k!="report"})
    data["SHA256SUMS"] = "".join(f"{digest(raw)}  {k}\n" for k,raw in data.items()).encode()
    stream = io.BytesIO()
    with ZipFile(stream,"w",ZIP_DEFLATED) as z:
        for name, raw in data.items():
            z.writestr(name, raw)
    return stream.getvalue()
