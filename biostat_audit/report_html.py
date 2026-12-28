"""Offline review view. No external resources, scripts, source text or file names."""
from html import escape

from .qc import TASKS


CSS = """
*{box-sizing:border-box}
:root{--ink:#122c36;--muted:#506670;--sea:#066c63;--edge:#d6e1e3;--bg:#f4f7f7;--mono:ui-monospace,Consolas,monospace}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:1050px;margin:auto;padding:26px 32px 50px}
header,nav,.row,.heading,footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,footer,.heading{justify-content:space-between}
header{margin-bottom:22px}
.brand{font-size:19px;font-weight:700;letter-spacing:-.6px}
.brand b{background:var(--sea);color:white;padding:3px 7px;border-radius:8px;font-size:17px}
.brand span{font-size:15px;font-weight:500;letter-spacing:0;color:var(--muted)}
a{color:var(--sea);font-weight:600;font-size:14px;text-underline-offset:4px}
.hero{padding:26px 30px 22px;border-radius:16px;background:#102f39;color:white}
.eyebrow,dt,.tag{font:600 12px/1.5 var(--mono);letter-spacing:1px;text-transform:uppercase}
.eyebrow{color:#91e5cf}
h1,h2,h3,p,dl,dd{margin:0}
h1{font-size:clamp(26px,4vw,38px);line-height:1.18;letter-spacing:-1.2px;margin:8px 0}
.hero p{color:#d3e8eb;font-size:15px}
.stats{display:grid;grid-template-columns:repeat(4,1fr);margin-top:22px;border-top:1px solid #456169;padding-top:16px}
.stats div{display:flex;flex-direction:column;gap:3px}
.stats b{font:600 24px/1.3 var(--mono)}
.stats span{color:#c5dde1;font-size:14px}
.heading{margin:28px 0 12px;gap:5px}
h2{font-size:21px;letter-spacing:-.5px}
h3{font-size:17px;line-height:1.4;margin:10px 0 5px}
.small,.location,dt,footer{font-size:13px;color:var(--muted)}
.location,code{font-family:var(--mono)}
article,.box{padding:18px 22px;background:white;border:1px solid var(--edge);border-radius:12px}
article{margin-bottom:12px;break-inside:avoid}
.tag{padding:3px 9px;border-radius:5px;font-size:11px;letter-spacing:.6px}
.review .tag{color:#8c3910;background:#fff0de}
.context .tag{color:#294d96;background:#eaf0ff}
.caller .tag{color:#09675b;background:#def5ed}
.location{margin-left:auto}
article p,.box p{font-size:15px;color:#3d5560}
label{display:flex;align-items:flex-start;gap:10px;cursor:pointer;font-size:15px}
article label{margin-top:12px;padding-top:11px;border-top:1px solid #e7edef}
input{margin:4px 0 0;flex:none;width:16px;height:16px;accent-color:var(--sea)}
input:checked+span{color:var(--sea);text-decoration:line-through}
.warn{margin:14px 0;background:#fff4e4;color:#853909;padding:12px 16px;border-left:4px solid #d78932}
.box label+label{margin-top:12px}
dl div{display:grid;grid-template-columns:158px minmax(0,1fr);gap:10px;padding:9px 0;border-bottom:1px solid #e7edef}
dl div:last-child{border:0}
dd,dt{font:13px/1.6 var(--mono);letter-spacing:0;text-transform:none}
footer{margin-top:20px}
@media(max-width:670px){
 main{padding:16px}.hero,article,.box{padding:16px}.stats{grid-template-columns:1fr 1fr;gap:14px}
 .location{width:100%;margin:0}dl div{grid-template-columns:1fr;gap:3px}.brand{gap:8px}
}
@media print{
 @page{margin:14mm}main{padding:0}body{background:white;font-size:11pt}nav,footer a{display:none}
 .hero{background:white;border:1px solid var(--edge);padding:12px}
 .hero,.hero p,.stats span,.eyebrow{color:var(--ink)}
 h2,.heading{break-after:avoid}.box,article{padding:12px}label,dl div{break-inside:avoid}
}
"""


def esc(value):
    return escape(str(value), quote=True)


def location(row):
    bits = [f'File {row["file_index"]}']
    if "hunk_index" in row:
        bits.append(f'Hunk {row["hunk_index"]}')
    for side in ("old", "new"):
        if row.get(side+"_line"):
            bits.append(f"{side} {row[side+'_line']}")
    return esc(" · ".join(bits))


def check(text):
    return f'<label><input type="checkbox" autocomplete="off"><span>{esc(text)}</span></label>'


def card(kind, tag, title, body, row, task):
    return (f'<article class="{kind}"><div class="row"><span class="tag">{esc(tag)}</span>'
            f'<span class="location">{location(row)}</span></div><h3>{esc(title)}</h3>'
            f'<p>{esc(body)}</p>{check(task)}</article>')


