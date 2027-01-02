"""Local acceptance dossier. Evidence completeness never represents production authorization."""
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
import re
from . import VERSION, readiness, store
from .core.worklist import unique
from .ledger import fingerprint
from .recovery import binding, require
from .sample_hashes import KNOWN
from .transfer import bounded

SCHEMA="harvey-pilot/1"
CASES={
    "ERP": ("采购与财务","脱敏三单与控制总额","在一个已关账期间按法人、币种、单位核对行数、差额和被排除记录。"),
    "KPI": ("采购绩效","供应商与价格复算","抽查分批交付、未到期和缺失日期。区分价格基准与财务认可的实际节约。"),
    "REV": ("独立复核","双人复核与预警闭环","预登记样本和阈值，核对误报、漏报、裁决、改派和预警重开记录。"),
    "IAM": ("企业 IT","身份与撤权","真实网关验证人员唯一性、离职撤权、密钥轮换、退出及跨组织拒绝。"),
    "WEB": ("业务用户","终端操作","记录受支持的 Mac、Windows 和移动设备实测，含导入、复核、导出和超时。"),
    "OPS": ("运维","并发、稳定性与恢复","在约定负载与时长下复测，登记停机、恢复耗时、数据缺口及告警处置。"),
    "QA": ("质量与合规","用途与记录管理","确认适用范围、变更审批、留存、培训和独立证据保管方式，记录未覆盖项。"),
}
REASONS={
    "no_business_batches":"没有有效业务批次", "batch_blockers":"批次核查未完成",
    "no_independent_archive":"未配置独立归档","no_checkpoint":"缺少首次回执",
    "archive_behind":"独立回执落后于当前事件","archive_invalid":"无法核验独立归档",
    "local_only":"尚未使用企业身份网关","example_gateway":"使用示例网关或试点配置",
    "example_input":"命中内置样例文件摘要","old_batch":"含旧版批次，须在本版重新核验",
    "missing_roles":"未配齐管理、采购、审计、裁决及至少两名复核员",
    "snapshot_changed":"工作区或审计位置已变化","restore_missing":"缺少对应恢复演练凭据",
    "restore_mismatch":"恢复演练与验收快照不符","evidence_incomplete":"验收项目存在缺口",
    "directory_unverified":"尚未核对原企业网关配置与人员目录",
    "directory_drift":"人员、角色或验签密钥已变更，须重新同步后再验收",
    "unconfirmed_pin":"尚未核对独立保存的材料摘要",
}


def summary(db,archive,live=False,gateway=None):
    try:
        state=readiness.preflight(db,archive)
    except (ValueError,OSError,KeyError,TypeError,IndexError):
        if not live or not archive:
            raise
        state=readiness.preflight(db,None)
        state["issues"]=["archive_invalid" if v=="no_independent_archive" else v for v in state["issues"]]
    issues=state["issues"]
    tag=binding(db)
    if tag["mode"]!="gateway":
        issues.append("local_only")
    elif tag["issuer"].split("/")[2].split(":")[0].lower().endswith(".invalid") or tag["scope"]["entity"]=="LOCAL":
        issues.append("example_gateway")
    identity_pin=None
    if gateway:
        require(tag==dict(mode="gateway",scope=gateway.scope,issuer=gateway.issuer,audience=gateway.aud),
                "企业配置与验收库不符")
        people=gateway.principals[0]
        current=sorted((u["name"],u["person"],u["role"]) for u in people if u["enabled"])
        expected=sorted(tuple(r) for r in db.execute("SELECT name,person,role FROM users WHERE enabled=1"))
        prior=db.execute("SELECT detail FROM events WHERE action='gateway_keys' ORDER BY seq DESC LIMIT 1").fetchone()
        identity_pin=fingerprint([gateway.fixed,gateway.key_hashes,people])
        if current!=expected or not prior or json.loads(prior[0])["digest"]!=fingerprint(gateway.key_hashes):
            issues.append("directory_drift")
    elif tag["mode"]=="gateway" and not live:
        issues.append("directory_unverified")
    roles=dict(db.execute("SELECT role,count(*) FROM users WHERE enabled=1 GROUP BY role"))
    if any(roles.get(k,0)<n for k,n in (("admin",1),("analyst",1),("auditor",1),("arbiter",1),("reviewer",2))):
        issues.append("missing_roles")
    known=legacy=0
    for item in state["checks"]:
        report=json.loads(db.execute("SELECT report FROM batches WHERE id=?",(item["batch"],)).fetchone()[0])
        known+=any(s["sha256"] in KNOWN for s in report["sources"].values())
        legacy+=report.get("version")!=VERSION
    if known:
        issues.append("example_input")
    if legacy:
        issues.append("old_batch")
    stamp=dict(version=VERSION,identity=identity_pin,workspace=fingerprint(tag),audit=state["audit"],portfolio=fingerprint(state["checks"]),
               roles=fingerprint([list(r) for r in db.execute("SELECT name,role,person,enabled FROM users ORDER BY name")]))
    return dict(snapshot=stamp,issues=issues,checked_at=state["checked_at"],archived=state["archived_events"],
                active=len(state["checks"]),held=sum(not x["clear"] for x in state["checks"]),
                sample_batches=known,mode=tag["mode"],approval=None)


def describe(state):
    state["reasons"]=[REASONS[k] for k in state["issues"]]
    state["controls"]=[dict(id=k,team=v[0],title=v[1],test=v[2]) for k,v in CASES.items()]
    return state


