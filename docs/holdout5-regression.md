# Fifth replay after parser development

**27 December 2026 · paired-9 · Experimental**

All **20 whole-file review items** are present at the same lines on the default patch scan. All **436 hunks** parsed. The 200 ordered observation lists match the strict reference frozen before these fixes. **Eight patches still have 12 manual caller checks.** Read those checks before acting on a `no_signal` report.

[First score](holdout5.md) · [Manifest](../evaluation/holdout5.json) · [Current record](../evaluation/holdout5-regression.json) · [Scanner](https://github.com/haiwei971-ui/biostat-diff-audit/tree/39e6f548a19a92c79bc953d72744e997d40a2517) · [CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/52044650028)

## What the comparison measures

These 200 changes from 20 R projects served as development inputs after the first score. This replay measures regression behavior. Neither the reference nor the current result has independent expert labels. The [first score](../evaluation/holdout5-results.json) remains available byte for byte.

| Measure | First patch scan | Current patch scan | Current verified-source scan |
| --- | ---: | ---: | ---: |
| Parsed hunks | 322/436 | 436/436 | 436/436 |
| Complete files | 146/200 | 200/200 | 200/200 |
| Same status and context flag | 138/200 | 200/200 | 200/200 |
| Same review lists | 197/200 | 200/200 | 200/200 |
| Same review lists if either mode has a review | 9/12 | 12/12 | 12/12 |
| Review findings at the same coordinates | 18/20 | 20/20 | 20/20 |
| Same ordered observations | 137/200 | 200/200 | 200/200 |
| Files with `needs_context` | 67 | 7 | 7 |

The first run had 22 review items, including four that the strict scan classified as ambiguous. The current 20 reviews all concern environment guards in 12 test files. The remaining 188 files have empty review lists. The 14 context requests comprise five tolerance questions, four ambiguous guard matches, four selection questions and one count question. Of the 200 pairs, **17 have nonempty observation lists** and **183 are empty on both sides**. All 17 nonempty lists match.

The saved comparison uses ordered rule, status, old line and new line tuples. The [additional check](../evaluation/verify_fifth.py) compares whole observation objects in memory, including summaries, questions and priority. It checks the original whole-file records and expanded input digests individually. Timestamps, boundary evidence and manual QC tasks are outside the observation list. Recovery was used for 343 hunks in 169 files. Parsing here means the scanner accepted the visible text under its limited R grammar. It does not certify the entire source as valid R.

## Where the findings changed

| Case | Evidence and result |
| --- | --- |
| [164 · report](https://github.com/easystats/report/commit/a2c222e1daab07652a02a50a7371cedb17ecd7ee) | File-start guards and an unchanged test header bound the visible setup. BSA-02 at new line 1 identifies the added CRAN skip. |
| [168 · see](https://github.com/easystats/see/commit/fb60e290dc47e48546e17a1f01da71078a8d72ef) | A clipped assertion precedes an extended test. BSA-02 at new line 17 identifies the new dependency guard. |
| [178 · butcher](https://github.com/tidymodels/butcher/commit/872624d7d0af342cb1ceb1ed0dc8209c1257ddf2) | Retain the guard at line 2. Show the four BSA-03 context questions at lines 35, 48, 53 and 58. |
| [184 · embed](https://github.com/tidymodels/embed/commit/e57aac1e624f5866f619c1a9cabc4b15f9be80d0) | Repeated test titles and identical dependency replacements leave two candidate pairs, lines 6 and 146, and lines 77 and 216. All four sites stay visible as `needs_context`. Six other replacements remain reviews. |

The 114 recovered hunks include 23 in [124 · admiraldev](https://github.com/pharmaverse/admiraldev/commit/12380c4f3306c847c3420f2fb8930592e84bc8c3). The parser checks complete neighboring tests and the unchanged body of the last clipped test separately. Additional checks cover function headers, list members, call boundaries, pipes and unchanged embedded script delimiters. The [synthetic controls](../tests/test_caller_recovery_controls.py) include missing operands, duplicate arguments, alternative Git alignments, unrelated titles and cross-file guards.

## Manual review outside the observation list

After parsing all 436 hunks and restoring the guard decisions, 192/200 patch reports already matched. The remaining differences were 12 generic scope questions with no extracted rule facts. [Bounded checks](../biostat_audit/r_local.py) now identify the visible change and assign a specific QC task at the original coordinates. This changes the status of these eight patch reports to `no_signal`. The hidden calls have **not** been verified by the default mode.

| Cases | Manual checks | What the reviewer should inspect |
| --- | ---: | --- |
| 14, 16 | 2 | Widget scripts, stylesheet names and how the enclosing function loads both resources |
| 70 | 1 | Arguments forwarded through the added ellipsis |
| 74 | 1 | The new option, numeric default, validation and receiving call |
| 80, 93 | 2 | Additional literal names and their consumers |
| 98 | 1 | Whether moving a validator preserves type, name and uniqueness checks |
| 105 | 5 | Deprecated aliases and their replacements at each wrapper and receiving call |

JSON and SARIF expose `caller_verified: false` and `qc_check` under `boundary_recovery`. Markdown flags the unverified calls and lists the manual checks by hunk. The verifier compares the coordinates of every prior scope request with the current checks. With trusted source, case 74 uses 11 verified preceding lines and the other 11 checks remain. When relying on a hidden call, compare complete revisions.

## Reproduce

Use the scanner revision linked above with Python 3.10 or later, Git, Bash, jq and authenticated GitHub CLI. Populate `cache` with the [download loop](holdout5.md#reproduce-the-first-score) through the `done` line, then run the following commands from the repository root.

```bash
set -euo pipefail
python3 -B -m evaluation.external "$cache" --holdout5 --check
python3 -B -m evaluation.verify_external_git "$cache" --holdout5
python3 -B -m evaluation.verify_fifth "$cache"
python3 -B -m unittest discover -q
```

Git reproduced all 200 strict reports from normalized endpoint pairs. The three report formats were checked on 1,350 scans across five project sets. The upstream R files were treated as text.

| Record | SHA-256 |
| --- | --- |
| First results | `92169bd107ebcbad53d70ea965e9b50221d2b13fd21313427d7b1193c3d39752` |
| Regression | `fc345fd2504777eaae57463d0e8ec2eb49347009e704a738c5caa0b085f55de5` |
