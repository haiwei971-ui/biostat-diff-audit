# Harvey BioStat Review v0.3

Local review for biopharma statistical programming and medical device purchasing. This development branch supports a controlled pilot with synthetic or authorized de-identified exports. Keep manual decisions and payment approvals in your usual systems.

[中文实操指南](START-HERE.md) · [Orders](orders.csv) · [Receipts](receipts.csv) · [Invoices](invoices.csv)

## What's new

[Operations and ERP fields](OPERATIONS.md) · [Historical validation](VALIDATION.md) · [Dated orders](pilot-orders.csv) · [Receipts](pilot-receipts.csv) · [Invoices](pilot-invoices.csv)

Run `python3 -B -m harvey_review --pilot --out ../dated` from this branch. Open `../dated/management.html` to inspect delivery and cost performance. Expect seven review tasks. See the operations guide to compare two reviewer files and generate the handoff snapshot. The examples below remain available for undated data.

## First run

From the repository root on this branch, use Python 3.10+ for purchasing. No installation, accounts or network calls are needed. Choose a new local output path. The optional picker uses Tk.

```bash
python3 -B -m harvey_review --sample --out ../qc-sample
python3 -B -m harvey_review --pick
```

Open `../qc-sample/index.html` in a current desktop browser. Seven synthetic orders, eight receipt rows and nine invoice rows form eight groups. One group matches, one needs price review and six are excluded from price analysis. Expect seven review items and exit 1.

In G00001, 40 and 60 units arrived against a 100-unit order at USD 10. Invoice rows 2 and 3 bill 70 units at USD 11 and 30 units at USD 9. Together they bill USD 1,040. Both differences remain visible, USD 70 above and USD 30 below order, even though the net difference is only USD 40. A separate EUR 800 group matches.

The standalone application in the trial kit uses the same flags. To run directly from this repository for purchasing, substitute `python3 -B -m harvey_review` for `python3 -I harvey-biostat-review.pyz` in the examples.

```bash
python3 -I harvey-biostat-review.pyz --workbook private.xlsx --out qc-01
python3 -I harvey-biostat-review.pyz --orders orders.csv --receipts receipts.xlsx --invoices invoices.csv --out qc-02
python3 -I harvey-biostat-review.pyz --orders orders.csv --receipts receipts.csv --invoices invoices.csv --decimal-comma --out qc-03
```

## Input contract

Use one purchasing entity per run, with consistent cut-off dates and document numbering. Export only the necessary fields. Use the sample headers for predictable mapping. The reader accepts reordered columns, common English and Chinese names and extra fields. An ambiguous or missing required header stops the run. Every sheet needs a header, even a table with zero transactions.

| Source | Additional columns beyond po_id, po_line, supplier_id, item_id |
| --- | --- |
| Orders | po_qty, po_unit_price, po_currency, po_uom |
| Receipts | receipt_id, receipt_line, received_qty, receipt_uom |
| Invoices | invoice_id, invoice_line, invoice_qty, invoice_unit_price, invoice_currency, invoice_uom |

- **Excel** accepts a values-only `.xlsx` with Orders, Receipts and Invoices sheets or three separate exports. A single-sheet file in a named role can use any sheet name. The first nonempty row is the header. Filtered and hidden rows are included. Remove totals, merges and formulas. Export ordinary cell values without macros, dates in amount columns or format-dependent IDs. Excel display formats are ignored. Legacy .xls files are unsupported.
- **Text** accepts UTF-8 CSV/TSV with a comma, semicolon or tab separator and one physical line per row. Use plain decimals with up to 12 integer and 6 fractional digits. For decimal commas use a semicolon or tab delimiter and `--decimal-comma` for all text files. No grouping separators, mixed conventions, scientific notation in text, negative quantities or credit notes.
- **Keys** are case-insensitive after trimming outer whitespace. Keep document and line IDs as text. A stored 001 differs from 1. A numeric cell formatted to display 001 stores 1. Missing PO references on receipts and invoices stay unmatched. Other required identifiers must be populated.
- **Measures** use positive ordered and invoiced quantities, nonnegative receipts and nonnegative unit prices on the same basis. Normalize taxes, freight, rebates and price-per-pack upstream. Validate three-letter currency and unit codes upstream. The tool applies no FX rates or pack conversions.

## Match rules and interpretation

Group by PO number and line, then check supplier, item, units and currency. Sum receipts and invoices independently within a group. No fuzzy matching or automatic allocation takes place. Duplicate receipt or invoice lines are detected by supplier, document and line across the full run. Each affected group stays excluded. Duplicate order keys also block comparison.

