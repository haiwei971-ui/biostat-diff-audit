from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import http.client
import io
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import threading
import unittest
from zipfile import ZipFile

from harvey_console import store
from harvey_console.importer import digest
from harvey_console.service import App, Error
from harvey_console.server import Local
from .test_import import sample, mapped


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.sqlite3"
        self.app=App(self.path)
        self.pw=secrets.token_urlsafe(16)
        self.login=dict(name="admin",password=self.pw)
        _,self.admin=self.app.run("setup",dict(**self.login,key=self.app.bootstrap))
        row=self.run_as("list")[0]
        self.b=dict(id=row["id"],pin=row["pin"])
        self.submit=dict(**self.b,task="T0001",outcome="confirmed",reason="test reason",reference="ref.1")

    def run_as(self,op,args=None,token=None):
        return self.app.run(op,args or {},self.admin if token is None else token)[0]

    def deny(self,status,op,args=None,token=None):
        with self.assertRaises(Error) as err:
            self.run_as(op,args,token)
        self.assertEqual(err.exception.status,status,str(err.exception))

    def user(self,name,role="reviewer"):
        tmp=secrets.token_urlsafe(16)
        self.run_as("create",dict(name=name,role=role,password=tmp))
        _,tok=self.app.run("login",dict(name=name,password=tmp))
        self.deny(403,"list",{},tok)
        _,new=self.app.run("change",dict(current=tmp,password=self.pw),tok)
        self.deny(401,"list",{},tok)
        return new

    def assign(self):
        a,b=self.user("user_a"),self.user("user_b")
        self.team=dict(**self.b,first="user_a",second="user_b")
        self.run_as("assign",self.team)
        return a,b

    def test_login_lockout_logout_and_expiry(self):
        self.deny(403,"setup",dict(self.login,key="invalid"))
        self.deny(401,"list",{},"bogus")
        for n in range(5):
            self.deny(401,"login",dict(self.login,password="wrong"))
        self.deny(429,"login",self.login)
        self.run_as("logout")
        self.deny(401,"list")

    def test_session_changed(self):
        with self.assertRaises(Error):
            self.app.run("list",{},self.admin,expected="other")
        with closing(store.connect(self.path)) as db:
            db.execute("UPDATE sessions SET seen=0")
        self.deny(401,"list")

    def test_roles_and_revoke(self):
        t=self.user("read_only","auditor")
        for op in ("create","reset","access","assign","ack","vote","import","inspect","check","templates"):
            self.deny(403,op,self.b,t)
        self.run_as("batch",self.b,t)
        self.run_as("audit",{},t)
        self.run_as("access",dict(name="read_only",role="analyst",enabled=True))
        self.deny(401,"audit",{},t)
        _,t=self.app.run("login",dict(name="read_only",password=self.pw))
        self.deny(403,"audit",{},t)
        self.run_as("access",dict(name="read_only",role="analyst",enabled=False))
        self.deny(401,"list",{},t)
        self.deny(401,"login",dict(name="read_only",password=self.pw))
        self.deny(403,"access",dict(name="admin",role="analyst",enabled=False))

    def test_reset(self):
        t=self.user("user_one")
        new=secrets.token_urlsafe(18)
        self.run_as("reset",dict(name="user_one",password=new))
        self.deny(401,"list",{},t)
        self.deny(401,"login",dict(name="user_one",password=self.pw))
        s,t=self.app.run("login",dict(name="user_one",password=new))
        self.assertEqual(s["change"],1)
        self.deny(403,"batch",self.b,t)

    def test_template_and_batch_integrity(self):
        p=dict(mapped(sample("sap")),save="template A")
        ready=self.run_as("check",p)
        p["pin"]=ready["pin"]
        self.deny(409,"import",dict(p,cutoff="2025-12-30"))
        self.assertFalse(self.run_as("templates"))
        first=self.run_as("import",p)
        self.assertEqual(len(self.run_as("templates")),1)
        self.deny(409,"import",p)
        p["cutoff"]="2025-12-29"
        p["pin"]=self.run_as("check",p)["pin"]
        self.run_as("import",p)
        self.assertEqual([x["revision"] for x in self.run_as("templates")],[2,1])
        self.deny(409,"export",dict(first,pin="0"*64))
        self.assertEqual(self.run_as("batch",first)["report"]["mapping"],p["mapping"])

    def test_creator_cannot_review_and_unassigned_hidden(self):
        a=self.user("author","analyst")
        p=mapped(sample("oracle"))
        p["pin"]=self.run_as("check",p,a)["pin"]
        record=self.run_as("import",p,a)
        self.run_as("access",dict(name="author",role="reviewer",enabled=True))
        _,t=self.app.run("login",dict(name="author",password=self.pw))
        self.assertEqual(self.run_as("list",{},t),[])
        self.deny(403,"batch",record,t)
        self.deny(403,"export",record,t)
        self.deny(400,"assign",dict(**record,first="author",second="other"))

    def test_blind_review_immutable_pair_and_conflict(self):
        a,b=self.assign()
        self.deny(400,"assign",dict(self.team,second="USER_A"))
        self.deny(403,"vote",self.submit)
        self.deny(409,"vote",dict(self.submit,pin="invalid"),a)
        self.run_as("vote",dict(self.submit,reviewer="user_b"),a)
        self.deny(409,"vote",self.submit,a)
        self.deny(409,"assign",self.team)
        self.deny(409,"access",dict(name="user_a",role="auditor",enabled=True))
        self.assertEqual(self.run_as("batch",self.b,b)["review"]["items"]["T0001"],dict(status="pending",votes={}))
        self.assertNotIn("test reason",str(self.run_as("batch",self.b)))
        self.deny(403,"logfile",{},a)
        self.run_as("vote",dict(self.submit,outcome="cleared"),b)
        rev=self.run_as("batch",self.b)["review"]
        self.assertEqual(rev["items"]["T0001"]["status"],"conflict")
        self.assertEqual(rev["outstanding"],7)
        self.assertEqual(rev["counts"]["conflict"],1)
        self.assertEqual(len(rev["items"]["T0001"]["votes"]),2)

    def test_parallel_replay_and_followup(self):
        a,b=self.assign()
        def post(_):
            try:
                self.run_as("vote",self.submit,a)
                return 200
            except Error as e:
                return e.status
        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(sorted(pool.map(post,range(3))),[200,409,409])
        self.run_as("vote",self.submit,b)
        follow=dict(self.submit,task="T0002",outcome="follow_up")
        self.deny(400,"vote",follow,a)
        self.run_as("vote",dict(follow,owner="ops",due="2027-05-01"),a)
        self.assertEqual(self.run_as("batch",self.b,b)["review"]["counts"]["follow_up"],0)
        self.run_as("vote",dict(self.submit,task="T0002"),b)
        rev=self.run_as("batch",self.b)["review"]
        self.assertEqual(rev["counts"]["confirmed"],1)
        self.assertEqual(rev["counts"]["follow_up"],1)
        self.assertEqual(rev["outstanding"],6)

    def test_alert_and_evidence(self):
        key=self.run_as("batch",self.b)["report"]["alerts"][0]["id"]
        item=dict(**self.b,alert=key,note="case_012345")
        self.run_as("ack",item)
        self.deny(409,"ack",item)
        self.assertEqual(len(self.run_as("batch",self.b)["report"]["alerts"]),5)
        _,raw=self.run_as("export",self.b)
        with ZipFile(io.BytesIO(raw)) as z:
            self.assertEqual(z.testzip(),None)
            self.assertIn(b"case_012345",z.read("acknowledgements.json"))
            self.assertEqual(digest(z.read("report.json")),self.b["pin"])
            for line in z.read("SHA256SUMS").decode().splitlines():
                pin,k=line.split()
                self.assertEqual(pin,digest(z.read(k)))
            self.assertIn("双人复核",z.read("management.html").decode())
            self.assertNotIn(b"CATH",z.read("report.json"))
        self.assertNotIn(b"case_012345",self.run_as("logfile")[1])

    def test_audit_integrity(self):
        self.deny(401,"login",dict(self.login,password="nope"))
        raw=self.run_as("logfile")[1]
        self.assertNotIn(self.pw.encode(),raw)
        self.assertNotIn(self.admin.encode(),raw)
        log=json.loads(raw)
        self.assertEqual(store.validate(log["events"])["head"],log["head"])
        self.assertEqual(log["events"][-1]["result"],"denied")
        log["events"][1]["actor"]="changed"
        with self.assertRaises(ValueError):
            store.validate(log["events"])
        with closing(store.connect(self.path)) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM events")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE batches SET label='x'")

    def test_log_paging_snapshot(self):
        for _ in range(51):
            self.run_as("list")
        first=self.run_as("audit")
        second=self.run_as("audit",dict(offset=50,through=first["through"]))
        ids=[r["seq"] for r in first["rows"]+second["rows"]]
        self.assertEqual(ids,list(range(first["count"],0,-1)))

    def test_http_controls(self):
        httpd=Local(self.app,0)
        thread=threading.Thread(target=httpd.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        def post(path,body,extra={}):
            h={"Content-Type":"application/json","Origin":httpd.origin,"X-Harvey":"1","X-Actor":"admin"}
            h.update(extra)
            with closing(http.client.HTTPConnection(httpd.host,timeout=5)) as con:
                con.request("POST","/api/"+path,json.dumps(body),headers=h)
                r=con.getresponse()
                return r.status,r.headers,r.read()
        for extra in [{"Origin":"https://example.invalid"},{"Host":"example.invalid"},{"X-Harvey":""}]:
            self.assertEqual(post("login",self.login,extra)[0],403)
        status,h,_=post("login",self.login)
        self.assertEqual(status,200)
        self.assertIn("HttpOnly",h["Set-Cookie"])
        self.assertIn("SameSite=Strict",h["Set-Cookie"])
        self.assertEqual(post("batch",self.b,{"Cookie":h["Set-Cookie"].split(";")[0]})[0],200)
        self.assertEqual(post("batch",self.b)[0],401)
        self.assertIn("frame-ancestors 'none'",h["Content-Security-Policy"])
