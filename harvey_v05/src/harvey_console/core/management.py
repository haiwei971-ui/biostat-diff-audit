"""Print-friendly, bilingual snapshot. Never include reviewer notes or raw business keys."""
from decimal import Decimal
from html import escape

STYLE = """
*{box-sizing:border-box}body{margin:0;color:#14323e;background:#eef3f4;font:15px/1.5 system-ui,sans-serif}
main,nav{width:min(1170px,94%);margin:auto}header{background:#102e39;color:#fff}nav,.head{display:flex;align-items:center;
justify-content:space-between;gap:12px;flex-wrap:wrap}nav{padding:18px 0}nav strong{font-size:20px;letter-spacing:-.5px}
button,a{font:600 14px system-ui;text-decoration:none;padding:8px 13px;color:#183c45;background:#fff;border:1px solid #cee0df;border-radius:7px;cursor:pointer}
nav b{background:#6ee2ba;color:#103943;padding:2px 7px;border-radius:5px;margin-right:10px}
h1{font-size:clamp(27px,4vw,38px);line-height:1.16;letter-spacing:-1.3px;margin:8px 0}h2{font-size:20px;margin:0 0 10px}
.head{padding:28px 0 22px}.kicker{font-size:12px;font-weight:750;color:#106a60;letter-spacing:1px}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
section,article{border:1px solid #d9e3e6;border-radius:13px;background:white;padding:20px;margin-bottom:15px}
article strong{display:block;font-size:30px;color:#106e61;font-variant-numeric:tabular-nums}article:nth-child(2) strong{color:#a24d1e}
small,footer,p{font-size:13px;color:#4d6974}p{margin:8px 0 0}.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums;font-size:14px}
th,td{border-bottom:1px solid #e0e8eb;padding:9px 10px;white-space:nowrap}
th{font-weight:600;color:#44616b;background:#f0f5f6;font-size:12px}th:first-child,td:first-child{text-align:left}
.bar{display:inline-block;vertical-align:middle;background:#e3eeec;height:7px;width:74px;margin-right:8px;border-radius:5px;overflow:hidden}
.bar i{display:block;height:100%;background:#108578}footer{padding:8px 0 36px;overflow-wrap:anywhere}
html[lang=en] .cn,html[lang=zh] .en{display:none}
@media(max-width:720px){.grid{grid-template-columns:1fr 1fr}section,article{padding:12px}article strong{font-size:23px}}
@media print{body{background:white;font-size:10pt}header,nav{background:white;color:#163744}main,nav{width:100%}
button,a,.bar{display:none}tr,article{break-inside:avoid}.scroll{overflow:visible}section,article{padding:9px;margin-bottom:7px}
h2{break-after:avoid}th,td{padding:4px;font-size:8pt}.head{padding:8px 0}h1{font-size:22px}p,small,footer{font-size:8pt}
@page{size:landscape;margin:12mm}}
"""


def tx(en, zh):
    return f'<span class="en">{escape(en)}</span><span class="cn">{escape(zh)}</span>'


def cell(value):
    return "—" if value is None else escape(str(value))


def number(value):
    if value is None:
        return "—"
    formatted = format(Decimal(value), ",f")
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


def rate(pct):
    if pct is None:
        return "—"
    return f'<span class="bar"><i style="width:{pct}%"></i></span>{pct}%'


def table(headers, rows):
    head = "".join(f"<th>{tx(a,b)}</th>" for a, b in headers)
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in rows)
    if not body:
        return "<p>" + tx("No eligible observations", "暂无符合条件的记录") + "</p>"
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def section(title, content, note):
    return f"<section><h2>{tx(*title)}</h2>{content}<p>{tx(*note)}</p></section>"


