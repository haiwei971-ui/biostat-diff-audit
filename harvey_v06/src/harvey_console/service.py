"""Application policy. All authorization decisions are made inside the write transaction."""
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from . import VERSION, store, evidence, ledger, flow, readiness, pilot
from datetime import datetime
from zoneinfo import ZoneInfo
from .core.tables import TableError
from .core.worklist import blank, check_notes, ReviewLimit, canonical
from .importer import demo, ingest, pin, digest
from .store import encoded, utc

ROLES = ("analyst", "reviewer", "auditor","arbiter")
ACCESS = {
    "admin": {"accounts","create","access","reset","assign","inspect","check","import","templates",
              "batch","ack","export","audit","logfile"},
    "analyst": {"batch","inspect","check","import","templates","ack","export"},
    "reviewer": {"batch","vote","amend","withdraw"},
    "arbiter": {"batch","decide"},
    "auditor": {"batch","export","audit","logfile"},
}
ACCESS["admin"].update({"alias","signoff","reassign","ticket","portfolio","owners","archive","history","drop"})
ACCESS["analyst"].update({"ticket","portfolio","owners","drop"})
ACCESS["auditor"].update({"portfolio","history","signoff"})
ACCESS["admin"].add("pilot")
ACCESS["auditor"].add("pilot")
OPEN = {"setup","login","state"}
COMMON = {"logout","change","list"}
OPS = OPEN | COMMON | set.union(*ACCESS.values())
IDENT = re.compile(r"[a-z][a-z0-9._-]{2,39}")
DUMMY = "00"*16 + "$" + "00"*32


class Error(Exception):
    def __init__(self, msg, status=400):
        self.status = status
        super().__init__(msg)


def require(ok, msg="请求参数不正确", status=400):
    if not ok:
        raise Error(msg, status)


def string(s, n=48):
    require(isinstance(s,str) and 0 < len(s.strip()) <= n and s.isprintable(), f"请填写 1 至 {n} 个可见字符")
    return s.strip()


def credential(s):
    require(isinstance(s,str) and 12 <= len(s) <= 128 and not s.isspace(), "密码须为 12 至 128 个字符")
    return s


def username(s):
    require(isinstance(s,str) and IDENT.fullmatch(s.lower()), "账号须以英文字母开头，限 3 至 40 位英文、数字、点、横线或下划线")
    return s.lower()


def view(row):
    return {k:row[k] for k in ("name","role","change","enabled")}


