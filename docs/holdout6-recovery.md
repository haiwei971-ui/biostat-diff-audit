# 500 R patches · complete hunk coverage and pending caller checks

**27 December 2026 · Experimental · Development regression**

The short scanner parsed **1,046/1,046 hunks** and reproduced the strict scanner's ordered `observations` on **500/500** patches. **458/500** patches also agree when comparing pending caller checks. The other 42 patches have 60 manual checks on short input. Reviewers should inspect those checks even when the report says `no_signal`.

[Results and digests](../evaluation/holdout6-recovery.json) · [Replay](../evaluation/regression500.py) · [First blind result](holdout6.md) · [Previous regression](holdout6-regression.md) · [Synthetic controls](../tests/test_cut_recovery.py)

## What the figures measure

Each of the same 500 historical changes from 50 R projects was scanned independently on a short patch, the same patch with verified prefix assistance, and a strict whole-file diff. The preset was `cdisc`. No changes were excluded. All strict records matched the locked first-run digest and a separate Git reconstruction using the original bytes. No upstream R code ran. Assisted and short observations agreed on all 500 patches.

| Endpoint | First blind run | Paired 10 | Paired 11 |
| --- | ---: | ---: | ---: |
| Short hunks parsed | 834/1,046 | 1,003/1,046 | 1,046/1,046 |
| All hunks parsed in patch | 357/500 | 464/500 | 500/500 |
| Same status and context flag | 350/500 | 438/500 | 500/500 |
| Matched review items at the same lines | 31/45 | 45/45 | 45/45 |
| Extra short-only review items | 1 | 0 | 0 |
| Identical ordered review lists | 493/500 | 500/500 | 500/500 |
| Identical ordered observations | 342/500 | 437/500 | 500/500 |
| Identical observations on the original 189 active patches | 31/189 | 126/189 | 189/189 |
| Short-input manual caller checks | 0 | 1 | 60 |

The full observation comparison uses every field in order, including rule, status, priority, wording and old and new line numbers. Of the 500 matching pairs, **455 are empty**. Of the other 45, 27 have review items and 18 request context only. Two patches with review items also request context. The scanner reproduces all 45 review items, including repeated rules.

### How to read the second comparison

A trace of an omitted caller is stored separately in `boundary_recovery`. This matters because 43 previous generic `scope` observations across 30 patches now have more specific manual tasks. The surrounding calls remain unverified. The earlier and current reports were compared by patch and by both line numbers, retaining duplicates. All 43 locations were preserved. This change in how scope questions are reported contributes to the 500/500 result.

| Current comparison | All 500 patches | At least one side has an observation or pending check |
| --- | ---: | ---: |
| Ordered observations alone | 500/500 | 87/87 |
| Ordered observations and pending caller checks | 458/500 | 45/87 |

The second row compares the entire lists of recovery entries with `caller_verified: false` as well as the observations. It excludes routine recovery metadata such as parser method names on already resolved boundaries. There are 413 pairs with neither observations nor pending checks. All 42 outstanding patches had empty observation lists. The 60 checks consist of 43 converted scope questions, 16 checks on newly recovered fragments and the earlier warning-handler transfer. The output still requires human judgment.

- In JSON, check `unverified_callers` and filter `boundary_recovery` for `caller_verified: false`. The `unverified_scope` flag identifies questions that would otherwise have been generic scope requests.
- SARIF records the same count and entries in `runs[0].properties`. The ordered findings in `results` alone do not carry these checks.
- In Markdown, inspect the unverified caller count and the individual hunk tasks in the QC checklist. For example, compare the effective tolerance after an assertion change and check the prediction scale when model postprocessing changes.

## Where the previous 63 differences went

| Previously different patches | Count | Change |
| --- | ---: | --- |
| Unparsed hunks, no separate scope question | 32 | Recovered clipped methods, declarations, calls, strings and tests |
| Unparsed hunks and a separate scope question | 4 | Recovered the fragment and retained a specific caller check |
| Parsed, scope question only | 26 | Replaced generic questions with specific manual tasks |
| Parsed, ambiguous output destination | 1 | Kept both unresolved writes and removed an unsupported old-line attribution |

The 36 previously incomplete patches contained 43 unparsed hunks. The parser checks both revisions before supplying neutral delimiters. A split assertion must have corresponding halves, matching omitted ranges and consistent variable bindings. The missing vector entries are never inferred. Evidence from a hunk heading alone cannot establish a caller. Where cross-hunk evidence is missing or ambiguous, the scanner can still request context.

These are deliberately narrow recovery paths developed on this sample. Parsing measures coverage of the scanner's supported grammar. It does not prove that a complete program is valid R or that an edit preserves behavior. Short and whole-file inputs share an implementation and can share mistakes. Independent human labels remain outstanding. Neither miss rate nor false-positive rate is estimated here. The original blind predictions remain the endpoint for the [locked human study](holdout6.md#human-evaluation-remains-open).

## Reproduce privately

Use the [archived first-run instructions](https://github.com/haiwei971-ui/biostat-diff-audit/blob/a2a6ec974dc43b85e66ee6a160b85322584c02a6/docs/holdout6.md#reproduce-privately) from that checkout. Keep the cache, ballots and predictions private and separate from reviewers. From this checkout, run the following with the same absolute cache path.

```bash
python3 -B -m evaluation.regression500 "$cache" --git --check \
  --first "$cache/first.json"
```

The evaluator checks the original manifest, input hashes, scanner policy, frozen strict records, current predictions and a separate digest of pending caller work. The optional `--first` validates the sealed predictions and reproduces the paired transitions. Without it, the check omits only the first-to-current transition table. For the previous 437/500 regression, use the [paired-10 checkout](https://github.com/haiwei971-ui/biostat-diff-audit/tree/fe264a5b22052c01940b06526d81d392ed0c5dd1) with its own evaluator and aggregate.
