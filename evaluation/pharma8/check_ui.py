"""Drive only invented ballots and toy patches in an isolated headless browser."""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import time

from .guard import require
from .pack import render

HARNESS = r"""
(async()=>{
 const ok=(condition,id)=>{if(!condition)throw Error(id)};
 const fire=(id,val)=>{$(id).value=val;$(id).dispatchEvent(new Event('input'))};
 const file=(id,data)=>Object.defineProperty($(id),'files',{configurable:true,value:[new File([JSON.stringify(data)],'test.json')]});
 window.confirm=()=>true;
 let captured;
 URL.createObjectURL=b=>{captured=b;return 'blob:test'};
 HTMLAnchorElement.prototype.click=()=>{};
 if(role==='C'){
  ok(!$('cases').disabled&&!$('workspace').offsetWidth,'premature access');
  file('cases',{manifest:'test-only',tokens:['toy-2','toy-1']});
  await $('cases').onchange()
 }
 ok($('rules').rows.length===15&&$('finish').disabled,'initial state');
 ok(!document.querySelector('img')&&$('diff').textContent.includes('</script>'),'encoding');
 ok(document.documentElement.scrollWidth<=innerWidth,'horizontal overflow');
 fire('who','demo-'+role);
 $('advance').click();ok($('bar').value===0,'unreviewed');
 document.querySelector('input[name="BSA-03"][value="review"]').click();
 $('quiet').click();fire('reason','synthetic A');
 start=performance.now()-2000;
 $('advance').click();ok($('bar').value===1,'first confirmation');
 $('save').click();const draft=JSON.parse(await captured.text());
 ok(!draft.complete&&draft.decisions[0].labels['BSA-03']==='review','draft');
 file('load',{...draft,role:'other'});await $('load').onchange();
 ok($('msg').textContent.includes('失败')&&$('bar').value===1,'foreign ballot');
 file('load',draft);await $('load').onchange();
 ok($('msg').textContent.includes('恢复')&&$('finish').disabled,'resume');
 $('quiet').click();fire('reason','synthetic B');start=performance.now()-2000;
 $('advance').click();ok(!$('finish').disabled,'complete');
 $('finish').click();const doc=JSON.parse(await captured.text());
 ok(doc.complete&&doc.decisions.length===2&&doc.decisions.every(d=>d.seconds>0&&
    !('confirmed' in d)&&Object.keys(d.labels).length===15),'export');
 document.body.replaceChildren('p8-ui-ok-'+role);
})().catch(e=>document.body.replaceChildren('p8-ui-error-'+e.message))
""".replace("</script>", r"<\/script>")


def exercise(file, role, profile):
    # --dump-dom can finish before an asynchronous File.text() or Blob.text().
    # Use a private pipe to this test process only, never a debugging port.
    args = ["bash", "-c", 'exec google-chrome "$@" 3<&0 4>&1 </dev/null >/dev/null',
            "p8-synthetic", "--headless", "--disable-background-networking",
            "--disable-gpu", "--no-first-run", "--user-data-dir=" + str(profile),
            "--window-size=" + ("390,844" if role == "B" else "1400,920"),
            "--remote-debugging-pipe", "about:blank"]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as chrome:
        deadline = time.monotonic() + 35
        pending = bytearray()
        serial = 0

        def command(method, params, session=None):
            nonlocal serial
            serial += 1
            request = dict(id=serial, method=method, params=params)
            if session:
                request["sessionId"] = session
            chrome.stdin.write(json.dumps(request).encode() + b"\0")
            chrome.stdin.flush()
            while True:
                while 0 not in pending:
                    left = deadline - time.monotonic()
                    require(left > 0 and select.select([chrome.stdout], [], [], left)[0], "Chrome timed out")
                    chunk = os.read(chrome.stdout.fileno(), 65536)
                    require(chunk, "Chrome closed its test pipe")
                    pending.extend(chunk)
                end = pending.index(0)
                reply = json.loads(pending[:end])
                del pending[:end+1]
                if reply.get("id") == serial:
                    require("error" not in reply, "Chrome rejected " + method + " " + str(reply.get("error")))
                    return reply["result"]

        try:
            tab = command("Target.createTarget", {"url": "about:blank"})
            session = command("Target.attachToTarget", dict(targetId=tab["targetId"], flatten=True))["sessionId"]
            nav = command("Page.navigate", dict(url=file.as_uri()), session)
            require("errorText" not in nav, "Cannot load the synthetic review page")
            while time.monotonic() < deadline:
                value = command("Runtime.evaluate", dict(
                    expression="document.body?.childNodes.length === 1 ? document.body.textContent : ''",
                    returnByValue=True), session)["result"].get("value", "")
                if value == "p8-ui-ok-" + role:
                    return
                require(not value.startswith("p8-ui-error-"), "Browser check failed " + role + " " + value)
                time.sleep(0.08)
            raise ValueError("No browser completion marker for " + role)
        finally:
            chrome.stdin.close()
            try:
                chrome.wait(timeout=4)
            except subprocess.TimeoutExpired:
                chrome.kill()
                chrome.wait()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for role in "ABC":
            body = '@@ -1 +1 @@\n-old()\n+new()\n # </script><img src="blocked">'
            page = render(role, "test-only", [("toy-1", body), ("toy-2", body)])
            code = page.split("<script>")[1].split("</script>")[0]
            def pin(script):
                return base64.b64encode(sha256(script.encode()).digest()).decode()
            page = page.replace(code, code + HARNESS).replace(pin(code), pin(code + HARNESS))
            file = root / (role + ".html")
            file.write_text(page, encoding="utf8")
            exercise(file, role, root / ("profile-"+role))
            print("Browser draft, validation and export passed", role)


if __name__ == "__main__":
    main()