def initialize(state,folder):
    folder.mkdir(mode=0o700)
    (folder/"evidence").mkdir(mode=0o700)
    forms={k:dict(status="pending",owner="",reviewer="",ticket="",completed_at="") for k in CASES}
    form=dict(schema=SCHEMA,snapshot=state["snapshot"],cases=forms)
    (folder/"assessment.json").write_text(json.dumps(form,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    guide="\n".join(k+" · "+" / ".join(v) for k,v in CASES.items())
    (folder/"checklist.txt").write_text(guide+"\n\n详见程序目录 PILOT.md。独立证据保存在 evidence/项目编号.txt，恢复记录保存在 drill.json。\n",encoding="utf-8")
    return dict(status="initialized",snapshot=state["snapshot"],issues=state["issues"],approval=None)


def document(path):
    return json.loads(bounded(path,1_000_000),object_pairs_hook=unique)


def utc_date(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:[.]\d{1,6})?(?:Z|[+]00:00)",value):
        return False
    try:
        return datetime.fromisoformat(value.replace("Z","+00:00"))<=datetime.now(timezone.utc)
    except ValueError:
        return False


def review(db,state,folder,pin):
    evidence=folder/"evidence"
    require(not folder.is_symlink() and evidence.is_dir() and not evidence.is_symlink(),"验收目录不完整或存在链接")
    form=document(folder/"assessment.json")
    require(set(form)=={"schema","snapshot","cases"} and form["schema"]==SCHEMA and
            set(form["cases"])==set(CASES),"验收表结构或项目不完整")
    issues=list(state["issues"])
    if form["snapshot"]!=state["snapshot"]:
        issues.append("snapshot_changed")
    users=dict(db.execute("SELECT name,role FROM users WHERE enabled=1"))
    hashes={}
    results=[]
    for key in CASES:
        row=form["cases"][key]
        require(set(row)=={"status","owner","reviewer","ticket","completed_at"} and
                all(isinstance(v,str) for v in row.values()) and row["status"] in {"pass","fail","blocked","pending"},
                "验收记录字段或状态无效")
        reasons=[]
        if row["status"]!="pass":
            reasons.append(row["status"])
        else:
            if row["owner"] not in users or users.get(row["reviewer"]) not in {"auditor","admin"} or row["owner"]==row["reviewer"]:
                reasons.append("independent_review_required")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{2,95}",row["ticket"]) or not utc_date(row["completed_at"]):
                reasons.append("bad_reference_or_time")
        path=evidence/(key+".txt")
        if path.is_symlink():
            raise ValueError("不允许证据文件链接")
        if path.exists():
            raw=bounded(path,1_000_000)
            require(raw.decode("utf-8-sig").strip(),"证据文件为空")
            hashes[key]=sha256(raw).hexdigest()
        elif row["status"]=="pass":
            reasons.append("missing_evidence")
        results.append(dict(id=key,declared=row["status"],gaps=reasons))
    for item in results:
        if item["id"] in hashes and list(hashes.values()).count(hashes[item["id"]])>1:
            item["gaps"].append("reused_evidence")
    if any(item["gaps"] for item in results):
        issues.append("evidence_incomplete")
    drill=None
    path=folder/"drill.json"
    if not path.exists():
        issues.append("restore_missing")
    else:
        drill=document(path)
        if not (drill.get("status")=="drill_verified" and drill.get("sessions")==0 and
                all(drill.get(k)==state["snapshot"][k] for k in ("version","workspace","audit","portfolio")) and
                drill.get("active_batches")==state["active"] and drill.get("held_batches")==state["held"] and
                utc_date(drill.get("checked_at")) and re.fullmatch("[0-9a-f]{64}",drill.get("sha256",""))):
            issues.append("restore_mismatch")
    digest=fingerprint(dict(form=form,evidence=hashes,drill=drill))
    if pin is None:
        issues.append("unconfirmed_pin")
    else:
        require(digest==pin,"材料与外部保存的验收摘要不符")
    return describe(dict(state,issues=issues,results=results,dossier_sha256=digest,
                         status="hold" if issues else "ready_for_review",approval=None))


def html(result):
    """Printable redacted report. Never interpolate free-text evidence, identities or paths."""
    rows=[]
    for item in result["results"]:
        team,title,task=CASES[item["id"]]
        status=" · ".join(item["gaps"]) or "资料齐备"
        rows.append(f'<tr><td>{item["id"]}</td><td><b>{title}</b><br>{team}</td><td>{task}</td><td>{escape(status)}</td></tr>')
    reasons="".join(f"<li>{escape(t)}</li>" for t in result["reasons"])
    heading="待处理" if reasons else "材料齐备 · 待人工决定"
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Harvey BioStat Review · 企业试点验收</title>
<style>body{{margin:4% auto;width:92%;max-width:1024px;color:#183746;font:15px/1.65 system-ui,sans-serif}}
header{{background:#113746;color:white;padding:24px;border-radius:12px}}h1{{margin:.3em 0}}
section{{background:#f3f7f8;padding:14px 24px;margin:16px 0;border-left:5px solid #d58836}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:12px;border-bottom:1px solid #ccdadd}}
th{{color:#087969}}small,td{{overflow-wrap:anywhere}}tr{{break-inside:avoid}}div{{overflow:auto}}
@media print{{header{{background:white;color:#183746}}}}</style>
<header>HARVEY BIOSTAT REVIEW　 /　 V{VERSION}<h1>企业试点验收 · {heading}</h1>
有效批次 {result["active"]}　待处理批次 {result["held"]}　审计事件 {result["snapshot"]["audit"]["count"]}</header>
<section>本次仅检查材料和数据状态。不得据此自动上线、付款或签署合规结论。<ul>{reasons}</ul></section>
<div><table><tr><th>编号</th><th>项目</th><th>所需证据</th><th>核查结果</th></tr>{''.join(rows)}</table></div>
<p>检查时间　{result["checked_at"]}<br><small>材料 SHA-256　{result["dossier_sha256"]}</small></p></html>"""
