"""Point-in-time operational checks. A clear snapshot never authorizes release or payment."""
from collections import defaultdict
from decimal import Decimal, localcontext
import json
from . import flow, store

LABELS = {
    "synthetic": "内置示例不纳入正式批次",
    "superseded": "版本已替代",
    "year_collision": "不同单据年度发现相同明细，需人工核查",
    "no_invoices": "缺少发票行",
    "missing_total": "尚未提供控制总额",
    "variance": "控制总额存在差异",
    "unsigned": "缺少独立总额签认",
    "pending": "双人复核未完成",
    "conflict": "复核意见冲突",
    "follow_up": "复核待跟进",
    "confirmed": "仍有已确认问题，须修订源数据或更正复核结论",
    "unticketed": "预警尚未建单",
    "open_tickets": "预警工单未关闭",
    "prior_tickets": "前序版本仍有未结工单",
}


def active_conflicts(db):
    """Conservative retrospective screen for duplicate content already in a 0.5.0 database."""
    years = {}
    for batch, text in db.execute("""SELECT id,report FROM batches b
            WHERE NOT EXISTS (SELECT 1 FROM registry WHERE parent=b.id)"""):
        report = json.loads(text)
        if not report["synthetic"]:
            years[batch] = report["basis"]["year"]
    seen = defaultdict(set)
    for batch, kind, content in db.execute("SELECT batch,kind,content FROM documents"):
        if batch not in years:
            continue
        seen[kind, content].add(batch)
    return {i for group in seen.values() if len({years[j] for j in group}) > 1 for i in group}


def snapshot(db, batch, report, collisions=None):
    """Only non-sensitive counters. Re-evaluate current versions, votes and tickets on each read."""
    i = batch["id"]
    sign = db.execute("SELECT actor FROM signoffs WHERE batch=?", (i,)).fetchone()
    signed = bool(sign and sign[0] != batch["creator"])
    counts = flow.compare(db, i, report)["counts"]
    current = dict(db.execute("SELECT alert,status FROM tickets WHERE batch=? ORDER BY id", (i,)))
    prior = {}
    # Carry open obligations across revisions even if a later rule change hides the alert.
    for key, alert, status in db.execute("""WITH RECURSIVE history(batch) AS (
            SELECT parent FROM registry WHERE batch=? UNION
            SELECT r.parent FROM registry r JOIN history h ON h.batch=r.batch
        ) SELECT t.batch,t.alert,t.status FROM tickets t JOIN history h ON h.batch=t.batch ORDER BY t.id""", (i,)):
        prior[key, alert] = status
    superseded = bool(db.execute("SELECT 1 FROM registry WHERE parent=?", (i,)).fetchone())
    collision = i in (active_conflicts(db) if collisions is None else collisions)
    return assess(batch, report, counts, current, signed, superseded, collision,
                  sum(state != "closed" for state in prior.values()))


def assess(batch, report, counts, current, signed, superseded, collision, prior_open):
    """Shared by the live view and the offline evidence consistency check."""
    i = batch["id"]
    totals = report["control"]["totals"]
    blockers = {}
    def flag(key, n):
        if n:
            blockers[key] = int(n)
    flag("synthetic", report["synthetic"])
    flag("superseded", superseded)
    flag("year_collision", collision)
    flag("no_invoices", not report["control"]["lines"])
    flag("missing_total", not report["control"]["provided"])
    flag("variance", sum(t["difference"] not in (None, "0") for t in totals))
    flag("unsigned", not signed)
    for name in ("pending", "conflict", "follow_up", "confirmed"):
        flag(name, counts[name])
    flag("unticketed", sum(a["id"] not in current for a in report["alerts"]))
    flag("open_tickets", sum(state != "closed" for state in current.values()))
    flag("prior_tickets", prior_open)
    return dict(batch=i, pin=batch["pin"], signed=signed, clear=not blockers, blockers=blockers,
                issues=[dict(code=k, label=LABELS[k], count=v) for k, v in blockers.items()], approval=None)


def portfolio(db):
    """Partition raw gross by current control state without changing the source total."""
    collisions = active_conflicts(db)
    checks, sums = [], defaultdict(lambda: defaultdict(Decimal))
    with localcontext() as ctx:
        ctx.prec = 96
        for row in db.execute("""SELECT * FROM batches b WHERE NOT EXISTS
                (SELECT 1 FROM registry WHERE parent=b.id) ORDER BY id DESC"""):
            report = json.loads(row["report"])
            if report["synthetic"]:
                continue
            check = snapshot(db, row, report, collisions)
            checks.append(check)
            bucket = "clear" if check["clear"] else "signed_hold" if check["signed"] else "unsigned"
            for t in report["control"]["totals"]:
                sums[t["currency"]][bucket] += Decimal(t["gross"])
        result = [dict(currency=k, **{name: format(sums[k][name], "f")
                         for name in ("clear", "signed_hold", "unsigned")}) for k in sorted(sums)]
    return dict(checks=checks, amounts=result, approval=None)


def preflight(db, archive):
    """Read one consistent SQLite snapshot, checking external coverage when provided."""
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("SQLite 结构或关联校验失败")
    state = store.verify(db)
    result = portfolio(db)
    issues = []
    if not result["checks"]:
        issues.append("no_business_batches")
    if any(not b["clear"] for b in result["checks"]):
        issues.append("batch_blockers")
    if not archive:
        issues.append("no_independent_archive")
        covered = None
    else:
        checkpoint = archive.check(db)
        covered = checkpoint["count"] if checkpoint else 0
        if not checkpoint:
            issues.append("no_checkpoint")
        if covered != state["count"]:
            issues.append("archive_behind")
    return dict(**result, audit=state, archived_events=covered, issues=issues,
                status="hold" if issues else "checks_clear", checked_at=store.utc())
