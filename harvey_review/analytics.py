"""Supplier metrics from dated order lines and comparable invoice transactions."""
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from io import StringIO
import csv

from .matching import fmt
from .tables import TableError

ZERO = Decimal(0)


def rounded(value, places=2):
    return format(value.quantize(Decimal(1).scaleb(-places)), "f")


def completion(due, cutoff, ordered, receipts, valid=True):
    """Score a due line once. Partial receipts count only when the order is filled."""
    if due is None or not valid:
        return "unknown", None
    if due > cutoff:
        return "not_due", None
    if any(d is None and qty for d, qty in receipts):
        return "unknown", None
    cumulative = ZERO
    for dt, amount in sorted((d, qty) for d, qty in receipts if d and qty):
        if dt > cutoff:
            break
        cumulative += amount
        if cumulative >= ordered:
            return ("on_time" if dt <= due else "late"), dt
    return "overdue", None


def summary(events):
    counts = Counter(events)
    scored = sum(counts[k] for k in ("on_time", "late", "overdue"))
    return dict(scored=scored, on_time=counts["on_time"], late=counts["late"],
                overdue=counts["overdue"], not_due=counts["not_due"], unknown=counts["unknown"],
                otd_pct=rounded(Decimal(counts["on_time"]) * 100 / scored) if scored else None)


def previous(month):
    y, m = map(int, month.split("-"))
    return f"{y-1:04d}-12" if m == 1 else f"{y:04d}-{m-1:02d}"


def trends(lines):
    """Monthly weighted prices. Compare consecutive calendar months at current volume."""
    groups = defaultdict(lambda: [ZERO, ZERO])
    for supplier, item, unit, currency, dt, qty, amount in lines:
        pair = groups[supplier, item, unit, currency, dt.isoformat()[:7]]
        pair[0] += qty
        pair[1] += amount
    rows = []
    with localcontext() as ctx:
        ctx.prec = 96
        for key, (qty, amount) in sorted(groups.items()):
            vendor, item, unit, currency, month = key
            prior = groups.get((*key[:-1], previous(month)))
            change = impact = None
            if prior and prior[1] > 0:
                # Form the difference before division to avoid rounding a baseline price.
                diff = prior[1] * qty - amount * prior[0]
                impact = rounded(diff / prior[0])
                change = rounded(-diff * 100 / (prior[1] * qty))
            rows.append(dict(supplier=vendor, item=item, unit=unit, currency=currency, month=month,
                             quantity=fmt(qty), amount=fmt(amount), avg_price=rounded(amount / qty, 6),
                             change_pct=change, prior_month_effect=impact))
    return rows


