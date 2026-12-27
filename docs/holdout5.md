# What a short patch missed across 20 new R projects

**27 December 2026 · Fifth project holdout · Experimental**

This page preserves the initial result. The current `--holdout5 --check` uses the [separate regression](holdout5-regression.md). The archived revision below reproduces this first score.

The default scanner reproduced **18 of 20 whole-file review findings** at the same locations. It missed two test guards. In a third patch, it treated four changes as review findings where the whole-file scanner requested more context. All 200 patches remain in the results.

[Selection protocol](../evaluation/holdout5.md) · [Manifest commit](https://github.com/haiwei971-ui/biostat-diff-audit/commit/f34ada51a4c89dd72972f9cde9aaccfaa854ebf8) · [Frozen scanner and evaluator](https://github.com/haiwei971-ui/biostat-diff-audit/tree/3027e2c8d5f60f73ddcc52382780688a00103517) · [Scanner CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/52041867128) · [First score](../evaluation/holdout5-results.json) · [Record tests](../tests/test_external.py)

## First results

Each repository supplied six implementation and four test changes through 31 December 2025. All 200 commits and patch digests are distinct. The 20 projects are absent from the 280 earlier changes. There are 153 distinct project/file pairs, so some paths repeat. Selection did not use scanner output. The manifest, scanner and first results were committed in that order.

| Measure | Patch only | Patch with verified source | Strict whole file |
| --- | ---: | ---: | ---: |
| Hunks parsed | 322/436 | 322/436 | 200/200 |
| Files fully parsed | 146/200 | 146/200 | 200/200 |
| Files requesting context | 67 | 66 | 7 |
| Files containing a review | 10 | 10 | 12 |
| Review findings | 22 | 22 | 20 |
| Same status as whole file | 139/200 | 140/200 | Reference |
| Same status and context flag | 138/200 | 139/200 | Reference |
| Same ordered review list | 197/200 | 197/200 | Reference |
| Same review list if either side flagged a review | **9/12** | **9/12** | Reference |
| Same ordered observations including context | **137/200** | **138/200** | Reference |

**188 of the 197 matching review lists were empty on both sides.** Of the 12 patches with a review on either side, eight also matched every context prompt. A short report can request context even when it contains a review. Check both the coverage and the independent `needs_context` flag.

All three scans use the same `cdisc` rules. The comparison includes rule, status, old and new line in order. A separate in-memory comparison of the entire `observations` arrays, including priority, summary and question, produced the same counts. It excludes report metadata, recovery evidence and checklist text. Item overlap counts each repeated review tuple only as many times as it occurs on both sides. There are no [independent human labels](independent-review.md). Agreement measures sensitivity to input context, and cannot establish detection accuracy or clinical suitability.

## Where the review lists diverged

| Case and upstream commit | Patch result | Strict result | What to check |
| --- | --- | --- | --- |
| [164 · report](https://github.com/easystats/report/commit/a2c222e1daab07652a02a50a7371cedb17ecd7ee) | 0/1 hunks, coverage request | BSA-02 at new line 1 | A new `skip_on_cran()` precedes a block ending mid-call. |
| [168 · see](https://github.com/easystats/see/commit/fb60e290dc47e48546e17a1f01da71078a8d72ef) | 0/1 hunks, coverage request | BSA-02 at new line 17 | An added dependency guard appears after a clipped assertion in an existing test. |
| [184 · embed](https://github.com/tidymodels/embed/commit/e57aac1e624f5866f619c1a9cabc4b15f9be80d0) | 10/10 hunks, ten BSA-02 reviews | Six reviews and four ambiguous matches | Ten tests change their dependency from `keras` to `keras3`. Repeated test names create competing matches at lines 6, 77, 146 and 216. Check test identity before deciding which classification is appropriate. |

Case [178 · butcher](https://github.com/tidymodels/butcher/commit/872624d7d0af342cb1ceb1ed0dc8209c1257ddf2) demonstrates why review overlap alone is insufficient. Both modes flag the guard at line 2. One unparsed hunk leaves a coverage request at line 32 in place of four whole-file tolerance questions at lines 35, 48, 53 and 58.

## Accounting for all 63 observation differences

- **54 patches had at least one unparsed hunk.** Twenty-eight had none parsed. Of 114 unparsed hunks, [124 · admiraldev](https://github.com/pharmaverse/admiraldev/commit/12380c4f3306c847c3420f2fb8930592e84bc8c3) accounts for 23 and [104 · readr](https://github.com/tidyverse/readr/commit/4bfeef07e19f9ae6fe82903dcef9560e5592a172) accounts for six.
- **Eight fully parsed patches** retained 12 scope questions about cropped arguments. Cases 14, 16, 70, 74, 80, 93 and 98 retained one each. Case 105 retained five. Verified source resolved only [74 · finetune](https://github.com/tidymodels/finetune/commit/4a4fbf4f4bb5f1306b39d294345a2f77e0e4440b), using 11 preceding lines at hunk 3.
- **One fully parsed patch**, case 184, disagreed on review classification and call pairing.

The new patch-only peer checks recorded zero inferences here. This sample provides no independent positive examples for those checks. The [previous 100-patch result](paired8.md) was obtained after development on those cases.

## Breakdown by project

The last two columns compare the default patch with the strict whole file. Each project contributes ten patches.

| Sample | Parsed hunks | Complete patches | Same reviews | Same observations |
| --- | ---: | ---: | ---: | ---: |
| Implementations | 222/287 | 85/120 | 120/120 | 77/120 |
| Tests | 100/149 | 61/80 | 77/80 | 60/80 |
| pharmaverse/admiraldev | 5/39 | 3/10 | 10/10 | 3/10 |
| pharmaverse/cardx | 13/22 | 6/10 | 10/10 | 6/10 |
| pharmaverse/teal.widgets | 8/16 | 5/10 | 10/10 | 3/10 |
| pharmaverse/teal.transform | 14/20 | 4/10 | 10/10 | 4/10 |
| pharmaverse/teal.slice | 15/30 | 3/10 | 10/10 | 3/10 |
| tidyverse/stringr | 13/14 | 9/10 | 10/10 | 9/10 |
| tidyverse/haven | 18/20 | 8/10 | 10/10 | 8/10 |
| pharmaverse/formatters | 19/25 | 7/10 | 10/10 | 7/10 |
| easystats/datawizard | 24/26 | 8/10 | 10/10 | 8/10 |
| easystats/correlation | 25/25 | 10/10 | 10/10 | 10/10 |
| easystats/report | 20/22 | 8/10 | 9/10 | 8/10 |
| easystats/see | 13/18 | 6/10 | 9/10 | 5/10 |
| tidymodels/finetune | 14/19 | 8/10 | 10/10 | 7/10 |
| tidymodels/workflowsets | 16/20 | 9/10 | 10/10 | 8/10 |
| tidymodels/butcher | 17/21 | 6/10 | 10/10 | 6/10 |
| tidymodels/embed | 23/27 | 8/10 | 9/10 | 6/10 |
| tidyverse/ggplot2 | 11/11 | 10/10 | 10/10 | 9/10 |
| tidyverse/readr | 33/39 | 9/10 | 10/10 | 8/10 |
| tidyverse/forcats | 10/10 | 10/10 | 10/10 | 10/10 |
| tidyverse/lubridate | 11/12 | 9/10 | 10/10 | 9/10 |
| **Total** | **322/436** | **146/200** | **197/200** | **137/200** |

## Reproduce the first score

Use the [archived first-score revision](https://github.com/haiwei971-ui/biostat-diff-audit/tree/7b80dffee8733292419ea1af8a28d855f4bbf356) with Python 3.10 or later, Bash, Git, jq and authenticated GitHub CLI. Run from the repository root. The evaluator verifies the digest of the patch and both snapshots, then reconstructs the complete normalized endpoints. The second command rebuilds Git object pairs directly from the two snapshots. Neither path executes upstream R code.

```bash
set -euo pipefail
cache="$(mktemp -d)"
while IFS=$'\t' read -r repo sha parent file
do
  gh api "repos/$repo/commits/$sha" > "$cache/$sha.json"
  gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/$file?ref=$sha" > "$cache/$sha.source"
  gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/$file?ref=$parent" > "$cache/$sha.before"
done < <(jq -r '.[] | [.repo, .sha, .parent, .file] | @tsv' evaluation/holdout5.json)
python3 -B -m evaluation.external "$cache" --holdout5 --check
python3 -B -m evaluation.verify_external_git "$cache" --holdout5
```

Git reproduced 200/200 strict results. A separate pass checked the JSON decisions, Markdown prompts and SARIF locations on 1,350 reports across all five project sets.

| Record | SHA-256 |
| --- | --- |
| [Manifest](../evaluation/holdout5.json) | `407670adcdaa9ab9780e09c748d437955459ea3f2b42e54a84ab249ad035c759` |
| [First score](../evaluation/holdout5-results.json) | `92169bd107ebcbad53d70ea965e9b50221d2b13fd21313427d7b1193c3d39752` |
