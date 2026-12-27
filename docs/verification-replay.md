# Evidence replay on 1,000 reconstructed Git pairs

These are engineering checks on previously used development cases. No independent human labels or individual predictions are needed. Keep this page separate from blind-review packets.

## Results

| Check | Result |
| --- | ---: |
| Evidence directories generated and reproduced with a separately retained receipt digest | 1,000 / 1,000 |
| Ordered observations identical across both scans | 1,000 / 1,000 |
| Primary hunks parsed | 1,220 / 1,224 |
| Pairs requiring human attention | 92 |
| Pairs with no pending flags | 908 |
| Pairs requiring inspection of incomplete coverage | 3 |
| Pairs with caller tasks despite an empty primary observation list | 26 |
| Overlapping Git function diffs recovered and referred for review | 1 |

On the initial run one of the 1,000 Git pairs stopped at overlapping function context. A new bounded retry regenerated ordinary unified context at the pinned revisions. The repeat run checked changed-line text and coordinates, then compared the full scan. The retry remains a manual task. A supplied overlapping patch still fails validation.

The 92 flagged pairs comprise 31 with review findings, 34 with context requests only, 26 with caller checks alone and one retry alone. Across all pairs 30 have caller checks. These categories overlap when accounting for individual tasks. Four hunks still lack complete parsing. A reproducible result can contain open work.

## Reproduce locally

Run from the scanner checkout with the verified [round-seven cache](holdout7.md). Use private temporary storage. The runner constructs temporary Git objects from checked bytes without checking out or executing upstream code. For each case it verifies the strict diff against the exact normalized endpoints, runs `--out` and repeats `--check` with the receipt digest captured from the first result. A failed comparison stops the run or produces a nonzero exit. Only aggregate counts are printed.

```bash
python3 -B -m evaluation.verify_evidence "$cache"
```

[Recorded output](../evaluation/verify-evidence.json) · Git 2.56.1 · Python 3.12 · `cdisc` preset. Git versions can generate different function boundaries. The analysis uses a temporary `sample.R` for each pair and excludes project-level configuration. It exercises the local Git workflow, including its limitations.

The [earlier paired-14 comparison](paired14.md) uses short patches with 1,765 hunks. This run regenerated Git function diffs with different context and only 1,224 hunks. Comparing the raw task counts between those runs cannot establish a reduction in false positives. Both scans use the same engine. Independent review is still required for accuracy estimates.
