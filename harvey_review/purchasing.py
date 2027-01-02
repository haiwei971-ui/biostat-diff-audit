"""Reconcile one matched invoice line per PO line. Never sum across currencies."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal, localcontext
import io
import re

HEADER = ("supplier_id,po_id,po_line,item_id,invoice_id,invoice_line,po_qty,received_qty,"
          "invoice_qty,po_unit_price,invoice_unit_price,po_currency,invoice_currency,"
          "po_uom,receipt_uom,invoice_uom").split(",")
MAX_ROWS = 10_000
PROMPTS = {
    "PO-01": "Repeated invoice line. Check the original invoice and any duplicate export.",
    "PO-02": "Repeated PO line. Reconcile split invoices or deliveries before comparing amounts.",
    "PO-03": "Currency mismatch. Verify the contract currency and approved conversion basis.",
    "PO-04": "Unit mismatch. Check the pack size and approved item conversion.",
    "PO-05": "Billed quantity exceeds the received quantity. Reconcile the goods receipts.",
    "PO-06": "Billed quantity exceeds the order. Check amendments and the billed quantity.",
    "PO-07": "Invoice unit price is higher. Check price tiers, amendments and effective dates.",
    "PO-08": "Invoice unit price is lower. Verify the agreed discount or correction.",
    "PO-09": "Quantities differ. Confirm any open balance, partial delivery or final adjustment.",
}


def quantity(value):
    if not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,6})?", value):
        raise ValueError("Invalid decimal")
    return Decimal(value)


def read_rows(raw):
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if next(rows, None) != HEADER:
        raise ValueError("Unexpected header")
    for i, row in enumerate(rows, 2):
        if (i > MAX_ROWS + 1 or i != rows.line_num or len(row) != len(HEADER)
                or any(not v or len(v) > 128 or not v.isprintable() or v != v.strip() for v in row)):
            raise ValueError("Invalid purchase row")
        if (not all(re.fullmatch("[A-Z]{3}", v) for v in row[11:13])
                or not all(re.fullmatch("[A-Z0-9_/-]{1,16}", v) for v in row[13:])):
            raise ValueError("Invalid currency or unit")
        supplier, po, line, _, invoice, invoiceline = (v.casefold() for v in row[:6])
        numbers = list(map(quantity, row[6:11]))
        if not numbers[0] or not numbers[2]:
            raise ValueError("Positive PO and billed quantities required")
        yield i, (supplier, po, line), (supplier, invoice, invoiceline), numbers, row[11:]


def reconcile(raw):
    data = list(read_rows(raw))
    if not data:
        raise ValueError("No purchase rows")
    orders = Counter(r[1] for r in data)
    invoices = Counter(r[2] for r in data)
    totals = defaultdict(lambda: dict(rows=0, billed=Decimal(0), above=Decimal(0), below=Decimal(0)))
    flags = []
    with localcontext() as context:
        context.prec = 48
        for i, order, invoice, values, units in data:
            requested, received, billed, price, actual = values
            curr, billed_currency, unit, recv_unit, billed_unit = units
            reasons = []
            amount = {}
            if invoices[invoice] > 1:
                reasons.append("PO-01")
            if orders[order] > 1:
                reasons.append("PO-02")
            if curr != billed_currency:
                reasons.append("PO-03")
            if not unit == recv_unit == billed_unit:
                reasons.append("PO-04")
            else:
                if billed > received:
                    reasons.append("PO-05")
                if billed > requested:
                    reasons.append("PO-06")
                if not requested == received == billed and billed <= min(received, requested):
                    reasons.append("PO-09")
            # Exclude ALL occurrences of ambiguous keys and every quantity mismatch.
            if not reasons:
                entry = totals[curr]
                entry["rows"] += 1
                entry["billed"] += actual * billed
                delta = (actual - price) * billed
                if delta:
                    entry["above" if delta > 0 else "below"] += abs(delta)
                    reasons.append("PO-07" if delta > 0 else "PO-08")
                    amount = dict(currency=curr, price_variance=format(delta, "f"))
            if reasons:
                flags.append(dict(row=i, rules=reasons, **amount))
    included = sum(entry["rows"] for entry in totals.values())
    amounts = {code: {key: format(n, "f") if isinstance(n, Decimal) else n for key, n in entry.items()}
               for code, entry in sorted(totals.items())}
    return dict(rows=len(data), flagged_rows=len(flags), excluded_rows=len(data)-included,
                comparable_rows=included, by_currency=amounts, flags=flags)
