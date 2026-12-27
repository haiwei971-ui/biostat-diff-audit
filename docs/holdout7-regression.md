# 1,000 R patches · first regression

**27 December 2026 · paired-12 · Experimental · Independent human labels pending**

The default scanner found all **47** review items from the frozen whole-file runs at the same rule and source lines. It also raised one additional item. Ordered observations matched in **976/1,000** patches. Counting outstanding manual checks as part of each result lowers agreement to **800/1,000**. An empty observation list can still require substantial work.

These patches informed development after the [locked first run](https://github.com/haiwei971-ui/biostat-diff-audit/blob/71d3caaacf91cfd8289fde28e607a8aac34aac7f/docs/holdout7.md). The [sample](../evaluation/holdout7.md), first predictions, human assignments and whole-file comparison are unchanged. The independent human study still evaluates the original predictions. Neither comparison supplies a false-positive rate or a miss rate.

[Machine-readable results](../evaluation/holdout7-regression.json) · [Offline runner](../evaluation/regression1000.py) · [Synthetic checks](../tests/test_structural.py)

## Results on the same 100 projects

| Endpoint | First run, patch | Regression, patch | Regression, assisted |
| --- | ---: | ---: | ---: |
| Parsed hunks | 1,526/1,765 | **1,761/1,765** | 1,761/1,765 |
| All short hunks parsed | 833/1,000 | 997/1,000 | 997/1,000 |
| Matched whole-file review items | 32/47 | **47/47** | 47/47 |
| Additional short-input review items | 3 | 1 | 1 |
| Ordered reviews and line numbers | 992/1,000 | 999/1,000 | 999/1,000 |
| Ordered reviews when either side flags a review | 24/32 | 30/31 | 30/31 |
| Status and context flag | 813/1,000 | 985/1,000 | 986/1,000 |
| Ordered decisions and lines | 801/1,000 | 977/1,000 | 978/1,000 |
| Exact ordered observations | 800/1,000 | **976/1,000** | 977/1,000 |
| Exact observations when either list has entries | 43/243 | 55/79 | 55/78 |
| Exact observations on each mode’s original active set | 43/243 | 219/243 | 219/242 |
| Observations and outstanding caller checks | 799/1,000 | **800/1,000** | 801/1,000 |
| Same two lists when either side has work | 43/244 | 44/244 | 44/243 |

All 800 originally equal observation lists stayed equal. Another 176 now match, including many cases where the earlier output only requested coverage. Of 976 agreements, **921 are empty pairs**. The project bootstrap in the [protocol](../evaluation/holdout7.md#context-sensitivity) gives descriptive 95% intervals of 99.4–100% for hunk coverage, 96.5–98.6% for observation agreement and 76.9–83.0% when including caller checks. Resampling does not account for tuning on these data.

## What changed

- **Review recovery.** Eight environment guards, one skip and six prior seed locations now match the strict input. Test additions can cross a cropped suite boundary. A changed test title can separate otherwise identical seed calls across neighboring hunks. Confirm the test identities and actual execution paths before deciding whether a seed was removed at runtime.
- **Ambiguous matches.** Repeated edits to a selection predicate can have more than one prior site. A repeated seed under a partially visible conditional may need context. All three previous patch-only items now request context. One newly parsed addition of a skip has a unique visible location in the patch. The strict input has competing prior calls. The local review remains visible.
- **Paired boundaries.** The fallback checks both token streams, the positions of shared delimiters and the owners of edited openers. Some wrapper changes require a complementary edge in another hunk of the same file. Cut literals have separate checks. The scanner never evaluates the input. A recovered fragment can still be ambiguous.
- **Manual work.** Of 36 earlier generic scope requests, 12 remain as observations and 24 across 19 patches became specific checks at the same old and new line coordinates. These include parallel RNG settings, rounding, rendering and argument forwarding. A transfer changes how work is reported. It does not confirm the missing caller.

There are **262 manual checks on 183 patches**, including 165 patches with no observations. JSON and SARIF expose `unverified_callers` and `boundary_recovery`. Entries with `caller_verified: false` carry an explicit `qc_check`. The Markdown checklist includes those tasks even when ordinary syntax parsing succeeds. Check these fields before interpreting `no_signal`.

## Remaining differences

The 24 default-mode observation differences fall into three groups.

| Patches | Outstanding issue |
| ---: | --- |
| 12 | An enclosing call or function remains unresolved. |
| 4 | Strict whole-file parsing is incomplete. Three of these also have incomplete short input. The fourth has an unsupported quoted name elsewhere in the file. |
| 8 | Ambiguous calls, missing prior locations or differing review decisions, including the additional skip. |

The four uncovered short hunks occur in three patches. One revision in each pair also fails whole-file delimiter checks. These failures stay in all primary denominators. The strict scanner parsed **996/1,000** full files. Scanner acceptance alone cannot establish that an R program is valid.

## Reproduce

Use Python 3.10+, Git and the checkout containing this regression. Prepare the original cache using the [download loop](https://github.com/haiwei971-ui/biostat-diff-audit/blob/71d3caaacf91cfd8289fde28e607a8aac34aac7f/docs/holdout7.md#private-reproduction) through the `done` line. Keep caches outside the repository. Run the regression command in place of the first-run scanner.

```bash
python3 -B -m unittest discover
python3 -B -m evaluation.regression1000 "$cache" --check --git
```

The runner checks the manifest, file digests, reconstructed endpoints, policy, all strict predictions and the regression aggregate. Git rebuilds every file pair from its original bytes. The optional `--previous` argument accepts the separate [500-patch cache](holdout6.md) and checks coverage and observation agreement on that set. Only the coordinator can supply `--first` with the private first-run file for the extra paired comparisons and scope-location checks. Keep private predictions and reviewer material out of public repositories, issue reports and CI logs.
