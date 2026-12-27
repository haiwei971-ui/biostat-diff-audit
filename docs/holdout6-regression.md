# 500 R patches after boundary recovery

**27 December 2026 · Development regression · Experimental**

All **45 whole-file review items** now appear at the same locations in short patches. The complete ordered observations agree on **437 of 500** patches. The remaining 63 differences concern requests for context. These 500 patches guided the changes to the scanner. Only the [first replay](holdout6.md) was blind.

[Aggregate and digests](../evaluation/holdout6-regression.json) · [Archived replay code](https://github.com/haiwei971-ui/biostat-diff-audit/blob/fe264a5b22052c01940b06526d81d392ed0c5dd1/evaluation/regression500.py) · [Sampling protocol](../evaluation/holdout6.md) · [First aggregate](../evaluation/holdout6-summary.json)

## What changed

The `paired-10` parser checks both sides of a cropped R edit. It can recognize an appended test after a cropped assertion, a guard in a nested test, a file guard at line one and a guard before a partial expectation. It checks the call and dependency argument before accepting the fragment. Other recovery paths use matching function and argument boundaries, unchanged markup and pipeline structure. An unknown enclosing call can still lead to a `scope` request.

Six patches regained 14 `BSA-02` environment checks. One short-only `BSA-01` finding concerned a warning handler moving from a caller to a helper. A unique pair of reciprocal edits, matching calls, consistent line offsets and a supporting function heading allow the scanner to record a possible transfer. Ambiguous pairs retain the review. See the [positive and negative controls](../tests/test_guard_frames.py).

**One caller still needs manual verification.** The scope of warnings caught can change. Inspect both revisions to check which invocations now skip a test. For `warning-handler-transfer`, JSON and SARIF retain both line numbers, the supporting hunk and `caller_verified: false` in `boundary_recovery`. The Markdown checklist carries the same QC task. It is separate from the observation list, even if the scanner returns `no_signal`.

## Comparison with the same strict whole-file results

All 500 changes from 50 R projects stayed in the sample. The `cdisc` preset ran independently on short patches, short patches with a verified source image and full files. Verified source produced the same observations as short input in all 500 cases. All 500 strict records also matched an independent Git reconstruction of the original blob pairs. No upstream R code ran during replay.

| Endpoint | First blind run | Regression |
| --- | ---: | ---: |
| Parsed short hunks | 834/1,046 (79.7%) | 1,003/1,046 (95.9%) |
| Patches with every hunk parsed | 357/500 | 464/500 |
| Same status and context flag | 350/500 | 438/500 |
| Same ordered review rules and line numbers | 493/500 | 500/500 |
| Same review list when either side has a review | 21/28 | 27/27 |
| Matched whole-file review items, retaining duplicates | 31/45 | 45/45 |
| Additional short-only review items | 1 | 0 |
| Same ordered observations, including context | 342/500 (68.4%) | 437/500 (87.4%) |
| Same observations when either list is nonempty | 31/189 | 44/107 |
| Same observations on the fixed 189 originally active patches | 31/189 | 126/189 |

The review comparison has 473 empty pairs. The full observation comparison has 393 empty pairs. The active subset changes as context requests disappear. Holding the original 189 active patches fixed gives a gain of 95 matches. All 342 original matches remain. Full equality compares every ordered observation field, including priority, wording and old and new lines. It excludes separate recovery metadata and manual tasks.

### Remaining work

- **36 patches** contain 43 hunks whose boundaries could not be established. These patches still request context.
- **27 more patches** parse completely but differ on context. Of these, 26 have a scope question and one has a protected-write question. Resolving syntax alone cannot settle these.
- On 62 of the 63 differences, short input requests context where the strict report has no signal. On the remaining patch the top-level status and context flag agree, but the observation lists differ.

This measures consistency between two inputs to one scanner. Independent reviewer ballots are still outstanding. Miss rate, false-positive rate and precision against human judgments remain unknown. The [human evaluation](holdout6.md#human-evaluation-remains-open) stays tied to the original predictions. Keep this report and all predictions away from reviewers.

## Reproduce privately

Use the [archived first-run checkout](https://github.com/haiwei971-ui/biostat-diff-audit/tree/a2a6ec974dc43b85e66ee6a160b85322584c02a6) and its [cache instructions](holdout6.md#reproduce-privately) to obtain the original files. Keep the cache outside the repository. For the [latest regression and manual comparison](holdout6-recovery.md), use the current evaluator. To reproduce the 437/500 result, switch to the [paired-10 checkout](https://github.com/haiwei971-ui/biostat-diff-audit/tree/fe264a5b22052c01940b06526d81d392ed0c5dd1) and run the following with the same absolute cache path.

```bash
python3 -B -m evaluation.regression500 "$cache" --check --git \
  --first "$cache/first.json"
```

With `--first`, the evaluator validates the sealed first prediction file and the paired transition counts. Omit that option to reproduce the current results and Git checks without the private predictions. Both paths validate the manifest, input hashes, scanner policy and ordered strict reference digest. The public regression summary contains pooled counts and digests only.
