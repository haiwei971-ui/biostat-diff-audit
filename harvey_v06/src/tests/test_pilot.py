"""Recovery, external evidence and signed gateway controls for the enterprise pilot."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

from harvey_console import store, recovery, pilot
from harvey_console.identity import Gateway
from harvey_console.service import Error
from harvey_console.transfer import Archive
from .test_v5 import Base
from .test_preflight import invoice
from . import test_ops as fixtures
from . import enterprise
from .packaged import APP


def put(path,body):
    nextfile=path.with_suffix(".tmp")
    nextfile.write_text(json.dumps(body),encoding="utf8")
    nextfile.replace(path)


class Restore(Base):
    def setUp(self):
        super().setUp()
        self.root=self.path.parent
        self.a=self.root/"vault"
        self.a.mkdir()
        self.archive=Archive(self.a)
        self.app.archive=self.archive
        self.copy=self.root/"copy.db"

    def savepoint(self):
        return recovery.backup(self.path,self.copy,self.archive)

    def test_snapshot_matches_later_flush_and_removes_sessions(self):
        self.save(invoice())
        receipt=self.savepoint()
        with closing(store.connect(self.path)) as db:
            self.assertTrue(db.execute("SELECT count(*) FROM sessions").fetchone()[0])
            self.assertEqual(receipt["audit"],store.verify(db))
            self.archive.flush(db)
            self.assertEqual(db.execute("SELECT action FROM events ORDER BY seq DESC LIMIT 1").fetchone()[0],"backup_request")
        before=self.copy.read_bytes()
        out=recovery.drill(self.copy,receipt["sha256"],self.archive)
        self.assertEqual(out["sessions"],0)
        self.assertEqual(out["active_batches"],1)
        self.assertEqual(out["held_batches"],1)
        self.assertIsNone(out["approval"])
        self.assertEqual(out["audit"],receipt["audit"])
        self.assertEqual(before,self.copy.read_bytes())

    def test_stale_backup_refused_after_new_checkpoint(self):
        receipt=self.savepoint()
        self.run_as("list")
        self.run_as("archive")
        with self.assertRaises(ValueError):
            recovery.drill(self.copy,receipt["sha256"],self.archive)

    def test_no_overwrite_no_missing_vault_and_no_co_location(self):
        receipt=self.savepoint()
        with self.assertRaises(ValueError):
            self.savepoint()
        self.assertEqual(recovery.file_hash(self.copy),receipt["sha256"])
        with self.assertRaises(ValueError):
            recovery.backup(self.path,self.root/"second",None)
        with self.assertRaises(ValueError):
            recovery.backup(self.path,self.a/"bad",self.archive)
        self.assertFalse((self.root/"second").exists())

    def test_bad_digest_wrong_vault_journal_and_missing_checkpoint(self):
        r=self.savepoint()
        with self.assertRaises(ValueError):
            recovery.drill(self.copy,"0"*64,self.archive)
        with self.assertRaises(ValueError):
            recovery.drill(self.copy,r["sha256"],None)
        new=self.root/"unrelated"
        new.mkdir()
        with self.assertRaises(ValueError):
            recovery.drill(self.copy,r["sha256"],Archive(new))
        (self.root/"copy.db-wal").touch()
        with self.assertRaises(ValueError):
            recovery.drill(self.copy,r["sha256"],self.archive)

    def test_refuse_session_bearing_copy_even_if_digest_matches(self):
        self.savepoint()
        unsafe=self.root/"unsafe.db"
        shutil.copyfile(self.path,unsafe)
        with self.assertRaisesRegex(ValueError,"会话"):
            recovery.drill(unsafe,recovery.file_hash(unsafe),self.archive)

    def test_admin_auditor_only_and_no_file_identifiers_in_dashboard(self):
        self.save(invoice())
        for role in ("analyst","reviewer","arbiter"):
            self.deny(403,"pilot",{},self.user("u"+role,role))
        view=self.run_as("pilot",{},self.user("independent","auditor"))
        self.assertIn("example_input",view["issues"])
        self.assertIn("local_only",view["issues"])
        self.assertEqual(len(view["controls"]),7)
        self.assertNotIn("VENDOR_ID",json.dumps(view))
        self.assertIsNone(view["approval"])

    def test_archive_status_on_dashboard_does_not_mask_integrity_failure(self):
        self.savepoint()
        self.a.rename(self.root/"detached")
        self.assertIn("archive_invalid",self.run_as("pilot")["issues"])
        with closing(store.connect(self.path)) as db:
            with self.assertRaises(OSError):
                pilot.summary(db,self.archive)

    def test_cli_zero_input_never_creates_db(self):
        path=self.root/"missing"
        run=subprocess.run([sys.executable,"-I",str(APP),"--pilot-init",str(self.root/"form"),"--data",str(path)],
                           capture_output=True)
        self.assertEqual(run.returncode,2)
        self.assertFalse(path.exists())


@unittest.skipUnless(fixtures.jwt,"enterprise dependencies required")
class SignedControls(unittest.TestCase):
    setUp=fixtures.Identity.setUp
    call=fixtures.Identity.call
    assertion=fixtures.Identity.assertion

    def test_public_key_overlap_rotation_and_rejection(self):
        prior=self.assertion("admin")
        self.call("admin")
        path=self.gateway.path
        config=json.loads(path.read_bytes())
        key=fixtures.rsa.generate_private_key(public_exponent=65537,key_size=2048)
        (path.parent/"next.pem").write_bytes(key.public_key().public_bytes(
            fixtures.serialization.Encoding.PEM,fixtures.serialization.PublicFormat.SubjectPublicKeyInfo))
        config["keys"]["next"]="next.pem"
        put(path,config)
        self.app.run("state",{},assertion=prior)
        import time
        at=int(time.time())
        fresh=fixtures.jwt.encode(dict(sub="example-admin",org="PILOT",entity="LOCAL",iat=at,exp=at+120,
                    aud=self.gateway.aud,iss=self.gateway.issuer),key,algorithm="RS256",headers={"kid":"next"})
        self.app.run("state",{},assertion=fresh)
        del config["keys"]["example"]
        put(path,config)
        with self.assertRaises(Error):
            self.app.run("state",{},assertion=prior)
        self.app.run("state",{},assertion=fresh)
        with closing(store.connect(self.app.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE action='gateway_keys'").fetchone()[0],3)
            self.assertNotIn(fresh,"".join(r[0] for r in db.execute("SELECT detail FROM events")))

    def test_policy_boundary_not_hot_swappable(self):
        path=self.gateway.path
        config=json.loads(path.read_bytes())
        for change in (dict(issuer="https://other.invalid"),dict(org="OTHER"),dict(directory="missing.json"),
                       dict(audience="other"),dict(keys={})):
            put(path,dict(config,**change))
            with self.assertRaises(Error):
                self.call("admin")

    def test_directory_change_after_freeze_detected(self):
        self.call("admin")
        with closing(store.connect(self.app.path)) as db:
            a=pilot.summary(db,None,gateway=Gateway(self.gateway.path))
            self.assertNotIn("directory_drift",a["issues"])
            self.assertIn("directory_unverified",pilot.summary(db,None)["issues"])
            self.data["people"][1]["enabled"]=False
            put(self.directory,self.data)
            b=pilot.summary(db,None,gateway=Gateway(self.gateway.path))
            self.assertIn("directory_drift",b["issues"])
            self.assertNotEqual(a["snapshot"],b["snapshot"])

    def test_parallel_signed_loopback(self):
        result=enterprise.run(0)
        self.assertEqual(result["read_requests"],6)
        self.assertEqual(result["restore"],"drill_verified")
        self.assertIsNone(result["approval"])


@unittest.skipUnless(fixtures.jwt,"enterprise dependencies required")
class Acceptance(unittest.TestCase):
    call=fixtures.Identity.call
    assertion=fixtures.Identity.assertion

    def setUp(self):
        fixtures.Identity.setUp(self)
        self.root=self.app.path.parent
        self.data_dir=self.root/"data"
        self.data_dir.mkdir(mode=0o700)
        self.app.path=self.app.path.rename(self.data_dir/"review.sqlite3")
        folder=self.root/"vault"
        folder.mkdir()
        self.v=Archive(folder)
        self.app.archive=self.v
        data=self.call("buyer","drop")
        b=self.call("buyer","drop",dict(pin=data["pin"]))
        self.call("admin","assign",dict(b,first="one",second="two"))
        for who in ("one","two"):
            self.call(who,"vote",dict(b,task="T0001",outcome="cleared",reason="training",reference="TEST"))
        self.call("auditor","signoff",dict(b,reference="TEST",comment="training"))
        snap=recovery.backup(self.app.path,self.root/"copy",self.v)
        self.receipt=recovery.drill(self.root/"copy",snap["sha256"],self.v)
        self.db=recovery.connect(self.app.path)
        self.addCleanup(self.db.close)
        self.state=pilot.summary(self.db,self.v,gateway=self.gateway)
        self.folder=self.root/"materials"
        pilot.initialize(self.state,self.folder)
        self.doc=self.folder/"assessment.json"
        self.form=pilot.document(self.doc)

    def complete(self):
        put(self.folder/"drill.json",self.receipt)
        for k,v in self.form["cases"].items():
            v.update(status="pass",owner="buyer",reviewer="auditor",ticket="SYN-"+k,completed_at=store.utc())
            (self.folder/"evidence"/(k+".txt")).write_text("SYNTHETIC-"+k,encoding="utf8")
        put(self.doc,self.form)

    def assess(self,pin=None):
        return pilot.review(self.db,self.state,self.folder,pin)

    def test_incomplete_defaults_and_redacted_report(self):
        result=self.assess()
        self.assertIn("restore_missing",result["issues"])
        self.assertIn("evidence_incomplete",result["issues"])
        self.assertEqual(result["status"],"hold")
        with self.assertRaises(FileExistsError):
            pilot.initialize(self.state,self.folder)
        self.complete()
        html=pilot.html(self.assess())
        for private in ("SYN-ERP","SYNTHETIC-ERP","auditor","buyer","example-admin"):
            self.assertNotIn(private,html)

    def test_missing_or_reused_proofs_block_completion(self):
        self.complete()
        evidence=self.folder/"evidence"
        (evidence/"WEB.txt").unlink()
        shutil.copyfile(evidence/"ERP.txt",evidence/"KPI.txt")
        result={x["id"]:x["gaps"] for x in self.assess()["results"]}
        self.assertIn("reused_evidence",result["ERP"])
        self.assertIn("reused_evidence",result["KPI"])
        self.assertIn("missing_evidence",result["WEB"])

    def test_self_review_bad_role_future_and_missing_case(self):
        self.complete()
        cases=self.form["cases"]
        cases["REV"]["reviewer"]="buyer"
        cases["IAM"]["reviewer"]="one"
        cases["QA"]["completed_at"]="2999-01-01T00:00:00Z"
        put(self.doc,self.form)
        gaps={x["id"]:x["gaps"] for x in self.assess()["results"]}
        for code in ("REV","IAM","QA"):
            self.assertTrue(gaps[code])
        del cases["OPS"]
        put(self.doc,self.form)
        with self.assertRaises(ValueError):
            self.assess()

    def test_external_pin_detects_changed_proof_and_demo_never_clears(self):
        self.complete()
        first=self.assess()
        verified=self.assess(first["dossier_sha256"])
        self.assertEqual(set(verified["issues"]),{"example_input","example_gateway"})
        self.assertEqual(verified["status"],"hold")
        self.assertIsNone(verified["approval"])
        (self.folder/"evidence"/"IAM.txt").write_text("changed",encoding="utf8")
        with self.assertRaises(ValueError):
            self.assess(first["dossier_sha256"])

    def test_ready_is_only_a_document_state(self):
        self.complete()
        # Unit-test the final branch independently of the fixture restrictions, not a pilot pass.
        self.state=dict(self.state,issues=[])
        digest=self.assess()["dossier_sha256"]
        self.assertIn("unconfirmed_pin",self.assess()["issues"])
        reviewed=self.assess(digest)
        self.assertEqual(reviewed["status"],"ready_for_review")
        self.assertIsNone(reviewed["approval"])

    def test_checkpoint_drift_invalidates_materials(self):
        self.complete()
        self.call("admin","list")
        self.state=pilot.summary(self.db,self.v,gateway=self.gateway)
        issues=self.assess()["issues"]
        self.assertIn("snapshot_changed",issues)
        self.assertIn("restore_mismatch",issues)
        self.assertIn("archive_behind",issues)

    def test_cli_end_to_end_hold_and_pin_failure(self):
        self.complete()
        args=[sys.executable,"-I",str(APP),"--data",str(self.data_dir),"--archive",str(self.v.path),
              "--enterprise",str(self.gateway.path),"--pilot-review",str(self.folder)]
        html=self.root/"status.html"
        a=subprocess.run(args+["--out",str(html)],capture_output=True)
        self.assertEqual(a.returncode,1,a.stderr)
        self.assertEqual(json.loads(a.stdout)["status"],"hold")
        self.assertIn("待处理",html.read_text(encoding="utf8"))
        self.assertEqual(subprocess.run(args+["--pin","0"*64],capture_output=True).returncode,2)
        self.assertEqual(subprocess.run(args+["--out",str(html)],capture_output=True).returncode,2)
