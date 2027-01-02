"""Offline blind evaluation. Analysts retain the sealed key outside the labeler's folder."""
import csv
from collections import defaultdict,Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
from statistics import median
from math import ceil
from zipfile import ZipFile

from .core.worklist import canonical,unique
from .ledger import ensure,fingerprint
from .readiness import assess

CATEGORIES=("duplicate_invoice","currency_conflict","late","overdue","unscored","price_exception",
            "supplier_delay","supplier_rate","supplier_rise","supplier_quality")
UNSUPPORTED=("returns","reversals")
HEADER=["case","level","source_rows","category","expert","manual_seconds","tool_seconds","unknown_reason"]


def verify_bundle(path):
    with ZipFile(path) as z:
        entries=z.namelist()
        ensure(len(entries)==len(set(entries)) and len(entries)<=50 and
               sum(i.file_size for i in z.infolist())<=300_000_000,"证据包参数不合法")
        manifest=z.read("SHA256SUMS").decode("utf8").splitlines()
        files={}
        for line in manifest:
            h,name=line.split("  ",1)
            ensure(name not in files and re.fullmatch(r"[a-zA-Z0-9_.-]+",name),"文件名无效")
            data=z.read(name)
            ensure(sha256(data).hexdigest()==h,"证据包摘要不匹配")
            files[name]=data
        ensure(set(files)==set(entries)-{"SHA256SUMS"} and
               {"review.json","batch.json","report.json","history.json","audit-tip.json",
                "control.json","version.json","matches.csv","decisions.csv","acknowledgements.json",
                "management.html","delivery.csv","suppliers.csv","trends.csv","costs.csv",
                "reconciliation.csv"}<=set(files),"证据文件不完整")
    report=json.loads(files["report.json"],object_pairs_hook=unique)
    batch=json.loads(files["batch.json"],object_pairs_hook=unique)
    ensure(fingerprint(report)==batch["pin"] and canonical(report["control"])==files["control.json"],
           "证据包的批次或金额不一致")
    if "readiness.json" in files or report.get("version") in {"0.5.1","0.6.0"}:
        ensure("readiness.json" in files,"缺少批次核查状态")
        check=json.loads(files["readiness.json"],object_pairs_hook=unique)
        version=json.loads(files["version.json"],object_pairs_hook=unique)
        review=json.loads(files["review.json"],object_pairs_hook=unique)
        history=json.loads(files["history.json"],object_pairs_hook=unique)
        sign=version["signoff"]
        counts=Counter(t["status"] for t in review["items"].values())
        ensure(set(review["items"])=={t["id"] for t in report["tasks"]} and
               set(counts)<={"pending","confirmed","cleared","conflict","follow_up"} and
               counts==Counter(review["counts"]),"复核队列与统计不一致")
        current={t["alert"]:t["status"] for t in history["tickets"]}
        # Prior versions and other years are outside this single-batch archive.
        flags=check["blockers"]
        expected=assess(batch,report,counts,current,bool(sign and sign["actor"]!=batch["creator"]),
                        bool(version["successor"]),bool(flags.get("year_collision")),flags.get("prior_tickets",0))
        ensure(canonical(expected)==files["readiness.json"],"批次核查状态不一致")
    return batch,report


def units(report):
    for g in report["purchasing"]["groups"]:
        rules=g["rules"]
        d=g.get("performance",{}).get("delivery")
        rows=" / ".join(k+"="+",".join(map(str,v)) for k,v in g["rows"].items())
        yield ("group",rows,{"duplicate_invoice":"M06" in rules,"currency_conflict":"M10" in rules,"late":d=="late",
                            "overdue":d=="overdue","unscored":d=="unknown" and bool(g.get("performance",{}).get("due")),
                            "price_exception":bool({"M15","M16"}.intersection(rules))})
    by_vendor=defaultdict(set)
    for item in report["alerts"]:
        by_vendor[item["supplier"]].add(item["kind"])
    for s in report["analytics"]["suppliers"]:
        flags=by_vendor[s["supplier"]]
        yield ("supplier","first_order_row="+str(s["first_order_row"]),
               {"supplier_delay":"overdue" in flags,"supplier_rate":"delivery" in flags,
                "supplier_rise":"price" in flags,"supplier_quality":"quality" in flags})


