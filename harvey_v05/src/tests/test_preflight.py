"""Launch rehearsal scenarios. Fixtures are synthetic and never enter a real workspace."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from hashlib import sha256
from harvey_console.core.tables import TableError
from harvey_console.core.worklist import canonical
import secrets
from unittest.mock import patch
from zipfile import ZipFile

from harvey_console import readiness, store, validation
from harvey_console.service import App, Error
from harvey_console.transfer import Archive
from .test_import import mapped, sample, edit
from .test_v5 import Base, pilot


def invoice(profile="oracle"):
    return dict(mapped(sample(profile)), control={"EUR":"610"})


class Trial(Base):
    def status(self,b):
        return self.run_as("batch",b)["versioning"]["readiness"]

    def sign(self,b):
        self.run_as("signoff",dict(b,comment="Total checked",reference="C-4"),self.user("finance","auditor"))

    def vault(self):
        path=self.path.parent/"vault"
        path.mkdir()
        self.app.archive=Archive(path,10)
        return self.app.archive

    def test_year_conflict_preserves_total_and_does_not_save_template(self):
        p=invoice()
        b=self.save(p)
        bad=dict(p,cutoff="2026-01-01",context={"year":"2026"},save="Wrong year")
        pre=self.run_as("check",bad)
        self.assertEqual(pre["plan"]["kind"],"year_conflict")
        self.assertEqual(pre["plan"]["conflicts"],[dict(batch=b["id"],year="2025",matched=7)])
        self.deny(409,"import",dict(bad,pin=pre["pin"],confirmed=True,parent=b["id"]))
        self.assertFalse(self.run_as("templates"))
        self.assertEqual(json.loads(next(r["detail"] for r in self.run_as("audit")["rows"]
                                       if r["action"]=="import"))["blocked_by"],"year_conflict")
        valid=dict(bad,context={"year":"2025"})
        self.assertEqual(self.run_as("check",valid)["plan"]["kind"],"analysis")
        latest=self.save(valid,prior=b["id"])
        portfolio=self.run_as("portfolio")
        self.assertEqual(portfolio["active"],[latest["id"]])
        self.assertEqual(portfolio["amounts"],{"EUR":"610"})
        self.assertIn("superseded",self.status(b)["blockers"])

    def test_concurrent_cross_year_previews_only_one_commits(self):
        p=invoice()
        entries=[p,dict(p,cutoff="2026-01-01")]
        requests=[dict(x,pin=self.run_as("check",x)["pin"]) for x in entries]
        def submit(payload):
            try:
                self.run_as("import",payload)
                return 200
            except Error as e:
                return e.status
        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(submit,requests)),[200,409])
        self.assertEqual(self.run_as("portfolio")["amounts"],{"EUR":"610"})

    def test_sap_disagrees_with_declared_year_or_mixes_years(self):
        p=invoice("sap")
        self.deny(400,"check",dict(p,context={"year":"2026"}))
        edit(p,"invoices","51002,2025","51002,2024")
        self.deny(400,"check",p)

    def test_disjoint_new_year_and_reused_invoice_only(self):
        self.save(invoice())
        p=dict(invoice(),context={"year":"2026"})
        for k in p["uploads"]:
            edit(p,k,"45000000","46000000")
        edit(p,"receipts","5500","5600")
        self.assertEqual(self.run_as("check",p)["plan"]["conflicts"][0]["matched"],2)
        edit(p,"invoices","5100","5200")
        self.save(p)
        self.assertEqual(self.run_as("portfolio")["amounts"],{"EUR":"1220"})

    def test_legacy_double_count_is_flagged_without_deletion(self):
        with patch("harvey_console.ledger.year_conflicts",return_value=[]):
            first=self.save(invoice())
            self.save(dict(invoice(),cutoff="2026-01-01"))
        state=self.run_as("portfolio")["readiness"]
        self.assertEqual(len(state["checks"]),2)
        self.assertTrue(all(t["blockers"]["year_collision"] for t in state["checks"]))
        self.deny(409,"signoff",dict(first,comment="sum",reference="a"),self.user("ind","auditor"))
        self.assertEqual(state["amounts"][0]["unsigned"],"1220")

    def test_offsetting_sap_variances_stay_on_hold_after_signoff(self):
        p=invoice("sap")
        edit(p,"invoices",",250,",",270,")
        edit(p,"invoices",",360,",",340,")
        b=self.save(p)
        self.sign(b)
        snap=self.status(b)
        self.assertEqual(snap["blockers"],{"pending":2})
        self.assertEqual(self.run_as("portfolio")["readiness"]["amounts"],
                         [dict(currency="EUR",clear="0",signed_hold="610",unsigned="0")])
        f=self.path.parent/"proof.zip"
        f.write_bytes(self.run_as("export",b)[1])
        with ZipFile(f) as z:
            self.assertEqual(json.loads(z.read("readiness.json")),snap)
            self.assertIn("Batch on hold",z.read("management.html").decode())
        self.assertEqual(validation.verify_bundle(f)[0]["pin"],b["pin"])

    def test_false_clear_contradicts_review_even_with_updated_manifest(self):
        b=self.save(invoice())
        self.sign(b)
        f=self.path.parent/"proof.zip"
        f.write_bytes(self.run_as("export",b)[1])
        with ZipFile(f) as z:
            files={k:z.read(k) for k in z.namelist() if k!="SHA256SUMS"}
        check=json.loads(files["readiness.json"])
        files["readiness.json"]=canonical(dict(check,clear=True,blockers={},issues=[]))
        with ZipFile(f,"w") as z:
            for k,data in files.items():
                z.writestr(k,data)
            z.writestr("SHA256SUMS","".join(sha256(v).hexdigest()+"  "+k+"\n" for k,v in files.items()))
        with self.assertRaises(TableError):
            validation.verify_bundle(f)

    def test_clear_requires_independent_review_and_current_archive(self):
        b=self.save(invoice())
        self.sign(b)
        one,two=self.user("one"),self.user("two")
        self.run_as("assign",dict(b,first="one",second="two"))
        vote=dict(b,task="T0001",outcome="cleared",reason="Checked",reference="F-101")
        self.run_as("vote",vote,one)
        self.assertNotIn("readiness",self.run_as("batch",b,two)["versioning"])
        self.deny(403,"portfolio",{},two)
        self.assertEqual(self.status(b)["blockers"],{"pending":1})
        self.run_as("vote",vote,two)
        self.assertTrue(self.status(b)["clear"])
        vault=self.vault()
        with closing(store.connect(self.path)) as db:
            self.assertEqual(readiness.preflight(db,None)["issues"],["no_independent_archive"])
            vault.flush(db)
            check=readiness.preflight(db,vault)
            self.assertEqual(check["status"],"checks_clear")
            self.assertIsNone(check["approval"])
            self.assertEqual(check["amounts"][0]["clear"],"610")
            self.run_as("list")
            self.assertEqual(readiness.preflight(db,vault)["issues"],["archive_behind"])

    def test_confirmed_and_disputed_exceptions_are_not_clear(self):
        b=self.save(invoice())
        self.sign(b)
        one,two=self.user("one"),self.user("two")
        self.run_as("assign",dict(b,first="one",second="two"))
        vote=dict(b,task="T0001",outcome="confirmed",reason="Reviewed",reference="F-101")
        self.run_as("vote",vote,one)
        self.run_as("vote",dict(vote,outcome="cleared"),two)
        self.assertEqual(self.status(b)["blockers"],{"conflict":1})
        stamp=self.run_as("batch",b)["review"]["items"]["T0001"]["stamp"]
        self.run_as("decide",dict(vote,stamp=stamp),self.user("judge","arbiter"))
        self.assertEqual(self.status(b)["blockers"],{"confirmed":1})

    def test_ack_does_not_close_ticket_and_old_obligation_survives(self):
        p=pilot()
        b=self.save(p)
        alert="S0003-overdue"
        self.run_as("ack",dict(b,alert=alert,note="read"))
        self.assertEqual(self.status(b)["blockers"]["unticketed"],5)
        ticket=dict(b,alert=alert,owner="admin",due="2026-12-31",note="investigate",status="open",version=0)
        self.run_as("ticket",ticket)
        self.assertEqual(self.status(b)["blockers"]["open_tickets"],1)
        new=self.save(dict(p,rules=dict(p["rules"],target=60)),prior=b["id"])
        self.assertEqual(self.status(new)["blockers"]["prior_tickets"],1)
        version=self.run_as("batch",b)["tickets"][alert]["id"]
        self.run_as("ticket",dict(ticket,status="closed",version=version,reference="C-12"))
        self.assertNotIn("prior_tickets",self.status(new)["blockers"])

    def test_stale_archive_interlocks_write_allows_read_and_recovery(self):
        v=self.vault()
        self.run_as("archive")
        v.healthy_at-=100
        p=invoice()
        data=dict(p,pin=self.run_as("check",p)["pin"])
        self.deny(409,"import",data)
        self.assertTrue(self.run_as("state")["archive"]["error"])
        self.assertEqual(len(self.run_as("list")),1)
        self.assertTrue(any('"blocked_by":"archive"' in r["detail"] for r in self.run_as("audit")["rows"]))
        self.run_as("archive")
        self.run_as("import",data)
        self.assertFalse(v.error)
        with self.assertRaises(ValueError):
            App(self.path)

    def test_lost_mount_before_first_scheduler_failure(self):
        v=self.vault()
        self.run_as("archive")
        v.path.rename(v.path.with_name("detached"))
        self.deny(409,"ack",dict(self.b,alert="S0003-overdue",note="not persisted"))
        self.assertFalse(self.run_as("batch",self.b)["actions"])
        self.deny(409,"archive")

    def test_preflight_rejects_unlogged_append_at_same_event_tip(self):
        v=self.vault()
        with closing(store.connect(self.path)) as db:
            v.flush(db)
            db.execute("INSERT INTO actions VALUES(?,?,?,?,?)",(self.b["id"],"S0003-overdue","admin","new",store.utc()))
            with self.assertRaises(ValueError):
                readiness.preflight(db,v)

    def test_empty_workspace_never_passes(self):
        path=self.path.parent/"empty.sqlite3"
        app=App(path,seed_demo=False)
        _,token=app.run("setup",dict(name="local",password=secrets.token_hex(12),key=app.bootstrap))
        self.assertFalse(app.run("list",{},token)[0])
        with closing(store.connect(path)) as db:
            check=readiness.preflight(db,None)
            self.assertIn("no_business_batches",check["issues"])
            self.assertEqual(check["status"],"hold")

    def test_template_revision_bound_to_preview_and_reordered_columns_allowed(self):
        from .test_v5 import transform
        p=invoice()
        self.save(dict(p,save="ERP"))
        template=self.run_as("templates")[0]
        for role in p["uploads"]:
            transform(p,role,lambda rows:"\n".join(",".join(reversed(r.split(","))) for r in rows))
        p.update(template_id=template["id"],cutoff="2025-12-30")
        pre=self.run_as("check",p)
        changed=dict(p,pin=pre["pin"])
        del changed["template_id"]
        self.deny(409,"import",changed)
        b=self.run_as("import",dict(p,pin=pre["pin"]))
        r=self.run_as("batch",b)["report"]
        self.assertEqual(r["template"]["revision"],1)
        self.assertEqual(r["header_pins"],template["header_pins"])

    def test_template_drift_requires_explicit_remapping(self):
        from .test_v5 import transform
        p=invoice()
        self.save(dict(p,save="ERP"))
        t=self.run_as("templates")[0]
        p.update(template_id=t["id"],cutoff="2025-12-30")
        self.deny(409,"check",dict(p,template_id=999))
        self.deny(400,"check",dict(p,template_id=True))
        pre=self.run_as("check",p)
        transform(p,"orders",lambda rows:"\n".join([rows[0]+",SITE"]+[r+",EU" for r in rows[1:]]))
        self.deny(409,"check",p)
        self.deny(409,"import",dict(p,pin=pre["pin"]))
        self.assertEqual(len(self.run_as("templates")),1)
        del p["template_id"]
        self.save(dict(p,save="ERP"))
        self.assertEqual(self.run_as("templates")[0]["revision"],2)