def management(report, pin, dual=None, check=None):
    a = report.get("analytics")
    p = report["purchasing"]
    label = tx("SYNTHETIC PILOT", "合成演示") if report["synthetic"] else tx("PRIVATE SNAPSHOT", "本地报告")
    label += "  /  " + cell(report["erp"].upper()) + "  /  " + cell(a["cutoff"] if a else None)
    parts = [f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Harvey BioStat Review · Management</title><style>{STYLE}</style></head><body>
<header><nav><strong><b>H</b>Harvey BioStat Review</strong><div>
<button onclick="document.documentElement.lang=document.documentElement.lang==='en'?'zh':'en'">{tx("中文","English")}</button>
<button onclick="window.print()">{tx("Print / PDF","打印或存为 PDF")}</button></div></nav></header>
<main><div class="head"><div><div class="kicker">{label}</div>
<h1>{tx("Procurement performance" if a else "Review summary", "采购绩效简报" if a else "复核简报")}</h1></div>"""]
    if not dual:
        parts.append('<a href="index.html">' + tx("Open review queue", "进入复核工作台") + '</a>')
    parts.append("</div>")
    if check:
        titles = {"synthetic":"Demo batch", "superseded":"Superseded version",
                  "year_collision":"Possible cross-year duplicate", "no_invoices":"Missing invoices",
                  "missing_total":"Missing control total", "variance":"Control variance",
                  "unsigned":"No independent sign-off", "pending":"Pending dual review",
                  "conflict":"Disputed results", "follow_up":"Follow-up required",
                  "confirmed":"Confirmed exceptions", "unticketed":"Alerts without tickets",
                  "open_tickets":"Open tickets", "prior_tickets":"Open tickets from earlier versions"}
        message = tx("Control totals signed", "总额已签认") if check["signed"] else tx("Control totals unsigned", "总额未签认")
        if check["issues"]:
            message += table([("Hold reason","待处理原因"),("Count","数量")], [
                [tx(titles[t["code"]],t["label"]),t["count"]] for t in check["issues"]])
        parts.append(section(("Batch checks clear","批次检查已通过") if check["clear"] else
                             ("Batch on hold","批次待处理"),message,
                             ("Snapshot at export. Check archive coverage separately. No payment authorization.",
                              "状态取自导出时点。请另行核对归档覆盖范围，批次检查不构成付款授权。")))
    if dual:
        c = dual["counts"]
        rows = [[c[k] for k in ("confirmed", "cleared", "conflict", "follow_up", "pending")] + [dual["outstanding"]]]
        parts.append(section(("Independent review", "双人复核"), table([
            ("Confirmed incl. rulings", "确认问题（含裁决）"), ("Cleared incl. rulings", "排除问题（含裁决）"), ("Conflict", "意见冲突"),
            ("Follow up", "待跟进"), ("Pending", "未完成"), ("Outstanding", "待处理合计")], rows),
            ("See decisions.csv for task IDs. Conflicts require a separate decision. Agreement is not approval.",
             "逐项结论见 decisions.csv。冲突需另行裁决，双方一致不代表审批通过。")))
    if a:
        d = a["delivery"]
        if a["receipt_date_basis"] in ("posting", "transaction"):
            parts.append("<article>"+tx("Timing uses posting or transaction dates as a proxy. Verify physical receipt dates before assessing the supplier.",
                                        "交期使用过账日或交易日作为近似值，评价供应商前请核对实际到货日。")+"</article>")
        stats = [(tx("On-time in full","按时收齐率"), d["otd_pct"]+"%" if d["scored"] else "—",
                  f'{d["on_time"]} / {d["scored"]} '+tx("scored lines","已评分订单行")),
                 (tx("Overdue open","逾期未收齐"), d["overdue"], str(d["late"])+" "+tx("completed late","行迟到收齐")),
                 (tx("Comparable groups","可比组"), f'{p["comparable_rows"]} / {p["rows"]}',
                  str(p["excluded_rows"])+" "+tx("excluded","组排除")),
                 (tx("Review tasks","复核任务"), len(report["tasks"]),
                  tx("Snapshot before review","复核前快照") if not dual else tx("See dual review","见双人复核"))]
        parts.append('<div class="grid">' + "".join(f"<article>{k}<strong>{v}</strong><small>{hint}</small></article>"
                     for k, v, hint in stats) + "</div>")
        rows = [[s["supplier"], cell(s.get("stable")), s["first_order_row"], s["lines"], rate(s["otd_pct"]),
                 f'{s["on_time"]}/{s["scored"]}', s["late"], s["overdue"], s["not_due"], s["unknown"],
                 s["price_review"], s["excluded"]] for s in sorted(a["suppliers"],
                    key=lambda x: (-x["overdue"], -x["late"], -x["excluded"], x["supplier"]))[:12]]
        parts.append(section(("Supplier performance", "供应商表现"), table([
            ("Supplier", "供应商"), ("Stable ID","稳定代号"), ("PO row","首笔订单行"), ("Lines","订单行"), ("On time","按时收齐率"),
            ("On / due", "按时 / 评分"), ("Late","迟到"), ("Overdue","逾期"), ("Future","未到期"),
            ("Unknown","待核"), ("Price flags","价差"), ("Excluded","排除")], rows),
            (f'{len(a["suppliers"])} supplier codes. Up to 12 shown by overdue and late lines. '
             f'{d["unknown"]} unknown and {d["not_due"]} future lines excluded from the rate. '
             f'{a["unassigned_groups"]} groups without a unique PO. Check small denominators.',
             f'共 {len(a["suppliers"])} 个供应商代号。按逾期和迟到行数列示前 12 个。'
             f'{d["unknown"]} 行信息不足，{d["not_due"]} 行未到期，均未评分。'
             f'{a["unassigned_groups"]} 组无法唯一关联订单。小样本需结合分母判断。')))
        rows = [[code, v["rows"], number(v["billed"]), number(v["above"]), number(v["below"]), number(v["net"]),
                 v["excluded_lines"], number(v["excluded_billed"])] for code,v in p["by_currency"].items()]
        parts.append(section(("Invoice exposure", "发票金额与风险"), table([
            ("Currency","币种"), ("Groups","可比组"), ("Billed","可比开票额"), ("Above PO","高于订单"),
            ("Below PO","低于订单"), ("Net","净差"), ("Excluded lines","排除行"), ("Excluded gross","排除行原额")], rows),
            ("Excluded gross may include duplicate invoices. Never add it to comparable spend.",
             "排除行原额可能包含重复发票，不能加到可比采购金额中。")))
        rows = [[v["currency"],v["reference_lines"],*[number(v[k]) if v["reference_lines"] else "—"
                 for k in ("reference_value","compared_spend","lower","higher","net_reference")],
                 v["month_pairs"], *[number(v[k]) if v["month_pairs"] else "—" for k in ("prev_lower","prev_higher")]]
                for v in a["costs"]]
        parts.append(section(("Cost versus reference", "成本与基准差异"), table([
            ("Currency","币种"), ("PO lines","基准行"), ("Reference","基准额"), ("Actual","实际额"),
            ("Lower","少支出"), ("Higher","多支出"), ("Net lower","净少支出"), ("MoM pairs","月对"),
            ("MoM lower","环比减少"), ("MoM higher","环比增加")], rows),
            ("Reference price × current volume minus actual spend. Month-on-month effects use prior-month weighted prices. "
             "Keep the two estimates separate. Neither confirms booked savings.",
             "基准单价乘以当期数量后减去开票额。环比按上月加权均价计算。两项估算不可相加，均不能当作已入账节约。")))
        points = sorted(a["trends"], key=lambda x: (x["month"], abs(Decimal(x["change_pct"] or "0"))), reverse=True)
        rows = [[v["month"],v["supplier"],v["item"],cell(v["unit"]),v["currency"],number(v["quantity"]),
                 number(v["avg_price"]),v["change_pct"]+"%" if v["change_pct"] is not None else "—",
                 number(v["prior_month_effect"])] for v in points[:16]]
        parts.append(section(("Monthly purchase prices", "采购价格趋势"), table([
            ("Month","月份"), ("Supplier","供应商"), ("Item","物料"), ("Unit","单位"), ("Currency","币种"),
            ("Quantity","数量"), ("Weighted price","加权价"), ("Change","环比"), ("Prior cost − actual","上月价差影响")], rows),
            (f'{a["trend_invoice_lines"]} dated comparable invoice lines. {a["undated_comparable_lines"]} without dates. '
             'Up to 16 monthly groups shown. Same vendor, item, unit and currency. A missing month gives no change estimate.',
             f'{a["trend_invoice_lines"]} 行可比发票有日期，{a["undated_comparable_lines"]} 行无日期。'
             '展示最近 16 个分组。按同一供应商、物料、单位和币种比较，月份不连续时不估算环比。')))
        if not dual:
            parts.append('<nav>'+''.join(f'<a download href="{k}.csv">{k}.csv</a>'
                         for k in ("suppliers", "delivery", "trends", "costs", "matches"))+'</nav>')
    parts.append('<footer>'+tx("Advisory only · no payment approval or electronic signature.",
                               "仅供辅助复核，不作为付款授权或电子签名。")+f'<br>Review SHA-256 · {pin}</footer></main></body></html>')
    return "".join(parts).encode("utf-8")
