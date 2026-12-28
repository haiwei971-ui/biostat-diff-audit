# Why the fourth replay now agrees on 100 patches

**27 December 2026 · Development regression · Experimental**

The default patch scan and strict whole-file scan now agree on all 100 ordered observation lists. **Against the previous frozen whole-file results, agreement is 99/100.** The only revised reference is case 3. All 26 review findings remain at their original locations. Both modes still ask for context on seven files.

[Scanner revision](https://github.com/haiwei971-ui/biostat-diff-audit/tree/3027e2c8d5f60f73ddcc52382780688a00103517) · [CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/52041867128) · [First score](holdout4.md) · [Previous regression](holdout4-regression.md) · [Current record](../evaluation/holdout4-paired8.json) · [Next 200 unseen patches](holdout5.md)

| Default patch measure | First run | paired-7 | paired-8 |
| --- | ---: | ---: | ---: |
| Parsed hunks | 146/188 | 188/188 | 188/188 |
| Fully parsed files | 70/100 | 100/100 | 100/100 |
| Same status and context flag | 71/100 | 96/100 | 100/100 |
| Same review lists | 98/100 | 100/100 | 100/100 |
| Whole-file review findings reproduced | 13/26 | 26/26 | 26/26 |
| Same ordered observations | 69/100 | 95/100 | 100/100 |
| Files requesting context | 34 | 11 | 7 |

Each column compares against the same revision's strict scan. The ordered observations include rule, status, old and new line for every review and context request. The full in-memory observation objects also agree for all 100 pairs. Recovery evidence and checklists may differ. Seven files contain review findings and 93 have empty review lists in both modes. These are the same patches used during development.

## One incorrect reference pairing

[003 · tune](https://github.com/tidymodels/tune/commit/b3246f5b75ec64c043677c22123edc003f2d832c) adds a second dynamic join at new line 393. The earlier join at old line 375 survives at new line 375. The short hunk begins at 378 and contains no deletion. Previously the strict matcher reused the surviving call as a baseline for the new join, placing BSA-13 ahead of the new BSA-05 at line 386.

The matcher now reserves an unresolved single-line join when the same key uniquely occupies the same unchanged diff line on both sides, allowing for inserted or deleted lines above it. It leaves changed or ambiguous sites alone. The BSA-13 question remains at line 393 with no old line. A verified prefix may record the survivor as `unchanged_old_line` in recovery metadata. The short scan for case 3 is unchanged. Only its strict and verified scans changed.

## Five scope questions in four files

The default mode uses only visible tokens in fully parsed hunks of the same file. These five edits now have specific QC reminders and supporting hunk numbers in `boundary_recovery`. The generic scope observations no longer appear for these edits, so their reports can return `no_signal`. **The caller is still unverified.** Inspect the full call before accepting the change. The optional verified mode checks the supplied source independently.

| Patch | Evidence available in the patch | Remaining check |
| --- | --- | --- |
| [004 · tune](https://github.com/tidymodels/tune/commit/fd7362a1acd311e04eff1e9bdd61d226ef9d7873) | Hunk 1 adds a literal branch before the same fallback. Hunks 2 and 3 compare the new output and input separately. | Confirm the enclosing function, branch order and fallback. |
| [013 · bayestestR](https://github.com/easystats/bayestestR/commit/2c13656d0ed3d73ff5725abb128db4b7a17460c2) | Hunks 4 and 5 forward an option already present in the outer list. Three visible qualified calls add the same option. | Check the receivers and their defaults in both functions. |
| [020 · modelbased](https://github.com/easystats/modelbased/commit/7cd8cf215a2aaf4f7f6efc7e8f7e64746368e435) | The literal vector tails in hunks 1 and 2 have exactly one compatible insertion position, with 20 elements following it. | Inspect the eight omitted lines and alignment of the complete vectors. |
| [061 · tune](https://github.com/tidymodels/tune/commit/4b4a91f2e964da607b73046fd37f4c5c1477402b) | Hunk 3 replaces a control variable with a factory call. Hunks 1 and 2 show matching sibling fields and a factory assignment. | Check local variable scope and the snapshot. The patch cannot establish runtime equivalence. |

[Rejection controls](../tests/test_r_peers.py) cover absent or conflicting peers, cross-file evidence, comments, multiple vector offsets and ambiguous assignments. The scanner never discards a matched rule to make a peer inference. [Record checks](../tests/test_external.py) pin the three results and all review locations. The fifth set measured generalization separately.

## Reproduce

Use the scanner revision linked above and define `fetch_sample` from the [cache instructions](holdout4.md#reproduce-the-archived-scores). Run from the repository root.

```bash
set -euo pipefail
fourth="$(mktemp -d)"
fetch_sample evaluation/holdout4.json "$fourth"
python3 -B -m evaluation.external "$fourth" --holdout4 --check
python3 -B -m evaluation.verify_external_git "$fourth" --holdout4
python3 -B -m unittest tests.test_r_peers tests.test_paired_blocks_context tests.test_external
```

Git reproduced 100/100 strict reports. The current result SHA-256 is `11d841c09d7bf2aa862b4e5bcb03725adb14590a744de31dbcef83ea4f321966`. The [previous regression](../evaluation/holdout4-regression.json) and [original score](../evaluation/holdout4-results.json) are unchanged.
