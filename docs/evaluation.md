# Experimental evaluation · 23 December 2026

All ten original GitHub patches now have every hunk parsed. Of 30 hunks, 18 parsed directly and 12 required paired boundary recovery. The full-context replay used no recovery. Two files still require semantic context. The 120 original synthetic and ten public excerpt decisions are unchanged. An additional 48 survival examples exercise three new checks.

[Per-case comparison](../evaluation/results.csv) · [Per-rule counts](../evaluation/metrics.json) · [File coverage](../evaluation/file-coverage.json) · [Independent review instructions](independent-review.md)

## Survival checks

[48-case comparison](../evaluation/survival-results.csv) · [Pinned labels](https://github.com/haiwei971-ui/biostat-diff-audit/commit/d8079dad1fc022a3f466686435aee66142d4baa5) · [Implementation](https://github.com/haiwei971-ui/biostat-diff-audit/commit/496c9901a3aa30c23ef23965cda35d9414949bf9)

| Check | Correct reviews | Quiet controls | Correct context requests | Exact decisions |
| --- | ---: | ---: | ---: | ---: |
| BSA-17 · Time and interval | 6/6 | 6/6 | 4/4 | 16/16 |
| BSA-18 · Event and censoring | 6/6 | 6/6 | 4/4 | 16/16 |
| BSA-19 · Formula | 6/6 | 6/6 | 4/4 | 16/16 |
| **Survival only** | **18/18** | **18/18** | **12/12** | **48/48** |

The [previous scanner](https://github.com/haiwei971-ui/biostat-diff-audit/tree/80f862465a91feefaf587d63a47d10adb4e3c517) emitted no observations on these inputs, matching only the 18 controls. The first development run matched 47/48. Moving a formula to an explicit named argument created unnecessary context requests. The scanner now pairs the nested outcome by the enclosing model target. The labels and patch digests were held fixed. This was a development correction on visible examples.

Across the two synthetic sets there are 66 expected reviews, 66 quiet controls and 36 context requests. The 19-rule scanner matched all 168. The public inputs below do **not** evaluate the three survival checks. There are no independent clinical programmer labels. Treat these counts as regression evidence and avoid inferring an error rate for future projects.

The [CI run](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/51269934222) ran 82 Python tests, evaluated fixed synthetic values with R 4.3.3 and survival 3.5.8, and checked all six Action outputs. The R checks verified the event counts, start–stop representation and number of model terms. They never execute the supplied diffs.

## Original 16-rule comparison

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

| ID and source | Selected statement | Expected | Direct hunks | Default with recovery | Full file status |
| --- | --- | --- | ---: | --- | --- |
| [1 · tidyverse/tibble](https://github.com/tidyverse/tibble/commit/7f172ea25048516bdb4b451161a162ee3cf47b9b) | Environment skip removed | BSA-02 · no_signal | 1/1 | 1/1 | no_signal |
| [2 · tidyverse/tibble](https://github.com/tidyverse/tibble/commit/cca1f1a3521da9515502cb5db6b121843b65a58a) | Environment skip introduced | BSA-02 · review | 1/1 | 1/1 | review · BSA-02 |
| [3 · tidymodels/lorax](https://github.com/tidymodels/lorax/commit/e440e0f60f03b53448a316dabf1c42752021e339) | Seed text in documentation only | BSA-07 · no_signal | 1/1 | 1/1 | no_signal |
| [4 · tidymodels/infer](https://github.com/tidymodels/infer/commit/10f6e5e5b20f5a9b61b00d3abbb3364bfa18c6dc) | Documentation line removed | BSA-07 · no_signal | 1/1 | 1/1 | no_signal |
| [5 · scipy/scipy](https://github.com/scipy/scipy/commit/cec439368c9dc172e1d0a2560072a832bbfd8ce2) | Generator family and seed changed | BSA-08 · review | 0/1 | 1/1 | review · BSA-08 |
| [6 · scipy/scipy](https://github.com/scipy/scipy/commit/6862fce53345884a7aed0a40a8984f69864020e6) | Generator family changed at the same seed | BSA-08 · review | 11/15 | 15/15 | review · BSA-08 |
| [7 · scipy/scipy](https://github.com/scipy/scipy/commit/4489e9370666a177f2c8a862313fa64717423ad0) | Indentation only in selected assignment | BSA-08 · no_signal | 1/1 | 1/1 | no_signal |
| [8 · r-lib/httr2](https://github.com/r-lib/httr2/commit/1179a4ca30a21c900b26863f886392eea9764355) | CI skip removed | BSA-02 · no_signal | 0/1 | 1/1 | needs_context · BSA-01 |
| [9 · r-lib/nanoparquet](https://github.com/r-lib/nanoparquet/commit/6ba02ca0570979fedfed079bf43418326456bee7) | Trailing comment removed | BSA-02 · no_signal | 1/6 | 6/6 | no_signal |
| [10 · scipy/scipy](https://github.com/scipy/scipy/commit/04a2be26e0135b64c9ccd5e799497917cc53698f) | Import and tolerance bindings outside selected lines | BSA-04 · needs_context | 1/2 | 2/2 | needs_context · BSA-04 |

### Parser replay on the same ten files

The [previous scanner](https://github.com/haiwei971-ui/biostat-diff-audit/tree/987e714184b74cd520ac4abde6cdf46632a3d073) treated each side as a standalone fragment. On the original patches this left 12 hunks unparsed. The default now retries only when both sides have matching, unchanged boundaries. It never consults the file after-image to parse an original patch. The changed lines go through the same extractors. The JSON report lists each recovery method, hunk index and original coordinates.

| Default-context boundary | Hunks recovered | What the scanner does |
| --- | ---: | --- |
| Nested Python indentation | 1 | Validates the shared leading suite and provides an outer block |
| Numeric sequence before a Python function | 4 | Reconstructs missing opening delimiters and checks that the prefix is a literal sequence |
| Start of the next Python definition | 1 | Provides a suite around earlier lines and an empty body for the unchanged trailing definition |
| R test block cut at one or both ends | 6 | Pairs the preceding test terminator and closes unchanged outer test or suffix delimiters |

The paired run had the same rules, statuses and new-line locations as the full-context run on all ten files. File 10 has one old-line difference. With limited context, the second assertion pairs with old line 47. The full file includes a function rename and its old line is unresolved. The BSA-04 question remains at new line 52 in both runs.

These are known regression cases. Boundary recovery cannot reconstruct omitted imports, scopes or runtime values. It can change matching behavior. Check the full function before making decisions. Pass `--strict-context` to reproduce the previous 18/30 hunk result on this set.

#### Earlier R tokenizer change

The [R tokenizer change](https://github.com/haiwei971-ui/biostat-diff-audit/commit/174ce3e695fa41ad58f948fa1154f25d4068cae1) handles backtick-quoted names and raw strings, including paired delimiters and dash runs. It consumes strings and comments before looking for calls. Unclosed names, mismatched raw terminators and incomplete blocks still produce a coverage request. The scanner performs limited lexical checks and does not prove that R would execute an entire file.

| Coverage measure | [Before](https://github.com/haiwei971-ui/biostat-diff-audit/blob/0682aed9b424789e14333335f746ddb7e9713e72/evaluation/file-coverage.json) | [After](../evaluation/file-coverage.json) |
| --- | ---: | ---: |
| Original GitHub hunks parsed | 18/30 | 18/30 |
| Original files with every hunk parsed | 5/10 | 5/10 |
| Full-context files parsed | 8/10 | 10/10 |

Every source digest and both patch digests per file matched the earlier run. The parser fix targeted two observed failures, so the second run measures regression coverage on known cases. For each file the expanded patch preserves the changed lines and restores unchanged lines from the pinned after-image. This yields a single hunk per file. Compare file counts across modes.

- **File 4, infer.** A backtick-quoted column name with a space previously stopped parsing. The removed seed example was in documentation. The full patch now yields `no_signal`.
- **File 8, httr2.** Quoted names and delimited raw strings now parse. The excerpt only removes an environment skip. The full change also modifies conditional skips. The scanner requests BSA-01 context because several earlier calls could match the new condition. Check when the test actually runs.
- **File 10, SciPy.** The scanner still requests BSA-04 context for two assertions. Check the effective absolute and relative tolerances before judging the change.

Full-context results comprise three files with review signals, two requesting context and five with no signal. File 6 illustrates the cost of incomplete context. Direct parsing produced nine generator findings while four hunks remained unparsed. Paired recovery and the full file both produced eleven. Only the selected statements have labels. Whole-file detection error rates remain unknown.

For review, generate a focused diff with enough context to include complete statements or functions. Preserve the original patch digest and retain expanded input as a separate record. Increasing context can introduce unsupported syntax elsewhere in a file or change which calls get paired.

## Reproduce

Use a trusted checkout of this project. The default tests run offline. The optional semantics checks use synthetic values in R with testthat and survival or Python with NumPy and pandas.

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
python3 -B -m evaluation.coverage "$cache" --check
python3 -B -m evaluation.coverage "$cache" --strict-context > "$cache/direct.json"
python3 -B -m evaluation.coverage "$cache" > "$cache/file-coverage.json"
diff -u evaluation/metrics.json "$cache/metrics.json"
diff -u evaluation/file-coverage.json "$cache/file-coverage.json"
```

The `--check` option compares the entire replay with the saved records, including input digests, hunk counts, review signals and context requests. It exits with an error on a difference. The replay checks each excerpt digest. The context replay checks added and unchanged lines against the pinned after-image. Compare output files to detect changes in source or patch rendering. Keep errors visible if GitHub omits a patch.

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

## Reproduce the survival baseline

Use the current evaluation code against a trusted copy of the earlier package. A full project history is needed. The older scanner exits 1 on the expanded cases because it lacks the survival checks.

```bash
set -euo pipefail
stage="$(mktemp -d)"
git archive 80f862465a91feefaf587d63a47d10adb4e3c517 biostat_audit | tar -x -C "$stage"
cp -R evaluation tests "$stage/"
(
  cd "$stage"
  python3 -B -m evaluation.evaluate --details > prior.json || test "$?" -eq 1
)
python3 -B -m evaluation.compare_survival "$stage/prior.json" > "$stage/paired.csv"
diff -u evaluation/survival-results.csv "$stage/paired.csv"
```
