"""Executable examples for document control, independent review and escalation."""
import base64
import copy
import io
import json
import sqlite3
import unittest
from contextlib import closing
from zipfile import ZipFile
from harvey_console import store,ledger
from harvey_console.service import App
from harvey_console.importer import demo
from . import test_service as prior
from .test_import import sample, mapped, doc, edit


def pilot():
    return mapped(dict(demo(),label="replay",control={"USD":"4480","EUR":"7710"}))


def transform(p,role,fn):
    text=base64.b64decode(p["uploads"][role]["data"]).decode()
    p["uploads"][role]=doc(fn(text.splitlines()).encode())


class Base(unittest.TestCase):
    setUp=prior.Workflow.setUp
    run_as=prior.Workflow.run_as
    deny=prior.Workflow.deny
    user=prior.Workflow.user
    assign=prior.Workflow.assign

    def save(self,p,**kwargs):
        checked=self.run_as("check",p)
        return self.run_as("import",dict(p,pin=checked["pin"],**kwargs))


class Finance(Base):
    def test_reordered_identity_line_breaks_columns_and_threshold(self):
        p=pilot()
        first=self.save(p)
        r=self.run_as("batch",first)["report"]
        original={x["stable"]:x["otd_pct"] for x in r["analytics"]["suppliers"]}
        self.assertEqual(r["analytics"]["suppliers"][0]["lines"],5)
        for k in p["uploads"]:
            transform(p,k,lambda rows:"\r\n".join(rows)+"\r\n")
        def duplicate():
            check=self.run_as("check",p)
            self.assertNotEqual(check["pin"],first["pin"])
            self.assertEqual(check["business"],r["business"])
            self.assertEqual(check["plan"]["kind"],"duplicate")
            self.deny(409,"import",dict(p,pin=check["pin"]))
        duplicate()
        for k in p["uploads"]:
            transform(p,k,lambda rows:"\n".join(",".join(reversed(row.split(","))) for row in [rows[0]]+rows[:0:-1]))
        duplicate()
        transform(p,"orders",lambda rows:"\n".join([rows[0],rows[3],rows[1],rows[2]]+rows[4:]))
        duplicate()
        p["rules"]=dict(p["rules"],target=75)
        second=self.save(p,prior=first["id"])
        view=self.run_as("batch",second)
        self.assertEqual(view["versioning"]["kind"],"analysis")
        latest=view["report"]["analytics"]["suppliers"]
        self.assertNotEqual(latest[0]["stable"],r["analytics"]["suppliers"][0]["stable"])
        self.assertEqual({x["stable"]:x["otd_pct"] for x in latest},original)
        port=self.run_as("portfolio")
        self.assertEqual(port["active"],[second["id"]])
        self.assertEqual(port["amounts"],p["control"])
        self.assertEqual(sum(x["lines"] for x in port["vendors"]),12)

    def test_revisions_partial_and_concurrent_preview(self):
        p=pilot()
        old=self.save(p)
        cut=copy.deepcopy(p)
        transform(cut,"invoices",lambda rows:"\n".join(rows[:-1]))
        self.assertEqual(self.run_as("check",cut)["plan"]["missing"],1)
        self.deny(409,"import",dict(cut,pin=self.run_as("check",cut)["pin"],confirmed=True,parent=old["id"],reason="test"))
        edit(p,"invoices","100,10,USD","100,11,USD")
        c=self.run_as("check",p)
        self.assertEqual((c["plan"]["kind"],c["plan"]["changed"]),("revision",1))
        self.assertEqual(c["plan"]["affected"],[dict(table="invoices",change="changed",rows=[2])])
        self.assertEqual(c["plan"]["amounts"][1]["delta"],"100")
        new=dict(p,pin=c["pin"],parent=old["id"],reason="invoice corrected")
        self.deny(409,"import",new)
        self.deny(409,"import",dict(new,confirmed=True,prior=None))
        saved=self.run_as("import",dict(new,confirmed=True))
        self.assertEqual(self.run_as("batch",old)["versioning"]["successor"],saved["id"])
        self.assertEqual(self.run_as("portfolio")["amounts"]["USD"],"4580")
        self.assertEqual(self.run_as("batch",old)["report"]["control"]["totals"][1]["gross"],"4480")
        # A changed multiplicity on a repeated invoice is a genuine change.
        transform(p,"invoices",lambda rows:"\n".join(rows+[rows[-1]]))
        self.assertEqual(self.run_as("check",p)["plan"]["changed"],1)

    def test_control_and_independent_approval(self):
        aud=self.user("auditor","auditor")
        p=pilot()
        self.deny(400,"check",dict(p,control={"EUR":"7710"}))
        s=self.save(dict(p,control={"EUR":"7711","USD":"4479"}))
        v=self.run_as("batch",s)["report"]["control"]
        self.assertEqual([t["difference"] for t in v["totals"]],["-1","1"])
        self.assertEqual(sum(x["lines"] for x in v["lines"]),13)
        for row in v["lines"]:
            self.assertEqual(int(row["included"])+int(row["excluded"]),int(row["gross"]))
        sign=dict(comment="checked",reference="F-101")
        self.deny(409,"signoff",dict(s,**sign),aud)
        b=self.save(p,parent=s["id"],confirmed=True,reason="controller")
        self.deny(403,"signoff",dict(b,**sign))
        self.run_as("signoff",dict(b,**sign),aud)
        self.deny(409,"signoff",dict(b,**sign),aud)
        self.assertEqual(self.run_as("batch",b)["versioning"]["signoff"]["actor"],"auditor")

    def test_alias_effective_date_and_workspace(self):
        first=self.save(pilot())
        view=self.run_as("batch",first)["report"]
        v=view["analytics"]["suppliers"][0]
        q=dict(first,local=v["supplier"],stable="NEW",effective="2027-01-01",reason="reused",reference="R1")
        self.deny(400,"alias",dict(q,stable="V-UNKNOWN"))
        stable=self.run_as("alias",q)["stable"]
        self.assertNotEqual(stable,v["stable"])
        self.assertEqual(self.run_as("check",pilot())["plan"]["kind"],"duplicate")
        new=dict(pilot(),cutoff="2027-01-10",context={"year":"2026"})
        b=self.save(new,parent=first["id"],confirmed=True,reason="reassigned")
        self.assertEqual(self.run_as("batch",b)["report"]["analytics"]["suppliers"][0]["stable"],stable)
        self.assertEqual(self.run_as("history",first)["supplier_links"][0]["reason"],"reused")
        with self.assertRaises(ValueError):
            App(self.path,scope=dict(ledger.DEFAULT_SCOPE,entity="B"))
        old=self.path.parent/"legacy.db"
        with closing(sqlite3.connect(old)) as db:
            db.execute("CREATE TABLE users(name text)")
        with self.assertRaises(ValueError):
            App(old)

    def test_multiple_predecessors(self):
        a,b=mapped(sample("sap")),mapped(sample("sap"))
        for k in b["uploads"]:
            for x,y in (("45000000","45000001"),("5500","6500"),("5100","7100")):
                transform(b,k,lambda lines:"\n".join(lines).replace(x,y))
        self.save(a)
        self.save(b)
        for k in a["uploads"]:
            tail=base64.b64decode(b["uploads"][k]["data"]).decode().splitlines()[1:]
            transform(a,k,lambda lines:"\n".join(lines+tail))
        self.assertEqual(len(self.run_as("check",a)["plan"]["parents"]),2)
        self.assertEqual(self.run_as("portfolio")["amounts"],{"EUR":"1220"})


