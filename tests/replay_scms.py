"""Offline, pinned external shipment-history check. No network, names or raw records in output."""
import csv
from datetime import date, datetime
from decimal import Decimal
import hashlib
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys

from harvey_review.analytics import completion, summary, trends
from harvey_review.tables import csv_rows

SHA = "918b992dd3e8d4b64d2a727b2c4ea607603d0c58f19484e73f7b78528c6a8673"


def require(condition):
    if not condition:
        raise ValueError("History or reconciliation mismatch")


def parse_day(value):
    d, m, y = value.split("-")
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(m) + 1
    return date(2000 + int(y), month, int(d))


def verify(raw):
    require(hashlib.sha256(raw).hexdigest() == SHA)
    # Use the same calculation functions as the operational workflow. Each row
    # gives exactly one client delivery, with no observations for undelivered orders.
    source = csv_rows(raw, limit=11000)
    header = next(source)[1]
    events, values, discrepancies, zero = {}, [], 0, 0
    for _, cells in source:
        row = dict(zip(header, cells, strict=True))
        due, delivered = map(parse_day, (row["Scheduled Delivery Date"], row["Delivered to Client Date"]))
        qty, price, amount = (Decimal(row[k]) for k in ("Line Item Quantity", "Pack Price", "Line Item Value"))
        state, _ = completion(due, date(2015, 12, 31), qty, [(delivered, qty)])
        vendor = row["Vendor"]
        events.setdefault(vendor, []).append(state)
        if price * qty != amount:
            discrepancies += 1
        elif amount == 0:
            zero += 1
        else:
            key = (row["Item Description"], row["Unit of Measure (Per Pack)"],
                   row["Country"], row["Vendor INCO Term"])
            values.append((vendor, key, "pack", "source", delivered, qty, amount))
    prices = trends(values)
    # Independent CSV parser, date conversion and integer-cents SQL aggregation.
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE obs (id INT PRIMARY KEY,v,item,pack,country,term,due,actual,q INT,p INT,a INT)")
    def iso(s):
        return datetime.strptime(s, "%d-%b-%y").date().isoformat()
    def cents(s):
        amount = Decimal(s) * 100
        require(amount == int(amount))
        return int(amount)
    for r in csv.DictReader(StringIO(raw.decode("utf-8-sig"), newline="")):
        db.execute("INSERT INTO obs VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
            r["ID"], r["Vendor"], r["Item Description"], r["Unit of Measure (Per Pack)"],
            r["Country"], r["Vendor INCO Term"], iso(r["Scheduled Delivery Date"]),
            iso(r["Delivered to Client Date"]), int(r["Line Item Quantity"]),
            cents(r["Pack Price"]), cents(r["Line Item Value"])))
    for vendor, n, hits in db.execute("SELECT v,count(*),sum(actual<=due) FROM obs GROUP BY v"):
        result = summary(events[vendor])
        require((result["scored"], result["on_time"]) == (n, hits))
    expected = db.execute("""SELECT v,item,pack,country,term,substr(actual,1,7),sum(q),sum(a)
        FROM obs WHERE q*p=a AND a>0 GROUP BY 1,2,3,4,5,6""").fetchall()
    lookup = {(v, (i, u, c, t), m): (q, a) for v, i, u, c, t, m, q, a in expected}
    require(len(lookup) == len(prices))
    checked_pairs = 0
    for row in prices:
        q, a = lookup[row["supplier"], row["item"], row["month"]]
        require(Decimal(row["quantity"]) == q and Decimal(row["amount"]) * 100 == a)
        require(Decimal(row["avg_price"]) == (Decimal(a) / (100*q)).quantize(Decimal("0.000001")))
        month = db.execute("SELECT strftime('%Y-%m',date(?,'-1 month'))", (row["month"] + "-01",)).fetchone()[0]
        prior = lookup.get((row["supplier"], row["item"], month))
        if prior:
            old_q, old_a = prior
            old_price, new_price = Decimal(old_a) / old_q, Decimal(a) / q
            expected_effect = ((old_price - new_price) * q / 100).quantize(Decimal("0.01"))
            expected_pct = ((new_price / old_price - 1) * 100).quantize(Decimal("0.01"))
            require(Decimal(row["prior_month_effect"]) == expected_effect and Decimal(row["change_pct"]) == expected_pct)
            checked_pairs += 1
        else:
            require(row["prior_month_effect"] is None and row["change_pct"] is None)
    count, diff, free, first, last = db.execute(
        "SELECT count(*),sum(q*p<>a),sum(q*p=a AND a=0),min(actual),max(actual) FROM obs").fetchone()
    require((count, diff, free) == (sum(map(len, events.values())), discrepancies, zero))
    db.close()
    return dict(source_sha256=SHA, rows=count, first_delivery=first, last_delivery=last,
                vendor_labels=len(events), delivery=summary(e for seq in events.values() for e in seq),
                price_inconsistent=discrepancies, zero_value_consistent=zero, priced_lines=len(values),
                monthly_cells=len(prices), adjacent_comparisons=checked_pairs,
                independent_sql="matched")


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).read_bytes()), indent=2))
