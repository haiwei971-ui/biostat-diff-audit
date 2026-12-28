# Fourth set regression · 100 R patches

**26 December 2026 · Archived paired-7 regression**

The [paired-8 follow-up](paired8.md) corrects the earlier join pairing in case 3. This page describes the previous scanner. Use the [archived repository](https://github.com/haiwei971-ui/biostat-diff-audit/tree/1cc8c1009e421e5d67e7bf8fbe0a449828818957) for the original `--holdout4 --check` below.

The short scanner now reports all 26 whole-file review findings across the seven affected files. It still needs more evidence in five files to reproduce every context prompt and source coordinate. If a review depends on a missing line, use the same revisions with `--whole-file` or supply the verified target file.

[First score](holdout4.md) · [Frozen sample](../evaluation/holdout4.json) · [Regression record](../evaluation/holdout4-regression.json) · [Scanner revision](https://github.com/haiwei971-ui/biostat-diff-audit/tree/5e4332ffe0c4a6042e1c8346df3cec9098735bfe) · [CI](https://github.com/haiwei971-ui/biostat-diff-audit/actions/runs/51969722272)

## What changed

The first run identified failures that guided development of `paired-7`. This is a regression on those same 100 commits. Each of the 100 strict whole-file reports and input digests is unchanged. The [record tests](../tests/test_external.py) compare them individually. All files remain in every denominator.

| Measure | First short scan | Current short scan | Current short scan with verified target |
| --- | ---: | ---: | ---: |
| Parsed hunks | 146/188 | 188/188 | 188/188 |
| Complete files | 70/100 | 100/100 | 100/100 |
| Same status and context flag | 71/100 | 96/100 | 100/100 |
| Same ordered review list | 98/100 | 100/100 | 100/100 |
| Same nonempty review list among files with whole-file findings | 5/7 | 7/7 | 7/7 |
| Whole-file review findings reproduced, including line numbers | 13/26 | 26/26 | 26/26 |
| Same ordered list including context prompts | 69/100 | 95/100 | 100/100 |
| Files requesting context | 34 | 11 | 7 |

The short scanner recovered 23 implementation hunks and 19 test hunks. The complete observation list matches on 56/60 implementation files and 39/40 test files. The comparison uses ordered rule, status, old line and new line. It excludes report timestamps, QC wording and recovery metadata. Both review lists were empty in 93 files. The same scanner provides the reference. These figures cannot estimate accuracy against independent expert decisions.

### Two test files account for all 13 recovered findings

- [071 · bayestestR](https://github.com/easystats/bayestestR/commit/1f313809ee7845dbaaf7cf4206c7d0a0b7fc3fde) now parses 5/5 hunks. It flags five environment guards at new lines 115, 127, 129, 153 and 155. At old line 117 a fixed seed left its former scope. The seed call is visible inside a test after the edit. Check which tests still share that setup. The three tolerance prompts remain.
- [073 · modelbased](https://github.com/easystats/modelbased/commit/e5246dbb2c8c0e72b9e9e6ca61bfddd770fd0640) now parses its complete hunk. After a nested close it recognizes a package guard and three appended tests. All seven guard reviews at new lines 179, 182, 183, 261, 262, 308 and 309 and all four tolerance prompts match the reference.

### Why five short reports still differ

The opt-in mode checks the SHA-256 digest supplied by the caller, after-side hunk text and intervening distances. It draws on at most 12 preceding unchanged lines per site. The reviewer must obtain the expected digest from a trusted revision. With only the patch, the scanner retains missing scope questions or leaves the unknown source location empty.

| Case | Extra lines at each site | Evidence used | Reviewer follow-up |
| --- | ---: | --- | --- |
| 003 | 6 | One identical qualified join in the preceding conditional block supplies old line 375 for new line 393. The prompt moves ahead of the mean review. | BSA-13 still asks about dynamic join keys. The BSA-05 review at line 386 stays intact. |
| 004 | 4 | A complete `dplyr::case_when` with a single discriminator and literal outcomes | Check category order and the fallback. |
| 013 | 1 and 1 | The `insight::get_parameters` opening and arguments forwarded by name | Check which defaults the caller overrides. |
| 020 | 8 | Literal values link the vector started in the preceding hunk to the next one. | Check alignment and order across columns. |
| 061 | 5 | A snapshot encloses a qualified call with a changed control argument. | Check control settings and snapshot output. |

These six checks leave seven files requesting context, the same as the whole-file scan. The [negative controls](../tests/test_paired_blocks_context.py) include competing join calls, different keys, missing operands, unsupported qualifiers and nonliteral vector gaps. The CLI records verified prefix lengths and evidence identifiers under `boundary_recovery`. The Markdown checklist keeps the remaining review questions.

## Reproduce

Use the [archived paired-7 checkout](https://github.com/haiwei971-ui/biostat-diff-audit/tree/1cc8c1009e421e5d67e7bf8fbe0a449828818957). Define `fetch_sample` from the [cache instructions](holdout4.md#reproduce-the-archived-scores) using Bash, GitHub CLI and jq. The evaluator uses Python 3.10 or later and Git. No upstream R source is executed.

```bash
set -euo pipefail
fourth="$(mktemp -d)"
fetch_sample evaluation/holdout4.json "$fourth"
python3 -B -m evaluation.external "$fourth" --holdout4 --check
python3 -B -m evaluation.verify_external_git "$fourth" --holdout4
python3 -B -m unittest tests.test_paired_blocks_context tests.test_external
```

Git reproduced all 100 strict reports from the normalized endpoint blobs. The earlier project replays and Pharmaverse checks also passed against their previous records. See the [first-run revision](https://github.com/haiwei971-ui/biostat-diff-audit/tree/508dd4e12bc119ace23ae51c17c415ff4a7b96e9) to reproduce the pre-development score.

| Record | SHA-256 |
| --- | --- |
| Sample | `9ed07466fbb4c29131910422241b087e92cd5ff9a8dc40877c3584441327d4af` |
| First score | `aebc7e400805a5f1d274d0d585e5ad21def8941ff5fd8fa39d28fc05d1a3667c` |
| Regression | `45f3938fbc92767e03ca558106cb0ceb61a7952ed2a5d609a68bca2ced88b5db` |