def register(bundle,out,minimum_precision,minimum_recall):
    ensure(0<=minimum_precision<=100 and 0<=minimum_recall<=100,"阈值须为 0 至 100")
    batch,report=verify_bundle(bundle)
    key=dict(batch=batch["pin"],synthetic=report["synthetic"],precision=minimum_precision,
             recall=minimum_recall,cases={},unsupported=list(UNSUPPORTED))
    out.mkdir(mode=0o700)
    with (out/"blind.csv").open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(HEADER)
        for level,refs,predictions in units(report):
            ident=secrets.token_hex(10)
            for category,yes in predictions.items():
                key["cases"][ident+"."+category]=[level,refs,yes]
                writer.writerow([ident,level,refs,category,"","","",""])
    (out/"sealed.json").write_bytes(canonical(key))
    return fingerprint(key)


def timing(values):
    if not values:
        return {"n":0,"median":None,"p90":None}
    return {"n":len(values),"median":median(values),"p90":sorted(values)[ceil(.90*len(values))-1]}


def evaluate(sealed,labels,expected):
    key=json.loads(sealed.read_bytes(),object_pairs_hook=unique)
    ensure(fingerprint(key)==expected,"登记摘要不一致，阈值或样本已改变")
    all_cases=key["cases"]
    counts={k:Counter() for k in CATEGORIES}
    seen=set()
    unresolved=[]
    times=defaultdict(list)
    with labels.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        ensure(reader.fieldnames==HEADER,"人工标注模板不正确")
        for r in reader:
            cat=r["category"]
            ident=r["case"]+"."+cat
            ensure(ident in all_cases and ident not in seen and None not in r,"样本重复或不属于登记批次")
            seen.add(ident)
            level,refs,pred=all_cases[ident]
            ensure(level==r["level"] and refs==r["source_rows"],"样本来源被更改")
            answer=r["expert"]
            ensure(answer in ("yes","no","unknown",""),"标注须为 yes、no、unknown 或空白")
            bucket=("tp" if pred else "fn") if answer=="yes" else ("fp" if pred else "tn") if answer=="no" else ("unknown" if answer else "missing")
            if answer=="unknown":
                reason=r["unknown_reason"]
                ensure(isinstance(reason,str) and reason.isprintable() and 0<len(reason.strip())<=240,
                       "无法判断的样本请填写简短原因（unknown_reason）")
                unresolved.append(dict(case=r["case"],category=cat,reason=reason.strip()))
            counts[cat][bucket]+=1
            if not pred and answer in ("yes","no"):
                counts[cat]["negative_checked"]+=1
            pair=[r[k] for k in ("manual_seconds","tool_seconds")]
            if any(pair):
                ensure(all(re.fullmatch("[1-9][0-9]{0,6}",x or "") for x in pair),"时长须成对填写正整数秒")
                times[cat].append(tuple(map(int,pair)))
    for ident in all_cases.keys()-seen:
        counts[ident.split(".")[-1]]["missing"]+=1
    stats={}
    for cat,c in counts.items():
        p=c["tp"]+c["fp"]
        n=c["tp"]+c["fn"]
        precision=round(c["tp"]*100/p,2) if p else None
        complete=not c["missing"] and not c["unknown"] and bool(c["negative_checked"])
        recall=round(c["tp"]*100/n,2) if complete and n else None
        ok=bool(complete and p and n and c["tp"]*100>=p*key["precision"] and c["tp"]*100>=n*key["recall"])
        stats[cat]=dict(**{k:c[k] for k in ("tp","fp","fn","tn","missing","unknown","negative_checked")},
                        precision_pct=precision,recall_pct=recall,threshold_met=ok,
                        manual_seconds=timing([a for a,b in times[cat]]),
                        tool_seconds=timing([b for a,b in times[cat]]))
    return {"registration":expected,"batch":key["batch"],"synthetic":key["synthetic"],
            "required_precision":key["precision"],"required_recall":key["recall"],
            "unsupported":key["unsupported"],"by_category":stats,"unresolved":unresolved,"approval":None}
