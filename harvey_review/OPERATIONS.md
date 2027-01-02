# Procurement and review operations · v0.3

## Dated run

Run at the repository root on this branch with Python 3.10+. The trial kit replaces `python3 -B -m harvey_review` with `python3 -I harvey-biostat-review.pyz` and omits the `harvey_review/` directory from input paths.

```bash
python3 -B -m harvey_review --pilot --out ../pilot
python3 -B -m harvey_review --erp sap --as-of 2025-12-31 \
  --orders harvey_review/examples/sap/orders.csv --receipts harvey_review/examples/sap/receipts.csv \
  --invoices harvey_review/examples/sap/invoices.csv --out ../sap-run
python3 -B -m harvey_review --erp oracle --as-of 2025-12-31 \
  --orders harvey_review/examples/oracle/orders.csv --receipts harvey_review/examples/oracle/receipts.csv \
  --invoices harvey_review/examples/oracle/invoices.csv --out ../oracle-run
```

Exit 1 is expected for these three examples because they have review tasks. Keep the terminal digest independently. Open `management.html` for the management snapshot and `index.html` for the worklist. Use the language switch and the print button to print or save a PDF. The summary shows up to 12 supplier rows and 16 monthly price groups. All rows are available in the original report's CSV files.

## Input mapping

Use flattened exports with one entity, item identifier and supplier identifier per transaction. Each order line needs one frozen delivery promise. Resolve multiple schedule lines to a unique, consistent key across all three sources before import. Export positive goods purchases only. Remove canceled obligations and reconcile returns, reversals and credits upstream. Exclude costs outside the agreed price basis. The profiles handle these mapped fields on top of the standard headers. They do not connect directly to ERP tenants or join raw database relations.

| Business field | Standard | SAP example | Oracle example |
| --- | --- | --- | --- |
| Common order key | po_id, po_line | EBELN, EBELP | PO_NUMBER, PO_LINE_NUMBER |
| Common identifiers | supplier_id, item_id | LIFNR, MATNR | VENDOR_ID, ITEM_ID |
| Order quantity, unit | po_qty, po_uom | MENGE, MEINS | QUANTITY_ORDERED, UOM_CODE |
| Order price, currency | po_unit_price, po_currency | NETPR ÷ PEINH, WAERS | UNIT_PRICE, CURRENCY_CODE |
| Promise | promised_date | EINDT | PROMISED_DATE |
| Receipt key | receipt_id, receipt_line | MBLNR, ZEILE, optional MJAHR | RECEIPT_NUM, RECEIPT_LINE_NUM |
| Receipt quantity, unit | received_qty, receipt_uom | MENGE, MEINS | QUANTITY_RECEIVED, UOM_CODE |
| Receipt date | receipt_date | BUDAT | TRANSACTION_DATE |
| Invoice key | invoice_id, invoice_line | BELNR, BUZEI, optional GJAHR | INVOICE_NUM, INVOICE_LINE_NUM |
| Invoice quantity, unit | invoice_qty, invoice_uom | MENGE, BSTME | QUANTITY_INVOICED, UOM_CODE |
| Invoice price, currency | invoice_unit_price, invoice_currency | WRBTR ÷ MENGE, WAERS | UNIT_PRICE, INVOICE_CURRENCY_CODE |
| Invoice date | invoice_date | BLDAT | INVOICE_DATE |
| Optional agreed reference | reference_unit_price | reference_unit_price | reference_unit_price |

SAP NETPR requires a positive integer PEINH. Normalize differing BPRME and MEINS upstream. Supply WRBTR only if it is the line's net transaction amount in the stated currency. The calculation preserves the exact line amount even when the implied price repeats. Only movement 101 is supported when BWART is present. Oracle TRANSACTION_TYPE, if present, must be RECEIVE. A mix of BUKRS, company code or legal entity IDs is rejected. If entity or year columns are absent, the exporter must guarantee a single scope with unique keys. Check displayed leading zeros against stored cell values.

When dates are present, supply `--as-of YYYY-MM-DD` and prefilter receipts and invoices to the cutoff. Supported input dates are YYYY-MM-DD, YYYYMMDD, DD.MM.YYYY and whole Excel day serials. An ambiguous slash date stops the run. Missing dates stay unknown. BUDAT and TRANSACTION_DATE are posting and transaction proxies. Export actual receipt dates under receipt_date instead when available. Use a single source per measure to avoid conflicting aliases.

References for export design include [SAP price fields](https://help.sap.com/doc/a3e5ac62801e4a58bd6d5c5b0c198855/1812/en-US/EdgeServicesCEBusinessEssentialFunctionsAPIGuide1812.pdf), [SAP material dates](https://help.sap.com/docs/sap-responsible-design-and-production/user-guide-sap-rdp/material-documents-rdp), [Oracle schedules](https://docs.oracle.com/en/cloud/saas/procurement/26c/fapra/op-purchaseorders-purchaseordersuniqid-child-lines-polineid-child-schedules-get.html) and [Oracle receiving transactions](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/25d/oedsc/rcvtransactionsinterface-19084.html). Map each site's actual export to the examples above.

## Reading the analysis

- **suppliers.csv** gives batch-local codes, first order row, line counts, on-time rate, late and overdue balances, unknown coverage and purchasing exceptions. Use the first order row for local identification. Codes are reassigned per run and cannot be joined across runs.
- **delivery.csv** traces each unique PO to its source row and first full receipt date. Count on-time lines over due, measurable lines. Later partial deliveries count as late when complete. Open past-due balances count against performance. Future lines, missing promised dates and unreliable receipt identities are unscored. A complete export with no receipt on a due line counts as overdue. Invoice quality does not decide delivery performance. D01, D02 and D03 surface late, open due and unreliable dated lines.
- **trends.csv** groups comparable dated invoice lines by supplier, item, unit, currency and invoice month. Weighted price equals total billed divided by quantity. Change uses the preceding calendar month only. Missing dates, zero prior prices and month gaps yield no comparison. Extend the input window to provide the prior month. A partial month is a provisional observation.
- **costs.csv** compares actual spend with an optional positive reference price supplied per PO line, multiplied by current quantity. Positive net indicates lower cost. A separate monthly estimate uses prior weighted price at current volume. Monthly effects round to two decimal places per group before summation. Never add reference savings, monthly effects and PO price variance. No baseline means no estimate. A reviewer must verify that a benchmark is valid for the period and price basis.
- **matches.csv** retains v0.2 group matching. A matched price and quantity can still generate a delivery task. The new report schema and notes require v0.3 for replay. Keep the older build with prior records.

## Paired review

Give each reviewer the same read-only run and a separate blank session. They should use distinct reviewer codes, enter a rationale and evidence reference, then choose issue confirmed, issue ruled out, or a follow-up with owner and due date. Export two JSON files outside the run. Replay using the original source arguments and separately stored digest.

```bash
python3 -B -m harvey_review --pilot --check ../pilot --review-sha256 "$SAVED_DIGEST" \
  --answers ../first.json --second-answers ../second.json --handoff ../paired
```

The handoff directory must be new and outside the original evidence. It contains decisions.csv, comparison.json and a printable management.html. Keep the digests returned by the terminal. Different final outcomes are conflicts. Follow-up takes priority over an open entry, followed by pending work. Both confirmed means the reviewers agree that a concern exists. Outstanding counts unresolved review items, not open commercial risks. Teams must track corrective action in their own system. No automatic approval or authentication occurs. Different codes do not prove separate human identities.
