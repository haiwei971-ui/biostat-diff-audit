# Review a statistical programming change

A change to a count can start several steps before the final calculation. The [synthetic example](../examples/statistical.diff) changes an XPT input, a filter, a join and a denominator in five lines. It only contains source text. No XPT file is required.

```bash
python3 -B -m biostat_audit examples/statistical.diff --preset cdisc
```

| New line | Expected finding | Evidence to review |
| ---: | --- | --- |
| 1 | BSA-09 | Compare input snapshot identifiers with the approved manifest. |
| 3 | BSA-11 | Count records and unique units entering and leaving the selected set. |
| 4 | BSA-13 | Check unmatched and repeated keys. A visit key and a cardinality check disappeared. |
| 5 | BSA-12 | Compare unique units and row counts after the join. |

The expected status is `review` with four observations and exit 0. Without the preset, the XPT change is outside the configured reader scope. These questions do not imply that a change is erroneous.

## Compare committed revisions locally

Run the scanner from a trusted checkout. Supply the root of a separate trusted, non-bare Git working tree and a base commit. These commands are examples for a repository with at least two commits.

```bash
python3 -B -m biostat_audit --repo /path/to/analysis --base HEAD~1 --preset cdisc
python3 -B -m biostat_audit --repo /path/to/analysis --base main --head topic --format json
```

The scanner resolves the two endpoints locally and runs `git diff -W` on those commits. The target defaults to `HEAD`. The comparison is direct between the two tips. Specify a merge-base commit explicitly when that is the intended baseline. Uncommitted and untracked edits are excluded. The scanner does not check out, merge, fetch or push anything. Git determines function boundaries using its diff configuration, so the result can still contain incomplete context. External diff commands, text conversion and automatic lazy fetching are disabled. Git requires local access to both revisions. Use a trusted repository and installation.

JSON `comparison` records the commit IDs and function-context request, and `file_digests` records the SHA-256 hash of each relative file path without disclosing source filenames in reports. Pass `--local-index` to emit `# file <N>\t<path>` to `stderr` only during local interactive review. Retain the patch digest separately. The same input limits apply. Invalid revisions, empty diffs and oversized inputs return exit 2. Binary changes, mode-only edits, pure renames and quoted UTF-8 paths inside `git diff` are skipped with a `coverage` (`needs_context`) observation rather than aborting the run. The scanner never opens dataset paths mentioned in the analyzed code.

### When a function diff is incomplete

Use `--whole-file` to repeat the comparison with complete changed text files. Git supplies context up to the 50,000-line input budget. The scanner rejects oversized input with exit 2. It never truncates a report to fit the limit. The CLI and Action force strict parsing for this mode. Standalone patches cannot use it.

```bash
python3 -B -m biostat_audit --repo /path/to/analysis --base HEAD~1 --head HEAD --whole-file --format json
```

JSON and SARIF record the resolved commits and `comparison.whole_file`. Compare the same commit IDs, then check the rules and source lines. The patch digest changes with context. A file can parse completely while dynamic arguments, repeated model fits or missing definitions still require review.

## Input, selection and denominator checks

| Change | Recognized forms | Important limits |
| --- | --- | --- |
| R pipelines | Multi-step `\|>` and `%>%` chains traced back to the chain root and root assignment target. Piped filters, means, joins, counts and readers. | No arbitrary placeholder substitution, cross-statement variable tracing or evaluation. |
| R joins | dplyr left, right, full, inner, semi and anti joins. Explicit keys given as strings, `c()`, or simple `join_by()` equality expressions, including after intermediate `select`/`mutate` pipe steps. | Natural joins, computed key lists and inequality joins require more context. The scanner does not calculate row counts. |
| R count | `n_distinct` with one or several named columns, literal `na.rm`, `n()`, `distinct(...) \|> nrow()`, `length(unique(...))`, and `nrow`/`length` on configured denominator names or n/N. | A group definition can change a result without changing the count expression. Group lineage is outside scope. |
| Input and output paths | Protected-root R (`read.csv`, `read.csv2`, `read.delim`, `readRDS`, `readr::read_csv`, `read_tsv`) and Python `read_csv` reads; R (`write.csv`, `write.table`, `saveRDS`, `writeLines`, `readr::write_csv`, `write_tsv`, `haven::write_xpt`, `arrow::write_parquet`) and pandas (`to_csv`, `to_parquet`) protected-root writes; plus `--preset cdisc` SAS/XPT/Parquet readers. All-literal `file.path(...)` (R) and `pathlib.Path(...)` / `/` joins (Python) are normalized before comparison. | Preset dataset readers require `--preset cdisc`. Dynamic path segments request context. Cannot verify contents, catalogs, selected columns or runtime paths. |

An unqualified R function is assumed to be the expected implementation. A bare `filter` is recognized inside a pipeline. The qualified `stats::filter` is excluded. Changes to explicit join keys, join type and relaxed cardinality checks share one BSA-13 observation. Reordering equality keys should stay quiet. Unresolved values may request context. Unsupported helpers or complex expressions can still be missed.

## What the preset selects

`--preset cdisc` is a convenience profile for reviewing source code. It provides no CDISC conformance check, regulatory status or clinical validation. Confirm every project-specific choice with a reviewer. Each explicit repeatable option replaces its corresponding preset list.

| Option | Preset values |
| --- | --- |
| `--protected-root` | inputs, data, raw, sdtm, adam, SDTM, ADaM |
| `--frame` | frame, df, adsl, adae, adlb, advs, adtte, adrs, ADSL, ADAE, ADLB, ADVS, ADTTE, ADRS |
| `--analysis-column` | score, AVAL, BASE, CHG |
| `--denominator` | denom, denominator, N, n_subjects, n_subj |
| `--filter-name` | keep, eligible |
| `--window-name` | in_window, in_visit_window |

Protected roots govern the existing CSV and R write checks. The extra dataset readers compare literal paths anywhere in the repository. A new read without a comparable baseline prompts a request for context. No dataset contents or source paths appear in the report.

## Reference interfaces

[Git diff](https://git-scm.com/docs/git-diff) · [R pipe](https://stat.ethz.ch/R-manual/R-devel/library/base/html/pipeOp.html) · [dplyr joins](https://dplyr.tidyverse.org/reference/mutate-joins.html) · [dplyr counts](https://dplyr.tidyverse.org/reference/n_distinct.html) · [haven SAS](https://haven.tidyverse.org/reference/read_sas.html) · [haven XPT](https://haven.tidyverse.org/reference/read_xpt.html) · [Arrow Parquet](https://arrow.apache.org/docs/r/reference/read_parquet.html) · [pandas SAS](https://pandas.pydata.org/docs/reference/api/pandas.read_sas.html) · [pandas Parquet](https://pandas.pydata.org/docs/reference/api/pandas.read_parquet.html)
