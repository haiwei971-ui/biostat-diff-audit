# Evidence replay on 1,000 reconstructed Git pairs

These are engineering checks on previously used development cases. No independent human labels or individual predictions are needed. Keep this page separate from blind-review packets.

## Results

| Check | Result |
| --- | ---: |
| Evidence directories generated and reproduced with a separately retained receipt digest | 1,000 / 1,000 |
| Ordered observations identical across both scans | 1,000 / 1,000 |
| Raw ordered caller checks identical | 970 / 1,000 |
| Raw observations and caller checks both identical | 970 / 1,000 |
| Clipped caller records restored by strict source replay | 30 / 30 |
| Outstanding caller records identical after replay | 1,000 / 1,000 |
| Ordered observations and outstanding caller checks both identical after replay | 1,000 / 1,000 |
| Primary hunks parsed | 1,220 / 1,224 |
| Unparsed primary hunks linked to a gap record | 4 / 4 |
| Pairs requiring human attention | 92 |
| Pairs with no pending flags | 908 |
| Pairs requiring inspection of incomplete coverage | 3 |
| Pairs with caller tasks despite an empty primary observation list | 26 |
| Overlapping Git function diffs recovered and referred for review | 1 |

On the initial run one of the 1,000 Git pairs stopped at overlapping function context. A new bounded retry regenerated ordinary unified context at the pinned revisions. The repeat run checked changed-line text and coordinates, then compared the full scan. The retry remains a manual task. A supplied overlapping patch still fails validation.

The 92 flagged pairs comprise 31 with review findings, 34 with context requests only, 26 with caller checks alone and one retry alone. Across all pairs 30 have caller checks. These categories overlap when accounting for individual tasks. After replay there are zero missing caller boundaries in these 30 records. All 30 still require independent semantic review, including 26 with no other flags. The 92 flagged pairs remain flagged.

Four primary hunks in three pairs remain unparsed. The whole-file R delimiter check found an issue only on the base side for three of those hunks and only on the head side for one. A whole-file hunk combined two edits and retained both observation links, leaving three whole-file gap rows. Counts describe the affected files. They cannot establish that each particular edit caused a syntax error.

## How the 30 differences were resolved

| Clipped R context | Restored | What was checked |
| --- | ---: | --- |
| Test transitions | 16 | Actual enclosing test call, title and braced scope |
| Shared frames | 10 | Surrounding function or continued pipe |
| Field frames | 3 | Static receiving call and its real closing delimiter |
| Literal frame | 1 | Boundaries of both the test and embedded text |

The verifier retrieved the two Git blobs for each affected file. It expanded the clipped hunk with identical context, checking edit coordinates and excluding other edits. Across the 30 strict rescans, 25 windows were local and five naturally spanned the entire file. The latter share the whole-file scope and provide no independent context contrast. All 12 original observations in the expanded windows were retained. Both raw reports are preserved.

A separate virtual environment installed the local wheel and repeated creation and digest-pinned verification on the 30 affected pairs. Each original primary observation list, boundary recovery record, patch digest and policy digest matched the pre-change capture. All 30 returned exit 1 for human review.

The post-replay comparison checks the same ordered observations plus the caller tasks that still lack evidence. It does not compare reviewer judgments or imply a clean scan. See the [replay procedure](verification.md#restore-a-clipped-r-caller).

## Reproduce locally

Run from the scanner checkout with the verified [round-seven cache](holdout7.md). Use private temporary storage. The runner constructs temporary Git objects from checked bytes without checking out or executing upstream code. For each case it verifies the strict diff against the exact normalized endpoints, runs `--out` and repeats `--check` with the receipt digest captured from the first result. A failed comparison stops the run or produces a nonzero exit. Only aggregate counts are printed.

```bash
python3 -B -m evaluation.verify_evidence "$cache" --check
```

The `--check` option verifies the [new replay aggregate](../evaluation/verify-caller-replay.json) and checks the comparable counts against the [original baseline](../evaluation/verify-evidence.json), including the manifest digest, Git version and denominator. The command leaves the baseline unchanged. Omit the option when investigating differences across environments.

[Recorded output](../evaluation/verify-caller-replay.json) · Git 2.56.1 · Python 3.12 · `cdisc` preset. Git versions can generate different function boundaries. The analysis uses a temporary `sample.R` for each pair and excludes project-level configuration. It exercises the local Git workflow, including its limitations.

## Synthetic context checks

Run `python3 -B -m evaluation.context_controls` without a private cache. The fixed generator creates insertions, deletions, repeated blank lines and replacements at five context widths. On Python 3.12 and 3.13 the verifier accepted 11,880 consistent pairs and rejected all 8,839 altered old-side and 8,870 altered new-side cases. The negative controls change a visible context line while preserving changed-line coordinates and text. CI runs the same check. These are software controls and do not estimate detection accuracy on clinical projects.

## Limits

The [earlier paired-14 comparison](paired14.md) uses short patches with 1,765 hunks. This run regenerated Git function diffs with different context and only 1,224 hunks. Comparing the raw task counts between those runs cannot establish a reduction in false positives. Both scans use the same engine. Independent review is still required for accuracy estimates.
