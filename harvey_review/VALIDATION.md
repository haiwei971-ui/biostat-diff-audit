# v0.3 validation record

## External history

The [SCMS delivery history description](https://www.projectwdata.net/dataset/4113) covers a historical global health supply program. The [CSV mirror at the selected Git revision](https://github.com/jrcinco/supply-chain-shipment-price-data/blob/3d12aa307c4fcfa19df7dfbfa2f277db9132c557/SCMS_Delivery_History_Dataset.csv) provides the bytes used here. No source records, product names, supplier names or prices from that dataset are bundled. This is a historical replay, with client deliveries from May 2006 through September 2015. It gives no estimate of current EU or US supplier performance.

Run from the repository root with the unmodified download outside the checkout. The test first checks SHA-256 `918b992dd3e8d4b64d2a727b2c4ea607603d0c58f19484e73f7b78528c6a8673`. Preserve the BOM and original record separators.

```bash
python3 -B -m tests.replay_scms ../SCMS_Delivery_History_Dataset.csv
```

| Check | Reproduced result |
| --- | --- |
| Unique delivery-history rows | 10,324 |
| Distinct vendor labels | 73 |
| Delivered by scheduled date | 9,138 of 10,324, or 88.51% |
| Delivered late | 1,186 |
| Pack price times quantity differs from line value | 719 excluded from price calculations |
| Consistent zero value | 17 more excluded from price calculations |
| Positive price-consistent rows | 9,588 |
| Weighted monthly aggregates | 6,633 |
| Adjacent monthly comparisons | 1,447 |

The first path uses the application CSV reader, delivery completion, supplier summary and price functions. The control path reads the original data independently with DictReader, parses calendar dates separately, checks unique IDs and uses SQLite and integer cents to aggregate. It compares all vendor on-time counts, monthly quantities and amounts, weighted prices, and adjacent-month effects and percentages. History is grouped by vendor label, item description, pack size, destination country and trade term, using the delivery month and the original price scale.

Only delivered rows are observed. The test treats each row as a completed delivery on the actual client delivery date. It does not reconstruct partial receipts, absent deliveries, invoices or contract baselines. Some vendor labels represent distribution centers. A product of price and quantity may differ from recorded value due to rounding or another price basis. These discrepancies are not fraud findings. The historical adapter allows this pinned input's row count while ordinary imports retain their 10,000 rows per table limit.

## Operational scenarios

The simulated [SAP](examples/sap/) and [Oracle](examples/oracle/) exports describe the same two lines. Both include one split delivery completed late. Each profile produces one line on time out of two, EUR 610 comparable billed, EUR 40 below the reference and a EUR 15 favorable monthly price effect. These are separate comparisons. Both CSV and in-memory Excel reader fixtures were checked. The packaged app also ran the CSV imports and evidence replay.

The dated `--pilot` scenario covers partial and late deliveries, a future line, a missing receipt date, a duplicate invoice and split billing. It produces 70% on-time among ten eligible lines, with two other lines excluded from scoring. The demo reference comparison yields USD 255 below and EUR 290 above reference. The currencies stay separate. Cross-batch records, invalid dispositions and duplicate reviewer codes are rejected. Disagreements remain in the handoff.

## Before operational use

1. Have the purchasing owner verify a de-identified, closed reporting window and one legal entity. Check line counts, document year, cancellations, returns, price basis, unit normalization and missing keys against ERP totals.
2. Compare receipt timestamps with physical dock records. Validate the frozen promised date and manually adjudicate partial deliveries, open balances and exceptions. Verify that missing receipts represent actual open obligations.
3. Ask finance to document the approved baseline, tax basis and effective period. Reconcile eligible spend and each currency separately. Keep avoided spend separate from booked savings.
4. Two named reviewers should independently review the same pinned batch using distinct codes, resolve every disagreement externally and retain the source, review and handoff digests in controlled storage.

No live SAP or Oracle tenant, production pharmaceutical purchasing ledger, physical desktop UI or authenticated two-person sign-off was tested. The pilot supplies review evidence. It cannot establish regulatory validation.
