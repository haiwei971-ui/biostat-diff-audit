# Pharmaverse round 8 · protocol before selection

The [freeze](freeze.json) pins the [original checkout](https://github.com/haiwei971-ui/biostat-diff-audit/tree/1c2c3607e33ab76dda0c5dd9f1f6ed0b0097df63), its scanner, both active regression aggregates, earlier manifests and historical scoring scripts. It also binds a private exclusion index of 1,980 commits, normalized patch digests, body digests and 203 repository names. Preserve earlier predictions, labels and packets separately. No tuning during this round. The freeze is an evidence lock and places no restrictions on GitHub branch permissions.

## Selection without predictions

Use the ordered public candidates in the lock. Keep the first five accessible non-fork projects with six eligible modifications under `R/` and four under `tests/`. Use default branch history through 2026-06-30 23:59:59 UTC, in GitHub order, at most 90 commits per directory. Skip merges, paths outside that directory, added/deleted/renamed files and unavailable or unsafe inputs. Take at most one file per commit, in lexical path order, with an R extension ignoring case. Use 1–200 changed lines, including at least one substantive line outside full-line comments. Reject obvious contacts or credential-like strings in review material. Verify UTF-8, both blob IDs, exact source reconstruction and the normalized GitHub patch and body digests. Exclude previous projects, commits, patches and bodies, and within-round duplicates. Count exclusions. Keep only complete project groups in candidate order. Do not inspect predictions or select cases by scanner results. If exhausted, register an extension before scanning.

Commit the manifest digest, assignment digest and selection ledger before producing predictions. Keep the sample key, upstream text, responses and individual predictions private. Use independent shuffled opaque assignments for A, B and C. Seal predictions before collecting responses. Use no source from reviewed projects as executable code.

## Endpoints

Run the frozen scanner with `cdisc`, without waivers or baselines. Compare ordered short-patch observations against strict whole-file results, including fingerprints, coordinates and duplicates. Keep partial coverage, caller work, empty pairs, nonempty pairs and stopped cases visible. Reconstruct local Git pairs from verified endpoints for a separate pinned verification and replay. Keep all 50 in denominators. Report any first-pass differences without retrospective correction. No additional cases after prediction.

Two independent R reviewers assess each original patch body without paths, predictions or one another's labels. Each labels all 15 applicable R rules as `review`, `quiet` or `context`, records a rationale and time, and confirms the complete set. C independently resolves every disputed patch without seeing previous votes. Use C only on disputed rules. A coordinator must verify identity, expertise and independence outside the software. Require an immutable adjudication record before scoring. Never count simulations as votes.

Primary human endpoint is whether any in-scope change warrants QC. A human review vote on any rule makes a patch positive. If none, any unresolved rule makes it indeterminate. Otherwise it is negative. A scanner review counts as positive. Context alone counts as unflagged. Report excluded judgments, initial agreement, TP/FP/FN/TN, recall, precision, F1, miss and false-positive rates, and per-rule results for both input modes. Empty denominators remain null. Findings are descriptive for this small purposive sample. Do not combine this cohort with earlier rounds or infer clinical accuracy from agreement between modes.

## R runtime checks

Test fixed, synthetic examples separately using actual R, testthat, dplyr and survival. Record versions, executable comparisons and scanner output separately. Include positive and negative contrasts in missing-value handling, test tolerances, joins, denominators and survival outcomes. Preserve unexpected results without changing rules or expected answers. Publish only aggregate evaluation results and synthetic examples. No automatically approved changes or software release.
