"""Run the delivered zipapp in temporary storage. Never print login or setup secrets."""
from contextlib import closing, contextmanager
import hashlib
import http.client
import io
import json
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
from zipfile import ZipFile
from .test_import import sample

SRC=Path(__file__).resolve().parents[1]
APP=SRC.parent/"Harvey-Review.pyz"


@contextmanager
def launch(folder,*extra):
    proc=subprocess.Popen([sys.executable,"-I",str(APP),"--no-browser","--port","0","--data",str(folder),*extra],
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf8")
    try:
        for line in proc.stdout:
            current=re.search(r"http://(127[.]0[.]0[.]1:[0-9]+)/(.+)?",line.strip())
            if current:
                break
        else:
            raise RuntimeError(proc.stderr.read())
        host,setup=current.groups()
        auth={}
        def call(op=None,data=None,static=None,raw=False):
            with closing(http.client.HTTPConnection(host,timeout=10)) as c:
                if static:
                    c.request("GET",static)
                else:
                    c.request("POST","/api/"+op,json.dumps(data or {}),headers={
                        "Origin":"http://"+host,"Content-Type":"application/json","X-Harvey":"1",**auth})
                r=c.getresponse()
                b=r.read()
                if r.status!=200:
                    raise ValueError((op,r.status,b[:200]))
                if r.getheader("Set-Cookie"):
                    auth["Cookie"]=r.getheader("Set-Cookie").split(";")[0]
                    auth["X-Actor"]=json.loads(b).get("name","-")
                return b if static or raw else json.loads(b)
        call.origin="http://"+host
        yield call,setup and setup.split("=",1)[-1]
    finally:
        if sys.platform!="win32":
            proc.send_signal(signal.SIGINT)
        else:
            proc.terminate()
        proc.communicate(timeout=10)


def main():
    with tempfile.TemporaryDirectory() as root:
        folder=Path(root)/"db"
        cred=dict(name="local_admin",password=secrets.token_urlsafe(18))
        with launch(folder) as (api,key):
            for url in ("/","/app.js","/app.css"):
                assert api(static=url)==(SRC/"harvey_console"/"static"/(url[1:] or "index.html")).read_bytes()
            state=api("state")
            assert state["setup"] and key
            me=api("setup",dict(**cred,key=key))
            batches=api("list")
            data=api("batch",batches[0])
            assert len(data["report"]["tasks"])==7
            s=sample("sap")
            s["control"]={"EUR":"610"}
            headers=api("inspect",s)
            s["mapping"]={k:x["hints"] for k,x in headers.items()}
            pre=api("check",s)
            assert pre["delivery"]["scored"]==2
            if shutil.which("node"):
                fixture=dict(state=state,pilot=api("pilot"),portfolio=api("portfolio"),version=state["version"],me=me,batches=batches,data=data,headers=headers,
                             logs=api("audit"),check=pre,pending=s)
                subprocess.run(["node",str(SRC/"tests/ui.cjs")],input=json.dumps(fixture),text=True,check=True)
            imported=api("import",dict(s,pin=pre["pin"],save="SAP pilot"))
            assert len(api("list"))==2
            assert api("portfolio")["amounts"]=={"EUR":"610"}
            assert api("check",s)["plan"]["kind"]=="duplicate"
            evidence=Path(root)/"proof.zip"
            evidence.write_bytes(api("export",imported,raw=True))
            with ZipFile(evidence) as z:
                assert z.testzip() is None and hashlib.sha256(z.read("report.json")).hexdigest()==pre["pin"]
            log=Path(root)/"audit.json"
            log.write_bytes(api("logfile",raw=True))
            api("logout")
        cli=[sys.executable,"-I",str(APP),"--data",str(folder)]
        preflight=subprocess.run(cli+["--preflight"],capture_output=True,check=False)
        assert preflight.returncode==1
        result=json.loads(preflight.stdout)
        assert result["status"]=="hold" and result["approval"] is None
        assert result["amounts"][0]["unsigned"]=="610" and "no_independent_archive" in result["issues"]
        empty=Path(root)/"clean"
        vault=Path(root)/"archive"
        vault.mkdir()
        clean=[sys.executable,"-I",str(APP),"--data",str(empty)]
        assert subprocess.run(clean+["--preflight"],capture_output=True).returncode==2 and not empty.exists()
        with launch(empty,"--no-demo","--archive",str(vault)) as (api,key):
            assert not api("state")["seed_demo"]
            api("setup",dict(**cred,key=key))
            assert api("list")==[]
            api("archive")
        assert subprocess.run(clean+["--preflight"],capture_output=True).returncode==2
        assert subprocess.run(clean+["--verify"],capture_output=True).returncode!=0
        state=subprocess.run(clean+["--archive",str(vault),"--preflight"],capture_output=True)
        assert state.returncode==1 and "no_business_batches" in json.loads(state.stdout)["issues"]
        with launch(empty,"--archive",str(vault)) as (api,key):
            api("login",cred)
            c=api("check",s)
            row=api("import",dict(s,pin=c["pin"]))
            accounts={name:secrets.token_urlsafe(16) for name in ["first","second","finance"]}
            for name,password in accounts.items():
                api("create",dict(name=name,password=password,role="auditor" if name=="finance" else "reviewer"))
            api("assign",dict(row,first="first",second="second"))
            api("logout")
            for name,password in accounts.items():
                api("login",dict(name=name,password=password))
                api("change",dict(current=password,password=secrets.token_urlsafe(16)))
                if name=="finance":
                    api("signoff",dict(row,reference="trial",comment="Control totals checked"))
                else:
                    api("vote",dict(row,task="T0001",outcome="cleared",reference="trial",reason="Synthetic test"))
                api("logout")
        if sys.platform!="win32":
            # Graceful close writes a final checkpoint after the last audit event.
            before=hashlib.sha256((empty/"review.sqlite3").read_bytes()).digest()
            result=json.loads(subprocess.check_output(clean+["--archive",str(vault),"--preflight"]))
            assert result["status"]=="checks_clear" and result["amounts"][0]["clear"]=="610"
            assert result["approval"] is None and result["audit"]["count"]==result["archived_events"]
            assert before==hashlib.sha256((empty/"review.sqlite3").read_bytes()).digest()
        assert subprocess.check_output(cli+["--verify-bundle",str(evidence),"--pin",pre["pin"],"--digest",hashlib.sha256(evidence.read_bytes()).hexdigest()]).decode().strip()==pre["pin"]
        folder_q=Path(root)/"holdout"
        receipt=subprocess.check_output(cli+["--register",str(evidence),"--precision","90","--recall","80",
                                             "--out",str(folder_q)]).decode().strip()
        scores=json.loads(subprocess.check_output(cli+["--score",str(folder_q/"sealed.json"),"--pin",receipt,
                                                        "--labels",str(folder_q/"blind.csv")]))
        assert scores["approval"] is None and scores["by_category"]["late"]["missing"]==2
        assert scores["by_category"]["late"]["recall_pct"] is None
        saved=json.loads(subprocess.check_output(cli+["--verify-file",str(log)]))
        assert saved["count"]==json.loads(log.read_text(encoding="utf8"))["count"]
        with launch(folder) as (api,key):
            assert not key
            api("login",cred)
            assert api("list")[0]["pin"]==imported["pin"]
            api("logout")
        restore=Path(root)/"restore"
        restore.mkdir(mode=0o700)
        expected=json.loads(subprocess.check_output(cli+["--verify"]))
        subprocess.check_output(cli+["--backup",str(restore/"review.sqlite3")])
        snapshot=(restore/"review.sqlite3").read_bytes()
        denied=subprocess.run(cli+["--backup",str(restore/"review.sqlite3")],capture_output=True)
        assert denied.returncode!=0 and (restore/"review.sqlite3").read_bytes()==snapshot
        with launch(restore) as (api,key):
            assert not key
            api("login",cred)
            assert api("list")[0]["pin"]==imported["pin"]
            assert api("audit")["count"]>expected["count"]
        print("Packaged run OK: static, login, import, duplicate, portfolio, evidence, registration, blind score, audit, restart, preflight, no-demo, archive binding, backup, no overwrite, restore")


if __name__=="__main__":
    main()
