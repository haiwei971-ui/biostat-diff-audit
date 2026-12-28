"""Drive only invented ballots and toy patches in an isolated headless browser."""
import base64
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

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
            result = subprocess.run(["google-chrome", "--headless", "--disable-background-networking",
                                     "--disable-gpu", "--user-data-dir=" + str(root / ("profile-"+role)),
                                     "--window-size=" + ("390,844" if role == "B" else "1400,920"),
                                     "--virtual-time-budget=4500", "--dump-dom", file.as_uri()],
                                    check=True, capture_output=True, timeout=45)
            require(f"<body>p8-ui-ok-{role}</body>".encode() in result.stdout,
                    "Browser check failed " + role + " " + result.stdout.decode(errors="replace")[-165:])
            print("Browser draft, validation and export passed", role)


if __name__ == "__main__":
    main()
