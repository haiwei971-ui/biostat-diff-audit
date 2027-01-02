"""Immutable opinions, replacement assignment history, arbitration and risk work orders."""
from datetime import datetime
import json
from .core.worklist import blank, canonical, check_notes
from .store import encoded, utc
from .ledger import date_text, fingerprint, label


def current(db,batch):
    votes={}
    for r in db.execute("SELECT * FROM votes WHERE batch=?",(batch,)):
        votes[r["task"],r["name"]]=dict(**json.loads(r["entry"]),at=r["created"],version=0)
    for r in db.execute("SELECT * FROM amendments WHERE batch=? ORDER BY id",(batch,)):
        votes[r["task"],r["name"]]=dict(**json.loads(r["entry"]),at=r["at"],version=r["id"])
    return votes


def compare(db,batch,report,viewer=None):
    pair=db.execute("SELECT a,b FROM pairs WHERE batch=?",(batch,)).fetchone()
    team=list(pair or [])
    frozen={r["task"]:[r["a"],r["b"]] for r in db.execute("SELECT * FROM locked WHERE batch=?",(batch,))}
    choices=current(db,batch)
    rulings={r["task"]:dict(**json.loads(r["entry"]),actor=r["actor"],at=r["at"])
             for r in db.execute("SELECT * FROM decisions WHERE batch=?",(batch,))}
    visible={}
    counts=dict.fromkeys(["pending","confirmed","cleared","conflict","follow_up"],0)
    for t in report["tasks"]:
        k=t["id"]
        who=frozen.get(k,team)
        seen={a:choices[k,a] for a in who if (k,a) in choices}
        paired=k in frozen
        status="pending"
        if paired:
            results={v["outcome"] or v["status"] for v in seen.values()}
            if len(seen)!=2 or "withdrawn" in results:
                raise ValueError("冻结记录不完整")
            status="follow_up" if "follow_up" in results else "conflict" if len(results)>1 else results.pop()
        original=status
        if k in rulings:
            status=rulings[k]["outcome"]
        expose=paired and (viewer is None or viewer in who)
        entries={a:v for a,v in seen.items() if expose or a==viewer}
        key=fingerprint(seen) if expose else None
        visible[k]=dict(status=status,original=original,votes=entries,paired=paired,
                        decision=rulings.get(k) if expose else None,stamp=key)
        if viewer is not None and not paired and not entries:
            visible[k]=dict(status="pending",votes={})
        counts[status]+=1
    return dict(team=team,items=visible,counts=counts,outstanding=sum(counts[k] for k in ("conflict","pending","follow_up")))


def opinion(p,k,actor,pin):
    outcome=p["outcome"]
    if outcome not in ("confirmed","cleared","follow_up"):
        raise ValueError
    follow=outcome=="follow_up"
    entry=dict(id=k,status="follow_up" if follow else "documented",
               outcome="" if follow else outcome,reason=label(p["reason"],600),
               reference=label(p["reference"],160),owner=label(p["owner"],64) if follow else "",
               due=date_text(p["due"]) if follow else "")
    form=blank(dict(tasks=[{"id":k}]),pin)
    check_notes(canonical(dict(form,reviewer=actor,entries=[entry])),form)
    return entry


