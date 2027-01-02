# Harvey Biostat Diff Audit

**Experimental · R and Python · Advisory only**

Review statistical code changes that can alter who gets counted, which tests run or how much error a check accepts. Intended for statistical programmers and reviewers working with human or AI-assisted edits in biopharma R&D.

[中文上手与盲评交接](docs/review.zh-CN.md) · [GitHub Action](docs/github-action.md) · [Verify and recover evidence](docs/verification.md) · [1,000 Git pairs and 500 additional patches](docs/verification-replay.md) · [Changelog](CHANGELOG.md) · [CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/workflows/checks.yml) · [Harvey](https://harveyi.com/)

## Harvey BioStat Review v0.6.0 · 企业试点验收

**Enterprise pilot, synthetic verification only.** The admin and auditor dashboard shows outstanding checks. Use the offline dossier to bind evidence to a frozen audit snapshot. Production approval remains external. No live customer deployment or ERP writeback.

本分支提供试点验收页、企业身份撤权和验签公钥轮换测试、并发三单检查、可核对的隔离恢复演练，以及七项证据核验。只使用经授权的脱敏数据，在独立工作区试点。

```sh
python3 -I harvey_v06/package.py
cd Harvey-BioStat-Review-v0.6.0
python3 -I Harvey-Review.pyz
```

[试点步骤](harvey_v06/PILOT.md) · [工作台使用](harvey_v06/README.md) · [运维手册](harvey_v06/OPERATIONS.md) · [验证记录](harvey_v06/VALIDATION.md) · [原始测试摘要](harvey_v06/TEST-RESULTS.txt)

## Harvey BioStat Review v0.5.1 · 历史版本

**Procurement review pilot.** Download the complete branch and run the commands below from the repository root with Python 3.10+. The first command assembles a standalone folder and ZIP offline. On later runs, start the application from the generated folder. Version 0.5.1 uses a new default data folder. It blocks repeated document keys across years and tracks review holds separately from sign-off. Run `--preflight` against a stopped copy with its independent checkpoints before a pilot. Use synthetic or authorized, de-identified data. Enterprise authentication requires an external identity gateway. Live ERP and customer acceptance testing remain open.

[Source](harvey_v05/src/harvey_console) · [Tests](harvey_v05/src/tests) · [Build script](harvey_v05/package.py)

本分支在 v0.5.0 采购复核工作台上加入跨年度防重、ERP 模板表头核验、签认后未结金额、归档故障写入限制和只读检查。范围为单一法人、单一采购组织及一套源系统。试点前请先阅读[升级与核查步骤](harvey_v05/OPERATIONS.md)。

**首次使用**　下载或检出本分支的完整仓库，在仓库根目录执行以下命令。需要 Python 3.10 或更高版本。本机模式只使用标准库。

```sh
python3 -I harvey_v05/package.py
cd Harvey-BioStat-Review-v0.5.1
python3 -I Harvey-Review.pyz
```

第一条命令会生成程序目录和同名 ZIP。也可在生成的目录内打开 Start-Here.html 阅读图文指南，或双击 Start-Mac.command、Start-Windows.cmd 启动。Windows 命令行可将 `python3` 换成 `py -3`。首次启动后在浏览器创建管理员，请勿分享终端中的初始化链接。

- [使用说明与样例核对](harvey_v05/README.md) · [企业部署、ERP 交付与备份恢复](harvey_v05/OPERATIONS.md)
- [验收清单](harvey_v05/VALIDATION.md) · [53 项测试与容量记录](harvey_v05/TEST-RESULTS.txt)
- 本机默认端口为 `8766`，数据存放在 `~/.harvey-biostat-v051`，不会自动迁移旧库。跨年重算务必核对原单据年度，财务总额签认后仍须查看未结明细。
- 当前支持文件和受控只读目录。企业身份需另配网关。合成测试尚不能代表真实采购数据验收，程序不自动付款或回写 ERP。

## Harvey BioStat Review v0.4.0-beta.1 · local procurement console

[中文上手指南](harvey_v04/README.md) · [Validation and limits](harvey_v04/VALIDATION.md) · [Source](harvey_v04/src/harvey_console) · [Tests](harvey_v04/src/tests)

Run the following from the **repository root on this branch** with Python 3.10+.
The first command assembles the standalone trial folder and ZIP from tracked sources, including shared v0.3 purchasing modules. It uses no network access and refuses to overwrite an existing output. On later runs, use only the second command.

```sh
python3 -I harvey_v04/package.py dist/Harvey-v04
python3 -I dist/Harvey-v04/Harvey-Review.pyz
```

在本分支根目录执行上面两条命令。试用包保存在 `dist/Harvey-v04.zip`，可运行目录为 `dist/Harvey-v04/`。首次使用请在本机浏览器创建管理员，勿分享初始化链接。也可打开生成目录中的 `Start-Here.html` 预览合成示例。账号和批次保存在用户主目录下的 `.harvey-biostat-v04`，请让试用数据库、备份和企业导出文件远离仓库。

The dashboard includes configurable export mappings, supplier alerts, local roles, two independent reviewer accounts, and a linked audit log. The synthetic pilot has seven review tasks, five alerts and a 70% on-time rate. The console runs on loopback only. Use de-identified files. ERP connectivity, enterprise identity, independent log retention and customer-led acceptance remain outside this pilot. Keep the v0.3 workflow below for code checks and historical evidence replay.

Reference trial ZIP SHA-256 (Linux, Python 3.12.16)

```text
837abe78b40043c7d17d0f2b3fd61d59b706e28aa0e324f4f3dddfe53451bd76
```

Different compression libraries can change ZIP bytes. To reproduce the checks, enter the generated `dist/Harvey-v04/src` directory and run the following. Node.js is optional for the interface template checks.

```sh
python3 -B -m unittest discover -v
python3 -B -m tests.packaged
python3 -B -m tests.scale
```

## Harvey BioStat Review v0.3 · offline pilot

[Three-way purchasing review](harvey_review/README.md) · [中文实操指南](harvey_review/START-HERE.md)

[Supplier performance, cost analysis and dual review](harvey_review/OPERATIONS.md) · [Public history and validation limits](harvey_review/VALIDATION.md)

Import Excel or CSV, including mapped SAP and Oracle exports. Compare on-time fulfillment, monthly weighted prices and spend against reference prices. Review the bilingual management report and compare two independent dispositions. The optional standalone build combines that queue with statistical and code checks. The native scanner, Actions and independent evaluation protocol are unchanged.

From this branch, run `python3 -B -m harvey_review --pilot --out ../qc-sample` and open `../qc-sample/management.html`. Expect exit 1 with seven tasks. Use `--pick` alone for the desktop importer.

## Quickstart

```bash
git clone https://github.com/haiwei971-ui/biostat-diff-audit.git
cd biostat-diff-audit
python3 -B -m biostat_audit examples/survival.diff --report-dir ../qc-run-01
```

Python 3.10+, standard library only, MIT licensed. Expect **3 review
findings**; open `../qc-run-01/report.html` offline. In CI, use the
[GitHub Action](docs/github-action.md) (policy is read from the base
revision) or the pre-commit hook in `.pre-commit-hooks.yaml`.

**Upgrading from an earlier checkout?** Re-review any v1 baselines and
short waiver fingerprints before using [the current suppression format](docs/verification.md#reviewed-findings-and-waivers).
A temporary waiver expires. A baseline counts reviewed occurrences. Both
leave missing context, unparsed hunks and caller checks open.

**Scope:** R and Python only. SAS is an explicit non-goal for now — see
[Boundaries](#boundaries). Human-labeled precision/recall is pending; the
[benchmark format and scoring script](evaluation/labeled/README.md) have
landed, real labels have not.

[Independent Pharmaverse round 8](docs/pharmaverse-round8.zh-CN.md) · On 50 new patches,
short and whole-file observation lists matched on 41, including 36 empty pairs.
Among the 14 with any observations, 5 matched. Reconstructed Git pairs matched
on observations and caller checks in 47 of 50 after replay. Human labels are
pending. [Protocol](evaluation/pharma8/README.md) · [First results](evaluation/pharma8/results.json) · [23 synthetic R contrasts](evaluation/pharma8/runtime-results.json)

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

In 1,000 reconstructed Git pairs, ordered observations agreed on all 1,000. Including caller checks gave **970/1,000** before restoration and **1,000/1,000** after [strict caller replay](docs/verification.md#restore-a-clipped-r-caller). The verifier restored 30 clipped R boundaries from committed source. **109 pairs still require human attention**, including three with four unparsed hunks. Separately, the original short patches matched whole-file observations in 1,000/1,000 and 500/500 development cases. Short patches retained caller checks in 191 and 43 cases respectively. These are consistency checks. Independent human accuracy measurements are pending. Open `primary/callers.json` when present for the source ranges and replay evidence. If a scan skipped hunks, `REVIEW.md` links a checksummed `gaps.json` with file numbers, ranges and endpoint hints. Unparsed hunks stay open for review.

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
| BSA-03 | Equality assertion removed or replaced, or tolerance loosened or removed | `1e-6` to `1e-3` |
| BSA-04 | Looser NumPy assert_allclose limits | Larger `atol` with unchanged `rtol` |
| BSA-05 | Summary excludes missing observations | `sum(x, na.rm = TRUE)`, `na.omit(x)`, `complete.cases(x)` |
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
- SAS programs are out of scope: `.sas` changes are reported as unsupported
  coverage, not scanned. SAS dataset *references* from R/Python (`.sas7bdat`,
  XPT readers under `--preset cdisc`) are covered by BSA-09. A SAS rule set
  is a possible future direction, not a current claim.
- Deletion semantics: deleting an equality assertion (BSA-03), a selection
  or time-window predicate (BSA-11/BSA-14), a join (BSA-13), a fixed seed
  (BSA-07) or a survival expression (BSA-17/18/19) is flagged for review.
  BSA-03/04 asks the reviewer to verify the effective default after an
  explicit tolerance is removed. A replacement assertion may still provide
  equivalent coverage. Other deletions have limited support.
- The tool cannot identify authorship, infer misconduct, approve changes or establish regulatory compliance. It is an engineering experiment. Do not use its output as a release gate, electronic signature or validated audit trail.

## Optional local installation

Install a trusted checkout into an isolated Python environment with `python3 -m pip install .`. Run `biostat-diff-audit examples/survival.diff` from this directory. The development version in `pyproject.toml` supports local builds. Version 0.2.0. PyPI publication is pending; install from a trusted checkout for now.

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


The full replay diary (blind replays, regressions and agreement counts)
lives in [docs/evaluation.md](docs/evaluation.md#replay-diary). Those
numbers measure agreement with the scanner's own whole-file scan, not
accuracy against human judgment.