class App:
    def __init__(self, path, *, scope=None, identity=None, archive=None, drop=None, seed_demo=True):
        self.seed_demo=seed_demo
        self.path = path
        self.identity=identity
        self.archive=archive
        self.drop=drop
        self.scope=dict(identity.scope if identity else scope or ledger.DEFAULT_SCOPE)
        if self.scope.keys()!=ledger.DEFAULT_SCOPE.keys() or not all(
                isinstance(v,str) and v==v.strip() and 0<len(v)<=80 and v.isprintable()
                for v in self.scope.values()):
            raise ValueError("工作区设置有误")
        try:
            self.zone=ZoneInfo(self.scope["timezone"])
        except KeyError:
            if self.scope["timezone"]!="UTC":
                raise ValueError("未知时区，请检查系统时区数据") from None
            from datetime import timezone
            self.zone=timezone.utc
        binding=dict(scope=self.scope,mode="gateway" if identity else "local",
                     issuer=identity.issuer if identity else None,audience=identity.aud if identity else None)
        store.init(path,binding)
        with closing(store.connect(path)) as db:
            if archive:
                archive.check(db)
            elif db.execute("SELECT 1 FROM archive_receipt").fetchone():
                raise ValueError("该数据库已有独立归档，请提供原 --archive 目录")
            self.bootstrap = None if identity or db.execute("SELECT 1 FROM users").fetchone() else secrets.token_urlsafe(32)
            self.expires = time.time()+900

    def run(self, op, args, token="", expected=None, assertion=None):
        with closing(store.connect(self.path)) as db:
            db.execute("BEGIN IMMEDIATE")
            req = Request(db, self, token if not self.identity else "")
            if self.identity:
                db.execute("SAVEPOINT directory")
                try:
                    name=self.identity.authorize(db,assertion)
                    req.user=db.execute("SELECT * FROM users WHERE name=? AND enabled=1",(name,)).fetchone()
                    req.actor,req.role=name,req.user["role"]
                except Exception:
                    db.execute("ROLLBACK TO directory")
                    store.record(db,"-","-","sso",result="denied")
                    db.commit()
                    raise Error("企业身份未通过，请联系身份系统管理员",401) from None
            db.execute("SAVEPOINT work")
            try:
                require(isinstance(args,dict))
                if op not in OPEN and expected is not None:
                    require(expected==req.actor, "当前账号已改变，请重新登录",401)
                if self.identity and op in {"setup","login","change","reset","create","access","logout"}:
                    raise Error("账号由企业身份系统管理",403)
                result = req.handle(op, args)
                if op != "state":
                    req.log(op)
                elif self.identity:
                    req.log("sso")
                db.commit()
                if op == "setup":
                    self.bootstrap = None
                return result, req.cookie
            except Exception as exc:
                db.execute("ROLLBACK TO work")
                if isinstance(exc, Error):
                    err = exc
                elif isinstance(exc,(TableError,ReviewLimit)):
                    err = Error(str(exc))
                elif isinstance(exc, (TypeError,KeyError,ValueError,AttributeError,IndexError,OverflowError)):
                    err = Error("请检查必填项、字段长度和日期格式")
                elif isinstance(exc,sqlite3.IntegrityError):
                    err = Error("记录已存在或已锁定，请刷新后检查",409)
                else:
                    err = Error("操作失败，未保存更改，请核对数据与存储空间",500)
                if req.fail:
                    db.execute("""UPDATE users SET fails=fails+1, locked=CASE WHEN fails>=4 THEN ?
                                  ELSE locked END WHERE name=?""",(req.now+300,req.fail))
                req.detail = {"status":err.status}
                if getattr(req,"blocked_by",None):
                    req.detail["blocked_by"]=req.blocked_by
                req.log(op if op in OPS else "invalid","denied" if err.status in (401,403,429) else "failed")
                db.commit()
                raise err from None

    def rejected(self):
        with closing(store.connect(self.path)) as db:
            db.execute("BEGIN IMMEDIATE")
            store.record(db,"-","-","request",result="rejected")
            db.commit()