def review_operation(req,b,report,team,op,p):
    from .service import require, username
    db,i,actor=req.db,b["id"],req.actor
    if op in ("assign","reassign"):
        a,c=username(p["first"]),username(p["second"])
        require(a!=c and b["creator"] not in (a,c),"请选择两名不同复核员，导入人不得参与")
        if op=="assign":
            require(req.one("""SELECT COUNT(*) FROM users WHERE enabled=1 AND role='reviewer'
                              AND name IN (?,?)""",a,c)[0]==2,"请选择两名已启用的复核员")
            require(not team,"已有分配，请使用受控改派",409)
            reason="initial"
        else:
            require(team and set(team)!=set([a,c]) and len(set(team)&{a,c})==1,
                    "一次只改派一名复核员")
            require(list(team)==p.get("prior"),"分配已变化，请刷新",409)
            new=next(iter({a,c}-set(team)))
            # If both reviewers have left, two successive replacements are still possible.
            require(req.one("SELECT 1 FROM users WHERE name=? AND enabled=1 AND role='reviewer'",new),
                    "替补人员须为已启用的复核员")
            require(not req.one("SELECT 1 FROM assignments WHERE batch=? AND (a=? OR b=?)",i,new,new),
                    "已参与本批次的人员不能作为替补",409)
            reason=label(p["reason"],240)
        db.execute("INSERT OR REPLACE INTO pairs VALUES(?,?,?)",(i,a,c))
        db.execute("INSERT INTO assignments(batch,a,b,actor,at,reason) VALUES(?,?,?,?,?,?)",(i,a,c,actor,utc(),reason))
        req.detail.update(before=list(team or []),after=[a,c],reason_sha256=fingerprint(reason))
        return {}
    k=p["task"]
    require(k in {t["id"] for t in report["tasks"]},"任务不在该批次内")
    req.target+="/"+k
    item=compare(db,i,report)["items"][k]
    require(not item["decision"],"任务已经裁决",409)
    if op=="decide":
        require(actor!=b["creator"] and not req.one(
            "SELECT 1 FROM assignments WHERE batch=? AND (a=? OR b=?)",i,actor,actor),
            "导入人和原复核人员不能裁决",403)
        require(item["status"] in ("conflict","follow_up") and p.get("stamp")==item["stamp"],
                "意见未配对、无需裁决或内容已更改",409)
        require(p["outcome"] in ("confirmed","cleared"),"裁决必须明确结论")
        record=opinion(p,k,actor,b["pin"])
        record["input_stamp"]=item["stamp"]
        db.execute("INSERT INTO decisions VALUES(?,?,?,?,?)",(i,k,actor,encoded(record),utc()))
    else:
        require(team and actor in team and actor!=b["creator"],"无此复核权限",403)
        old=current(db,i).get((k,actor))
        if op=="vote":
            require(not old and not item["paired"],"已有记录，不允许重复提交",409)
            record=opinion(p,k,actor,b["pin"])
            db.execute("INSERT INTO votes VALUES(?,?,?,?,?)",(i,k,actor,encoded(record),utc()))
        else:
            require(old and p.get("version")==old["version"],"记录版本已变化，请刷新",409)
            require(not item["paired"] or actor in item["votes"],"非原复核人员",403)
            if op=="withdraw":
                require(not item["paired"] and old["status"]!="withdrawn",
                        "双方均已提交时仅可追加更正",409)
                record=dict(id=k,status="withdrawn",outcome="")
            else:
                record=opinion(p,k,actor,b["pin"])
            reason=label(p["why"],240)
            db.execute("""INSERT INTO amendments(batch,task,name,kind,entry,reason,at)
                          VALUES(?,?,?,?,?,?,?)""",(i,k,actor,op,encoded(record),reason,utc()))
            req.detail.update(prior_sha256=fingerprint(old),why_sha256=fingerprint(reason))
        if not item["paired"]:
            effective=current(db,i)
            if all(effective.get((k,a),{}).get("status") in ("documented","follow_up") for a in team):
                db.execute("INSERT INTO locked VALUES(?,?,?,?)",(i,k,*team))
    req.detail["entry_sha256"]=fingerprint(record)
    return {}


def history(db,i):
    locked={(r["task"],a) for r in db.execute("SELECT * FROM locked WHERE batch=?",(i,)) for a in (r["a"],r["b"])}
    out={}
    for table in ("assignments","votes","amendments","decisions","tickets"):
        rows=[]
        for row in db.execute(f"SELECT * FROM {table} WHERE batch=? ORDER BY rowid",(i,)):
            d=dict(row)
            if table in ("amendments","votes") and (row["task"],row["name"]) not in locked:
                d["record_sha256"]=fingerprint(d)
                d.pop("entry")
                d.pop("reason",None)
                d.pop("kind",None)
            rows.append(d)
        out[table]=rows
    out["supplier_links"]=[dict(r) for r in db.execute("""SELECT v.local,a.stable,a.actor,a.at,a.reason,a.evidence,a.effective
        FROM aliases a JOIN vendors v ON v.namespace=a.namespace AND v.source=a.source
        WHERE v.batch=? ORDER BY a.id""",(i,))]
    return out


def tickets(db,i,day):
    grouped={}
    for row in db.execute("SELECT * FROM tickets WHERE batch=? ORDER BY id",(i,)):
        grouped.setdefault(row["alert"],[]).append(dict(row))
    result={}
    for k,events in grouped.items():
        last=events[-1]
        end=last["at"] if last["status"]=="closed" else utc()
        seconds=(datetime.fromisoformat(end)-datetime.fromisoformat(events[0]["at"])).total_seconds()
        result[k]=dict(**last,history=events,elapsed_seconds=max(0,int(seconds)),
                       overdue=last["status"]!="closed" and last["due"]<day)
    return result


def ticket_operation(req,i,report,p):
    from .service import require, username
    k=p["alert"]
    require(k in {a["id"] for a in report["alerts"]})
    req.target+="/"+k
    prior=req.one("SELECT * FROM tickets WHERE batch=? AND alert=? ORDER BY id DESC LIMIT 1",i,k)
    require(p.get("version")== (prior["id"] if prior else 0),"工单已变化，请刷新",409)
    old=prior["status"] if prior else "none"
    state=p["status"]
    allowed={"none":["open"],"open":["open","working","closed"],
             "working":["working","closed"],"closed":["open"]}
    require(state in allowed[old],"请按建单、处理、关闭、重开的顺序操作")
    owner=username(p["owner"])
    require(req.one("SELECT 1 FROM users WHERE name=? AND enabled=1 AND role IN ('admin','analyst')",owner),
            "负责人须为有效管理员或采购分析员")
    if prior and req.role!="admin":
        require(req.actor==prior["owner"],"仅负责人或管理员可更新工单",403)
    due=date_text(p["due"])
    note=label(p["note"],400)
    ref=label(p["reference"],160) if state=="closed" or p.get("reference") else ""
    req.db.execute("""INSERT INTO tickets(batch,alert,actor,owner,due,status,note,evidence,at)
                      VALUES(?,?,?,?,?,?,?,?,?)""",(i,k,req.actor,owner,due,state,note,ref,utc()))
    req.detail.update(before=old,after=state,owner=owner,due=due,content_sha256=fingerprint([note,ref]))
    return {}

