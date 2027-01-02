"""Aggregate independently by PO line. Never create a receipt × invoice join."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal, localcontext
from io import StringIO

from .tables import LAYOUT, TableError

DELIVERY_REASONS = {
    "D01": ("Received late", "Check the first date the full ordered quantity was received."),
    "D02": ("Overdue balance", "Escalate the undelivered balance and verify the cutoff."),
    "D03": ("Unscored delivery", "Check missing receipt dates, duplicate rows or identity conflicts."),
}
REASONS = {
    "M01": ("Missing order", "Locate the order line or correct the PO reference."),
    "M02": ("Duplicate order key", "Confirm the correct order version and purchasing entity."),
    "M03": ("Missing receipt", "Verify the delivery and the receipt cut-off."),
    "M04": ("Missing invoice", "Confirm billing status and the invoice cut-off."),
    "M05": ("Repeated receipt line", "Check the goods receipt document and line across all orders."),
    "M06": ("Repeated invoice line", "Check for duplicate exports or billing across all orders."),
    "M07": ("Supplier conflict", "Reconcile the vendor identifiers across the three sources."),
    "M08": ("Item conflict", "Confirm the material identifier and any approved substitution."),
    "M09": ("Unit conflict", "Check pack sizes and normalize all units upstream."),
    "M10": ("Currency conflict", "Check the transaction currency. No conversion was applied."),
    "M11": ("Receipt differs from order", "Check open quantities, partial receipts and amendments."),
    "M12": ("Invoice differs from order", "Verify unbilled or excess quantities against the order."),
    "M13": ("Invoice exceeds receipts", "Check the billed excess against evidence of delivery."),
    "M14": ("Invoice below receipts", "Confirm any remaining invoice or quantity adjustment."),
    "M15": ("Price above order", "Check effective prices, amendments and taxes."),
    "M16": ("Price below order", "Confirm credits, discounts and contract terms."),
    "M17": ("Incomplete PO reference", "Supply the original PO number and line. No match was inferred."),
}
ZERO = Decimal(0)


def fmt(n):
    return format(n, "f")


def group_key(role, row):
    if not row["po_id"] or not row["po_line"]:
        return (None, role, row["row"])
    return row["po_id"], row["po_line"]


def document(row, kind):
    return row["supplier_id"], row.get(kind + "_year"), row[kind + "_id"], row[kind + "_line"]


def total(rows, key):
    return sum((v[key] for v in rows), ZERO)


def row_refs(group):
    return {role: [r["row"] for r in rows] for role, rows in group.items()}


def reconcile_tables(tables):
    """One purchasing entity per run. Return source row numbers, never business identifiers."""
    groups = {}
    duplicates = {kind: Counter(document(r, kind) for r in tables[kind + "s"])
                  for kind in ("receipt", "invoice")}
    for role in LAYOUT:
        for row in tables[role]:
            key = group_key(role, row)
            groups.setdefault(key, {k: [] for k in LAYOUT})[role].append(row)
    result = []
    totals = defaultdict(lambda: dict(rows=0, billed=ZERO, above=ZERO, below=ZERO,
                                     excluded_lines=0, excluded_billed=ZERO))
    with localcontext() as ctx:
        ctx.prec = 50
        for number, (key, group) in enumerate(groups.items(), 1):
            pos, rec, inv = (group[role] for role in LAYOUT)
            reasons = []
            if key[0] is None:
                reasons.append("M17")
            if len(pos) != 1:
                reasons.append("M02" if pos else "M01")
            if pos and not rec:
                reasons.append("M03")
            if pos and not inv:
                reasons.append("M04")
            for kind, rows, code in (("receipt", rec, "M05"), ("invoice", inv, "M06")):
                if any(duplicates[kind][document(r, kind)] > 1 for r in rows):
                    reasons.append(code)
            for field, code in (("supplier_id", "M07"), ("item_id", "M08")):
                if len({r[field] for rows in group.values() for r in rows}) > 1:
                    reasons.append(code)
            units = {r["po_uom"] for r in pos} | {r["receipt_uom"] for r in rec} | {r["invoice_uom"] for r in inv}
            currencies = {r["po_currency"] for r in pos} | {r["invoice_currency"] for r in inv}
            if len(units) > 1:
                reasons.append("M09")
            if len(currencies) > 1:
                reasons.append("M10")
            valid_identity = not set(reasons).intersection({
                "M01", "M02", "M05", "M06", "M07", "M08", "M09", "M17"})
            qty = {}
            if valid_identity:
                ordered = pos[0]["po_qty"]
                received, billed = total(rec, "received_qty"), total(inv, "invoice_qty")
                qty = dict(ordered=fmt(ordered), received=fmt(received) if rec else None,
                           invoiced=fmt(billed) if inv else None, unit=pos[0]["po_uom"])
                if rec and ordered != received:
                    reasons.append("M11")
                if inv and ordered != billed:
                    reasons.append("M12")
                if rec and inv and billed != received:
                    reasons.append("M13" if billed > received else "M14")
            comparable = not reasons
            case = dict(id=f"G{number:05d}", rows=row_refs(group), rules=reasons, quantities=qty,
                        comparable=comparable, variance=None)
            if comparable:
                price = pos[0]["po_unit_price"]
                currency = pos[0]["po_currency"]
                entry = totals[currency]
                above = below = invoiced = ZERO
                lines = []
                for line in inv:
                    value = line.get("line_amount", line["invoice_qty"] * line["invoice_unit_price"])
                    difference = value - line["invoice_qty"] * price
                    lines.append(dict(row=line["row"], quantity=fmt(line["invoice_qty"]),
                                      price=fmt(line["invoice_unit_price"]), delta=fmt(difference)))
                    invoiced += value
                    above += max(difference, ZERO)
                    below += max(-difference, ZERO)
                if above:
                    reasons.append("M15")
                if below:
                    reasons.append("M16")
                entry["rows"] += 1
                entry["above"] += above
                entry["below"] += below
                entry["billed"] += invoiced
                case["variance"] = dict(currency=currency, ordered=fmt(ordered * price),
                                        billed=fmt(invoiced), above=fmt(above), below=fmt(below),
                                        net=fmt(above - below), po_price=fmt(price), lines=lines)
            else:
                for line in inv:
                    entry = totals[line["invoice_currency"]]
                    entry["excluded_lines"] += 1
                    entry["excluded_billed"] += line.get("line_amount", line["invoice_unit_price"] * line["invoice_qty"])
            case["status"] = ("excluded" if not comparable else "price_review" if reasons else "matched")
            result.append(case)
    if any(sum(len(g["rows"][k]) for g in result) != len(tables[k]) for k in LAYOUT):
        raise TableError("Source row count mismatch.")
    flags = [g for g in result if g["rules"]]
    excluded = sum(not g["comparable"] for g in result)
    summary = {code: {k: fmt(v) if isinstance(v, Decimal) else v for k, v in entry.items()}
               for code, entry in sorted(totals.items())}
    with localcontext() as ctx:
        ctx.prec = 50
        for currency, entry in totals.items():
            summary[currency]["net"] = fmt(entry["above"] - entry["below"])
    return dict(mode="three_way", rows=len(result), source_rows={k: len(tables[k]) for k in LAYOUT},
                flagged_rows=len(flags), price_reviews=len(flags) - excluded, matched_rows=len(result) - len(flags),
                excluded_rows=excluded, comparable_rows=len(result) - excluded,
                counts=dict(sorted(Counter(x for g in flags for x in g["rules"]).items())),
                by_currency=summary, groups=result)


def locations(case, limit=6):
    labels = []
    for key, label in zip(LAYOUT, ("PO", "GR", "INV")):
        rows = case["rows"][key]
        text = ",".join(map(str, rows[:limit])) or "—"
        if len(rows) > limit:
            text += f" (+{len(rows)-limit})"
        labels.append(label + " " + text)
    return " · ".join(labels)


def ledger(data):
    """A one-record-per-group audit export with controlled values and physical source rows."""
    stream = StringIO(newline="")
    out = csv.writer(stream)
    out.writerow(["group", "status", "rules", "order_rows", "receipt_rows", "invoice_rows",
                  "ordered_qty", "received_qty", "invoice_qty", "unit", "currency",
                  "po_amount", "billed", "above", "below", "net"])
    for g in data["groups"]:
        v, q = g["variance"] or {}, g["quantities"]
        unit = q.get("unit", "")
        if unit.startswith("-"):
            unit = "'" + unit
        out.writerow([g["id"], g["status"], " ".join(g["rules"]),
                      *[" ".join(map(str, g["rows"][k])) for k in LAYOUT],
                      q.get("ordered"), q.get("received"), q.get("invoiced"), unit,
                      *[v.get(k) for k in ("currency", "ordered", "billed", "above", "below", "net")]])
    return stream.getvalue().encode("utf-8-sig")
