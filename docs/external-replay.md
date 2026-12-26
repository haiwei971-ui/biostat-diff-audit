# First project holdout · 26 December 2026

This report preserves the first score. See [the next evaluation](holdout2.md) for the regression run, the tolerance fix and the second project holdout.

The scanner gave the same top-level status for **37 of 50 held-out changes** and the same ordered observations for **32 of 50**. One short patch hid an assertion whose tolerance increased tenfold. Reviewers should inspect the complete call before relying on a quiet result.

[Locked sample and protocol](https://github.com/haiwei971-ui/biostat-diff-audit/tree/c2cafcb6e8f73b97ae2e74597eee1a793aa5e3e3/evaluation/external.md) · [Frozen scanner and evaluator](https://github.com/haiwei971-ui/biostat-diff-audit/tree/819328ad3b4fa7716fcfde8564b5cdd5b5560a7a) · [Commit manifest](../evaluation/external.json) · [First-run records](../evaluation/external-results.json)

## What was compared

Each sample is one modified R file from a distinct commit. The scanner used the cdisc preset on the original GitHub patch, on that patch with optional digest-verified call context, and on the same edits expanded to a single strict full-file hunk. The full-file scan is a comparison point. It can abstain or fail to parse. There were no independent human labels. Agreement cannot establish sensitivity, specificity, clinical correctness or validation for regulated use.

The first 30 additional commits cover R implementation files. Combining them with 20 known development cases gives 50 changes. A second view uses only the 30 new implementation changes and 20 new test changes from those five projects. The two groups of 50 overlap by 30. There are 70 distinct commits overall and 35 distinct project/file pairs in the external set. Related changes can recur.

| Group | Short hunks parsed | Complete short files | Complete full files | Status and context flag agree | Review lists agree | All observations agree | All with verified source |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development 20 | 121/121 | 20/20 | 20/20 | 20/20 | 20/20 | 19/20 | 20/20 |
| Added 30 | 60/73 | 18/30 | 28/30 | 21/30 | 30/30 | 18/30 | 18/30 |
| Combined 50 | 181/194 | 38/50 | 48/50 | 41/50 | 50/50 | 37/50 | 38/50 |
| External 50 | 88/107 | 34/50 | 47/50 | 37/50 | 47/50 | 32/50 | 32/50 |

The status-only counts were identical to the joint status and context-flag counts. The last two columns compare ordered (rule, status, old line, new line) tuples, including every context prompt. Metadata, timestamps and message wording are outside this measure. Review-only agreement can include empty lists. In particular, the 30 implementation changes had zero review observations in both modes. All 24 review observations on the combined set came from the original 20.

Only development case 11 used verified prefixes. Its two R argument tails needed 7 and 3 preceding lines. The supplied source had no effect on the 50 held-out reports. The scanner does not substitute whole-file output or infer omitted coordinates.

## External results by repository

Each row includes six implementation changes and four test changes. Failed parses remain in all denominators.

| Project | Short hunks | Complete short files | Complete full files | Status | Review lists | All observations |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [survival](https://github.com/therneau/survival) | 12/15 | 7/10 | 7/10 | 9/10 | 9/10 | 6/10 |
| [yardstick](https://github.com/tidymodels/yardstick) | 18/22 | 6/10 | 10/10 | 6/10 | 9/10 | 5/10 |
| [broom](https://github.com/tidymodels/broom) | 12/14 | 8/10 | 10/10 | 8/10 | 10/10 | 8/10 |
| [rtables](https://github.com/pharmaverse/rtables) | 34/38 | 7/10 | 10/10 | 7/10 | 10/10 | 7/10 |
| [gtsummary](https://github.com/ddsjoberg/gtsummary) | 12/18 | 6/10 | 10/10 | 7/10 | 9/10 | 6/10 |

## Cases for follow-up

- [External 35](https://github.com/tidymodels/yardstick/commit/8f32b67d0775b0b759cbf5fce6547cad5f821aaa) changed tolerance from `1e-4` to `1e-3`. The patch starts at line 19 and the `expect_equal` call starts at 18. The short input returned `no_signal` while the full input triggered BSA-03. Inspect assertions with a changed tolerance even if their enclosing call is absent. The verified-prefix option in this revision covers selected list and time-to-event source calls only.
- [External 33](https://github.com/therneau/survival/commit/6041e65888df057a68ef39a6a3dc7f7ce83e0ed4) and [external 48](https://github.com/ddsjoberg/gtsummary/commit/835d835bd8c83e1701be1504daa01de39ae0dc08) produced three BSA-11 review findings between them on short inputs. Repeated candidate predicates in full files led to context requests. Inspect which expressions actually correspond before judging either result.
- Ten further status differences involved `needs_context` on the patch and `no_signal` on the expanded file. The short parser left 19 hunks unresolved across 16 files. Three full files also failed strict parsing, including [04](https://github.com/therneau/survival/commit/e2c8bc9d3e49302463fa14c2d11464bb37550425), [05](https://github.com/therneau/survival/commit/c0396fb4fbacbe5207dbc81d35507579da2271b6) and [31](https://github.com/therneau/survival/commit/59f74b585c3f9cb5eb77f9dfcfd9271bf42d8fb4). These are scanner limitations. No upstream defect is inferred.

Keep this run as the baseline. Once these examples inform implementation changes, treat subsequent results on them as regressions. For independent decisions use the [human review protocol](independent-review.md).

## Reproduce the first run

Use [the archived revision containing the scanner and saved first run](https://github.com/haiwei971-ui/biostat-diff-audit/tree/09343b0c97737b74e5580b7721f7470a038fedad), Python 3.10+, Git, Bash, GitHub CLI and jq. Prepare `pcache` with both commit JSON and target snapshots using the [20-case instructions](evaluation.md#reproduce-the-pharmaverse-replay). The following commands fetch public repository files into a disposable directory. No upstream program is run.

```bash
set -euo pipefail
ecache="$(mktemp -d)"
while IFS=$'\t' read -r repo sha parent file
do
  gh api "repos/$repo/commits/$sha" > "$ecache/$sha.json"
  gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/$file?ref=$sha" > "$ecache/$sha.source"
  gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/$file?ref=$parent" > "$ecache/$sha.before"
done < <(jq -r '.[] | [.repo, .sha, .parent, .file] | @tsv' evaluation/external.json)

python3 -B -m evaluation.external "$pcache" "$ecache" --check
python3 -B -m evaluation.verify_external_git "$ecache"
```

The first command verifies the selection, digests, parent relationships and reconstructed endpoints, then checks all 70 records against the saved run. The second creates temporary Git pairs directly from normalized parent and target blobs. It reproduced all 50 strict reports, including the three coverage requests. The saved record SHA-256 is `7629da8328af3b475a904eb3bae679f4ec3d299a22f19f4e2083653558a152f0`.
