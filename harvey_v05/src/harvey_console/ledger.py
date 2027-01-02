"""Canonical document identities and reconciliation for one bound purchasing workspace."""
from collections import defaultdict, Counter
from datetime import date
from decimal import Decimal, localcontext
import hashlib
import hmac
import json
import re

from .core.tables import TableError
from .core.worklist import canonical

DEFAULT_SCOPE = dict(entity="LOCAL", org="PILOT", system="EXPORT", timezone="UTC")
KIND = {"orders":"po", "receipts":"receipt", "invoices":"invoice"}


def ensure(test, msg):
    if not test:
        raise TableError(msg)


def token(secret, *parts):
    return hmac.new(secret, canonical(parts), hashlib.sha256).hexdigest()


def fingerprint(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def decimal_text(n):
    out = format(n, "f")
    return out.rstrip("0").rstrip(".") if "." in out else out


def value(v):
    if isinstance(v, Decimal):
        return decimal_text(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


def date_text(value):
    try:
        result = date.fromisoformat(value).isoformat()
        ensure(result == value, "日期格式应为 YYYY-MM-DD")
        return result
    except (ValueError, TypeError):
        raise TableError("日期格式应为 YYYY-MM-DD") from None


def label(s, limit=120):
    ensure(isinstance(s,str) and s.isprintable() and 0<len(s.strip())<=limit, "请提供有效的口径或证据说明")
    return s.strip()


def control(rows, purchase, expected):
    """Recompute totals directly from source invoices and independently from the match groups."""
    fields=("quantity","gross","included","excluded")
    grouped=defaultdict(lambda:{k:Decimal(0) for k in fields})
    inv={r["row"]:r for r in rows["invoices"]}
    seen=set()
    counts=Counter()
    units=defaultdict(Decimal)
    for role,records in rows.items():
        prefix=KIND[role]
        for r in records:
            units[role,r[prefix+"_uom"]]+=r["received_qty" if role=="receipts" else prefix+"_qty"]
    def amount(r):
        return r.get("line_amount",r["invoice_qty"]*r["invoice_unit_price"])
    def pair(r):
        return r["invoice_currency"],r["invoice_uom"]
    for r in inv.values():
        key=pair(r)
        counts[key]+=1
        grouped[key]["quantity"]+=r["invoice_qty"]
        grouped[key]["gross"]+=amount(r)
    for g in purchase["groups"]:
        for n in g["rows"]["invoices"]:
            ensure(n not in seen,"发票来源行重复归属")
            seen.add(n)
            r=inv[n]
            grouped[pair(r)]["included" if g["comparable"] else "excluded"]+=amount(r)
    ensure(seen==set(inv),"存在未归属发票来源行")
    lines=[]
    for (currency,unit),v in sorted(grouped.items()):
        gap=v["gross"]-v["included"]-v["excluded"]
        ensure(gap==0,"发票金额勾稽失败")
        lines.append(dict(currency=currency,unit=unit,lines=counts[currency,unit],
                          **{k:decimal_text(x) for k,x in v.items()},gap="0"))
    currencies={}
    for code,r in purchase["by_currency"].items():
        gross=sum((v["gross"] for (c,_),v in grouped.items() if c==code),Decimal(0))
        ensure(gross==Decimal(r["billed"])+Decimal(r["excluded_billed"]), "三单合计金额勾稽失败")
        currencies[code]=gross
    if expected is not None:
        ensure(isinstance(expected,dict) and expected.keys()==currencies.keys(),"ERP 控制总额必须逐币种覆盖所有发票")
    totals=[]
    for code,gross in sorted(currencies.items()):
        ext=None
        if expected is not None:
            s=str(expected[code])
            ensure(re.fullmatch(r"[0-9]{1,36}(?:\.[0-9]{1,12})?",s),"ERP 总额须为无分隔符的非负十进制金额")
            ext=Decimal(s)
        totals.append(dict(currency=code,gross=decimal_text(gross),
                          control=decimal_text(ext) if ext is not None else None,
                          difference=decimal_text(gross-ext) if ext is not None else None))
    return dict(lines=lines,totals=totals,provided=expected is not None,
                units=[dict(role=k,unit=u,qty=decimal_text(v)) for (k,u),v in sorted(units.items())],
                unassigned=[dict(group=g["id"],rows=g["rows"],rules=g["rules"])
                            for g in purchase["groups"] if "performance" not in g])


def prepare(data, tables, purchase, metrics, mapping, synthetic, ctx):
    scope=ctx["scope"]
    meta=data.get("context",{})
    ensure(isinstance(meta,dict),"请提供批次业务口径")
    if ctx["enterprise"]:
        ensure(all(meta.get(k) for k in ("year","price","tax","exceptions","promise","reference")),
               "企业模式须明确单据年度、计价、税费、承诺日期及例外处理依据")
        ensure(isinstance(data.get("control"),dict),"企业模式需要逐币种 ERP 控制总额")
    year=str(meta.get("year") or data["cutoff"][:4])
    ensure(re.fullmatch("[1-9][0-9]{3}",year),"请提供四位单据年度")
    basis=dict(year=year,price=label(meta.get("price","按导出单位计价")),
                tax=label(meta.get("tax","沿用导出口径")),promise=label(meta.get("promise","订单冻结承诺日")),
                exceptions=label(meta.get("exceptions","上游处理冲销、退货和跨期补录")),
                reference=label(meta.get("reference","试用样本")))
    for role,rows in tables.items():
        if ctx["enterprise"]:
            ensure("entity_id" in mapping[role], f"{role} · 企业模式须映射法人编码 entity_id")
        for r in rows:
            if "entity_id" in r:
                ensure(r["entity_id"]==scope["entity"].casefold(),
                       f"{role} · 第 {r['row']} 行法人和当前工作区不符")
    ns=fingerprint([scope["system"],scope["entity"],scope["org"],synthetic])
    secret=ctx["key"]
    # Keep multiplicity: identical invoice lines do not cancel each other.
    grouped=defaultdict(list)
    positions=defaultdict(list)
    identities=[]
    for role,records in tables.items():
        kind=KIND[role]
        for r in records:
            keys=[r.get(kind+"_year",year),r[kind+"_id"],r[kind+"_line"]]
            if kind!="po":
                keys.append(r["supplier_id"])
            ensure(str(keys[0]) == year, f"{role} · 第 {r['row']} 行单据年度与批次不一致，请按年度拆分")
            identities.append((role, keys[1:]))
            key=token(secret,ns,role,keys)
            content={k:value(v) for k,v in r.items() if k not in ("row","date_basis","entity_id")}
            positions[key].append(r["row"])
            grouped[role,key].append(token(secret,ns,role,content))
    docs=[(role,k,fingerprint(sorted(v))) for (role,k),v in sorted(grouped.items())]
    business=fingerprint(docs)
    db=ctx["db"]
    # Stable IDs use the supplier key, never the batch-local ordinal or the display name.
    orders={r["row"]:r for r in tables["orders"]}
    effective={}
    if db is not None:
        for v in db.execute("SELECT * FROM aliases WHERE namespace=? AND effective<=? ORDER BY effective,id",
                            (ns,data["cutoff"])):
            effective[v["source"]]=v["stable"]
    vendors=[]
    local={}
    for s in metrics["suppliers"]:
        raw=orders[s["first_order_row"]]["supplier_id"]
        source=token(secret,"supplier",ns,raw)
        stable=effective.get(source,"V-"+source[:16].upper())
        s["stable"]=stable
        local[s["supplier"]]=stable
        vendors.append((s["supplier"],source,stable,ns))
    for g in purchase["groups"]:
        perf=g.get("performance")
        if perf:
            perf["stable"]=local[perf["supplier"]]
    config=fingerprint(dict(erp=data["profile"],mapping=mapping,comma=data.get("comma",False),basis=basis))
    with localcontext() as decimal_context:
        decimal_context.prec=96
        audit=control(tables,purchase,data.get("control"))
    ctx.update(docs=docs,vendors=vendors,positions=positions,identities=identities)
    return dict(scope=scope,basis=basis,namespace=ns,business=business,configuration=config,control=audit)


def context(db, app):
    return dict(db=db,key=db.execute("SELECT key FROM workspace").fetchone()[0],
                scope=app.scope,enterprise=bool(app.identity))


def year_conflicts(db, report, ctx):
    """Re-key incoming identifiers under earlier fiscal years without storing plain IDs."""
    scope = report["namespace"]
    year = report["basis"]["year"]
    historical = defaultdict(list)
    for batch, text in db.execute("""SELECT b.id,b.report FROM batches b JOIN registry r ON r.batch=b.id
            WHERE r.dataset=? AND NOT EXISTS (SELECT 1 FROM registry WHERE parent=b.id)""", (scope,)):
        old = json.loads(text)["basis"]["year"]
        if old != year:
            historical[old].append(batch)
    if not historical:
        return []
    db.execute("CREATE TEMP TABLE other_year(doc TEXT PRIMARY KEY)")
    blocked = []
    for old, ids in historical.items():
        db.execute("DELETE FROM other_year")
        db.executemany("INSERT OR IGNORE INTO other_year VALUES(?)", (
            (token(ctx["key"], scope, role, [old, *parts]),) for role, parts in ctx["identities"]))
        for batch in ids:
            hits = db.execute("""SELECT count(*) FROM documents d JOIN other_year y ON y.doc=d.doc
                                 WHERE d.batch=?""", (batch,)).fetchone()[0]
            if hits:
                blocked.append(dict(batch=batch, year=old, matched=hits))
    return blocked


def classify(db, report, ctx):
    conflicts = year_conflicts(db, report, ctx)
    if conflicts:
        return dict(kind="year_conflict", parent=None, parents=[r["batch"] for r in conflicts],
                    conflicts=conflicts, year=report["basis"]["year"])
    db.execute("CREATE TEMP TABLE incoming(doc TEXT PRIMARY KEY,content TEXT,kind TEXT)")
    db.executemany("INSERT INTO incoming VALUES(?,?,?)",((k,v,t) for t,k,v in ctx["docs"]))
    hits=db.execute("""SELECT d.batch,count(*) AS matched,sum(d.content<>i.content) AS changed
                       FROM incoming i JOIN documents d ON i.doc=d.doc
                       WHERE NOT EXISTS(SELECT 1 FROM registry x WHERE x.parent=d.batch)
                       GROUP BY d.batch ORDER BY d.batch""").fetchall()
    n=len(ctx["docs"])
    if not hits:
        return dict(kind="new",parent=None,changed=0,added=n,matched=0,missing=0)
    if len(hits)>1:
        return dict(kind="overlap",parents=[r["batch"] for r in hits],parent=None)
    h=hits[0]
    old=db.execute("SELECT report FROM batches WHERE id=?",(h["batch"],)).fetchone()
    prior=json.loads(old[0])
    prev=db.execute("SELECT count(*) FROM documents WHERE batch=?",(h["batch"],)).fetchone()[0]
    missing=prev-h["matched"]
    kind="overlap" if missing else "revision"
    if not missing and report["business"]==prior["business"]:
        old_links=dict(db.execute("SELECT source,stable FROM vendors WHERE batch=?",(h["batch"],)))
        new_links={source:stable for _,source,stable,_ in ctx["vendors"]}
        if (report["basis"]!=prior["basis"] or old_links!=new_links or
                report["control"]["totals"]!=prior["control"]["totals"]):
            kind="revision"
        elif (report["rules"]!=prior["rules"] or
              report["analytics"]["cutoff"]!=prior["analytics"]["cutoff"]):
            kind="analysis"
        else:
            kind="duplicate"
    # Include amount deltas and affected source rows for a human revision decision.
    before={r["currency"]:r["gross"] for r in prior["control"]["totals"]}
    after={r["currency"]:r["gross"] for r in report["control"]["totals"]}
    with localcontext() as c:
        c.prec=96
        amounts=[dict(currency=k,previous=before.get(k,"0"),current=after.get(k,"0"),
                      delta=decimal_text(Decimal(after.get(k,"0"))-Decimal(before.get(k,"0"))))
                 for k in sorted(before.keys()|after.keys())]
    differences=[]
    if h["changed"] or n>h["matched"]:
        for row in db.execute("""SELECT i.doc,i.kind,d.content FROM incoming i
                LEFT JOIN documents d ON d.doc=i.doc AND d.batch=?
                WHERE d.content IS NULL OR d.content<>i.content ORDER BY i.kind,i.doc""",(h["batch"],)):
            differences.append(dict(table=row["kind"],rows=ctx["positions"][row["doc"]],
                                    change="changed" if row["content"] else "added"))
    return dict(kind=kind,parent=h["batch"],matched=h["matched"],added=n-h["matched"],
                changed=h["changed"],missing=missing,amounts=amounts,affected=differences)


def register(db,batch,report,ctx,plan,reason):
    db.execute("INSERT INTO registry VALUES(?,?,?,?,?,?,?,?)",
               (batch,plan["parent"],reason,plan["kind"],report["business"],report["namespace"],
                report["configuration"],json.dumps(plan,sort_keys=True)))
    db.executemany("INSERT INTO documents VALUES(?,?,?,?)",
                   ((batch,k,v,t) for t,k,v in ctx["docs"]))
    db.executemany("INSERT INTO vendors VALUES(?,?,?,?,?)",((batch,*x) for x in ctx["vendors"]))


def info(db,i):
    r=dict(db.execute("SELECT * FROM registry WHERE batch=?",(i,)).fetchone())
    nxt=db.execute("SELECT batch FROM registry WHERE parent=?",(i,)).fetchone()
    r["successor"]=nxt[0] if nxt else None
    r["changes"]=json.loads(r["changes"])
    sign=db.execute("SELECT * FROM signoffs WHERE batch=?",(i,)).fetchone()
    r["signoff"]=dict(sign) if sign else None
    return r


def portfolio(db):
    from . import readiness
    totals=defaultdict(Decimal)
    by_vendor=defaultdict(Counter)
    active=[]
    with localcontext() as c:
        c.prec=96
        for b in db.execute("""SELECT * FROM batches b WHERE NOT EXISTS
                             (SELECT 1 FROM registry n WHERE n.parent=b.id) ORDER BY id"""):
            data=json.loads(b["report"])
            ensure(fingerprint(data)==b["pin"],"历史批次校验失败")
            if data["synthetic"]:
                continue
            active.append(b["id"])
            for t in data["control"]["totals"]:
                totals[t["currency"]]+=Decimal(t["gross"])
            for v in data["analytics"]["suppliers"]:
                code=v["stable"]
                for k in ("lines","scored","on_time","late","unknown","not_due","overdue"):
                    by_vendor[code][k]+=v[k]
    return dict(active=active,readiness=readiness.portfolio(db),amounts={k:decimal_text(v) for k,v in totals.items()},
                vendors=[dict(stable=k,**v,otd_pct=str(round(100*v["on_time"]/v["scored"],2))
                         if v["scored"] else None) for k,v in sorted(by_vendor.items())])

