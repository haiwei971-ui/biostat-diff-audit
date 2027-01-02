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
def launch(folder):
    proc=subprocess.Popen([sys.executable,"-I",str(APP),"--no-browser","--port","0","--data",str(folder)],
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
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
            headers=api("inspect",s)
            s["mapping"]={k:x["hints"] for k,x in headers.items()}
            pre=api("check",s)
            assert pre["delivery"]["scored"]==2
            if shutil.which("node"):
                fixture=dict(version=state["version"],me=me,batches=batches,data=data,headers=headers,
                             logs=api("audit"),check=pre,pending=s)
                subprocess.run(["node",str(SRC/"tests/ui.cjs")],input=json.dumps(fixture),text=True,check=True)
            imported=api("import",dict(s,pin=pre["pin"],save="SAP pilot"))
            assert len(api("list"))==2
            with ZipFile(io.BytesIO(api("export",imported,raw=True))) as z:
                assert z.testzip() is None and hashlib.sha256(z.read("report.json")).hexdigest()==pre["pin"]
            log=Path(root)/"audit.json"
            log.write_bytes(api("logfile",raw=True))
            api("logout")
        cli=[sys.executable,"-I",str(APP),"--data",str(folder)]
        saved=json.loads(subprocess.check_output(cli+["--verify-file",str(log)]))
        assert saved["count"]==json.loads(log.read_text())["count"]
        with launch(folder) as (api,key):
            assert not key
            api("login",cred)
            assert api("list")[0]["pin"]==imported["pin"]
            api("logout")
        restore=Path(root)/"restore"
        restore.mkdir(mode=0o700)
        expected=json.loads(subprocess.check_output(cli+["--verify"]))
        subprocess.check_output(cli+["--backup",str(restore/"review.sqlite3")])
        with launch(restore) as (api,key):
            assert not key
            api("login",cred)
            assert api("list")[0]["pin"]==imported["pin"]
            assert api("audit")["count"]>expected["count"]
        print("Packaged run OK: static files, setup, import, exports, log verification, restart, backup and restore")


if __name__=="__main__":
    main()
