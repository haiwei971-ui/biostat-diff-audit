# Experimental evaluation · 23 December 2026

The 16 checks matched all 120 designed examples. On the ten public files, only five default-context patches parsed completely. A reviewer should check for incomplete coverage even when a report also contains a finding.

[Per-case comparison](../evaluation/results.csv) · [Per-rule counts](../evaluation/metrics.json) · [File coverage](../evaluation/file-coverage.json) · [Independent review instructions](independent-review.md)

## What was measured

The [initial design and challenge cases](https://github.com/haiwei971-ui/biostat-diff-audit/commit/62b0d28b8971ba4ebfce7ce194d5ea5cbcdb94c9) preceded the first scanner. The [64 additional cases and ten public selections](https://github.com/haiwei971-ui/biostat-diff-audit/commit/e8ebadb3fe7490d77c402f008d331e376ccb324c) preceded the [16-rule implementation](https://github.com/haiwei971-ui/biostat-diff-audit/commit/362963f1c2269e52aa86798472e4fe947c0abc38). The implementer saw the inputs and supplied the labels. The initial Python parser struggled with indented statements following a leading comment. The expanded implementation retries this case. These data therefore measure regression behavior, with no blinded validation or population error estimate.

| Set | Expected review | Expected quiet | Expected context | Exact decisions |
| --- | ---: | ---: | ---: | ---: |
| Design, excluding a separate general assertion control | 16 | 16 | 4 | 36/36 |
| First challenge | 8 | 8 | 4 | 20/20 |
| New paired and ambiguous cases | 24 | 24 | 16 | 64/64 |
| **Synthetic subtotal** | **48** | **48** | **24** | **120/120** |
| Selected public statements, scored separately | 3 | 6 | 1 | 10/10 |

Each case targets one rule. A positive requires that rule to emit `review`. A different rule, an abstention or an error alone counts as a miss. Any review on a quiet control counts as a false positive. Context cases are outside both denominators. The exact score also requires the correct overall status and the complete observation list, so an extra observation fails it. Empty denominators yield JSON null. The per-rule file groups cases by **intended rule**. Coverage requests and execution errors are counted separately.

| Scanner | Set | Correct review | False negatives | False positives | Correct context | Exact | Execution errors |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [8 checks](https://github.com/haiwei971-ui/biostat-diff-audit/tree/2214dbdb047c67c513a279682f874e8da4c7f52a) | Synthetic | 16/48 | 32/48 | 0/48 | 8/24 | 72/120 | 0 |
| 16 checks | Synthetic | 48/48 | 0/48 | 0/48 | 24/24 | 120/120 | 0 |
| 8 checks | Public excerpts | 1/3 | 2/3 | 0/6 | 0/1 | 6/10 | 0 |
| 16 checks | Public excerpts | 3/3 | 0/3 | 0/6 | 1/1 | 10/10 | 0 |

The 32 synthetic misses from the earlier scanner all target checks it did not implement. The old parser returned four coverage requests on the public excerpts. A generic coverage request does not answer a rule-specific question.

[AI Diff Audit v1.7.0](https://github.com/haiwei971-ui/ai-diff-audit/tree/ff78660a1a12a25b718b601658b084ee09aac3bc) reported no general findings on these same 130 inputs. A separate assertion change triggered `ASSERTION_WEAKENED`. General findings have a different purpose. No BSA accuracy score is assigned to that tool. The comparison script rejects differences in the input digests.

## What happened on whole file patches

The [manifest](../evaluation/public.json) pins ten commits across six public projects. Cases were selected by searching for relevant edits and inspecting candidate statements. Each excerpt takes the first matching changed line on each selected side. A single neutral comment supplies shared context. No third-party code is executed. The excerpt labels describe the selected lines only. Repositories can recur, cases can be related and just four rule IDs are represented. There are no clinical data or claims about the correctness of the projects.

| ID and source | Selected statement | Expected | Original hunks parsed | Full context parsed |
| --- | --- | --- | ---: | --- |
| [1 · tidyverse/tibble](https://github.com/tidyverse/tibble/commit/7f172ea25048516bdb4b451161a162ee3cf47b9b) | Environment skip removed | BSA-02 · no_signal | 1/1 | Yes |
| [2 · tidyverse/tibble](https://github.com/tidyverse/tibble/commit/cca1f1a3521da9515502cb5db6b121843b65a58a) | Environment skip introduced | BSA-02 · review | 1/1 | Yes |
| [3 · tidymodels/lorax](https://github.com/tidymodels/lorax/commit/e440e0f60f03b53448a316dabf1c42752021e339) | Seed text in documentation only | BSA-07 · no_signal | 1/1 | Yes |
| [4 · tidymodels/infer](https://github.com/tidymodels/infer/commit/10f6e5e5b20f5a9b61b00d3abbb3364bfa18c6dc) | Documentation line removed | BSA-07 · no_signal | 1/1 | No |
| [5 · scipy/scipy](https://github.com/scipy/scipy/commit/cec439368c9dc172e1d0a2560072a832bbfd8ce2) | Generator family and seed changed | BSA-08 · review | 0/1 | Yes |
| [6 · scipy/scipy](https://github.com/scipy/scipy/commit/6862fce53345884a7aed0a40a8984f69864020e6) | Generator family changed at the same seed | BSA-08 · review | 11/15 | Yes |
| [7 · scipy/scipy](https://github.com/scipy/scipy/commit/4489e9370666a177f2c8a862313fa64717423ad0) | Indentation only in selected assignment | BSA-08 · no_signal | 1/1 | Yes |
| [8 · r-lib/httr2](https://github.com/r-lib/httr2/commit/1179a4ca30a21c900b26863f886392eea9764355) | CI skip removed | BSA-02 · no_signal | 0/1 | No |
| [9 · r-lib/nanoparquet](https://github.com/r-lib/nanoparquet/commit/6ba02ca0570979fedfed079bf43418326456bee7) | Trailing comment removed | BSA-02 · no_signal | 1/6 | Yes |
| [10 · scipy/scipy](https://github.com/scipy/scipy/commit/04a2be26e0135b64c9ccd5e799497917cc53698f) | Import and tolerance bindings outside selected lines | BSA-04 · needs_context | 1/2 | Yes |

Original file patches had **18/30 parseable hunks** and **5/10 fully parseable files**. Patch 6 returned nine BSA-08 findings while four hunks remained unparsed. With added context, each file became one hunk, so compare **files** across conditions. Eight files parsed completely. Patch 5 recovered a generator change and patch 6 produced eleven BSA-08 findings. Files 4 and 8 encounter unsupported R syntax, including quoted names and a raw string. File 10 parsed with context and still requested clarification. The original and expanded versions are paired checks on the same files. These results cannot estimate errors on whole changes because only the selected statements have labels.

For review, generate a focused diff with enough context to include complete statements or functions. Preserve the original patch digest and retain expanded input as a separate record. Increasing context can introduce unsupported syntax elsewhere in a file or change which calls get paired.

## Reproduce

Use a trusted checkout of this project. The default tests run offline. The optional semantics checks use synthetic values in R with testthat or Python with NumPy and pandas.

```bash
python3 -B -m unittest discover -v
python3 -B -m evaluation.evaluate --details
Rscript --vanilla tests/semantics.R
python3 -B -m evaluation.semantics
```

To reproduce the public checks, use the GitHub CLI and jq in Bash. Read the manifest first. Keep the disposable cache outside the repository. Use a GitHub account with public read access. No private project access is needed.

```bash
set -euo pipefail
cache="$(mktemp -d)"
while IFS=$'\t' read -r repo sha file
do
  gh api "repos/$repo/commits/$sha" > "$cache/$sha.json"
  gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/$file?ref=$sha" > "$cache/$sha.source"
done < <(jq -r '.[] | [.repo, .sha, .file] | @tsv' evaluation/public.json)

python3 -B -m evaluation.evaluate --cache "$cache" > "$cache/metrics.json"
python3 -B -m evaluation.coverage "$cache" > "$cache/file-coverage.json"
diff -u evaluation/metrics.json "$cache/metrics.json"
diff -u evaluation/file-coverage.json "$cache/file-coverage.json"
```

The replay checks each excerpt digest. The context replay checks added and unchanged lines against the pinned after-image. Compare output files to detect changes in source or patch rendering. Keep errors visible if GitHub omits a patch.

To repeat the two baselines, set `UPSTREAM` to a trusted local checkout of the linked general auditor revision. Use a complete history for this companion. The old scanner is extracted to an isolated temporary directory. Its evaluation exits 1 because some expectations concern new rules.

```bash
python3 -B -m evaluation.baseline "$UPSTREAM/scripts/audit-diff.py" \
  --cache "$cache" > "$cache/general.json"
mkdir "$cache/old"
git archive 2214dbdb047c67c513a279682f874e8da4c7f52a biostat_audit | tar -x -C "$cache/old"
cp -R evaluation tests "$cache/old/"
(
  cd "$cache/old"
  python3 -B -m evaluation.evaluate --cache "$cache" --details > "$cache/old.json" || test "$?" -eq 1
)
python3 -B -m evaluation.compare "$cache" "$cache/old.json" "$cache/general.json" > "$cache/results.csv"
diff -u evaluation/results.csv "$cache/results.csv"
```

The scanner is advisory. It cannot establish regulatory compliance, statistical validity, an independent audit history or readiness to gate a release.
