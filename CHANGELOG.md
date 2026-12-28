# Changelog

All notable changes to `biostat-diff-audit` are documented here.
The tool is advisory only and does not establish GxP compliance or automated approval.

## Unreleased · experimental-4

- Aggregate unsupported/binary coverage observations for non-code files into one summary row (count, extension distribution, file indices) instead of one needs_context per file; dataset and protected-path files stay per-file. `--coverage-detail` restores per-file reporting. Found by replaying 100 admiral commits (1,250 of 1,487 observations were per-file coverage noise).
- Bind reviewed findings to their file and change, count duplicates, reject v1 baselines and prevent temporary waivers from becoming permanent exceptions. Preserve coverage and caller ownership when filtering observations.
- Pair R assertion changes within their edit and test. Surface removed checks and joins even when another call changes elsewhere. Resolve summary arguments using named and positional binding.
- Include the HTML digest in new receipts. A missing current HTML handoff requires verified recovery. Keep older receipts with their original trusted verifier.
- Read Action policy from a regular file in the resolved base tree with a 65,536-byte limit. Verify both Actions with different base, head and workspace contents.
- Score sparse labels explicitly and prioritize review findings regardless of order. Add independent aggregate files for the current [1,000 and 500 development cases](docs/verification-replay.md).

## v0.2.0 · 2026-12-28

### Adoption, trust boundary and rule coverage

- Add an MIT `LICENSE` and package license metadata; bump the version to
  0.2.0 (`pyproject.toml` and `biostat_audit.__version__`).
- GitHub Actions now read the `policy` file from the **base revision**
  (`git show <base>:<path>`), never from the pull-request head, so an author
  cannot weaken their own review in the same change. Patch mode warns that
  the workspace policy must come from a trusted checkout.
- Waivers and baselines: policy JSON accepts `waivers` (rule + path and/or
  fingerprint + reason + expiry; expired waivers stop applying and are
  reported). `--write-baseline` records observation fingerprints and
  `--baseline` reports only new observations. Suppressed items stay visible
  in the report under `suppressed`.
- Name inference: reader/DataFrame assignments and ADaM dataset names join
  the configured frame hints; denominator-like targets (`n_total`, `n_*`),
  selection-predicate names (`analysis_set`, `*_fl`) and population-flag
  columns (`SAFFL`, `FASFL`, ...) are recognized without a policy file.
  Policy names are hints, not gates.
- BSA-05 widens from `mean(na.rm=)` to `sum`/`sd`/`var`/`median`/`quantile`/
  `min`/`max` with `na.rm`, plus `na.omit` and `complete.cases`. Deleting an
  equality assertion, selection/time-window predicate or join is flagged;
  removing an explicit tolerance so the default applies is review.