def html_report(report):
    rows = report["observations"]
    callers = [s for s in report["boundary_recovery"] if s.get("caller_verified") is False]
    review = sum(o["status"] == "review" for o in rows)
    missing = report["hunks"] - report["parsed_hunks"]
    if missing:
        title = "Incomplete coverage"
    elif review:
        title = "Changes need review"
    elif report["attention_required"]:
        title = "Context needs review"
    elif report.get("suppressed"):
        title = "No open findings after suppression"
    else:
        title = "No flagged changes"
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        'style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f'<title>Harvey · {title}</title><style>{CSS}</style></head><body><main id="top">',
        '<header><div class="brand row"><b aria-hidden="true">H</b>Harvey<span>Biostat Diff Audit</span></div>',
        '<nav><a href="#work">Review</a><a href="#qc">QC checklist</a><a href="#evidence">Evidence</a></nav></header>',
        '<section class="hero"><div class="eyebrow">Advisory review · Scanner output</div>',
        f'<h1>{title}</h1><p>Keep this report separate from blind review materials. '
        'Record decisions in your controlled review record.</p><div class="stats">',
    ]
    for value, caption in ((review, "Review findings"), (len(rows)-review, "Context requests"),
                           (len(callers), "Caller checks"),
                           (f'{report["parsed_hunks"]}/{report["hunks"]}', "Parsed hunks")):
        parts.append(f'<div><b>{esc(value)}</b><span>{caption}</span></div>')
    parts.append('</div></section>')
    if report.get("suppressed") or report.get("expired_waivers"):
        parts.append(f'<p class="warn">Suppressed findings · {len(report.get("suppressed", []))} '
                     f'&nbsp; Expired waivers · {len(report.get("expired_waivers", []))}. '
                     'See the private JSON report for details.</p>')
    if missing:
        parts.append(f'<p class="warn"><strong>Unparsed hunks · {missing}</strong> &nbsp;'
                     'Inspect both complete revisions before drawing a conclusion.</p>')
    parts.append('<div class="heading" id="work"><h2>Review queue</h2>'
                 '<span class="small">Temporary checks only. Changes are not saved.</span></div>')
    for n, item in enumerate(rows, 1):
        kind = "review" if item["status"] == "review" else "context"
        status = item["priority"]+" priority" if kind == "review" else "Needs context"
        parts.append(card(kind, f'{n:02d} · {item["rule"]} · {status}', item["summary"], item["question"],
                          item, TASKS[item["rule"]]))
    for row in callers:
        peers = row.get("supporting_hunks", [])
        message = "Confirm the enclosing call in both revisions."
        if peers:
            message += " Compare supporting hunks " + ", ".join(map(str, peers)) + "."
        parts.append(card("caller", "Caller unverified", row.get("evidence", row["method"]).replace("-", " ").capitalize(),
                          message, row, row.get("qc_check", "Inspect the omitted context.")))
    if not (rows or callers):
        parts.append('<div class="box">No observations or pending caller checks. '
                     'Review unsupported changes separately. This result gives no automatic approval.</div>')
    parts.append('<div class="heading" id="qc"><h2>QC checklist</h2></div><div class="box">')
    parts.append(check("Confirm both revisions, the analysis plan and the input and policy digests."))
    if report["recovered_hunks"]:
        parts.append(check("Inspect all recovered boundaries in the complete functions."))
    if missing:
        parts.append(check("Resolve unparsed hunks before sign-off."))
    if report.get("moved_tests"):
        parts.append(check("Verify fixture scope and execution order in moved tests."))
    parts.append(check("Record unresolved issues and the independent reviewer's disposition."))
    parts.append('<p class="small" style="margin-top:16px">For all evidence-specific checks and a sign-off '
                 'template, use the Markdown QC checklist.</p></div>')
    parts.append('<div class="heading" id="evidence"><h2>Evidence</h2>'
                 '<span class="small">No source paths or snippets shown</span></div><div class="box"><dl>')
    for name, value in (("UTC", report["created_utc"]), ("Status", report["status"]),
                        ("Attention required", "yes" if report["attention_required"] else "no"),
                        ("Files", report["files"]), ("Recovered hunks", report["recovered_hunks"]),
                        ("Ruleset", report["ruleset"]), ("Parser", report["context_mode"]),
                        ("Preset", report.get("preset") or "default"),
                        ("Patch SHA-256", report["patch_sha256"]), ("Policy SHA-256", report["policy_sha256"]),
                        ("After SHA-256", report.get("after_sha256")),
                        ("Base commit", report.get("comparison", {}).get("base_commit")),
                        ("Head commit", report.get("comparison", {}).get("head_commit"))):
        if value is not None:
            parts.append(f'<div><dt>{esc(name)}</dt><dd>{esc(value)}</dd></div>')
    parts.append('</dl></div><footer>Harvey · Experimental · Advisory only'
                 '<a href="#top">Back to top</a></footer></main></body></html>')
    return "\n".join(parts)
