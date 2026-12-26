# R patch review across five new projects

**26 December 2026 · Third project holdout · Experimental**

This page preserves the first score. Use the [archived revision](https://github.com/haiwei971-ui/biostat-diff-audit/tree/8f7629687914037252efc41946369f0dd2bb1cc2) to reproduce it. On the current branch `--holdout3 --check` verifies the [separate regression run](holdout4.md#third-set-after-development).

The short patches and strict whole-file inputs produced the same 11 review findings, including their source locations. **Only 31 of the 50 complete observation lists agreed.** On 17 patches the scanner could not parse every hunk. In two more files it needed to see the enclosing calls. When a review depends on the omitted context, repeat the comparison with `--whole-file` on the same commits.

[Sample locked before scoring](https://github.com/haiwei971-ui/biostat-diff-audit/tree/4042f02a62bf63066676f13680164c3bc8cf0256/evaluation/holdout3.md) · [Frozen scanner](https://github.com/haiwei971-ui/biostat-diff-audit/tree/5ad6df9e7b396728459514e54d89f07d482e90c5) · [Scanner CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/51917585027) · [Input digests](../evaluation/holdout3.json) · [First scores](../evaluation/holdout3-results.json)

## New sample and prior regression

The third set contains 50 different commits and 41 distinct project/file pairs. Each project contributed six R implementation changes and four test changes. Repositories, commit IDs and patch digests are disjoint from the earlier samples. Related edits and repeated file paths were retained. The second set was used for development after its first score and is shown separately.

| Sample | Short hunks parsed | Complete short files | Complete full files | Same status | Same status and context flag | Same review list | Same full list | Same full list with verified source |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Second set, first score](holdout2.md) | 174/206 | 34/50 | 50/50 | 36/50 | 35/50 | 48/50 | 33/50 | 33/50 |
| [Second set, regression](../evaluation/holdout2-regression.json) | 206/206 | 50/50 | 50/50 | 49/50 | 49/50 | 50/50 | 48/50 | 50/50 |
| **Third set, first score** | **88/116** | **33/50** | **50/50** | **35/50** | **35/50** | **50/50** | **31/50** | **31/50** |

The scanner uses the `cdisc` preset in each mode. The comparator is a strict, expanded single hunk from the same patch and both pinned endpoints. Lists compare ordered tuples of rule, status, old line and new line. The review column includes only `review` observations. The full list includes every `needs_context` observation as well. Timestamps, explanations, QC checklist text and recovery metadata are outside this measure. The flag is `needs_context`, which can coexist with a review. No failed parse was removed. The first external set also reproduced its [previous regression record](../evaluation/external-regression.json) unchanged.

**Interpretation.** These comparisons measure how a single scanner responds to available context. The six files with review findings in the third set contained ten BSA-02 and one BSA-01 observations. In the other 44 files both review lists were empty. No independent expert decisions were collected. Review-list agreement cannot estimate detection accuracy or establish compliance. See the [separate review protocol](independent-review.md).

## Third set by repository

Case numbers refer to [the locked manifest](../evaluation/holdout3.json). Parentheses give the number of incomplete hunks in each affected file. Every expanded file parsed. No eligible prefix was found on this set.

| Project | Short hunks | Complete files | Same status | Same review list | Same full list | Incomplete cases (hunks) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| pharmaverse/teal | 11/18 | 6/10 | 7/10 | 10/10 | 6/10 | 01 (4), 02 (1), 06 (1), 31 (1) |
| tidymodels/parsnip | 32/38 | 8/10 | 7/10 | 10/10 | 6/10 | 11 (5), 38 (1) |
| easystats/insight | 12/15 | 7/10 | 8/10 | 10/10 | 7/10 | 13 (1), 40 (1), 41 (1) |
| tidymodels/workflows | 7/11 | 6/10 | 6/10 | 10/10 | 6/10 | 23 (1), 24 (1), 43 (1), 46 (1) |
| easystats/effectsize | 26/34 | 6/10 | 7/10 | 10/10 | 6/10 | 25 (3), 28 (2), 30 (1), 47 (2) |

The scanner parsed 49/69 implementation hunks and 39/47 test hunks. The short input requested context in 23 files and full input requested it in eight. Among the 33 complete short patches, 31 matched every observation.

### Where the short patch lost information

- **[Case 38](https://github.com/tidymodels/parsnip/commit/1c57fc2391830fad6104166bde2f1b8ac3669a36)** adds a conditional block after two closing braces. Short input produced one coverage request. Full input produced four prompts each for survival time, event coding and model formula. The new expressions lack a comparable prior expression. All 12 prompts ask for context.
- **[Case 01](https://github.com/pharmaverse/teal/commit/0a543d7a55fc9d70dbe726755f25cd78aef5ab6f)** had four incomplete hunks. Expanded input exposed a BSA-01 context request on line 696. **[Case 41](https://github.com/easystats/insight/commit/a776da848e45da953d4a7d5ae9b00566685ef917)** and **[case 47](https://github.com/easystats/effectsize/commit/672a4ddf039c2ae20e96c91f4d21dbc2964a7d1c)** each exposed three additional BSA-03 requests with complete source.
- **[Cases 08](https://github.com/tidymodels/parsnip/commit/bea062dc2aea4482f0d9940187078a4329798a67) and [12](https://github.com/tidymodels/parsnip/commit/85904448b0519355f3384f02941c436e5fb74d44)** parsed completely. Their short patches exposed nested arguments without the owning calls. The scanner retained three and two scope requests respectively. Neither expanded file produced observations.

Keep these outcomes as the first score. Changes informed by this set should be reported as regression results.

## How the second set changed

The `paired-5` checks recovered 32 hunks. They keep edits and line coordinates intact. The counts below refer to newly recovered hunks, including multiple hunks in a single file.

| Boundary checked on both sides | Hunks |
| --- | ---: |
| Outer logical options after a cropped inner call | 6 |
| Named functions containing shared inner blocks or calls | 5 |
| Cropped vectors of literal strings | 5 |
| Test guards at file start or after a test close | 4 |
| Reflow with identical tokens in recognized wrappers | 4 |
| Pipe migrations into unchanged verbs | 3 |
| Snapshot wrappers around the same pipeline | 2 |
| Shared assignment tail, terminal test and snapshot pipeline source | 3 |

[Case 47](https://github.com/easystats/parameters/commit/5fa46888f52762a03f9cab89ae5b6e355a92ea0a) inserted a CRAN skip. [Case 50](https://github.com/easystats/parameters/commit/1553b4f7493fd94bdb7291dd47c90bcad65e84a2) raised a package version requirement. Both now flag BSA-02 at line 1 using the patch alone. All three later review findings in case 50 survived. Across the second set, seven files had review findings and 43 had empty review lists.

Two short patches still require extra evidence. The scanner accepts at most 12 unchanged preceding lines from a digest-verified target. It also checks that rule matches, locations, values and ambiguity are preserved before resolving these scope questions.

- Case 03 required 11 lines to verify the enclosing function and a new complete definition. The other three context questions remain.
- Case 34 required 4–10 lines in each of eight hunks to identify `expect_equal` with unchanged operands and a changed `ignore_attr` option. The recovered call is recorded in JSON and SARIF. The Markdown QC checklist still asks whether attributes such as class or units must be compared. The current rules do not independently classify attribute policy changes.

[Boundary controls](../tests/test_r_boundaries.py) cover malformed and private calls, unsupported prefixes, edits away from file start, incomplete syntax and differing operands. [Score checks](../tests/test_external.py) preserve the first-run digests and account for every file.

## Reproduce

Use the archived revision linked above with Python 3.10+, Bash, Git, GitHub CLI and jq. Define the `fetch_sample` function from the [cache instructions](holdout2.md#reproduce) in the same shell. The evaluator checks the patch and both file digests and reconstructs both normalized endpoints. The Git check uses the two normalized blobs directly in a temporary repository. Neither path runs upstream R code.

```bash
set -euo pipefail
second="$(mktemp -d)"
third="$(mktemp -d)"
fetch_sample evaluation/holdout2.json "$second"
fetch_sample evaluation/holdout3.json "$third"
python3 -B -m evaluation.external "$second" --holdout2 --check
python3 -B -m evaluation.verify_external_git "$second" --holdout2
python3 -B -m evaluation.external "$third" --holdout3 --check
python3 -B -m evaluation.verify_external_git "$third" --holdout3
```

Git reproduced the strict reports for both sets, 50/50 each. The [second-set first report](holdout2.md) links to the archived revision for repeating the earlier run. The current `--holdout2 --check` verifies the separate regression record.

| Record | SHA-256 |
| --- | --- |
| Second set, regression | `e95c53ffdea6d165cf4f83fcc9438153be9e8c3e63fe1bc2141bfd663f623def` |
| Third set, first score | `98e322290333da085228ad51ba2d775ad6d5829256dfb5ae812647d8cb7d60f5` |