- Evidence bundles: `REVIEW.html` joined the bundle in this release.
  The original compatibility check could misclassify missing HTML.
  See the unreleased fix and [receipt guidance](docs/verification.md#keep-older-receipts-reproducible).
- Packaging: `.pre-commit-hooks.yaml`, Action `branding`, `CONTRIBUTING.md`,
  `SECURITY.md`, issue templates, Python 3.11/3.12/3.13 CI matrix, test
  files renamed by topic, README quickstart with the replay diary moved to
  `docs/evaluation.md`, SAS stated as an explicit non-goal, and a
  human-labeled benchmark format plus per-rule precision/recall scorer under
  `evaluation/labeled/` (real labels pending).


### Survival rule coverage, Action parity and offline verification overview

- Extend `BSA-19` to `survdiff` (unqualified or `survival::survdiff`), covering model formula changes, split-function assignment pairing, and explicit `rho` (log-rank vs Peto-Peto weighting), `subset` and `na.action` options.
- Detect implicit default `censor` polarity reversals (`0` vs `1`) under `BSA-18` when switching between `admiral` `event_source` and `censor_source` without explicit `censor` arguments, while keeping explicit-default equivalence and single-sided additions quiet.
- Support workspace-relative `policy` JSON files across both the advisory Action (`action.yml`) and the two-pass verification Action (`verify/action.yml`), rejecting symlinks and path traversal. Add `sarif-paths`, `report-sarif` and `review-html` to `verify/action.yml` without altering the path-redacted `review-dir` evidence bundle.
- Add machine-readable `reason` diagnostics for `open` records in `primary/callers.json`, and generate a script-free, CSP-locked top-level `REVIEW.html` overview alongside `REVIEW.md` verified by `--check` and `--repair-to`.

### Caller context from pinned Git sources

- Restore clipped R calls, functions, test transitions, pipes and embedded literals by adding unchanged context from both committed blobs. Replay the exact changed rows in strict mode.
- Keep raw observations and caller flags. Save verified ranges and digests in `primary/callers.json`. Report agreement after replay separately and keep semantic review open.
- Add [caller replay results](evaluation/verify-caller-replay.json) and compare them with the original baseline. Exercise successful restoration, unsupported tasks, changed evidence and guarded recovery in CI.

### Context integrity and gap review

- Check every shared context line in both revisions and stop on mismatched ranges. Run deterministic [context controls](evaluation/context_controls.py) in CI.
- Add a checksummed gap index and endpoint hints. Preserve the scanner's original observations and coverage counts.
- Compare ordered caller checks separately. Record both comparisons in v2 verification receipts and the verification Action. Retain the original verifier for replaying v1 evidence.
- Check the full development replay against its [recorded aggregate](evaluation/verify-evidence.json) with `--check`.

### Evidence replay and guarded recovery

- Add `biostat-verify` and a separate GitHub verification Action. Pin commit pairs, compare changed lines across contexts and retain unresolved work from either pass. Keep reviewer decisions open.
- Retry overlapping Git function hunks once with ordinary three-line context. Preserve input rejection for externally supplied malformed diffs.
- Check report bytes on disk and support replay and recovery into a new directory with an independently retained receipt digest. Add [development replay results](docs/verification-replay.md) and installed-wheel tests.

### Offline review and coordinator checks

- Generate a private HTML, Markdown, JSON and SARIF report set with a checksum manifest from one scan. Add a terminal summary, optional exact patch digest and opt-in CLI exits for review findings or all pending work.
- Reject empty BOM-only input, nonregular input files, unsafe file labels and out-of-range coordinates. Keep local path display separate from SARIF path disclosure.
- Check the original three blind review downloads without opening the coordinator archive. Reject ambiguous duplicate finals, linked files and invalid return structures. Add [Chinese handoff instructions](docs/review.zh-CN.md).
- Extend the isolated wheel and Action checks to cover new outputs, digests and offline HTML. The scoring protocol, assignments, predictions and paired-14 decision rules are unchanged.

### Paired-14 and independent review preparation

- Locate repeated structural edits in broken R inputs while keeping those hunks incomplete. Retain three cropped scope questions as specific, linked manual tasks.
- Expose `attention_required` consistently across JSON, Markdown, SARIF and the Action. The [latest replay](docs/paired14.md) matches 1,000/1,000 observation lists and 809/1,000 when manual tasks are included. The same 242 patches still need attention.
- Check independent returns locally before scoring. The preflight reads no predictions and prints no individual votes.

### Paired-13 and pre-release checks

- Isolate directory tests, account for a removed skip condition and preserve ambiguity when several edited calls compete. Improve locations for piped readers and incomplete R function signatures.
- Keep all 47 previous strict review items and add one skip review. The [versioned comparison](docs/paired13.md) records both frozen-reference and same-version results, including pending caller tasks.
- Add `unverified-callers` and `attention-required` to the advisory Action. Test wheel installation, the console entry point, three report formats and invalid input in isolation.

### First 1,000-patch regression

- Extend paired R recovery to test transitions, method wrappers and selected string boundaries. Keep clipped callers explicit in JSON, SARIF and the Markdown checklist.
- Recover all 15 missing review items and retain one new patch-only review. The [first 1,000-patch regression](docs/holdout7-regression.md) parses 1,761/1,765 hunks, matches 976/1,000 ordered observation lists and matches 800/1,000 when outstanding caller checks are included.

### First 1,000-patch replay

- Record the [first blind replay on 1,000 new patches](docs/holdout7.md) with the scanner frozen. Original patches matched 800/1,000 whole-file observation lists, including 757 empty pairs. Among nonempty pairs on either side, 43/243 matched.
- Add a locked sample, independent Git replay and a two-reader scoring workflow. Independent human judgments are pending.

### Second 500-patch regression

- Recover the remaining 43 R hunks using `paired-11` and preserve ambiguous write destinations across hunks. The [current regression](docs/holdout6-recovery.md) matches 500/500 ordered observation lists and 458/500 lists when pending caller checks are included.
- Expose `unverified_callers` in JSON and SARIF. Retain 43 earlier scope questions as specific QC tasks with the original old and new lines.

### First 500-patch regression

- Restore 14 environment checks in cropped R tests with `paired-10`. Preserve a possible warning-handler transfer as a manual caller check with both line numbers.
- Record the [500-patch regression](docs/holdout6-regression.md) separately from the [first blind result](docs/holdout6.md). The scanner parsed 1,003/1,046 hunks, matched 45/45 review items and agreed on 437/500 complete lists.

### 200-patch regression

- Recover clipped R tests, declarations, nested calls, pipelines and UI script edges with `paired-9`. The [fifth regression](docs/holdout5-regression.md) parses 436/436 hunks and matches all 20 review items.
- Preserve competing guard locations in identically titled tests. Keep manual QC checks for 12 unverified callers in eight files.
- Compare all 200 ordered observation lists to the frozen strict reports. Keep the [first project score](docs/holdout5.md) separately.

### Earlier on 2026-12-27

- Keep surviving dynamic joins separate from inserted copies. Show supporting hunks and the unverified caller in QC output for four kinds of R edits.
- Preserve both historical scores on the [fourth set](docs/paired8.md). The current scan matches 100/100 complete lists and 99/100 against the previous strict record.
- Archive the [first 200-patch replay](docs/holdout5.md) from 20 unseen projects. Of 436 hunks, 322 parsed. The default scanner matched 137 observation lists and 9 of 12 active review lists.

### 2026-12-26

- Recover 42 clipped R hunks with `paired-7`. All 26 review findings on the [fourth regression](docs/holdout4-regression.md) match the whole-file comparison, including test guards and a seed scope change.
- Restore a missing join location with verified source while retaining the dynamic key question. Add QC checks for case branches, forwarded settings, literal vector alignment and snapshot controls.
- Preserve the first score separately. The short scanner matches all ordered observations in 95/100 files. Verified source raises agreement to 100/100 on this development set.

- Recover clipped R methods, test sequences, declarations and conditional blocks with `paired-6`. All 116 third-set hunks now parse in regression. Short patches reproduce all 11 review findings.
- Check selected model registration and data frame options with verified preceding source. Preserve the QC prompts about settings and column types.
- Record the [fourth holdout](docs/holdout4.md) on 100 changes from ten new projects. Short patches reproduce 13 of 26 whole-file review findings. Cases 071 and 073 account for the difference.

- Recover first-line test guards and additional R function, pipe and test boundaries with `paired-5`. All 206 second-set hunks parse in regression, including the two first-line BSA-02 changes.
- Resolve selected function boundaries and assertion options with bounded verified source. Retain QC questions about function responsibilities and attribute checks.
- Preserve [the third project holdout](docs/holdout3.md). Of 50 new patches, 33 parsed completely and 31 agreed with all ordered whole-file observations.

- Add `paired-4` recovery for additional R pipes, function headers, literal fields and test boundaries. Localize exposed parentheses while retaining coverage failures. The diagnostic revision changes the policy digest in both modes.
- Flag visible tolerance increases in cropped tests. Preserve uncertainty about the callee until a bounded, verified prefix identifies the assertion.
- Save [the regression run and second independent project sample](docs/holdout2.md). Of 50 new changes, 34 parsed completely as short patches and 33 matched all whole-file observations.

- Recognize unchanged moved tests and preserve all competing fit locations in split-function QC records. On 20 development changes the complete ordered lists agree on 19 patches alone and 20 with a verified after-image.
- Add opt-in `--after-image` and `--after-sha256` to supply bounded R call context. The default scanner remains patch-only.
- Record [the first project holdout](docs/external-replay.md). Of 50 changes in five additional projects, 37 match on status and 32 match on the complete ordered observation list.
- Pair unique R survival model assignments across split functions and verify forwarded confidence levels against summary calls and labels. Record the evidence in JSON and add targeted QC prompts. The default policy digest changes.
- Report agreement for short and expanded patches separately. All 20 pinned file statuses, context flags and 24 review findings match. The initial cross-hunk comparison matched 17/20 ordered observation lists.
- Recover the last 19 cropped R hunks on the pinned sample with `paired-3`. Default coverage reaches 121/121 hunks across 20/20 files. Strict coverage stays at 32/121.
- Add `scope` as a context note for edited arguments with hidden callees and function boundaries moved across hunks. It carries no automatic decision. The 19 statistical checks are unchanged.
- Add a JSON-only replay with `python3 -B -m evaluation.pharmaverse CACHE --patch-only --check`. This mode needs no source snapshots.
- Recover 102 of 121 original Pharmaverse hunks with `paired-2`, up from 73 on the same inputs. Review [coverage by file](docs/evaluation.md#pharmaverse-historical-commit-replay).
- Add `--whole-file` in repository mode and `whole-file` to the Action. Replay complete files with strict parsing against two local commits.
- Match untouched calls before duplicate additions and removals. This corrects missed test skips, row exclusions and seed removals. The matching revision changes the policy digest.
- Keep SARIF fingerprints stable across file reordering. Encode opted-in relative URIs and reject ambiguous paths. Verify all seven Action outputs in CI.
- Reject duplicate JSON policy keys and blank list entries.

## v0.1.0 · 2026-12-23

### Added
- **SARIF 2.1.0 output (`--format sarif`)** compatible with GitHub Code Scanning and PR inline annotations.
  - Artifact URIs are redacted (`file-<N>`) by default to preserve path minimization.
  - Opt-in `--sarif-paths` (CLI) and `sarif-paths: 'true'` (Action) populate repository-relative paths when uploading to Code Scanning.
  - Action now emits `report-sarif` alongside `report-json` and `report-markdown`.
- **Ready-to-use PR workflow template** at `examples/biostat-qc-workflow.yml` (pinned to `@v0.1.0`) with optional Code Scanning upload snippet.
- **`admiral` TTE source specification checks** (`event_source`, `censor_source`, `tte_source`, unqualified or `admiral::` qualified):
  - `censor` coding changes and `filter` predicate changes map to `BSA-18`.
  - `date` field changes map to `BSA-17`.
  - Dynamic `rlang` unquoting (`!!`) abstains with `needs_context`.
- **`coxph` fitting option checks** (`ties`, `weights`, `subset`, `na.action`) mapped to `BSA-19` when explicitly supplied.
- **Pharmaverse historical commit evaluation** (`evaluation/pharmaverse.json`, `evaluation/pharmaverse.py`, `evaluation/pharmaverse-results.csv`, `evaluation/pharmaverse-coverage.json`) covering 20 distinct `pharmaverse/admiral` and `pharmaverse/tern` commits.

### Improved
- Real Git multi-file resilience (binary diffs, mode changes, pure renames, quoted UTF-8 paths) with `file_digests` and stderr-only `--local-index`.
- Multi-step R `|>` / `%>%` pipeline chain-root and `distinct() |> nrow()` / `length(unique())` denominator resolution.
- R/Python protected I/O symmetry (`read.csv`, `readRDS`, `readr::read_csv`, `write_xpt`, `write_parquet`, `df.to_csv`, `df.to_parquet`).
- Canonical namespace normalization inside survival formulas and `is_event` / `exprs(CNSR = ...)` derivations.
- Multi-test `testthat` and trailing `name <- function(...)` R boundary recovery.
- Default `expect_equal` / `assert_allclose` calls without explicit tolerances stay quiet unless a prior explicit tolerance was removed.