class Casework(Base):
    def test_withdraw_amend_stale_and_arbitrate(self):
        a,b=self.assign()
        judge=self.user("judge","arbiter")
        v=self.submit
        self.run_as("vote",v,a)
        self.run_as("withdraw",dict(v,version=0,why="mistake"),a)
        def task(t):
            return self.run_as("batch",self.b,t)["review"]["items"][v["task"]]
        self.assertEqual(task(b),dict(status="pending",votes={}))
        self.assertFalse(task(judge)["votes"])
        self.deny(409,"amend",dict(v,why="prior",version=0),a)
        self.run_as("amend",dict(v,why="correct",version=task(a)["votes"]["user_a"]["version"]),a)
        self.run_as("vote",dict(v,outcome="cleared"),b)
        conflict=task(judge)
        self.assertEqual(conflict["status"],"conflict")
        self.assertEqual(len(conflict["votes"]),2)
        decision=dict(v,stamp=conflict["stamp"])
        self.deny(403,"decide",decision)
        self.run_as("amend",dict(v,outcome="cleared",reason="new ref",version=0,why="typo"),b)
        self.deny(409,"decide",decision,judge)
        self.deny(409,"withdraw",dict(v,why="late",version=0),a)
        self.run_as("decide",dict(decision,stamp=task(judge)["stamp"]),judge)
        self.assertEqual(task(a)["decision"]["actor"],"judge")
        self.deny(409,"decide",decision,judge)
        self.deny(409,"amend",dict(v,version=0,why="late"),b)
        events=self.run_as("history",self.b)
        self.assertEqual(len(events["amendments"]),3)
        self.assertEqual(len(events["decisions"]),1)

    def test_reassign_and_unpaired_evidence(self):
        a,b=self.assign()
        c=self.user("user_c")
        self.run_as("vote",self.submit,a)
        self.run_as("vote",self.submit,b)
        extra=dict(self.submit,task="T0002",reason="SECRET-A")
        self.run_as("vote",extra,a)
        orphan=dict(self.submit,task="T0003",reason="SECRET-B")
        self.run_as("vote",orphan,b)
        swap=dict(self.team,second="user_c",prior=["user_a","user_b"],reason="leave")
        self.run_as("reassign",swap)
        self.deny(409,"reassign",dict(swap,second="user_b",prior=["user_a","user_c"]))
        self.deny(403,"batch",self.b,b)
        view=self.run_as("batch",self.b,c)["review"]["items"]
        self.assertEqual(view["T0002"],{"status":"pending","votes":{}})
        self.assertFalse(view["T0001"]["votes"])
        self.deny(409,"vote",self.submit,c)
        _,raw=self.run_as("export",self.b)
        with ZipFile(io.BytesIO(raw)) as z:
            self.assertNotIn(b"SECRET",b"".join(z.read(k) for k in z.namelist()))
        self.run_as("vote",dict(extra,reason="independent"),c)
        self.assertEqual(self.run_as("batch",self.b,c)["review"]["items"]["T0002"]["status"],"confirmed")

    def test_both_assignees_departed(self):
        a,b=self.assign()
        for name in ("user_a","user_b"):
            self.run_as("access",dict(name=name,role="reviewer",enabled=False))
        c,d=self.user("user_c"),self.user("user_d")
        self.deny(401,"batch",self.b,a)
        self.deny(401,"batch",self.b,b)
        self.run_as("reassign",dict(self.team,first="user_c",prior=["user_a","user_b"],reason="departure 1"))
        self.run_as("reassign",dict(self.team,first="user_c",second="user_d",prior=["user_c","user_b"],reason="departure 2"))
        self.run_as("vote",self.submit,c)
        self.run_as("vote",self.submit,d)
        self.assertEqual(self.run_as("batch",self.b)["review"]["counts"]["confirmed"],1)

    def test_ticket_lifecycle(self):
        key="S0003-overdue"
        owner=self.user("buyer","analyst")
        self.run_as("ack",dict(self.b,alert=key,note="seen"))
        self.assertEqual(self.run_as("batch",self.b)["tickets"],{})
        p=dict(self.b,alert=key,version=0,owner="buyer",due="2020-01-01",status="open",note="investigate")
        self.run_as("ticket",p)
        self.assertTrue(self.run_as("portfolio")["cases"][0]["overdue"])
        self.deny(409,"ticket",p)
        def current():
            return self.run_as("batch",self.b)["tickets"][key]
        p.update(status="working",version=current()["id"])
        self.run_as("ticket",p,owner)
        p.update(status="closed",version=current()["id"])
        self.deny(400,"ticket",p,owner)
        self.run_as("ticket",dict(p,reference="R01"),owner)
        self.assertFalse(current()["overdue"])
        self.run_as("ticket",dict(p,status="open",version=current()["id"]),owner)
        self.assertEqual(len(current()["history"]),4)
        self.assertTrue(current()["overdue"])