def analyze(tables, purchase, cutoff):
    """Compute receipt performance independently from invoice quality."""
    for role, key in [("orders", "promised_date"), ("receipts", "receipt_date"), ("invoices", "invoice_date")]:
        for row in tables[role]:
            if row.get(key):
                if not cutoff:
                    raise TableError("Dated exports require --as-of YYYY-MM-DD.")
                if role != "orders" and row[key] > cutoff:
                    raise TableError(f"Filter {role} to the cutoff. Later date at row {row['row']}.")
    by_role = {role: {r["row"]: r for r in rows} for role, rows in tables.items()}
    vendors, items, detail, history = {}, {}, [], []
    by_vendor = defaultdict(list)
    metrics = defaultdict(lambda: dict(reference_lines=0, lower=ZERO, higher=ZERO, reference_value=ZERO,
                                       compared_spend=ZERO, prev_lower=ZERO, prev_higher=ZERO, month_pairs=0))
    missing_dates = unassigned = 0
    with localcontext() as ctx:
        ctx.prec = 96
        for group in purchase["groups"]:
            refs = group["rows"]
            if len(refs["orders"]) != 1:
                unassigned += 1
                continue
            po = by_role["orders"][refs["orders"][0]]
            vendor = vendors.setdefault(po["supplier_id"], f"S{len(vendors)+1:04d}")
            item = items.setdefault(po["item_id"], f"I{len(items)+1:05d}")
            receipts = [by_role["receipts"][n] for n in refs["receipts"]]
            valid = "M05" not in group["rules"] and all(
                r["receipt_uom"] == po["po_uom"] and r["supplier_id"] == po["supplier_id"]
                and r["item_id"] == po["item_id"] for r in receipts)
            due = po.get("promised_date")
            state, filled = completion(due, cutoff, po["po_qty"],
                                       [(r.get("receipt_date"), r["received_qty"]) for r in receipts], valid)
            delay = ((filled or cutoff) - due).days if state in ("overdue", "late") else None
            data = dict(group=group["id"], supplier=vendor, item=item, order_row=po["row"],
                        due=due.isoformat() if due else None, filled=filled.isoformat() if filled else None,
                        delivery=state, delay_days=delay, match=group["status"], reference_effect=None,
                        currency=po["po_currency"])
            detail.append(data)
            by_vendor[vendor].append(data)
            group["performance"] = data
            if not group["comparable"]:
                continue
            cost = metrics[po["po_currency"]]
            ref = po.get("reference_unit_price")
            if ref and ref > ZERO:
                actual = Decimal(group["variance"]["billed"])
                target = ref * po["po_qty"]
                cost["reference_lines"] += 1
                cost["reference_value"] += target
                cost["compared_spend"] += actual
                cost["lower"] += max(target - actual, ZERO)
                cost["higher"] += max(actual - target, ZERO)
                data["reference_effect"] = fmt(target - actual)
            for n in refs["invoices"]:
                inv = by_role["invoices"][n]
                when = inv.get("invoice_date")
                if not when:
                    missing_dates += 1
                    continue
                qty = inv["invoice_qty"]
                amount = inv.get("line_amount", qty * inv["invoice_unit_price"])
                history.append((vendor, item, po["po_uom"], po["po_currency"], when, qty, amount))
        monthly = trends(history)
        for point in monthly:
            if point["prior_month_effect"] is not None:
                delta = Decimal(point["prior_month_effect"])
                cost = metrics[point["currency"]]
                cost["prev_lower"] += max(delta, ZERO)
                cost["prev_higher"] += max(-delta, ZERO)
                cost["month_pairs"] += 1
        costs = []
        for code, cost in sorted(metrics.items()):
            cost["net_reference"] = cost["lower"] - cost["higher"]
            costs.append(dict(currency=code, **{k: fmt(v) if isinstance(v, Decimal) else v
                                               for k, v in cost.items()}))
    suppliers = []
    for vendor, rows in sorted(by_vendor.items()):
        counts = Counter(r["match"] for r in rows)
        suppliers.append(dict(supplier=vendor, lines=len(rows), first_order_row=rows[0]["order_row"],
                              **summary(r["delivery"] for r in rows),
                              matched=counts["matched"], price_review=counts["price_review"],
                              excluded=counts["excluded"]))
    basis = next((r["date_basis"] for r in tables["receipts"] if r.get("receipt_date")), None)
    return dict(receipt_date_basis=basis, cutoff=cutoff.isoformat() if cutoff else None, delivery=summary(d["delivery"] for d in detail),
                suppliers=suppliers, trends=monthly, costs=costs, unassigned_groups=unassigned,
                trend_invoice_lines=len(history), undated_comparable_lines=missing_dates)


def csv_export(rows, fallback):
    stream = StringIO(newline="")
    fields = list(rows[0]) if rows else fallback
    writer = csv.writer(stream)
    writer.writerow(fields)
    for row in rows:
        values = [row[k] for k in fields]
        writer.writerow(["'" + v if isinstance(v, str) and v.startswith(("=", "+", "@", "-"))
                         and k == "unit" else v for k, v in zip(fields, values)])
    return stream.getvalue().encode("utf-8-sig")


def exports(metrics, purchase):
    detail = [g["performance"] for g in purchase["groups"] if "performance" in g]
    return {"suppliers.csv": csv_export(metrics["suppliers"], ["supplier", "lines", "otd_pct"]),
            "trends.csv": csv_export(metrics["trends"], ["supplier", "item", "unit", "currency", "month",
                                                         "quantity", "amount", "avg_price", "change_pct",
                                                         "prior_month_effect"]),
            "delivery.csv": csv_export(detail, ["group", "supplier", "item", "order_row", "delivery"]),
            "costs.csv": csv_export(metrics["costs"], ["currency", "reference_lines", "net_reference"])}
