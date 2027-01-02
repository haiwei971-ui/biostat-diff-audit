"""In-memory ingestion. Keep source digests, mapped labels and redacted results only."""
import base64
import csv
import hashlib
import io
import zlib
from datetime import date
from decimal import Decimal, localcontext
from importlib.resources import files
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from . import VERSION, ledger
from .core import tables as tab
from .core.analytics import analyze
from .core.matching import reconcile_tables
from .core.worklist import collect, canonical, ReviewLimit

DEFAULTS = {"target": 90, "minimum": 3, "rise": 10}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(ok, message):
    if not ok:
        raise tab.TableError(message)


def demo():
    return dict(profile="standard", cutoff="2026-12-31", rules=DEFAULTS, comma=False,
                uploads={k: {"format": "csv", "data": base64.b64encode(
                    files("harvey_console.core").joinpath("pilot-" + k + ".csv").read_bytes()
                ).decode()} for k in tab.LAYOUT})


def alerts(metrics, rules):
    spikes = {}
    for t in metrics["trends"]:
        if t["change_pct"] and Decimal(t["change_pct"]) >= rules["rise"]:
            spikes.setdefault(t["supplier"], []).append(t)
    result = []
    for s in metrics["suppliers"]:
        code = s["supplier"]
        def flag(kind, level, reason):
            result.append(dict(id=code+"-"+kind, supplier=code, kind=kind, level=level,
                               reason=reason, order_row=s["first_order_row"]))
        if s["overdue"]:
            flag("overdue", 3, f'{s["overdue"]} 行到期未收齐，核对未交余额和收货截止日期')
        if s["scored"] >= rules["minimum"] and s["on_time"]*100 < rules["target"]*s["scored"]:
            flag("delivery", 2, f'准时率 {s["otd_pct"]}%（{s["on_time"]}/{s["scored"]}），低于 {rules["target"]}%')
        if code in spikes:
            top = max(spikes[code], key=lambda x: Decimal(x["change_pct"]))
            flag("price", 2, f'{len(spikes[code])} 组环比上涨 ≥ {rules["rise"]}%，最高 +{top["change_pct"]}%'
                 f' · {top["month"]} / {top["item"]} / {top["currency"]} / {top["unit"]}')
        if s["unknown"] or s["excluded"]:
            flag("quality", 1, f'{s["unknown"]} 行交期无法评分，{s["excluded"]} 组排除金额比较，核对源单据')
    return sorted(result, key=lambda a: (-a["level"], a["supplier"]))


def ingest(data, preview=False, synthetic=False, context=None):
    profile = data.get("profile")
    check(profile in tab.PROFILES, "请选择 ERP 格式")
    uploads, selected = data.get("uploads"), data.get("mapping")
    check(isinstance(uploads, dict) and set(uploads) in ({"workbook"}, set(tab.LAYOUT)),
          "请选择一个工作簿或三份单据")
    check(selected is None or isinstance(selected, dict) and set(selected) == set(tab.LAYOUT)
          and all(isinstance(v, dict) for v in selected.values()), "映射需要覆盖三张表")
    comma = data.get("comma", False)
    check(type(comma) is bool, "小数点设置无效")
    sources, headers, tables, mapping = {}, {}, {}, {}
    def parse(role, rows, epoch=False, text=False):
        rows = list(rows)
        header = next((r for _, r in rows if any(x.strip() for x in r)), [])
        check(0 < len(header) <= tab.MAX_COLS and all(0 < len(x) <= 128 and x.isprintable()
              and tab.normalized(x) for x in header), f"{role} · 表头须非空且每列不超过 128 个字符")
        check(len({tab.normalized(c) for c in header}) == len(header), f"{role} · 表头重复或过于相似")
        hints = tab.suggest(role, header, profile)
        headers[role] = dict(labels=header, hints=hints, fields=list(tab.aliases(role, profile)),
                             required=[k for k in tab.LAYOUT[role]
                                       if not (profile == "sap" and k == "invoice_unit_price")])
        if preview:
            return
        try:
            choice = selected[role] if selected is not None else None
            fields = tab.header_map(role, header, profile, choice)
            mapping[role] = {k: header[i] for k,i in fields.items()}
            tables[role] = tab.records(role, rows, comma and text, profile, epoch, choice)
        except tab.TableError as exc:
            raise tab.TableError(f"{role} · {exc}") from None
    try:
        for role, doc in uploads.items():
            fmt = doc["format"]
            raw = base64.b64decode(doc["data"], validate=True)
            check(0 < len(raw) <= tab.MAX_FILE, "文件须非空且不超过 8 MB")
            sources[role] = dict(format=fmt, sha256=digest(raw))
            if fmt == "xlsx":
                with ZipFile(io.BytesIO(raw)) as z:
                    book = tab.Book(z)
                    for key in tab.LAYOUT if role == "workbook" else [role]:
                        parse(key, book.rows(key, role == "workbook"), book.epoch1904)
            else:
                check(role != "workbook" and fmt in ("csv", "tsv"), "仅支持 CSV、TSV 或 XLSX")
                parse(role, tab.csv_rows(raw), text=True)
        if preview:
            return headers
        cutoff = date.fromisoformat(data["cutoff"])
        check(cutoff.isoformat() == data["cutoff"], "截止日应为 YYYY-MM-DD")
        entities = {r["entity_id"] for rows in tables.values() for r in rows if "entity_id" in r}
        check(len(entities) <= 1, "发现多个法人，请分开导入")
        check(any(tables.values()), "三张表均无数据")
        rules = data.get("rules", DEFAULTS)
        check(isinstance(rules, dict) and rules.keys() == DEFAULTS.keys()
              and all(type(x) is int for x in rules.values()) and 1 <= rules["target"] <= 100
              and 1 <= rules["minimum"] <= 10000 and 1 <= rules["rise"] <= 1000, "预警阈值超出范围")
        purchase = reconcile_tables(tables)
        metrics = analyze(tables, purchase, cutoff)
        with localcontext() as ctx:
            ctx.prec = 96
            for cost in metrics["costs"]:
                cost["net_month"] = format(Decimal(cost["prev_lower"]) - Decimal(cost["prev_higher"]), "f")
        tasks = collect(purchase)
        extra=ledger.prepare(data,tables,purchase,metrics,mapping,synthetic,context) if context is not None else {}
        warnings=alerts(metrics,rules)
        if extra:
            # Ignore column ordering, retain exact spelling, including unmapped columns.
            extra["header_pins"]={role: digest(canonical(sorted(h["labels"]))) for role,h in headers.items()}
            stable={s["supplier"]:s["stable"] for s in metrics["suppliers"]}
            for warning in warnings:
                warning["stable"]=stable[warning["supplier"]]
        return dict(**extra,version=VERSION, synthetic=synthetic, sources=sources, erp=profile, mapping=mapping,
                    decimal_comma=comma, purchasing=purchase, analytics=metrics, tasks=tasks,
                    rules=rules, alerts=warnings, reviewer_decision=None)
    except (tab.TableError, ReviewLimit):
        raise
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, ArithmeticError, OSError, EOFError,
            csv.Error, BadZipFile, ET.ParseError, zlib.error, RuntimeError, AttributeError):
        raise tab.TableError("检查截止日期、文件格式、编码和工作表名称") from None


def pin(report):
    return digest(canonical(report))
