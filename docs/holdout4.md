# What short R patches left out across ten new projects

**26 December 2026 · Fourth project holdout · Experimental**

This report preserves the first score. Use the [archived revision](https://github.com/haiwei971-ui/biostat-diff-audit/tree/508dd4e12bc119ace23ae51c17c415ff4a7b96e9) to reproduce it. The current `--holdout4 --check` verifies the [separate regression record](holdout4-regression.md).

Short patches reproduced **13 of the 26 review findings** that the same scanner reported on whole files. All 13 missing findings came from two test files. Both short reports requested more context and parsed zero hunks. Check coverage before relying on an empty review list.

[Pre-scoring protocol](https://github.com/haiwei971-ui/biostat-diff-audit/tree/bf6d33966352366f9872bd0c96bfdaa4a5e67ef6/evaluation/holdout4.md) · [Frozen scanner and evaluator](https://github.com/haiwei971-ui/biostat-diff-audit/tree/5ba6d648068791e6b818e34e1ee98f855cc95bc3) · [Scanner CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/51967252041) · [100 pinned changes](../evaluation/holdout4.json) · [First scores](../evaluation/holdout4-results.json)

## How to read the results

Each of ten previously unused repositories contributed six implementation changes and four test changes. The 100 commits cover 87 distinct project/file pairs. Repeated paths and related changes remain in the sample. Repository names, commits and patch digests are disjoint from earlier sets. The [selection rules](../evaluation/external.md) use a cutoff of 31 December 2025.

The same scanner ran the `cdisc` preset on the short patch, on the short patch with digest-verified target source and on the strict whole-file comparison. We compared ordered tuples of rule, status, old line and new line. The review list includes only `review`. The full list also includes every request for context. Both measures retain incomplete files. The independent `needs_context` flag can coexist with a review. Explanations, timestamps and QC text are outside these comparisons.

| Sample | Short hunks | Complete short files | Complete whole files | Same status | Same status and context flag | Same review list | Same full list | Same full list with verified source |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Third set, first score](holdout3.md) | 88/116 | 33/50 | 50/50 | 35/50 | 35/50 | 50/50 | 31/50 | 31/50 |
| [Third set, regression](../evaluation/holdout3-regression.json) | 116/116 | 50/50 | 50/50 | 48/50 | 48/50 | 50/50 | 47/50 | 50/50 |
| Fourth set, implementation | 102/125 | 42/60 | 60/60 | 42/60 | 42/60 | 60/60 | 41/60 | 41/60 |
| Fourth set, tests | 44/63 | 28/40 | 40/40 | 29/40 | 29/40 | 38/40 | 28/40 | 28/40 |
| **Fourth set, first score** | **146/188** | **70/100** | **100/100** | **71/100** | **71/100** | **98/100** | **69/100** | **69/100** |

Of 98 matching review lists, **93 were empty on both sides**. Five of the seven files with whole-file findings had matching nonempty lists. The short scanner requested context in 34 files and the whole-file scanner in seven. The verified-prefix mode found no eligible window on the fourth set. It requires every hunk to parse before attempting to identify a missing caller.

This measures sensitivity to input context. Both modes may miss a change or raise the same unwarranted concern. There are no independent expert labels. See the [independent review protocol](independent-review.md).

## Three cases to inspect first

| Upstream change | Short input | Whole-file evidence |
| --- | --- | --- |
| [071 · bayestestR](https://github.com/easystats/bayestestR/commit/1f313809ee7845dbaaf7cf4206c7d0a0b7fc3fde) | 0/5 hunks parsed. Several partial tests share closing delimiters. | Five BSA-02 environment guards at new lines 115, 127, 129, 153 and 155. One BSA-07 seed removal at old line 117. BSA-03 also requests context at new lines 47, 48 and 140. |
| [073 · modelbased](https://github.com/easystats/modelbased/commit/e5246dbb2c8c0e72b9e9e6ca61bfddd770fd0640) | 0/1 hunks parsed. A nested test closes before subsequent tests. | Seven BSA-02 guards at new lines 179, 182, 183, 261, 262, 308 and 309. Four BSA-03 requests at 195, 237, 274 and 292. |
| [003 · tune](https://github.com/tidymodels/tune/commit/b3246f5b75ec64c043677c22123edc003f2d832c) | Both hunks parsed. The BSA-13 join prompt at new line 393 lacks an old line. | The prompt connects old line 375 to new line 393 and appears before the BSA-05 review at new line 386. Both modes agree on that review. |

All 30 incomplete patches differed on the full list. Case 063 still agreed on status and the review list. Of the 70 complete patches, only 003 had a different full list. For an incomplete comparison, rerun the same base and head with [whole-file context](../README.md#default-context-diffs). A verified prefix cannot recover an unparsed hunk.

## Fourth set by repository

Each row represents ten files. Parentheses count unparsed hunks per case. All 42 are included.

| Project | Short hunks | Complete files | Same status | Same review list | Same full list | Incomplete cases (hunks) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| tidymodels/tune | 11/17 | 5/10 | 6/10 | 10/10 | 4/10 | 001 (1), 004 (1), 005 (1), 061 (2), 063 (1) |
| tidymodels/hardhat | 13/20 | 5/10 | 5/10 | 10/10 | 5/10 | 007 (1), 008 (2), 009 (2), 065 (1), 066 (1) |
| easystats/bayestestR | 12/25 | 4/10 | 4/10 | 9/10 | 4/10 | 013 (2), 015 (1), 018 (1), 069 (1), 070 (3), 071 (5) |
| easystats/modelbased | 21/23 | 8/10 | 8/10 | 9/10 | 8/10 | 020 (1), 073 (1) |
| tidyverse/dplyr | 22/27 | 6/10 | 6/10 | 10/10 | 6/10 | 025 (1), 030 (2), 078 (1), 080 (1) |
| tidyverse/tidyr | 18/19 | 9/10 | 9/10 | 10/10 | 9/10 | 036 (1) |
| r-lib/testthat | 11/14 | 7/10 | 7/10 | 10/10 | 7/10 | 038 (1), 041 (1), 042 (1) |
| tidyverse/purrr | 11/13 | 8/10 | 8/10 | 10/10 | 8/10 | 044 (1), 090 (1) |
| pharmaverse/teal.data | 16/16 | 10/10 | 10/10 | 10/10 | 10/10 | None |
| tidymodels/dials | 11/14 | 8/10 | 8/10 | 10/10 | 8/10 | 060 (2), 098 (1) |

## Third set after development

The original [third-set scores](../evaluation/holdout3-results.json) and all 50 strict reference reports remain unchanged. The `paired-6` recovery checks both sides of a hunk before grouping a clipped method, literal row, call, test or function boundary. It also handles complete conditional blocks appended after shared closing braces. The [synthetic controls](../tests/test_r_sequences.py) include malformed operands, changed wrappers, unknown methods, uneven literal rows and unsupported qualifiers.

All 28 previously unparsed hunks now parse. Case 001 recovers a BSA-01 question at new line 696. Case 038 recovers four prompts each for time, event coding and model formula. Cases 041 and 047 recover three tolerance prompts each. These are requests for context. All 11 review findings in six files still match.

Short input preserves seven extra scope questions across three files. A verified prefix of six lines at each of three sites in case 008 exposes `set_pred`. Five lines at each of two sites in 012 expose `set_encoding`. Two and four lines in 047 expose `data.frame` calls with a changed `stringsAsFactors` option. The scanner requires unchanged rule matches, values, ambiguity and source coordinates before clearing those questions. The Markdown report retains reminders to review model settings and column types.

## Reproduce the archived scores

Use the archived revision linked above with Python 3.10 or later, Bash, Git, GitHub CLI and jq. The cache stores public patches and source snapshots. The evaluator checks the patch digest, both endpoint digests and the reconstructed normalized file contents. The separate Git comparison builds temporary snapshots directly from the endpoint blobs. Neither path executes upstream R code.

```bash
set -euo pipefail
fetch_sample() {
  local manifest="$1" cache="$2"
  while IFS=$'\t' read -r repo sha parent file
  do
    gh api "repos/$repo/commits/$sha" > "$cache/$sha.json"
    gh api -H 'Accept: application/vnd.github.raw+json' \
      "repos/$repo/contents/$file?ref=$sha" > "$cache/$sha.source"
    gh api -H 'Accept: application/vnd.github.raw+json' \
      "repos/$repo/contents/$file?ref=$parent" > "$cache/$sha.before"
  done < <(jq -r '.[] | [.repo, .sha, .parent, .file] | @tsv' "$manifest")
}
third="$(mktemp -d)"
fourth="$(mktemp -d)"
fetch_sample evaluation/holdout3.json "$third"
fetch_sample evaluation/holdout4.json "$fourth"
python3 -B -m evaluation.external "$third" --holdout3 --check
python3 -B -m evaluation.verify_external_git "$third" --holdout3
python3 -B -m evaluation.external "$fourth" --holdout4 --check
python3 -B -m evaluation.verify_external_git "$fourth" --holdout4
```

Git reproduced all 50 third-set and 100 fourth-set strict reports. The [record checks](../tests/test_external.py) pin the first scores, sample separation, project totals and coordinates of the missing review findings. Keep any later development results separate.

| Record | SHA-256 |
| --- | --- |
| Third set, regression | `1f3cfeb85f8ccaa4d19edb9326b090bdebe7aa0dadb08dd47a45e6543e4e0d07` |
| Fourth set, first score | `aebc7e400805a5f1d274d0d585e5ad21def8941ff5fd8fa39d28fc05d1a3667c` |
