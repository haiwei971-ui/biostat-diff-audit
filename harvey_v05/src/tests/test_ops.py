"""Loopback gateway, file adapter, restore checkpoints and independent quality assessment."""
from contextlib import closing
import csv
import hashlib
import http.client
import io
import json
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
from zipfile import ZipFile
from harvey_console.service import App,Error
from harvey_console import ledger,store,transfer,validation
from harvey_console.server import Local
from harvey_console.identity import Gateway
from .test_import import EXAMPLES,sample,mapped
from .test_v5 import Base

try:
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization
except ImportError:
    jwt=None


@unittest.skipUnless(jwt,"install requirements-enterprise.txt to validate signed gateway assertions")
class Identity(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        (root/"gateway-public.pem").write_bytes(self.key.public_key().public_bytes(
            serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        file=root/"config.json"
        shutil.copy(EXAMPLES/"gateway.example.json",file)
        self.directory=root/"people.example.json"
        shutil.copy(EXAMPLES/self.directory.name,self.directory)
        self.data=json.loads(self.directory.read_bytes())
        self.gateway=Gateway(file)
        self.app=App(root/"review.sqlite3",identity=self.gateway,drop=EXAMPLES/"drop")

    def assertion(self,user,**kwargs):
        now=int(time.time())
        base=dict(sub="example-"+user,org="PILOT",entity="LOCAL",iat=now,exp=now+120,
                  aud=self.gateway.aud,iss=self.gateway.issuer)
        return jwt.encode(dict(base,**kwargs),self.key,algorithm="RS256",headers={"kid":"example"})

    def call(self,user,op="state",args=None,**claims):
        return self.app.run(op,args or {},assertion=self.assertion(user,**claims))[0]

    def test_reject_invalid_claims_and_password_fallback(self):
        self.assertIsNone(self.app.bootstrap)
        self.assertFalse(self.call("admin")["setup"])
        for changes in (dict(org="else"),dict(entity="B"),dict(iss="https://other.invalid"),
                        dict(sub="unknown"),dict(exp=int(time.time())+660),dict(aud="other"),
                        dict(iat=int(time.time())-120,exp=int(time.time())-1)):
            with self.assertRaises(Error):
                self.call("admin",**changes)
        with self.assertRaises(Error):
            self.app.run("state",{})
        for op in ("login","change","setup","create","reset","logout"):
            with self.assertRaises(Error):
                self.call("admin",op)
        with self.assertRaises(Error):
            self.call("buyer","check",dict(mapped(sample("sap")),control={"EUR":"610"}))
        delivery=transfer.read_delivery(EXAMPLES/"drop",{},ledger.DEFAULT_SCOPE)
        del delivery["control"]
        with self.assertRaises(Error):
            self.call("buyer","check",delivery)
        with self.assertRaises(Error):
            self.call("buyer","check",dict(mapped(sample("sap")),control={"EUR":"610"},context=delivery["context"]))
        with self.assertRaises(ValueError):
            App(self.app.path)

    def test_multiple_subjects_role_revocation_and_departure(self):
        c=self.call("buyer","drop")
        b=self.call("buyer","drop",dict(pin=c["pin"]))
        self.assertEqual(self.call("one","list"),[])
        self.assertEqual(self.call("one-alternate")["user"]["name"],"one")
        with self.assertRaises(Error):
            self.call("admin","assign",dict(b,first="one",second="one"))
        self.call("admin","assign",dict(b,first="one",second="two"))
        vote=dict(b,task="T0001",outcome="confirmed",reason="test",reference="T")
        self.call("one","vote",vote)
        with self.assertRaises(Error):
            self.call("one-alternate","vote",vote)
        assertion=self.assertion("buyer")
        self.app.run("export",b,assertion=assertion)
        def update():
            self.directory.write_text(json.dumps(self.data))
        self.data["people"][1]["role"]="reviewer"
        update()
        for op in ("export","batch"):
            with self.assertRaises(Error):
                self.app.run(op,b,assertion=assertion)
        with self.assertRaises(Error):
            self.call("admin","reassign",dict(b,first="one",second="buyer",prior=["one","two"],reason="swap"))
        self.data["people"][1]["enabled"]=False
        update()
        with self.assertRaises(Error):
            self.app.run("state",{},assertion=assertion)
        self.data["people"][2]["subjects"].remove("example-one-alternate")
        self.data["people"][3]["subjects"].append("example-one-alternate")
        update()
        with self.assertRaises(Error):
            self.call("one-alternate")

    def test_proxy_transport(self):
        with Local(self.app,0) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                for origin,user,status in [(server.origin,None,401),(server.origin,"admin",200),
                                           ("https://other.invalid","admin",403)]:
                    with closing(http.client.HTTPConnection(*server.server_address,timeout=4)) as c:
                        headers={"Host":server.host,"Origin":origin,"Content-Type":"application/json","X-Harvey":"1"}
                        if user:
                            headers["X-Harvey-Identity"]=self.assertion(user)
                        c.request("POST","/api/state","{}",headers=headers)
                        res=c.getresponse()
                        self.assertEqual(res.status,status)
                        self.assertIsNone(res.getheader("Set-Cookie"))
                        if status==200:
                            self.assertEqual(json.loads(res.read())["user"]["name"],"admin")
            finally:
                server.shutdown()
                thread.join()


class Operations(Base):
    def test_drop_retry_corruption_and_changed_control(self):
        root=self.path.parent/"drop"
        self.app.drop=shutil.copytree(EXAMPLES/"drop",root)
        first=self.run_as("drop")
        file=root/"orders.csv"
        file.write_bytes(file.read_bytes()+b"\n")
        self.deny(400,"drop",dict(pin=first["pin"]))
        shutil.copy(EXAMPLES/"drop"/file.name,file)
        manifest=root/"manifest.json"
        raw=manifest.read_bytes()
        manifest.write_bytes(raw.replace(b'"610"',b'"611"'))
        self.deny(409,"drop",dict(pin=first["pin"]))
        manifest.write_bytes(raw)
        b=self.run_as("drop",dict(pin=first["pin"]))
        self.deny(409,"drop",dict(pin=first["pin"]))
        self.assertEqual(self.run_as("portfolio")["active"],[b["id"]])
        manifest.write_bytes(raw.replace(b'"PILOT"',b'"OTHER"'))
        self.deny(400,"drop")
        manifest.write_bytes(raw)
        file.write_bytes(file.read_bytes().replace(b"LOCAL,",b"OTHER,"))
        d=json.loads(raw)
        d["files"]["orders"]["sha256"]=hashlib.sha256(file.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(d))
        self.deny(400,"drop")

    def test_checkpoint_scheduled_outage_restore_and_rollback(self):
        root=self.path.parent
        folder=root/"vault"
        folder.mkdir()
        archive=transfer.Archive(folder,0.03)
        self.app.archive=archive
        archive.start(self.path)
        try:
            for _ in range(100):
                if archive.last:
                    break
                time.sleep(.02)
            self.assertIsNotNone(archive.last)
        finally:
            archive.close(self.path)
        old=root/"old.db"
        shutil.copy(self.path,old)
        folder.rename(root/"offline")
        self.deny(409,"archive")
        self.assertTrue(archive.error)
        folder.mkdir()
        self.deny(409,"archive")
        folder.rmdir()
        (root/"offline").rename(folder)
        self.deny(409,"ack",dict(self.b,alert="S0003-overdue",note="paused"))
        self.run_as("archive")
        self.run_as("ack",dict(self.b,alert="S0003-overdue",note="opened"))
        self.run_as("archive")
        self.assertIsNone(archive.error)
        with closing(store.connect(old)) as db:
            with self.assertRaises(ValueError):
                archive.check(db)
        with closing(store.connect(self.path)) as db:
            archive.check(db,required=True)
            db.execute("DROP TRIGGER protect_actions_UPDATE")
            db.execute("UPDATE actions SET note='altered'")
            with self.assertRaises(ValueError):
                archive.check(db)

    def test_blind_evaluation_and_no_recall_without_controls(self):
        root=self.path.parent
        f=root/"case.zip"
        f.write_bytes(self.run_as("export",self.b)[1])
        out=root/"blind"
        pin=validation.register(f,out,95,90)
        labels=out/"blind.csv"
        sealed=out/"sealed.json"
        report=validation.evaluate(sealed,labels,pin)
        self.assertIsNone(report["by_category"]["late"]["recall_pct"])
        self.assertEqual(report["unsupported"],["returns","reversals"])
        with labels.open(encoding="utf-8-sig",newline="") as stream:
            rows=list(csv.reader(stream))
        self.assertEqual(rows[0],validation.HEADER)
        answers=json.loads(sealed.read_bytes())["cases"]
        for row in rows[1:]:
            actual=answers[row[0]+"."+row[3]][2]
            row[4:]=["yes" if actual else "no","20","10",""]
        def score():
            with labels.open("w",encoding="utf-8-sig",newline="") as stream:
                csv.writer(stream).writerows(rows)
            return validation.evaluate(sealed,labels,pin)["by_category"]
        stats=score()
        self.assertEqual(stats["duplicate_invoice"]["tp"],1)
        self.assertEqual(stats["late"]["tp"],2)
        self.assertTrue(stats["late"]["threshold_met"])
        self.assertEqual(stats["overdue"]["manual_seconds"]["p90"],20)
        self.assertIsNone(stats["currency_conflict"]["recall_pct"])
        late=[r for r in rows if r[3]=="late"]
        next(r for r in late if r[4]=="yes")[4]="no"
        next(r for r in reversed(late) if r[4]=="no")[4]="yes"
        self.assertEqual((score()["late"]["fn"],score()["late"]["fp"]),(1,1))
        late[0][4]="unknown"
        with self.assertRaises(ValueError):
            score()
        late[0][7]="missing timestamp"
        self.assertIsNone(score()["late"]["recall_pct"])
        rows.pop()
        self.assertEqual(score()["supplier_quality"]["missing"],1)
        with self.assertRaises(ValueError):
            validation.evaluate(sealed,labels,"changed")
        rows.append(rows[1])
        with self.assertRaises(ValueError):
            score()
        changed=root/"changed.zip"
        with ZipFile(f) as za,ZipFile(changed,"w") as zb:
            for k in za.namelist():
                zb.writestr(k,za.read(k) if k!="history.json" else b"{}")
        with self.assertRaises(ValueError):
            validation.verify_bundle(changed)

