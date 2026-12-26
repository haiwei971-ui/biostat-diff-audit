# Does a short R patch tell the whole story?

**26 December 2026 · Experimental evaluation**

This page preserves the second set’s first score. Use [the archived revision](https://github.com/haiwei971-ui/biostat-diff-audit/tree/3b76ecebbd57c27454efd01a1231553dd80eace1) to reproduce it. The current `--holdout2 --check` verifies the [separate regression run](holdout3.md).

On 50 previously unused changes, the default scanner parsed **174 of 206 hunks**. It returned the same ordered observations as a strict whole-file comparison in **33 of 50 files**. Two short patches missed a first-line test skip or a change to its conditions. Both requested more context. For reviewers, the practical check is to inspect `parsed_hunks` and `needs_context` even when a report already has a `review` finding.

[Sample locked before scoring](https://github.com/haiwei971-ui/biostat-diff-audit/tree/dea2f3ea7e8061a9edb08c2bcefb90570ca9264c/evaluation/holdout2.md) · [Frozen scanner and evaluator](https://github.com/haiwei971-ui/biostat-diff-audit/tree/52fac5054ef2e0fc7f6539489cdcdf3ffffb6522) · [50 input records](../evaluation/holdout2.json) · [First scores](../evaluation/holdout2-results.json) · [Scanner CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/51915904086)

## What changed between the two rounds

The first external set informed development of `paired-4`. Its replay now measures regression behavior. The second set uses five other repositories and has no shared commits or patch digests with the earlier suites. Each project supplied six R implementation changes and four test changes. There were 50 distinct commits and 39 distinct project/file pairs. Repeated paths and related changes remain in the sample.

| Sample and scanner | Parsed short hunks | Complete short files | Complete full files | Same status | Same status and flag | Same review list | Same full list | Same full list with verified source |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [First set, original score](external-replay.md) | 88/107 | 34/50 | 47/50 | 37/50 | 37/50 | 47/50 | 32/50 | 32/50 |
| [First set, regression](../evaluation/external-regression.json) | 104/107 | 47/50 | 47/50 | 43/50 | 42/50 | 47/50 | 41/50 | 42/50 |
| **Second set, first score** | **174/206** | **34/50** | **50/50** | **36/50** | **35/50** | **48/50** | **33/50** | **33/50** |

Each comparison uses the same frozen scanner and `cdisc` preset for both inputs in that row. The flag is `needs_context`. Review lists include only observations at `review`. Full lists include every observation, in order, comparing rule, status and both line numbers. Wording and timestamps are excluded. Failures stay in the denominator, so two identical coverage requests can agree. The first set includes three such agreements. Of the 47 fully parsed pairs in that regression, 38 matched exactly without extra source.

These are measurements of sensitivity to input context. Both sides use the same scanner. No independent human labels were collected. The figures cannot establish accuracy, safety, regulatory validation or performance in other projects. See the [independent review protocol](independent-review.md).

## Second set by project

| Repository | Parsed hunks | Complete files | Same status | Same status and flag | Same review list | Same full list | Incomplete cases (unparsed hunks) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| pharmaverse/cards | 25/33 | 7/10 | 7/10 | 7/10 | 10/10 | 6/10 | 01 (1), 32 (1), 34 (6) |
| tidymodels/rsample | 90/97 | 7/10 | 7/10 | 7/10 | 10/10 | 7/10 | 12 (1), 36 (1), 38 (5) |
| easystats/performance | 19/22 | 8/10 | 8/10 | 8/10 | 10/10 | 8/10 | 16 (1), 40 (2) |
| tidymodels/recipes | 18/24 | 7/10 | 7/10 | 7/10 | 10/10 | 7/10 | 24 (3), 44 (2), 46 (1) |
| easystats/parameters | 22/30 | 5/10 | 7/10 | 6/10 | 8/10 | 5/10 | 29 (1), 30 (3), 47 (1), 49 (2), 50 (1) |

The 30 implementation changes accounted for 10 unparsed hunks. The 20 test changes accounted for 22. Of the 34 completely parsed short patches, 33 had identical ordered observations. [Case 03](https://github.com/pharmaverse/cards/commit/484df108b75a4a0d9c917da69fa5f9da11788dea) retained an extra scope question. No verified prefix met the bounded lookbehind conditions on this set.

### Two review findings that depended on whole-file context

The short runs returned eight review findings and the expanded runs returned ten. All ten were BSA-02 environment checks. Of the 48 files with matching review lists, 43 had no review findings on either side. The remaining five contained matching reviews.

- [Case 47](https://github.com/easystats/parameters/commit/5fa46888f52762a03f9cab89ae5b6e355a92ea0a) added `skip_on_cran()` on line 1. With a cropped following test, the short scan returned `needs_context`. Full input identified the skip.
- [Case 50](https://github.com/easystats/parameters/commit/1553b4f7493fd94bdb7291dd47c90bcad65e84a2) changed the minimum dependency version on line 1. The short scan flagged three later changes and requested context for the first hunk. The expanded scan flagged all four. Looking at top-level status alone would conceal the difference.

For these two cases the edited lines were already visible. The patch began at the start of the file and ended inside a test. The missing leading anchor prevented recovery. Adding preceding lines cannot resolve a first-line edit. Keep this first score fixed when using these cases for further development.

## Regression evidence from the first set

The new recovery checks cover trailing pipes, declarations, named literal fields, shared test boundaries and complete additions or removals after a top-level close. They recovered 16 of the 19 previously unparsed hunks. The other three have unmatched parentheses at two distinct historical endpoints.

| Case | Side and location | Evidence |
| --- | --- | --- |
| 04 | Prior, line 19 | The [condition](https://github.com/therneau/survival/blob/c0396fb4fbacbe5207dbc81d35507579da2271b6/R/residuals.coxph.R#L19) has an opening parenthesis still pending at a closing brace. |
| 05 | Target, line 19 | The same file and revision as the prior side of 04. |
| 31 | Prior, line 93 | The [call](https://github.com/therneau/survival/blob/fee7e80e5575c3ddc9aac60b3bbc58346744e556/tests/residms.R#L93) remains open through the end of the file. |

Both input sizes now report the affected side and line. These are token-level diagnostics. The scanner leaves the hunks unparsed and requests manual review. The R tests check synthetic syntax examples. Upstream code was never executed.

[Case 35](https://github.com/tidymodels/yardstick/commit/8f32b67d0775b0b759cbf5fce6547cad5f821aaa) raised the visible tolerance from `1e-4` to `1e-3`. The original short result was `no_signal`. The new short review points to line 22 and separately asks the reviewer to verify the missing callee. One verified preceding line identifies the assertion on line 18 and reproduces the whole-file result. The patch alone still differs by location and scope.

Cases 33 and 48 still produce local predicate reviews where the expanded comparison sees several candidates. Cases 08, 09, 11, 19, 21 and 49 retain extra scope questions. All nine differences remain in the patch-only results.

## Reproduce

Use the archived revision linked above with Python 3.10+, Bash, Git, GitHub CLI and jq. The [original selection protocol](../evaluation/external.md) and [second manifest](../evaluation/holdout2.md) describe the inputs. Fetch the pinned public files into disposable directories. The evaluation verifies each patch digest, both endpoints, the parent and the reconstructed text. It never evaluates upstream R code.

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
second="$(mktemp -d)"
fetch_sample evaluation/holdout2.json "$second"
python3 -B -m evaluation.external "$second" --holdout2 --check
python3 -B -m evaluation.verify_external_git "$second" --holdout2
```

For the regression run, prepare `pcache` using [the Pharmaverse instructions](evaluation.md#reproduce-the-pharmaverse-replay), including the target snapshots. Use the same Bash session.

```bash
first="$(mktemp -d)"
fetch_sample evaluation/external.json "$first"
python3 -B -m evaluation.external "$pcache" "$first" --check
python3 -B -m evaluation.verify_external_git "$first"
```

The Git verification builds temporary pairs directly from normalized snapshots, independently of patch expansion. It reproduced 50/50 strict reports for each set, including the three first-set coverage requests. The [record checks](../tests/test_external.py) pin the saved results and validate project separation.

| Record | SHA-256 |
| --- | --- |
| First set, regression | `1de487ab0fcfbf06282f24fc0fd171e363088f73c3996f87e5663b982ad7fd34` |
| Second set, first score | `43bce309252191ec0f0d4c2ce74ad684f822b83c2db0dda93f16c5273f7e0c1d` |
