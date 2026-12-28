# Harvey Biostat Diff Audit

**Experimental · R and Python · Advisory only**

Review statistical code changes that can alter who gets counted, which tests run or how much error a check accepts. Intended for statistical programmers and reviewers working with human or AI-assisted edits in biopharma R&D.

[中文上手与盲评交接](docs/review.zh-CN.md) · [GitHub Action](docs/github-action.md) · [Verify and recover evidence](docs/verification.md) · [1,000-patch comparison](docs/paired14.md) · [Changelog](CHANGELOG.md) · [CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/workflows/checks.yml) · [Harvey](https://harveyi.com/)

## Try a local review

Use Python 3.10+ in a trusted checkout. This example needs no R installation, study data or third-party packages. Use a **new** directory under an existing private parent for every run.

```bash
python3 -B -m biostat_audit examples/survival.diff --report-dir ../qc-run-01
```

Expect **3 review findings, 0 context requests, 0 unverified callers and 1/1 parsed hunks**. Open `../qc-run-01/report.html` offline. Inspect the event definition, the removed stratification term and the time field. The page works without scripts. Its checkboxes are temporary. Copy `qc.md` to your controlled record for evidence and disposition. Keep scanner output away from independent blind reviewers.

[Survival checks and limits](docs/survival.md) · [Sample checklist](examples/survival-qc.md) · [48 paired results](evaluation/survival-results.csv)

### Catch a pending check with no findings

```bash
python3 -B -m biostat_audit examples/caller.diff --format summary --fail-on attention
```

Expect **exit 1** with no observations and **one unverified caller**. The patch shows an edit to parallel random number settings but omits the enclosing call. Inspect the full revisions and compare the results across worker counts. In the [latest replay](docs/paired14.md), 177 of 1,000 patches had only manual tasks.

### Keep the evidence together

| File | Use |
| --- | --- |
| `report.html` | Navigate findings, context gaps and caller checks by file number and line. |
| `qc.md` | Copy the detailed checklist into the review record. |
| `report.json` | Match the input and policy digests and inspect recovery details. |
| `report.sarif` | Import findings into a compatible tool. Paths are redacted by default. |
| `SHA256SUMS` | Verify the four original files before annotating any copy. |

Use `(cd ../qc-run-01 && shasum -a 256 -c SHA256SUMS)` on macOS or `(cd ../qc-run-01 && sha256sum -c SHA256SUMS)` on Linux. A missing manifest means the set is incomplete. Checksums detect changes relative to a trusted manifest. They do not prove authorship. Use `--patch-sha256 HEX` with a digest obtained independently to check the exact input, including line endings.

`--report-dir` refuses to overwrite an existing directory. The scanner requests owner-only access on POSIX. Use a private parent directory you control. Without an explicit `--format`, the CLI prints Markdown for a normal scan and a short summary for a saved report. Use `--format html` for just the standalone page or `--format summary` for a short terminal result.

## Verify a Git change end to end

```bash
python3 -B -m biostat_audit.verify --repo "$ANALYSIS_REPO" \
  --base HEAD~1 --head HEAD --preset cdisc --out ../qc-run-pair
```

Use a trusted local checkout and a new private directory. Open `REVIEW.md` for the combined work list. The verifier compares function and strict whole-file scans at the same commits, checks the evidence on disk and preserves pending work from both passes. Save the stdout `receipt_sha256` separately for replay. Exit 0 means no pending flags, 1 means human work and 2 means verification stopped.

In 1,000 reconstructed Git pairs, ordered observations agreed on all 1,000. Including caller checks gave **970/1,000** before restoration and **1,000/1,000** after [strict caller replay](docs/verification.md#restore-a-clipped-r-caller). The verifier restored 30 clipped R boundaries from committed source and preserved all original human tasks. Open `primary/callers.json` when present for the source ranges and replay evidence. If a scan skipped hunks, `REVIEW.md` links a checksummed `gaps.json` with file numbers, ranges and endpoint hints. Unparsed hunks stay open for review.

[Recompute or rebuild a damaged report](docs/verification.md) · [GitHub verification Action](docs/github-action.md) · [Replay results](docs/verification-replay.md)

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

If the function diff still cuts through a call, run the same comparison with `--whole-file`. This requests complete changed files from Git and turns off boundary recovery. It requires both commits locally and keeps the normal input limits.

```bash
python3 -B -m biostat_audit --repo /path/to/analysis --base HEAD~1 --whole-file --preset cdisc
```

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

For incomplete hunks the default `paired-14` mode compares syntax on both sides of the patch. It handles cropped R argument lists, function signatures and bodies, selected package qualifiers, piped calls, named literal fields, rows of string literals, method lists, adjacent tests, first-line test guards, renamed and nested tests, terminal conditional blocks and some function splits. It also handles indented Python suites and numeric sequences. It keeps the edited lines and their original coordinates. It never opens paths from the diff.

Inspect `unverified_callers` in JSON or SARIF run properties even when `status` is `no_signal`. Each pending entry in `boundary_recovery` has `caller_verified: false`. Some now carry `unverified_scope: true` and a specific task in place of a generic scope observation. The Markdown checklist lists these tasks by hunk. An omitted caller may change the interpretation of a recovered edit.

A `coverage` note can indicate a fragment the scanner could not parse. A `scope` note means the scanner parsed the visible edits but needs the enclosing call or function to interpret them. Both set `needs_context`. Check that flag even when `status` is `review`. With a trusted checkout, repeat the comparison with `--whole-file`.

The scanner can compare a unique model assignment across a function split. It can also trace a confidence level from two matching defaults through a forwarding argument, a Cox summary and a matching percentage label. JSON records the evidence under `boundary_recovery`. The Markdown checklist asks you to verify the pairing and any runtime overrides.

For a small set of cropped R edits, [supporting hunks](docs/paired8.md) can explain a literal mapping, forwarded option, aligned vector insertion or test control. JSON and SARIF record `caller_verified: false` with `supporting_hunks`. Check the missing caller in the full revisions even if the status is `no_signal`. Markdown retains the corresponding QC task.

For other [recognized argument edits](docs/holdout5-regression.md#manual-review-outside-the-observation-list), `boundary_recovery` includes a specific `qc_check` with `caller_verified: false`. Inspect these entries even when `needs_context` is false. Repeated test titles can also leave several possible previous guard locations. Look for `candidate_old_lines` and compare the full tests.

For a single modified R file, `--after-image` with `--after-sha256` can supply missing lines above a cropped list, time-to-event source, testthat equality assertion, model registration, data frame constructor or split function definition. A changed attribute comparison still appears in the QC checklist when a verified assertion resolves the scope question. See [verified context](docs/evaluation.md#verified-context-for-a-single-patch). The default scanner reads only the patch. An unchanged dynamic join is recorded separately from a new occurrence. Review the unresolved key question even if the earlier call is visible.

If a cropped test shows a larger literal tolerance and matching operands, BSA-03 points to the edited argument. A separate scope question asks you to confirm the assertion. A verified `expect_equal` opener can establish the call location. An unmatched parenthesis on one edited side can produce a coverage note at the affected line. The hunk remains unparsed.

The JSON `parsed_hunks` count includes `recovered_hunks`. Inspect `boundary_recovery` to locate them. Use `--strict-context` to disable the fallback. Omitted definitions or scopes may change the result, so review important findings against complete functions.

## Read a report

| Status | Interpretation | Default CLI exit |
| --- | --- | ---: |
| `review` | A supported signal requires human judgment. | 0 |
| `needs_context` | The available context could not resolve at least one check. | 0 |
| `no_signal` | No supported signal was found in the parsed changes. | 0 |
| `error` | Invalid input, unreadable patch or invalid policy. | 2 |

Use `--fail-on review` for exit 1 on any review finding. Use `--fail-on attention` to also include context requests, incomplete coverage and pending callers. Both options produce the report first. Errors take precedence and exit 2. An invalid scan in JSON or SARIF mode returns an error object with a short code and message. Check the exit code before importing the result. The GitHub Action stays advisory and exposes `attention-required`.

Check `attention_required` in JSON or SARIF run properties before sign-off. It includes incomplete parsing and unverified callers even if `status` is `no_signal`. Use the attached line locations, peer hunks and manual tasks to review the original revisions.

A report can contain both findings and unresolved observations. Check the JSON `needs_context` flag as well as the top-level status. An observation includes a one-based file index in patch order and source line numbers where available. Reports omit source lines and redact filenames by default. JSON records per-file `path_sha256` entries under `file_digests`. Use `--local-index` only in a private terminal. It prints names to `stderr`, which CI may capture. Only `--sarif-paths` opts into path disclosure in SARIF. The report carries UTC time, identifiers for the rule set and SHA-256 digests of the input and policy. Keep the source patch, trusted revision, selected policy and review decision in the appropriate controlled location.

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

[1,000-patch blind replay](docs/holdout7.md) · [500-patch regression and QC tasks](docs/holdout6-recovery.md) · [500-patch blind replay](docs/holdout6.md) · [200-patch regression](docs/holdout5-regression.md) · [100-patch regression](docs/paired8.md) · [Evaluation notes](docs/evaluation.md)

```bash
python3 -B -m unittest discover -v
python3 -B -m evaluation.evaluate
```

The [Pharmaverse replay](docs/evaluation.md#pharmaverse-historical-commit-replay) uses 20 pinned file changes from `admiral` and `tern`. Context changes the amount of code available for review.

| Input | Parsed hunks | Files with every hunk parsed |
| --- | ---: | ---: |
| GitHub three-line patches, strict | 32/121 | 2/20 |
| [Earlier default](https://github.com/haiwei971-ui/biostat-diff-audit/tree/b02234c6e0371b27131e82c2f3b1becc8e2296ce) | 73/121 | 5/20 |
| [Previous default, paired-2](https://github.com/haiwei971-ui/biostat-diff-audit/tree/5cdb6405a4ee0b3db39cfa60d822904f80c2e81e) | 102/121 | 14/20 |
| Current default, paired-14 | **121/121** | **20/20** |
| Complete files from reconstructed Git pairs, strict | **20/20** | **20/20** |

On these 20 development files, short patches and whole files agreed on every top-level status, context flag and `review` location. Ordered observations including context prompts matched on **19/20** patches alone and **20/20** with verified source assistance. Eleven files requested additional context in both modes.

On [1,000 fresh R patches from 100 other projects](docs/holdout7.md), the frozen scanner parsed **1,526/1,765** short hunks. Ordered observations matched strict whole-file input on **800/1,000** patches. Both lists were empty in 757 cases. When either list had entries, **43/243** matched. Review rules and lines agreed in **24/32** cases with reviews on either side. The strict scan itself parsed 996/1,000 files completely. Human accuracy metrics are pending.

The [paired-14 replay](docs/paired14.md) matched **1,000/1,000 ordered observation lists** against the same version on whole files. Both lists were empty for 935 patches. Against the frozen paired-13 reference, 999/1,000 matched. Four hunks remain incomplete. **242 patches still require attention**. Including manual caller checks, agreement is **809/1,000**. The new scanner retains all 48 review items and moves three generic scope requests into specific manual tasks. Independent human accuracy remains unknown.

In the [paired-13 replay](docs/paired13.md), the short and whole-file scans agreed on all **48 review items**. All 47 previous whole-file items remain. The added item concerns an unconditional test skip. Ordered observations matched on **996/1,000** patches, including **932 empty pairs**. Against the unchanged previous reference, 985/1,000 matched. Including pending caller tasks gives **808/1,000** within the new version. Four hunks remain incomplete. These are development results on previously seen patches.

After development on those same 1,000 patches, [paired-12](docs/holdout7-regression.md) parsed **1,761/1,765** short hunks and matched **47/47** whole-file review items. It raised one additional review. Ordered observations agreed on **976/1,000** changes, including 921 empty pairs. Including unresolved caller checks gives **800/1,000**. Check `unverified_callers` even if the report has no observations. There were 262 outstanding checks across 183 patches.

The [first blind replay of 500 new patches](docs/holdout6.md) from 50 other R projects parsed **834/1,046** short hunks. Complete observation lists agreed on **342/500** patches, including 311 empty pairs. Among patches with observations on either side, **31/189** matched. Short input retained 31 of 45 whole-file review items. Independent human labeling is pending, so miss and false-positive rates remain unknown.

After development on these same patches, [the first regression](docs/holdout6-regression.md) parsed **1,003/1,046** hunks and matched **45/45** review items across 27 patches. Full lists agreed on **437/500** patches, including 393 empty pairs. On the original 189 active patches, **126/189** now agree. One possible warning-handler transfer still needs a manual caller check. At that stage 63 differences concerned context requests.

The [second 500-patch regression](docs/holdout6-recovery.md) parsed **1,046/1,046** hunks. The ordered observation lists agree on **500/500** patches, including **455 empty pairs**. Comparing outstanding caller checks as well gives **458/500**. Short input still requires 60 checks on 42 patches, including 43 generic scope questions that became specific manual tasks. These results measure agreement with the same scanner on whole files. Independent human review is pending.

On the [first run across 200 patches from 20 unseen projects](docs/holdout5.md), the default scanner parsed **322/436 hunks** and matched **137/200** complete observation lists. Of 197 matching review lists, 188 were empty. Nine of the 12 patches with reviews matched exactly on review locations. Two short patches missed test guards and one classified four ambiguous calls as reviews.

After development on those same 200 patches, [the regression](docs/holdout5-regression.md) parsed **436/436 hunks** and matched **20/20 review items**. All **200/200 ordered observation lists** agree with the frozen strict scan. Seventeen lists contain observations. Eight patches still have 12 manual checks for omitted callers. The comparison excludes QC metadata and has no independent human labels.

The [previous 100 patches](docs/paired8.md) were used for development. On these inputs the scanner parsed **188/188 hunks**, retained **26/26 reviews** and matched **100/100** complete lists against the current strict scan. Agreement with the [previous strict results](docs/holdout4-regression.md) is **99/100**. Case 3 corrected an old-line association for a duplicated join. Both archived scores remain available.

After development on the [third set](docs/holdout3.md), coverage rose from 88/116 to **116/116** hunks. All 50 patches parsed completely. Ordered observations agreed on 47/50 short patches and 50/50 with verified source. The [regression record](evaluation/holdout3-regression.json) preserves the distinction from the original 31/50 first score.

On the [second set](docs/holdout2.md), now used for regression, short coverage rose from 174/206 to **206/206** hunks. Cases 47 and 50 now flag changes to test skips at line 1. Full observation lists agreed on 48/50 short patches and 50/50 with verified source. The [first external set](docs/external-replay.md) retains its earlier regression results of 104/107 hunks and 41/50 ordered matches, or 42/50 with verified source. These counts measure agreement across inputs. There are no independent expert labels.

The scanner matched project labels on [168 synthetic examples](evaluation/metrics.json), [10 general public excerpts](evaluation/results.csv) and [20 Pharmaverse excerpts](evaluation/pharmaverse-results.csv). All 30 hunks in the ten general public patches parsed. The examples have no independent adjudication. See [how to run a separate review](docs/independent-review.md).

The tests check the exact rule and status, including unresolved cases. The optional R checks use `Rscript --vanilla tests/semantics.R` with testthat 3.x and the survival package for the time-to-event examples. See the [evaluation notes](docs/evaluation.md) for scope and limitations.

A useful contribution is a small synthetic before/after pair, the expected decision and a justification. Include an example that should stay quiet when possible. Keep participant records, credentials, proprietary code, identifiers and confidential analysis plans out of public issues.
