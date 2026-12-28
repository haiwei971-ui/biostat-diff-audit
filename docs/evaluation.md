# Experimental evaluation · 27 December 2026

In the [paired-14 replay](paired14.md) all 48 review items and all 1,000 observation lists agree within version. The previous strict reference matches 999 lists. The same 242 short patches require attention, including 177 with manual tasks only. Compare caller tasks too and 809/1,000 agree. Reproduce these numbers with the [versioned runner](paired14.md#reproduce).

The [paired-13 comparison](paired13.md) replays the [seventh set](holdout7.md). All 48 review items agree by rule and location. Ordered observations agree on 996/1,000 patches, including 932 empty pairs. Agreement falls to 808/1,000 when pending caller checks are included. The same short outputs match 985/1,000 observation lists against the previous strict reference. Run the [new versioned comparison](paired13.md#reproduce-the-comparison) from [cb5590e](https://github.com/haiwei971-ui/biostat-diff-audit/tree/cb5590e5058511c50fd624cbc7cf062a542036f4). Use [7b43bbe](https://github.com/haiwei971-ui/biostat-diff-audit/tree/7b43bbe5b037d3018abb834eda946a4057d18da6) to reproduce the previous policy.

The [sixth set](holdout6.md) remains at 500/500 ordered observations and 458/500 with pending caller checks. These are development replays. Independent human review remains open.

The [first score for the fifth set](holdout5.md) covers 200 patches from 20 new projects. The default scanner parsed 146 completely and matched 137 ordered observation lists. It recovered 18 of 20 whole-file review items. Two test guards were missing and four ambiguous matches appeared as reviews. Of 197 matching review lists, 188 were empty on both sides.

After development on the fifth set, the [current regression](holdout5-regression.md) parses all 436 hunks, recovers the 20 review items and reproduces all 200 observation lists against the unchanged strict results. The [offline verifier](../evaluation/verify_fifth.py) compares full observation objects and checks the original coordinates of 12 scope prompts now represented by specific QC checks. These eight files still require caller review. Seven files have `needs_context` in both modes. The regression cannot establish generalization to unseen projects.

On the [fourth set’s first run](holdout4.md), 70 of 100 patches parsed completely and 69 matched every observation. After [two development iterations](paired8.md), the default scanner covers all 188 hunks and all 26 review findings. The 100 complete lists agree with the current strict scan. Against the [archived paired-7 reference](holdout4-regression.md), 99 agree. The only strict change corrects a surviving dynamic join in case 3.

The [third set](holdout3.md) is now a regression suite. All 116 hunks parse, with 47/50 matching lists or 50/50 with verified source, up from 31/50 on first scoring.

On the Pharmaverse development set, the default scanner parsed **121/121 hunks in 20/20 files** using only the original GitHub patches. Short patches and full files agreed on **20/20 statuses**, including the independent `needs_context` flag. All 24 `review` observations matched by rule and source coordinates. Counting every context prompt, 19/20 ordered observation lists matched. Adding verified context to two hunks in one file brought this to 20/20. On the second set, now a regression suite, 48/50 lists matched without assistance and 50/50 with verified context, up from [33/50 on the first run](holdout2.md). The first set is now a regression suite with 41/50 matching lists, up from [32/50 at first scoring](external-replay.md).

The 19 checks matched the project labels for 20 selected Pharmaverse excerpts, 10 earlier public excerpts and 168 synthetic examples. The labels and samples were visible during development. These are regression results.

[Pharmaverse comparison](../evaluation/pharmaverse-results.csv) · [Pharmaverse file coverage](../evaluation/pharmaverse-coverage.json) · [General comparison](../evaluation/results.csv) · [Per-rule counts](../evaluation/metrics.json) · [Independent review instructions](independent-review.md)

## Survival checks

[48-case comparison](../evaluation/survival-results.csv) · [Pinned labels](https://github.com/haiwei971-ui/biostat-diff-audit/commit/d8079dad1fc022a3f466686435aee66142d4baa5) · [Implementation](https://github.com/haiwei971-ui/biostat-diff-audit/commit/496c9901a3aa30c23ef23965cda35d9414949bf9)

| Check | Correct reviews | Quiet controls | Correct context requests | Exact decisions |
| --- | ---: | ---: | ---: | ---: |
| BSA-17 · Time and interval | 6/6 | 6/6 | 4/4 | 16/16 |
| BSA-18 · Event and censoring | 6/6 | 6/6 | 4/4 | 16/16 |
| BSA-19 · Formula | 6/6 | 6/6 | 4/4 | 16/16 |
| **Survival only** | **18/18** | **18/18** | **12/12** | **48/48** |

The [previous scanner](https://github.com/haiwei971-ui/biostat-diff-audit/tree/80f862465a91feefaf587d63a47d10adb4e3c517) emitted no observations on these inputs, matching only the 18 controls. The first development run matched 47/48. Moving a formula to an explicit named argument created unnecessary context requests. The scanner now pairs the nested outcome by the enclosing model target. The labels and patch digests were held fixed. This was a development correction on visible examples.

Across the two synthetic sets there are 66 expected reviews, 66 quiet controls and 36 context requests. The 19-rule scanner matched all 168. The ten general public inputs below predate the three survival checks, while the separate 20-commit Pharmaverse replay below evaluates `BSA-17`, `BSA-18` and `BSA-19` on historical `admiral` and `tern` commits. There are no independent clinical programmer labels. Treat these counts as regression evidence and avoid inferring an error rate for future projects.

The [scanner CI run](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/52044650028) checks the Python suite, fixed synthetic R examples and all seven Action outputs, including the SARIF report. The R examples verify event counts, start–stop representation, model terms and the default confidence level for Cox summaries. They never run code from supplied diffs.

## Pharmaverse historical commit replay

[Pinned manifest](../evaluation/pharmaverse.json) · [20-case comparison](../evaluation/pharmaverse-results.csv) · [20-file coverage](../evaluation/pharmaverse-coverage.json)

The manifest pins 20 distinct historical commits across [`pharmaverse/admiral`](https://github.com/pharmaverse/admiral) (5 commits) and [`pharmaverse/tern`](https://github.com/pharmaverse/tern) (15 commits). Thirteen excerpts target survival time, censoring/event derivation and survival formula checks (`BSA-17`, `BSA-18`, `BSA-19`), and seven target test skips, numerical tolerances, missing-value exclusion, random seeds, selection pipes and ADaM/SDTM joins (`BSA-02`, `BSA-03`, `BSA-05`, `BSA-07`, `BSA-11`, `BSA-13`). Each excerpt extracts verbatim lines or a contiguous statement slice from the pinned commit patch and checks its SHA-256 digest before running `--preset cdisc`. No R package code is executed.

| Scanner | Set | Correct review | False negatives | False positives | Correct context | Exact | Execution errors |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [16 checks (`80f8624`)](https://github.com/haiwei971-ui/biostat-diff-audit/tree/80f862465a91feefaf587d63a47d10adb4e3c517) | Pharmaverse excerpts (`cdisc`) | 4/9 | 5/9 | 0/8 | 1/3 | 12/20 | 0 |
| 19 checks (current) | Pharmaverse excerpts (`cdisc`) | **9/9** | **0/9** | **0/8** | **3/3** | **20/20** | **0** |

The pre-survival 16-rule revision missed all five positive survival model/time/event changes (`pharmaverse-1` through `pharmaverse-5`), missed both dynamic survival context requests (`pharmaverse-11` `CNSR = !!cnsr_val` in `admiral::derive_param_tte` and `pharmaverse-12` `coxph(formula = as.formula(x))` in `tern`), and emitted an unnecessary `BSA-03` context prompt on `pharmaverse-20` (`expect_equal` namespace qualification with no explicit tolerance). Current hardening normalizes canonical package qualifiers inside survival terms (`survival::strata`, `survival::Surv`, `dplyr::mutate(is_event = CNSR == 0)`), abstains on `rlang` `!!` quasiquotation unquoting, and keeps default assertions without explicit tolerances quiet unless a prior tolerance was removed.

| ID and source | Selected change | Expected | Direct hunks | Default with recovery | Full file (`expanded`) |
| --- | --- | --- | ---: | ---: | --- |
| [1 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/c339dd32193d41b9de7ef8cd6907155ba0eb02e1) | Cox interaction covariate `AGE` to `age` | BSA-19 · review | 0/3 | 3/3 | needs_context · BSA-19 |
| [2 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/edf6af394758a8f31ec135444be2133c99c7fb28) | `+ strata(strata_data)` absent in paired branch | BSA-19 · review | 5/12 | 12/12 | no_signal |
| [3 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/9f8462bbf7358701a1759c7719b3924275ee12fa) | Cox interaction term `armcd` to `arm` | BSA-19 · review | 0/18 | 18/18 | needs_context · BSA-17, BSA-18 |
| [4 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/1c298a00fba89cdfd1ebb6f15a9db5344870256e) | `Surv(time_to_event, event) ~ arm` refactored in `coxph` | BSA-19+BSA-17+BSA-18 · review | 3/6 | 6/6 | review · BSA-17, BSA-18, BSA-19 |
| [5 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/ed2114fec4a2153ed11cc0fd4d8bb51de9fe1526) | Multi-line `survfit` changed time, event and arm | BSA-19+BSA-17+BSA-18 · review | 3/3 | 3/3 | review · BSA-11, BSA-17, BSA-18, BSA-19 |
| [6 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/0937cf6039c2771bb7fead858ffa7035665089ee) | `survival::` added to `coxph`, `Surv` and `strata` | BSA-19 · no_signal | 1/4 | 4/4 | needs_context · BSA-03 |
| [7 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/8d457cf4077043674717eced4e822726889bbf08) | `survival::` removed on standalone `Surv` formula | BSA-19 · no_signal | 0/2 | 2/2 | needs_context · BSA-19 |
| [8 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/b47dea2f832e7f3b789f92f194c33efd271c9abd) | `dplyr::` added to `mutate(is_event = CNSR == 0)` | BSA-18 · no_signal | 0/3 | 3/3 | no_signal |
| [9 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/fb2084794cdda41773946a3aeef7640223834e66) | `Surv(...)` formula text edited inside `stop()` string | BSA-19 · no_signal | 3/4 | 4/4 | no_signal |
| [10 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/360c0143c336a71a266ad6544b7ac1ea78841cbf) | Roxygen example `mutate(is_event = CNSR == 0)` removed | BSA-18 · no_signal | 3/7 | 7/7 | no_signal |
| [11 · pharmaverse/admiral](https://github.com/pharmaverse/admiral/commit/30989ef00ad1dcc941d6c143ff0e52b5e9095b9d) | `CNSR = !!cnsr_val` dynamic injection in `derive_param_tte` | BSA-18 · needs_context | 9/23 | 23/23 | needs_context · BSA-11, BSA-18 |
| [12 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/7f253c0c83959ec84c57ef12fae62ce5baa8e3f6) | Dynamic `as.formula(x)` passed to `coxph` | BSA-19 · needs_context | 3/7 | 7/7 | needs_context · BSA-19 |
| [13 · pharmaverse/admiral](https://github.com/pharmaverse/admiral/commit/d77f569b3035588e3447baf0a4afb189ffc0bc56) | Comment on CDISC `censor == 0` convention added | BSA-18 · no_signal | 0/1 | 1/1 | no_signal |
| [14 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/e062ba6191b14a693036b55a5b930e5817f0cd44) | `skip_on_ci()` added in `g_km` tests | BSA-02 · review | 0/6 | 6/6 | review · BSA-02 |
| [15 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/c4d6063dfde0821f4ed48f4461b5df6af8939acd) | Pairwise Cox `expect_equal` tolerance `1e-7` to `1e-6` | BSA-03 · review | 0/8 | 8/8 | review · BSA-03 |
| [16 · pharmaverse/admiral](https://github.com/pharmaverse/admiral/commit/833a60153134a77f13b25e9fa5f0e4766e644738) | `aval = mean(aval, na.rm = TRUE)` added in summary test | BSA-05 · review | 0/1 | 1/1 | review · BSA-05 |
| [17 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/5b929efde5dfb8529761a8ca57415f67ed9d154c) | `set.seed` generator configuration changed | BSA-07 · review | 1/1 | 1/1 | review · BSA-07 |
| [18 · pharmaverse/tern](https://github.com/pharmaverse/tern/commit/2e9a5d7e9f396c7b8c1dc4578e95de84e38f23b1) | `%>%` migrated to `\|>` on unchanged `ARMCD` filter | BSA-11 · no_signal | 0/9 | 9/9 | needs_context · BSA-11 |
| [19 · pharmaverse/admiral](https://github.com/pharmaverse/admiral/commit/0c3ed38ac7aa77c9a0a99cab73e0a9e58f9ea942) | `SUPPQUAL` `left_join(pivoted[[i]], by = by_vars)` | BSA-13 · needs_context | 1/2 | 2/2 | needs_context · BSA-13 |
| [20 · pharmaverse/admiral](https://github.com/pharmaverse/admiral/commit/0b4c257f7e1963c18dabd54753f9aa72b864da25) | `dplyr::group_vars` inside default `expect_equal` | BSA-03 · no_signal | 0/1 | 1/1 | no_signal |

### Observations from the 20 whole-file Pharmaverse patches

| Same pinned inputs | Direct | Recovered | Total parsed | Complete files | Files with context requests |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Earlier default](https://github.com/haiwei971-ui/biostat-diff-audit/blob/b02234c6e0371b27131e82c2f3b1becc8e2296ce/evaluation/pharmaverse-coverage.json) | 32 | 41 | 73/121 | 5/20 | 17/20 |
| [Previous default, paired-2](https://github.com/haiwei971-ui/biostat-diff-audit/tree/5cdb6405a4ee0b3db39cfa60d822904f80c2e81e) | 32 | 70 | 102/121 | 14/20 | 13/20 |
| [Paired-3 before file-level comparison](https://github.com/haiwei971-ui/biostat-diff-audit/tree/d73f1fbced80a1cde06530e2aaf0c3f6ccb22831) | 32 | 89 | **121/121** | **20/20** | 12/20 |
| [Current default, paired-14](https://github.com/haiwei971-ui/biostat-diff-audit/tree/383d935121a8e3b700b38e217cdfd7045b289b72) | 32 | 89 | **121/121** | **20/20** | 11/20 |
| Reconstructed Git pairs, strict whole-file | 20 | 0 | 20/20 | 20/20 | 11/20 |

The source, short patch and expanded patch digests match the baseline for each case. The source links above now use the complete commit IDs from the manifest. An offline test checks all 20 links, both hunk counts and the expanded status.

The boundary parser still recovers the same 89 hunks. These five groups account for the 19 recoveries added after `paired-2`. The [saved results](../evaluation/pharmaverse-coverage.json) record file and hunk numbers, original coordinates and methods.

| Recovery method | Hunks | Case IDs | Evidence required |
| --- | ---: | --- | --- |
| `r-arguments` | 6 | 2, 4, 11 | A comma-separated list with at least two stable fields and shared closing positions. An edited argument requests scope unless the reporting checks below account for it. |
| `r-formals` | 5 | 2, 11 | Matching visible parameters and a closing parenthesis at the beginning of a function body. |
| `r-namespace` | 4 | 7, 8 | The same open call, assignment target and test title, with a recognized package qualifier added or removed. |
| `r-function-split` | 2 | 4 | A sequence of named function definitions with an anchored shared edge. The new enclosing scope needs review. |
| `r-test-sequence` | 2 | 18 | A common test boundary, literal test headers and corresponding pipe operators around visible calls. |

The scanner applies the normal rule extractors to the original edit lines surrounded by paired grouping delimiters. It never substitutes an omitted callee. A `scope` note marks uncertainty about the enclosing code after structural recovery. Two such notes remain in case 11. The ambiguous model group in case 4 records both function boundaries alongside the candidate lines. Strict mode skips both boundary recovery and cross-hunk matching.

### How the two inputs differ

The [earlier scanner](https://github.com/haiwei971-ui/biostat-diff-audit/blob/439ff008336236fdaf0b3f37b9d80b305c3df3de/evaluation/pharmaverse-coverage.json) and the [current scanner](../evaluation/pharmaverse-coverage.json) used the same 20 development files. All source and patch digests, excerpt labels and expanded results are unchanged.

| Agreement by file | Previous | Patch only | With verified source |
| --- | ---: | ---: | ---: |
| Top-level `status` | 20/20 | 20/20 | 20/20 |
| `status` and `needs_context` together | 20/20 | 20/20 | 20/20 |
| Ordered `review` rules and old/new lines | 20/20 | 20/20 | 20/20 |
| All ordered rules, statuses and old/new lines | 17/20 | **19/20** | **20/20** |

Both modes report 6 files with `review`, 8 with `needs_context` and 6 with `no_signal`. The independent context flag is true for 11 files, including three with review findings. Both modes return the same 24 review findings. The file-level comparisons rely on the following evidence.

- **Case 2 now reports `no_signal`.** The two visible function signatures introduce the same default and a named argument forwards it unchanged. Both Cox model calls retain their terms. The level matches the [documented Cox summary default](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/summary.coxph.html) and reproduces the two prior percentage labels. The three edits at new lines 152, 381 and 408 appear under `boundary_recovery` with `confidence-default` evidence. The checklist still asks about runtime overrides. The scan cannot establish the identity of an omitted callee or prove that control flow is equivalent.
- **Case 3 retains two prompts at line 706.** Four complete `test_that` blocks changed position with identical text. The scanner matches unique titles and whole blocks, then cancels only unpaired, known survival facts at identical relative coordinates. The `moved_tests` records and QC prompts preserve the need to check fixture order. Changed, duplicated and incomplete tests retain their prompts.
- **Case 4 now reports `review` with `needs_context`.** A unique Cox assignment is visible on opposite sides of a function split. BSA-19, BSA-17 and BSA-18 pair old line 248 with new line 215. Identical fitting options cancel. The two fragments carry `paired-model-assignment` evidence. Three competing prior fits at old lines 215, 223 and 231 lead to three unresolved rule observations at new line 204. The scanner makes no unique assignment. JSON and SARIF preserve candidate and boundary coordinates under `ambiguous_model`. The QC checklist identifies the lines to inspect.
- **Case 11 still differs with the patch alone.** Both lists contain seven observations. The patch begins one argument list at line 1714. The enclosing call at 1711 and the filter at 1713 are absent. Claiming their identities or line numbers from this patch would be speculative. The scanner retains two `scope` notes until the reviewer supplies a matching source file.

The scanner only compares hunks within a single file and skips the comparison if any hunk fails to parse. For confidence levels it requires matching visible model calls, consistent old and new levels and an exact label match. Ambiguous assignments, dynamic levels, conflicting defaults or unrecognized uses leave the relevant context prompts in place. The [synthetic controls](../tests/test_r_context.py) exercise these limits.

### Verified context for a single patch

Provide a trusted after-image and the expected SHA-256 from the pinned target revision. For example, to reproduce case 11, use the [Pharmaverse cache](#reproduce-the-pharmaverse-replay) and run the following from the repository root.

```bash
sha=$(jq -r '.[10].sha' evaluation/pharmaverse.json)
file=$(jq -r '.[10].file' evaluation/pharmaverse.json)
digest=$(jq -r '.[10].source_sha256' evaluation/pharmaverse-coverage.json)
jq -r --arg file "$file" '.files[] | select(.filename == $file) |
  "--- a/" + $file + "\n+++ b/" + $file + "\n" + .patch' "$pcache/$sha.json" > "$pcache/case11.diff"

python3 -B -m biostat_audit "$pcache/case11.diff" --preset cdisc --format json \
  --after-image "$pcache/$sha.source" --after-sha256 "$digest"
```

This opt-in mode reads the supplied file, checks its digest and validates all after-side hunks and intervening gap lengths. It accepts a single R patch with nonempty aligned ranges. It cannot be combined with repository or strict mode. The scanner never opens a path from a patch. The caller is responsible for the trusted digest and the base revision.

After ordinary recovery, selected argument tails, test assertions and function boundaries can use up to 12 preceding unchanged lines. Both sides must expose a supported list, time-to-event source, equality assertion or complete named function sequence. In first-set case 35 a single verified line recovers the `expect_equal` location. Without it the visible tolerance increase remains a conditional review on the argument line. The scanner reconsiders competing source fields together and keeps any established local changes. In case 11, hunks 21 and 22 used 7 and 3 preceding lines respectively. Three of those lines were already visible in the preceding hunk. JSON records the source digest and `verified_prefix_lines` separately from the original patch digest. This run reproduced all seven observations, including the unresolved source arguments.

For a split function, the verified source must establish a common first definition and distinct names. For a comparison option, the scanner requires matching operands and an explicit change to the logical `ignore_attr` option on `expect_equal`. Both checks preserve existing rule matches, values, coordinates and ambiguity. The QC checklist retains a follow-up about attribute comparison or changed function responsibilities. Digest verification checks the supplied file against the caller’s expected digest. The caller must obtain that digest from a trusted revision.

The same checks apply to named settings inside the final list argument of `set_pred` and `set_encoding`, with unchanged outer fields. For `data.frame`, only a change to a literal logical `stringsAsFactors` option with unchanged named columns qualifies. The Markdown report retains a reminder to review the setting. No prefix is used if the file has an unparsed hunk.

The fourth replay has six verified sites across five files. The matcher now keeps an unchanged single-line dynamic join separate from a newly inserted copy. A verified prefix can identify the unchanged neighbor without assigning it to the new call. Both scans retain the dynamic-key question. Other verified checks cover literal branches, forwarded parameters, snapshot controls and literal vectors.

In patch-only mode, [peer checks](../biostat_audit/r_peers.py) examine at most 32 ordered, fully parsed hunks and 96,000 combined characters per file. They require corresponding visible edits and no extracted facts in the cropped fragment. The report records the supporting hunk indices and marks the caller unverified. The omitted call still needs inspection. [Rejection cases](../tests/test_r_peers.py) exercise conflicting peers and missing anchors.

See [the new paired controls](../tests/test_paired_blocks_context.py), [the negative controls](../tests/test_hunk_evidence.py), [test and function boundaries](../tests/test_r_boundaries.py), [sequence and verified-source checks](../tests/test_r_sequences.py) and [the fourth project replay](holdout4.md).

These results measure parsing coverage and agreement on visible development samples. They do not establish generalization to other repositories or the correctness of the changes.

- **Reviewer action.** Inspect the `needs_context` flag, including on parsed hunks. Compare both revisions using `--repo`, `--base` and `--whole-file` when the surrounding calls are available.
- **Whole-file replay.** The [replay script](../evaluation/replay_git.py) verifies the original patch and after-image digests, reconstructs both sides of each selected file and writes normalized text to temporary Git objects. Each comparison produces one complete hunk. Strict scanning reproduced the expanded rules, statuses and old/new line coordinates on 20/20 pairs. These temporary endpoints represent individual files and do not reconstruct entire upstream repositories.
- **Excerpt versus full-function context.** In `pharmaverse-1`, the selected line renames `AGE` to `age` (`BSA-19 · review`); the full test block reassigns `mod <- coxph(...)` twice (`armcd * age` and `arm * age`), so whole-file matching abstains (`needs_context · BSA-19`) rather than guessing which assignment corresponds to which prior call. In `pharmaverse-2`, the selected pair contrasts the stratified and unstratified `coxph` lines, whereas the full function retains both branches inside a new `if (any(is_event == TRUE))` guard (`no_signal`). Always confirm excerpts against full function context.
- **Package code versus study TLG scripts.** `admiral` and `tern` are reusable clinical R libraries that pass column names and expressions through parameters (`!!cnsr_val`, `as.formula(x)`, `by_vars`), which naturally exercise `needs_context` abstentions alongside direct `Surv`/`coxph`/`survfit` formulas in unit tests and modeling functions. These results do not measure sensitivity or specificity on confidential study-specific ADaM or TLG scripts.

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

## Reproduce the Pharmaverse replay

For a patch-only replay, start with a new directory containing only the 20 saved commit responses. The check compares the original patch digests, counts, recovery records, decisions and line coordinates to the pinned JSON. This mode only needs the commit JSON from each upstream project. It skips source expansion.

```bash
set -euo pipefail
pcache="$(mktemp -d)"
while IFS=$'\t' read -r repo sha file
do
  gh api "repos/$repo/commits/$sha" > "$pcache/$sha.json"
done < <(jq -r '.[] | [.repo, .sha, .file] | @tsv' evaluation/pharmaverse.json)

python3 -B -m evaluation.pharmaverse "$pcache" --patch-only --check
```

Expected output includes `20/20 complete files, 121/121 hunks (direct 32/121), 89 recovered, 11 requesting context`. Use `--patch-only --strict-context` without `--check` to inspect direct parsing.

For the separate whole-file replay, add the source snapshots to the same directory. The `--coverage --check` command prints all four agreement counts and names the files with differences.

```bash
while IFS=$'\t' read -r repo sha file
do
  gh api -H 'Accept: application/vnd.github.raw+json' \
    "repos/$repo/contents/$file?ref=$sha" > "$pcache/$sha.source"
done < <(jq -r '.[] | [.repo, .sha, .file] | @tsv' evaluation/pharmaverse.json)

python3 -B -m evaluation.pharmaverse "$pcache" --check
python3 -B -m evaluation.pharmaverse "$pcache" --coverage --check
python3 -B -m evaluation.replay_git "$pcache"

pstage="$(mktemp -d)"
git archive 80f862465a91feefaf587d63a47d10adb4e3c517 biostat_audit | tar -x -C "$pstage"
python3 -B -m evaluation.pharmaverse "$pcache" --compare "$pstage" > "$pcache/pharmaverse-results.csv"
diff -u evaluation/pharmaverse-results.csv "$pcache/pharmaverse-results.csv"
```

## Replay diary

Moved from the README. Development results on previously seen patches; independent human labeling is pending (see `evaluation/labeled/`).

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
