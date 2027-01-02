"""Isolated real loopback HTTP workload. All identities and keys are short-lived fixtures."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import argparse
import http.client
import json
from math import ceil
from pathlib import Path
import threading
import time

from harvey_console import recovery, store, VERSION
from harvey_console.server import Local
from harvey_console.transfer import Archive
from . import test_ops as fixtures


def expect(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(seconds, pause=.18):
    expect(fixtures.jwt is not None,"Enterprise dependencies required")
    f=fixtures.Identity()
    f.setUp()
    root=f.app.path.parent
    work=root/"data"
    work.mkdir(mode=0o700)
    f.app.path=f.app.path.rename(work/"review.sqlite3")
    archive=root/"archive"
    archive.mkdir()
    vault=Archive(archive,10)
    f.app.archive=vault
    server=Local(f.app,0)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    vault.start(f.app.path)
    thread.start()

    def post(name,op,data=None,token=None,want=200):
        assertion=token or f.assertion(name)
        start=time.monotonic()
        with closing(http.client.HTTPConnection(*server.server_address,timeout=30)) as conn:
            conn.request("POST","/api/"+op,json.dumps(data or {}),headers={
                "Origin":server.origin,"Host":server.host,"X-Actor":name,"X-Harvey":"1",
                "X-Harvey-Identity":assertion,"Content-Type":"application/json"})
            response=conn.getresponse()
            raw=response.read()
            expect(response.getheader("Set-Cookie") is None,"Unexpected gateway cookie")
            expect(response.getheader("Cache-Control")=="no-store","Cache policy mismatch")
            if want is not None:
                expect(response.status==want,f"{op} expected {want}, received {response.status}")
            return response.status,json.loads(raw),(time.monotonic()-start)*1000

    def exercise():
        first=post("buyer","drop")[1]
        barrier=threading.Barrier(6)
        def send(_):
            barrier.wait(timeout=10)
            return post("buyer","drop",dict(pin=first["pin"]),want=None)
        with ThreadPoolExecutor(max_workers=6) as pool:
            submissions=list(pool.map(send,range(6)))
            expect(sorted(x[0] for x in submissions)==[200]+[409]*5,"Expected exactly one committed delivery")
            batch=next(r[1] for r in submissions if r[0]==200)
            post("admin","assign",dict(batch,first="one",second="two"))
            vote=dict(batch,task="T0001",outcome="cleared",reason="Synthetic exercise",reference="TEST-01")
            votes=list(pool.map(lambda n:post(n,"vote",vote,want=None),("one","one","two","two")))
            expect(sorted(r[0] for r in votes)==[200,200,409,409],"Repeated votes accepted")
            post("auditor","signoff",dict(batch,reference="TEST-02",comment="EUR 610 synthetic"))
            expect(post("auditor","portfolio")[1]["readiness"]["amounts"][0]["clear"]=="610","Totals mismatch")
            post("one","pilot",want=403)
            post("buyer","pilot",want=403)
            post("judge","pilot",want=403)
            post("two","state",token=f.assertion("two",org="OTHER"),want=401)
            token=f.assertion("buyer")
            def enabled(flag):
                f.data["people"][1]["enabled"]=flag
                path=root/"next.json"
                path.write_text(json.dumps(f.data),encoding="utf8")
                path.replace(f.directory)
            enabled(False)
            post("buyer","list",token=token,want=401)
            post("admin","state")
            enabled(True)
            post("buyer","list")
            start=time.monotonic()
            def read(name):
                deadline=0
                timings=[]
                while not timings or time.monotonic()-start<seconds:
                    if time.monotonic()>=deadline:
                        auth=f.assertion(name)
                        deadline=time.monotonic()+60
                    op=("list","batch","state")[len(timings)%3]
                    status,data,ms=post(name,op,batch if op=="batch" else {},auth)
                    if op=="batch":
                        expect(data["report"]["control"]["totals"][0]["gross"]=="610","Readback mismatch")
                    elif op=="list":
                        expect(len(data)==1 and data[0]["pin"]==batch["pin"],"Cross-batch drift")
                    else:
                        expect(data["user"]["name"]==name,"Unexpected actor")
                    timings.append(ms)
                    if seconds:
                        time.sleep(pause)
                return timings
            groups=list(pool.map(read,("admin","buyer","one","two","auditor","judge")))
            elapsed=time.monotonic()-start
        times=sorted(ms for group in groups for ms in group)
        screen=post("auditor","pilot")[1]
        expect(screen["sample_batches"]==1 and screen["approval"] is None,"Demo treated as real")
        expect(not vault.error,"Archive scheduler failed")
        return dict(version=VERSION,synthetic=True,clients=6,seconds=round(elapsed,2),read_requests=len(times),
                    unexpected_responses=0,p50_ms=round(times[ceil(.5*len(times))-1],2),
                    p95_ms=round(times[ceil(.95*len(times))-1],2),max_ms=round(times[-1],2),
                    committed_imports=1,duplicate_imports_blocked=5,accepted_votes=2,duplicate_votes_blocked=2,
                    permission_denials=3,disabled_principal_rejected=True,wrong_org_rejected=True)

    try:
        try:
            result=exercise()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
            vault.close(f.app.path)
        with closing(store.connect(f.app.path)) as db:
            events=store.verify(db)
            expect(vault.check(db,True)["count"]==events["count"],"Incomplete checkpoint")
            expect(db.execute("SELECT COUNT(*) FROM votes").fetchone()[0]==2,"Vote multiplicity")
            expect(db.execute("SELECT COUNT(*) FROM batches").fetchone()[0]==1,"Duplicate persisted")
            expect(db.execute("SELECT COUNT(*) FROM events WHERE action='drop' AND result='failed'").fetchone()[0]==5,
                   "Missing denied-import audit events")
        path=root/"copy.sqlite3"
        saved=recovery.backup(f.app.path,path,vault)
        drill=recovery.drill(path,saved["sha256"],vault)
        expect(saved["audit"]==drill["audit"] and drill["sessions"]==0,"Restore mismatch")
        return dict(result,checkpoints=len(list(archive.glob("anchor-*.json"))),
                    audit_events=drill["audit"]["count"],restore=drill["status"],approval=None)
    finally:
        f.doCleanups()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--seconds",type=int,default=30)
    args=parser.parse_args()
    if not 0<=args.seconds<=3600:
        parser.error("choose 0..3600 seconds per run")
    print(json.dumps(run(args.seconds),indent=2))
