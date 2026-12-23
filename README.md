# Harvey Biostat Diff Audit

**v0.1.0 · Advisory only · R and Python**

Review statistical code changes that can alter who gets counted, which tests run or how much error a check accepts. Intended for statistical programmers and reviewers working with human or AI-assisted edits in biopharma R&D.

[中文说明](docs/review.zh-CN.md) · [Evaluation notes](docs/evaluation.md) · [Changelog](CHANGELOG.md) · [CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/workflows/checks.yml) · [Harvey](https://harveyi.com/)

## Try the survival QC example

```bash
python3 -B -m biostat_audit examples/survival.diff --format markdown
```

From a trusted checkout, expect three prompts about an event definition, a time field and a removed stratification term. The Markdown report includes a pending QC checklist. The [GitHub Action](docs/github-action.md) writes the checklist to the job summary and creates a matching JSON report. A successful job can contain review findings.

[Survival checks and limits](docs/survival.md) · [Sample checklist](examples/survival-qc.md) · [48 paired results](evaluation/survival-results.csv)

## Same mean, different denominator

```diff
- eligible = frame
+ eligible = frame.dropna(subset=["score"])
```

With scores `[2.0, None, 6.0]`, the mean of observed values stays at 4.0. The row count falls from three to two. A test that checks only the mean will miss this change.

**BSA-06** asks the reviewer to compare row counts and unique units in each group. The analysis plan determines whether the change is appropriate.

## Try the sample

Use Python 3.10+ from a trusted checkout. The scanner uses the standard library and reads a UTF-8 unified diff. It does not import the code in the patch, execute R or access referenced data files.

```bash
git clone https://github.com/haiwei971-ui/biostat-diff-audit.git
cd biostat-diff-audit
python3 -B -m biostat_audit examples/missing.diff
python3 -B -m biostat_audit examples/missing.diff --format json
python3 -B -m biostat_audit examples/survival.diff --format sarif
```

Use `--format sarif` for SARIF 2.1.0 output compatible with GitHub Code Scanning (artifact URIs stay redacted as `file-<N>` unless `--sarif-paths` is explicitly passed). A copy-pasteable PR workflow template is available at [examples/biostat-qc-workflow.yml](examples/biostat-qc-workflow.yml).

Expect `review`, one `BSA-06` observation on file 1, line 2 and exit 0. The example uses synthetic code only.

To review another checkout, keep the scanner in its own trusted directory. Prepare a patch from two known commits in the analysis repository. Include enough context to parse each function or test. Run the scanner from this repository.

```bash
python3 -B -m biostat_audit /path/to/change.diff --format json
```

Use `-` for stdin. Repeat `--protected-root` to replace the default root `inputs`. Repeat `--frame` to replace the default pandas receiver names `frame` and `df`. These settings should come from a trusted reviewer. Use repository-relative POSIX roots. The scanner does not resolve symlinks.

## Trace a change from input to denominator

```bash
python3 -B -m biostat_audit examples/statistical.diff --preset cdisc
python3 -B -m biostat_audit --repo /path/to/analysis --base HEAD~1 --preset cdisc
```

The first command needs no dataset. Expect four review questions about an XPT input, analysis selection, join keys and the counting unit. The second uses a trusted local repository and compares committed revisions with `git diff -W`. Use `--head` to select another target. Uncommitted changes are excluded.

The optional preset selects common dataset readers and review names. It cannot validate CDISC compliance. See [supported R pipelines, readers and local Git usage](docs/statistical-review.md).

## Reproduce a join that adds two rows

```diff
- out = left.merge(right, on=["id", "visit"], how="left", validate="m:1")
+ out = left.merge(right, on="id", how="inner")
```

Each table has three key pairs (1, 1), (1, 2) and (2, 1). Joining on both columns yields three rows. Joining on ID alone yields five because each of the two rows for ID 1 matches twice. Keeping the many-to-one check would have caught the duplicate right keys.

```bash
python3 -B -m biostat_audit examples/merge.diff
```

Expect one BSA-13 review covering keys, join type and loss of a uniqueness check. The [optional pandas example](evaluation/semantics.py) verifies the counts on synthetic values.

## 19 checks in this experiment

| Rule | Review signal | Example |
| --- | --- | --- |
| BSA-01 | Unconditional testthat skip | Added `skip()` or `skip_if(TRUE)` |
| BSA-02 | Test environment changes | Added `skip_on_cran()` or changed `skip_on_os()` |
| BSA-03 | Larger explicit testthat tolerance | `1e-6` to `1e-3` |
| BSA-04 | Looser NumPy assert_allclose limits | Larger `atol` with unchanged `rtol` |
| BSA-05 | Mean excludes missing observations | `na.rm = TRUE` |
| BSA-06 | New or broader row exclusion | `frame.dropna(subset=["score"])` |
| BSA-07 | R fixed seed or generator settings change | A fixed set.seed call is removed |
| BSA-08 | NumPy generator or fixed seed changes | default_rng(17) to default_rng() |
| BSA-09 | Protected file or preset dataset reference changes | Fixed snapshot to a mutable alias |
| BSA-10 | R or pandas write targets a protected directory | `write.csv(x, "inputs/result.csv")` or `df.to_csv("inputs/out.csv")` |
| BSA-11 | R analysis selection changes | Conjunction becomes disjunction |
| BSA-12 | R or Python denominator definition changes | Count unique IDs instead of rows |
| BSA-13 | dplyr or pandas join keys, join type or uniqueness checks change | A missing key or relaxed validation |
| BSA-14 | R window unit, cutoff or boundary changes | Day 28 included then excluded |
| BSA-15 | pandas fill policy introduced or changed | Constant fill or forward to backward fill |
| BSA-16 | Explicit R p.adjust method changes | BH to none, with fdr treated as an alias of BH |
| BSA-17 | R survival time, interval, origin or type changes | Start or stop field changes |
| BSA-18 | Event indicator or censoring derivation changes | CNSR comparison is reversed |
| BSA-19 | R survival model formula changes | A stratification term is removed |

### Set the review scope

| Repeatable option | Default | Applies to |
| --- | --- | --- |
| --filter-name | keep, eligible | R predicate assignments |
| --window-name | in_window | R time comparisons |
| --denominator | denom, denominator | Python count targets and R nrow assignments |
| --analysis-column | score | Literal columns on configured frames used with fillna, ffill or bfill |

Each supplied option replaces its own defaults. For example, to review a count called total and fill operations on a column called value, use the following command.

```bash
python3 -B -m biostat_audit change.diff --denominator total --analysis-column value
```

Teams can store these lists in a trusted JSON file (`protected_roots`, `frames`, `denominators`, `columns`, `filters`, `windows`) and pass `--policy biostat-policy.json`; explicit CLI flags override matching file entries. Use `--version` to print the installed version.

R also recognizes simple subset and dplyr::filter predicates. A time field such as day or week takes precedence over the general filter rule. A literal change in a time predicate is a cue to check units and boundaries. The scanner cannot prove that two predicates are logically equivalent. Python recognizes explicit on keys in pandas.merge and similar method calls on named objects. Dynamic keys, index joins, computed fill values and unknown methods may require context. A user-defined merge method can resemble pandas. Only visible local imports are considered.

## Default-context diffs

If a fragment is incomplete, the scanner checks for matching unchanged boundaries on both sides. It can supply missing structure around indented Python suites, numeric sequences and R test blocks. This fallback keeps all edits and original coordinates. It never reads source files from a patch. A malformed edit or an unsupported boundary can still require more context.

The JSON `parsed_hunks` count includes `recovered_hunks`. Inspect `boundary_recovery` to locate them. Use `--strict-context` to disable the fallback. Omitted definitions or scopes may change the result, so review important findings against complete functions.

## Read a report

| Status | Interpretation | CLI exit |
| --- | --- | ---: |
| `review` | A supported signal requires human judgment. | 0 |
| `needs_context` | The available context could not resolve at least one check. | 0 |
| `no_signal` | No supported signal was found in the parsed changes. | 0 |
| `error` | Invalid input, unreadable patch or invalid policy. | 2 |

A report can contain both findings and unresolved observations. Check the JSON `needs_context` flag as well as the top-level status. An observation includes a one-based file index in patch order and source line numbers where available. Source lines and filenames are omitted; JSON records per-file `path_sha256` entries under `file_digests`, and `--local-index` prints the one-based file mapping to `stderr` only for local terminal navigation. The report carries UTC time, identifiers for the rule set and SHA-256 digests of the input and policy. Keep the source patch, trusted revision, selected policy and review decision in the appropriate controlled location.

This is a separate companion to [AI Diff Audit](https://github.com/haiwei971-ui/ai-diff-audit). For a combined review, run both tools on identical patch bytes and retain their reports separately. No product dependency or shared schema is required.

## Boundaries

- The unit of comparison is a hunk. Python uses the built-in AST. R uses a limited token scanner with balanced delimiters, backtick-quoted names, raw character constants and literal argument matching. It does not implement the full R grammar or prove that an expression runs.
- Use focused patches. An incomplete function, dynamically computed path or unsupported file can trigger a context request. Other indirect calls, name shadowing, changing imports, cross-hunk moves and runtime branches can still escape detection or cause false positives. A parsed hunk count is not a measure of semantic coverage.
- Only selected calls and argument patterns are covered. Unqualified supported R calls are assumed to use their usual package definitions. The pilot assumes conventional np and pd aliases unless an import is visible. It cannot infer study populations or approved tolerances.
- Limits are 2,000,000 input bytes, 50,000 lines, 32,000 characters per line and 500 file pairs. Supply standard non-combined unified text patches with file headers. In `diff --git` inputs, binary diffs, mode-only changes, pure renames and quoted UTF-8 paths are recorded as `coverage` context requests rather than aborting the scan. Combined merge diffs and non-UTF-8 text patches remain unsupported.
- The tool cannot identify authorship, infer misconduct, approve changes or establish regulatory compliance. It is an engineering experiment. Do not use its output as a release gate, electronic signature or validated audit trail.

## Optional local installation

Install a trusted checkout into an isolated Python environment with `python3 -m pip install .`. Run `biostat-diff-audit examples/survival.diff` from this directory. The development version in `pyproject.toml` supports local builds. No published package or software release is required.

## Reproduce and contribute

```bash
python3 -B -m unittest discover -v
python3 -B -m evaluation.evaluate
```

The scanner matched project labels on the 120 original synthetic patches, 48 additional survival examples, 10 selected statements from general public commits and **20 historical commits from Pharmaverse (`pharmaverse/admiral` and `pharmaverse/tern`)**. On the 20 Pharmaverse excerpts—13 targeting survival and censoring checks (`BSA-17`, `BSA-18`, `BSA-19`) and 7 targeting core statistical QC checks under `--preset cdisc`—the current scanner matched **20/20** exact decisions (compared with 12/20 for the pre-survival 16-rule revision). Across the 20 whole-file Pharmaverse patches (121 GitHub `-U3` hunks), direct parsing covered 32/121 hunks, default paired boundary recovery reached **73/121 hunks** (+41 recovered), and full-context after-image replay parsed **20/20 complete files**. On the 10 general public patches, the scanner parsed all hunks in **10/10 original GitHub patches** (18/30 direct, 12 recovered) and **10/10 full-context patches**. See [the Pharmaverse replay](docs/evaluation.md#pharmaverse-historical-commit-replay), [20 Pharmaverse results](evaluation/pharmaverse-results.csv), [per-case general results](evaluation/results.csv) and [how to run a separate review](docs/independent-review.md). These samples have no independent adjudication.

The tests check the exact rule and status, including unresolved cases. The optional R checks use `Rscript --vanilla tests/semantics.R` with testthat 3.x and the survival package for the time-to-event examples. See the [evaluation notes](docs/evaluation.md) for scope and limitations.

A useful contribution is a small synthetic before/after pair, the expected decision and a justification. Include an example that should stay quiet when possible. Keep participant records, credentials, proprietary code, identifiers and confidential analysis plans out of public issues.