| Rule | Review |
| --- | --- |
| M01–M04, M17 | Missing order, repeated order key, missing receipt or invoice, incomplete PO reference |
| M05–M06 | Repeated receipt or invoice line |
| M07–M10 | Different suppliers, items, units or currencies |
| M11–M14 | Different ordered, received or invoiced quantities, including open balances |
| M15–M16 | Invoice unit price above or below the PO price |

Only a unique order with matching identities, currency, unit and equal total quantities enters price analysis. A partial delivery may be valid business activity. Review cut-off and amendments before escalating. Each included invoice contributes its quantity × (invoice price − order price), using decimal arithmetic. Positive and negative amounts are shown separately by currency. Excluded gross is the sum of excluded invoice source rows, including possible duplicates. Keep it separate from comparable spend. Variances alone do not establish savings, overpayment or misconduct.

## Manual review and handoff

1. Keep the terminal's `review_sha256` in a separate controlled location. Open `index.html`. Search by group, rule or owner, then compare physical row numbers against the local source files. `matches.csv` contains every group. `review.json` also lists the comparable invoice lines.
2. Enter a reviewer code for the notes file. Each recorded item needs a rationale and evidence reference. Follow-up also needs an owner code and calendar due date. Use one reviewer per file. To resume work, import the last export. Export before closing and keep versioned copies **outside** the run directory. The browser holds changes in memory.
3. Replay with the same software build, original flags and byte-identical sources. Retain the separate notes digest. A changed source, changed ledger, wrong task binding, extra report file or incomplete disposition stops validation. Original evidence remains read-only. Re-run corrected inputs in a new folder. Old pilot notes require their original build.

```bash
python3 -I harvey-biostat-review.pyz --workbook private.xlsx \
  --check qc-01 --review-sha256 "$SAVED_REVIEW_DIGEST" --answers notes.json
```

Exit 0 means no machine-generated tasks. Exit 1 means a completed analysis with review items, even after all are documented. On replay with notes, `outstanding` counts open and follow-up items. Exit 2 means the operation stopped. Verify an `operation` of `created` or `verified` before relying on outputs. The tool cannot verify reviewer identity, evidence truth, approvals or electronic signatures.

Protect the inputs, terminal summary, outputs and free-text notes. Source identifiers are omitted from structured purchasing results. Monetary values, units, physical rows, digests and notes may still be confidential. Do not include patient names or identifiable supplier information. Keep files out of public repositories.

Limits per export are 8,000,000 bytes, 10,000 data rows per role, 256 columns and 40 MB uncompressed Excel content. One review supports 2,000 tasks and 10 MB of notes. If a run exceeds the limits, partition only along complete document boundaries and check for duplicates across partitions. Never remove exceptions to force a clean report.

## Statistical code and legacy input

Build the standalone zipapp to combine code and purchasing reviews. Use trusted local checkouts and pinned Git revisions. Choose a private output path outside the checkout. The sample uses only artificial examples.

```bash
python3 -I harvey-biostat-review.pyz --demo --out qc-demo
python3 -I harvey-biostat-review.pyz --repo "$REPO" --base "$BASE_SHA" --head "$HEAD_SHA" --preset cdisc --out qc-git
python3 -I harvey-biostat-review.pyz --patch example.diff --workbook private.xlsx --out qc-combined
python3 -I harvey-biostat-review.pyz --purchases purchases.csv --out qc-legacy
```

Use a combined queue only for the same authorized audience. The legacy [consolidated CSV](purchases.csv) needs one previously matched invoice and receipt per PO line. Use the three-table mode for split transactions. The two input modes are mutually exclusive.

Git mode sends the same function and whole-file diffs to both engines. The Biostat evidence preserves coverage gaps and unresolved calls. Use `--policy relative/path.json` for a Biostat policy from the base tree. Code checks use AI Diff Audit defaults with visible inline waivers and supplemental Python test checks. A patch alone lacks whole-file context. The tools do not execute the target code. Dynamic behavior and indirect calls can be missed. The shared queue has no independently established precision or recall. Keep blind evaluation materials separate from machine output.

## Build and verify

Use a trusted checkout of [AI Diff Audit v1.7.0](https://github.com/haiwei971-ui/ai-diff-audit/tree/ff78660a1a12a25b718b601658b084ee09aac3bc) with unchanged LF bytes. The builder checks the peer module and license digests. Both MIT notices are packaged. The native pip and Action entry points remain independent.

```bash
python3 -I harvey_review/build.py ../ai-diff-audit ../harvey-biostat-review.pyz
python3 -B -m unittest discover -v
python3 -I tests/review_smoke.py ../harvey-biostat-review.pyz
node tests/review_ui.cjs ../qc-sample/index.html ../sample-notes.json
```

The last command tests generated JavaScript using a mock DOM in Node 20+. Supply only a trusted synthetic report created by the same checkout. Real desktop, ERP export and reviewer acceptance remain separate pilot steps.
