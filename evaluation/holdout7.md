# Seventh holdout · protocol fixed before scoring

Freeze [paired-11](https://github.com/haiwei971-ui/biostat-diff-audit/tree/fb34720f87f86008645a911c044790b54d43e36c) without changing any scanner file. Use the built-in `cdisc` preset with default options. The short-input policy SHA-256 is `1246cc3e89b063fdf8d9d2118f0eaaad8444b8e3253f524cbb6f982bb038ce91`. Lock the final manifest, analysis and assignment digests in Git before first predictions. Preserve failures and the first outcome. No tuning on this round.

## Selection

The target is 1,000 public R file patches, six under `R/` and four under `tests/` for each of the first 100 eligible distinct repositories in [candidate order](holdout7-candidates.txt). This is a purposive sample. Projects and edits can share authors or conventions. R packages outside medicine are included. Do not infer clinical use, AI authorship or Python coverage.

Apply the [historical design](external.md) through 2025-12-31T23:59:59Z. Use up to 120 commits per directory in default branch history order. Keep single-parent commits and sort modified `.R` paths case insensitively by extension and lexically by path. Require an available GitHub diff with 1–200 changed lines and a nonblank change outside full-line comments. Keep one eligible file per commit. Verify the two file blob identifiers, decode UTF-8 and reconstruct both normalized endpoints. Exclude unavailable or truncated content, unsafe paths, material unsuitable for the private reviewer packets and incomplete projects. Record exclusions. If the candidate list is exhausted, lock additional candidates before scoring.

Exclude all projects, commits and normalized patch digests in the earlier 980 changes. Check canonical project names and exclude within-round duplicates including duplicate diff bodies without file headers. Prefer earlier projects, then implementations, then tests. Record all implementation changes in project order followed by tests in project order. No scanner results or rule labels enter selection. Never execute downloaded code.

## Context sensitivity

Run each case independently with a short patch, verified after-image assistance and strict whole-file input. Rebuild Git pairs separately. Report parsed hunks, fully parsed files, status, context, ordered reviews with line numbers, exact ordered observation objects and unmatched review items with multiplicity. Count empty agreements and report nonempty subsets. Separately compare observations together with pending caller tasks. Keep all 1,000 cases in primary denominators. Report descriptive 95% percentile intervals from 5,000 resamples of whole projects using Python Random(1000). The strict scan measures sensitivity to context and cannot establish correctness.

## Human endpoint

Preserve the [two-reader design](holdout6.md#independent-human-endpoint). Two independent people each review all 1,000 diff bodies in different orders, with separate opaque tokens and no predictions or project headers. Do not show them this repository, the result summary or each other's responses. Require a reviewer code, judgment, reason, time and primary R rule for a positive label. An independent third person adjudicates all decision or primary-rule disagreements. Freeze complete responses and adjudications before joining to sealed predictions. Keep votes, mapping and individual predictions private. This software cannot certify identity, expertise or blinding.

Measure whether any in-scope change warrants human QC in the patch. Exclude unresolved human judgments and report their count. Count scanner review as positive and all other statuses as unflagged, including context-only results. Record context-only and manual work separately. Report counts, initial agreement, precision, recall, F1, miss rate and false-positive rate for each mode. Undefined denominators remain null. Apply the same project bootstrap to the human metrics. Human metrics remain unavailable until the judgments are locked.

## Frozen selection

[Ten ordered shards](holdout7/) contain 1,000 unique changes from 100 public, non-fork repositories with 702 distinct project/file pairs. There are 997 distinct before-images and 1,000 distinct after-images. Both Git blob IDs and both reconstructed endpoints were checked. The previous 980 original diff bodies were checked for reuse as well as the manifest digests. The SHA-256 of the ten files concatenated in filename order is `57759951e679696f375e7061ef0c2e0d2a0e97d782d4e2ab81d98867c2e23e2e`.

The [selection ledger](holdout7-selection.tsv) covers the candidate prefix through the 100th eligible project. Selection used up to four 30-commit pages per path. Of 139 candidates, 19 histories returned 404 and five returned non-list responses. Two projects lacked enough implementation history and 12 lacked sufficient test history. Another had only three eligible test edits. Its entire group was excluded. Parallel lookahead beyond the prefix is outside the sample.

Among accessible groups, 301 commit inspections found no eligible file. Eight candidate patches triggered a conservative contact or credential pattern filter for reviewer packets. Six after-images could not be reconciled to patch context, one transfer failed Git object verification and one duplicate was skipped. All checks took place before predictions.

[Replay](blind1000.py) · [Human scoring](human1000.py) · [Tests with synthetic outcomes](../tests/test_blind_replay_1000.py). The three randomized assignments are bound by a digest. Their mapping and the original predictions remain private.