class Request:
    def __init__(self, db, app, token):
        self.db, self.app, self.now = db, app, int(time.time())
        self.actor, self.role, self.target, self.detail = "-", "-", "", {}
        self.cookie, self.fail = None, None
        self.sid = digest(token.encode())
        db.execute("DELETE FROM sessions WHERE seen<=? OR created<=?",(self.now-1800,self.now-28800))
        self.user = self.one("""SELECT u.* FROM users u JOIN sessions s ON s.name=u.name
                               WHERE s.token=? AND u.enabled=1""", self.sid)
        if self.user:
            self.actor,self.role = self.user["name"],self.user["role"]

    def one(self, sql, *params):
        return self.db.execute(sql,params).fetchone()

    def log(self, op, status="ok"):
        return store.record(self.db,self.actor,self.role,op,self.target,status,self.detail)

    def start(self, name):
        self.user=self.one("SELECT * FROM users WHERE name=?",name)
        self.actor,self.role=name,self.user["role"]
        self.cookie=secrets.token_urlsafe(36)
        self.db.execute("DELETE FROM sessions WHERE token=?", (self.sid,))
        self.db.execute("INSERT INTO sessions VALUES(?,?,?,?)",
                        (digest(self.cookie.encode()),name,self.now,self.now))
        return view(self.user)

    def auth(self, op, p):
        db=self.db
        name=username(p["name"])
        self.target=name
        if op=="setup":
            require(self.app.bootstrap and self.now < self.app.expires and
                    secrets.compare_digest(self.app.bootstrap,p.get("key","")) and
                    not self.one("SELECT 1 FROM users"),"初始化链接失效，请重新启动程序",403)
            db.execute("INSERT INTO users(name,role,pwd,enabled,change) VALUES(?,?,?,1,0)",
                       (name,"admin",store.password(credential(p["password"]))))
            result=self.start(name)
            self.log("admin_created")
            if not self.app.seed_demo:
                return result
            ctx=ledger.context(db,self.app)
            report=ingest(demo(),synthetic=True,context=ctx)
            batch=self.insert_batch("采购示例 · 2026 年第四季度",report)
            ledger.register(db,batch["id"],report,ctx,ledger.classify(db,report,ctx),"synthetic")
            self.log("demo")
            self.target,self.detail=name,{}
            return result
        who=self.one("SELECT * FROM users WHERE name=?",name)
        require(not who or who["locked"] <= self.now,"登录暂时受限，5 分钟后再试",429)
        pwd=p.get("password")
        require(isinstance(pwd,str) and 0 < len(pwd) <= 128)
        if not store.matches(pwd,who["pwd"] if who else DUMMY) or not who or not who["enabled"]:
            self.fail=name
            raise Error("账号或密码不正确，或账号已停用",401)
        db.execute("UPDATE users SET fails=0,locked=0 WHERE name=?", (name,))
        return self.start(name)

    def handle(self,op,p):
        db=self.db
        if op=="state":
            return dict(version=VERSION, seed_demo=self.app.seed_demo and not self.app.identity, setup=bool(self.app.bootstrap),user=view(self.user) if self.user else None,
                        enterprise=bool(self.app.identity),scope=self.app.scope,
                        drop=bool(self.app.drop),archive=self.app.archive.status() if self.app.archive else None,
                        logout=self.app.identity.logout if self.app.identity else None)
        if op in ("setup","login"):
            return self.auth(op,p)
        require(self.user,"请重新登录",401)
        db.execute("UPDATE sessions SET seen=? WHERE token=?",(self.now,self.sid))
        if op=="logout":
            db.execute("DELETE FROM sessions WHERE token=?",(self.sid,))
            self.cookie=""
            return {}
        if op=="change":
            self.target=self.actor
            require(self.user["locked"]<=self.now,"请稍后重试",429)
            if not store.matches(credential(p["current"]), self.user["pwd"]):
                self.fail=self.actor
                raise Error("当前密码不正确",403)
            require(p["current"]!=p["password"],"新密码不能与旧密码相同")
            db.execute("UPDATE users SET pwd=?,change=0,fails=0,locked=0 WHERE name=?",
                       (store.password(credential(p["password"])),self.actor))
            db.execute("DELETE FROM sessions WHERE name=?",(self.actor,))
            return self.start(self.actor)
        require(not self.user["change"],"请先修改临时密码",403)
        require(op=="list" or op in ACCESS[self.role],"当前角色无此权限",403)
        if op in {"import","assign","reassign","ack","ticket","alias","signoff","vote","amend","withdraw","decide"} or (op=="drop" and p.get("pin")):
            if self.app.archive:
                try:
                    self.app.archive.guard(db)
                except Exception:
                    self.blocked_by="archive"
                    raise Error("独立归档异常，已暂停业务写入。请管理员在审计日志中重新归档",409) from None
            elif db.execute("SELECT 1 FROM archive_receipt").fetchone():
                raise Error("此库已绑定独立归档，请恢复原归档配置",409)
        if op=="list":
            sql="""SELECT id,label,creator,created,pin,
                (SELECT batch FROM registry WHERE parent=batches.id) successor FROM batches"""
            params=()
            if self.role=="reviewer":
                sql+=" WHERE id IN (SELECT batch FROM pairs WHERE a=? OR b=?)"
                params=(self.actor,self.actor)
            return [dict(r) for r in db.execute(sql+" ORDER BY id DESC",params)]
        if op=="pilot":
            state=pilot.summary(db,self.app.archive,live=True)
            self.detail=dict(snapshot=pin(state["snapshot"]),issues=state["issues"])
            return pilot.describe(state)
        if op=="portfolio":
            out=ledger.portfolio(db)
            day=datetime.now(self.app.zone).date().isoformat()
            cases=[]
            for row in db.execute("SELECT id,pin,report FROM batches ORDER BY id DESC"):
                r=json.loads(row["report"])
                require(pin(r)==row["pin"],"历史批次摘要不一致",409)
                statuses=flow.tickets(db,row["id"],day)
                for alert in r["alerts"]:
                    status=statuses.get(alert["id"],{})
                    cases.append(dict(batch=row["id"],alert=alert["id"],demo=r["synthetic"],
                                      old=row["id"] not in out["active"] and not r["synthetic"],
                                      **{k:status.get(k) for k in ("owner","due","overdue","elapsed_seconds","status")}))
            out["cases"]=sorted(cases,key=lambda x:(not x["overdue"],x["due"] or ""))
            return out
        if op=="owners":
            return [x[0] for x in db.execute("SELECT name FROM users WHERE enabled=1 AND role IN ('admin','analyst') ORDER BY name")]
        if op=="archive":
            require(self.app.archive,"未配置独立归档目录")
            try:
                return self.app.archive.flush(db)
            except Exception:
                raise Error("独立归档失败，请检查目录、历史摘要与权限",409) from None
        if op=="drop":
            require(self.app.drop,"当前未配置受控导入目录")
            from .transfer import read_delivery
            try:
                p=read_delivery(self.app.drop,p,self.app.scope)
            except OSError:
                raise Error("交付目录未就绪，请稍后重试",409) from None
            return self.imports("import" if p.get("pin") else "check",p)
        if op=="accounts":
            return [view(r) for r in db.execute("SELECT * FROM users ORDER BY name")]
        if op in ("create","access","reset"):
            return self.account(op,p)
        if op=="templates":
            return [dict(id=r["id"],label=r["label"],revision=r["revision"],**json.loads(r["config"]))
                    for r in db.execute("SELECT * FROM templates ORDER BY id DESC")]
        if op in ("inspect","check","import"):
            return self.imports(op,p)
        if op in ("audit","logfile"):
            state=store.verify(db)
            if op=="logfile":
                rows=[dict(r) for r in db.execute("SELECT * FROM events ORDER BY seq")]
                raw=canonical(dict(**state,events=rows))
                self.detail=dict(**state,file_sha256=digest(raw))
                return ("audit.json",raw)
            offset=p.get("offset",0)
            require(type(offset) is int and 0<=offset<=2**31)
            through=p.get("through",state["count"])
            require(type(through) is int and 0<=through<=state["count"])
            term=p.get("query","")
            require(isinstance(term,str) and len(term)<=100)
            rows=db.execute("""SELECT * FROM events WHERE seq<=? AND instr(lower(actor||' '||action||' '||target||' '||result),?)
                               ORDER BY seq DESC LIMIT 51 OFFSET ?""",(through,term.lower(),offset)).fetchall()
            return dict(**state, through=through, more=len(rows)>50, rows=[dict(r) for r in rows[:50]])
        return self.business(op,p)

    def account(self, op, p):
        name=username(p["name"])
        self.target=name
        db=self.db
        if op=="create":
            require(p["role"] in ROLES)
            db.execute("INSERT INTO users(name,role,pwd,enabled,change) VALUES(?,?,?,1,1)",
                       (name,p["role"],store.password(credential(p["password"]))))
            self.detail={"role":p["role"]}
        else:
            user=self.one("SELECT * FROM users WHERE name=?",name)
            require(user and user["role"]!="admin","不能在此处修改管理员",403)
            if op=="access":
                role,enabled=p["role"],p["enabled"]
                require(role in ROLES and type(enabled) is bool)
                if role!=user["role"]:
                    require(not self.one("SELECT 1 FROM pairs WHERE a=? OR b=?",name,name),
                            "账号已绑定复核批次，保留原角色或停用账号",409)
                self.detail=dict(before=view(user),role=role,enabled=enabled)
                db.execute("UPDATE users SET enabled=?,role=? WHERE name=?",(enabled,role,name))
            else:
                db.execute("UPDATE users SET pwd=?,change=1,fails=0,locked=0 WHERE name=?",
                           (store.password(credential(p["password"])),name))
            db.execute("DELETE FROM sessions WHERE name=?",(name,))
        return {}

    def insert_batch(self, label, report):
        h=pin(report)
        rec=self.db.execute("INSERT INTO batches(pin,label,creator,created,report) VALUES(?,?,?,?,?)",
                            (h,label,self.actor,utc(),encoded(report)))
        self.target=str(rec.lastrowid)
        self.detail=dict(pin=h,profile=report["erp"],rules=report["rules"],
                         fields=pin(report["mapping"]),sources=report["sources"],
                         rows=report["purchasing"]["source_rows"],tasks=len(report["tasks"]))
        return dict(id=rec.lastrowid,pin=h)

    def imports(self,op,p):
        if op=="inspect":
            out=ingest(p,preview=True)
            if self.app.identity:
                for h in out.values():
                    h["required"].append("entity_id")
            self.detail={"profile":p["profile"],"headers":pin(out)}
            return out
        require(isinstance(p.get("mapping"),dict),"请先识别并确认字段")
        ctx=ledger.context(self.db,self.app)
        string(p["label"])
        report=ingest(p,context=ctx)
        template_config=dict(profile=p["profile"],mapping=report["mapping"],comma=report["decimal_comma"],
                             header_pins=report["header_pins"])
        if "template_id" in p:
            ident=p["template_id"]
            require(type(ident) is int and 0<ident<2**63,"模板编号无效")
            row=self.one("SELECT id,revision,config FROM templates WHERE id=?",ident)
            if not row or json.loads(row["config"])!=template_config:
                self.blocked_by="template_mismatch"
                raise Error("模板缺少表头摘要或文件结构、字段映射、数字格式有变化。请解除模板并逐列确认",409)
            report["template"]=dict(id=ident,revision=row["revision"],digest=digest(row["config"].encode()))
        h=pin(report)
        plan=ledger.classify(self.db,report,ctx)
        if op=="check":
            self.detail={"pin":h,"classification":plan["kind"],"plan_sha256":pin(plan)}
            return dict(pin=h,plan=plan,source={k:p[k] for k in ("profile","cutoff","label")},control=report["control"],business=report["business"],rows=report["purchasing"]["source_rows"],alerts=len(report["alerts"]),
                        tasks=len(report["tasks"]),delivery=report["analytics"]["delivery"])
        require(p.get("pin")==h,"数据或配置已改变，请重新预检",409)
        require(not self.one("SELECT 1 FROM batches WHERE pin=?",h),"相同批次已存在，请在批次列表中查看",409)
        if plan["kind"]=="year_conflict":
            self.blocked_by="year_conflict"
        require(plan["kind"]!="year_conflict","与另一单据年度的有效批次重叠，已阻止写入。请核对年度和单据编号",409)
        require(plan["kind"]!="duplicate","相同业务内容已存在，本次不重复计入",409)
        require(plan["kind"]!="overlap","命中多个批次或只覆盖部分旧单据，请先完成人工对账并提交完整修订",409)
        reason=""
        if plan["kind"]=="revision":
            require(p.get("parent")==plan["parent"] and p.get("confirmed") is True,
                    "请复核重叠单据并确认修订的原批次",409)
            reason=string(p.get("reason"),300)
        if plan["kind"]=="analysis":
            reason="重新分析，原始单据仅计入一次"
        if "prior" in p:
            require(plan["parent"]==p["prior"],"预检后批次状态已变，请重新检查",409)
        if p.get("save"):
            label=string(p["save"])
            config=encoded(template_config)
            n=self.one("SELECT COUNT(*) FROM templates WHERE label=?",label)[0]+1
            ident=self.db.execute("INSERT INTO templates(label,revision,config) VALUES(?,?,?)",
                                  (label,n,config)).lastrowid
            self.target,self.detail=str(ident),dict(revision=n,config=digest(config.encode()))
            self.log("template_saved")
        batch=self.insert_batch(string(p["label"]),report)
        ledger.register(self.db,batch["id"],report,ctx,plan,reason)
        if "template" in report:
            self.detail["template"]=report["template"]
        self.detail.update(business=report["business"],plan={k:v for k,v in plan.items()
                               if k not in ("affected","amounts")},changes_sha256=pin(plan),reason_sha256=pin(reason))
        return batch

    def business(self,op,p):
        db=self.db
        i=p["id"]
        require(type(i) is int and 0<i<2**63)
        self.target=str(i)
        team=self.one("SELECT a,b FROM pairs WHERE batch=?",i)
        if self.role=="reviewer":
            require(team and self.actor in tuple(team),"该批次未分配给当前账号",403)
        row=self.one("SELECT * FROM batches WHERE id=?",i)
        require(row,"批次不存在",404)
        report=json.loads(row["report"])
        require(row["pin"]==pin(report),"报告摘要不一致，已停止操作",409)
        self.detail={"pin":row["pin"]}
        if op=="batch":
            if self.role=="reviewer":
                report.pop("mapping")
            tickets=flow.tickets(db,i,datetime.now(self.app.zone).date().isoformat())
            actions=evidence.actions(db,row)
            if self.role=="reviewer":
                actions={k:{"name":"已确认","note":"","created":a["created"]} for k,a in actions.items()}
                tickets={}
            version = ledger.info(db,i)
            if self.role != "reviewer":
                version["readiness"] = readiness.snapshot(db,row,report)
            return dict(report=report,actions=actions,tickets=tickets,versioning=version,
                        review=evidence.comparison(db,row,report,self.actor if self.role=="reviewer" else None))
        require(p.get("pin")==row["pin"],"批次摘要不一致，请刷新",409)
        if op=="export":
            raw=evidence.bundle(db,row,report)
            self.detail["file_sha256"]=digest(raw)
            return (f"Harvey-B{i:04}.zip",raw)
        if op in ("assign","reassign","vote","amend","withdraw","decide"):
            return flow.review_operation(self,row,report,team,op,p)
        if op=="ack":
            key=p["alert"]
            require(key in {a["id"] for a in report["alerts"]})
            self.target+="/"+key
            note=string(p["note"],300)
            db.execute("INSERT INTO actions VALUES(?,?,?,?,?)",(i,key,self.actor,note,utc()))
            self.detail["note_sha256"]=digest(note.encode())
        elif op=="ticket":
            return flow.ticket_operation(self,i,report,p)
        elif op=="history":
            return flow.history(db,i)
        elif op=="alias":
            src=self.one("SELECT * FROM vendors WHERE batch=? AND local=?",i,p["local"])
            require(src,"供应商代号无效")
            effective=ledger.date_text(p["effective"])
            reason=string(p["reason"],240)
            reference=string(p["reference"],160)
            target=p["stable"]
            if target=="NEW":
                target="V-"+secrets.token_hex(8).upper()
            else:
                require(self.one("""SELECT 1 FROM vendors WHERE namespace=? AND stable=?
                          UNION SELECT 1 FROM aliases WHERE namespace=? AND stable=?""",
                           src["namespace"],target,src["namespace"],target),"目标代号不存在或跨法人")
            db.execute("""INSERT INTO aliases(namespace,source,stable,effective,actor,at,reason,evidence)
                          VALUES(?,?,?,?,?,?,?,?)""",
                       (src["namespace"],src["source"],target,effective,self.actor,utc(),reason,reference))
            self.detail.update(local=p["local"],before=src["stable"],after=target,effective=effective,
                               evidence_sha256=pin([reason,reference]))
            return {"stable":target}
        elif op=="signoff":
            require(row["creator"]!=self.actor,"导入人不能独立核对自己的批次",403)
            require(not ledger.info(db,i)["successor"],"已替代版本不接受新签认",409)
            control=report["control"]
            require(i not in readiness.active_conflicts(db),"旧数据存在跨年度重复，请先核查",409)
            require(control["lines"] and control["totals"] and control["provided"] and all(x["difference"]=="0" for x in control["totals"]),
                    "缺少 ERP 控制总额或存在未解释差异，须先核对并修订",409)
            note=string(p["comment"],300)
            ref=string(p["reference"],160)
            db.execute("INSERT INTO signoffs VALUES(?,?,?,?,?,?)",(i,self.actor,utc(),"currency-unit",ref,note))
            self.detail.update(basis_sha256=pin([ref,note]))
        else:
            raise Error("操作不存在",404)
        return {}
