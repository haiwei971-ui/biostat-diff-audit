# Sixth holdout · protocol before scoring

The scanner is [paired-9 at 9a1ea57](https://github.com/haiwei971-ui/biostat-diff-audit/tree/9a1ea57d84d56f20315125b7d844b5978fe90803). Use `cdisc` with no overrides. The original patch policy SHA-256 is `1f9da141246b7fc82235eb6b6fefde00c35f59423718371203686c302c230745`. Freeze the 500-row manifest and analysis code before making predictions. Preserve the first run even if later work improves these results.

## Selection

Follow [the original protocol](external.md) through 2025-12-31T23:59:59Z, at most six pages of 20 commits for each directory. Require verified, reconstructible endpoints. Use 50 new projects with six R implementation commits and four additional test commits each. Use all implementations in project order followed by all tests in that order. Exclude repositories, commits and normalized patch digests from all seven prior manifests (480 changes). Require distinct commits and digests within this round. For an inaccessible or incomplete project replace its entire slot before scanning, recording exclusions. A transfer or verification failure must be documented. Do not use predictions for sampling.

This is a purposive sample of R packages with enough accessible history and tests. Repositories can share contributors, paths and patterns can repeat, and projects are the independent sampling units for uncertainty estimates. No claim is made about prevalence in clinical practice, Python or AI authorship.

## Input sensitivity

Scan each original GitHub patch, the patch plus the digest-verified after-image, and the strict whole-file expansion independently. Count coverage, context requests, manual caller checks, status, status with context flag, ordered review tuples and all ordered observations. Tuples contain rule, status and both line numbers. Also compare full observation objects and report the subset with observations on either side. Keep empty and incomplete reports in the primary denominator. Compare matched and unmatched review items with multiplicity. A strict whole-file result is another prediction from the same scanner. The comparison measures sensitivity to input context only. Do not tune on this round before recording the first score.

## Independent human endpoint

Use a patch-level extension of [the independent review process](../docs/independent-review.md). The single target is whether at least one in-scope change in the supplied R diff warrants statistical QC under the existing [review categories](../README.md). A change can warrant review even if intended. This endpoint does not test whether every rule, explanation or location is correct.

Two independent reviewers each see all 500 original diff bodies, in separate random orders with opaque IDs. Withhold project headers, commit messages, results, prevalence and each other's decisions. Source text can still contain clues. Do not execute the text, look up projects or use automated predictions. Record a reviewer code, decision, rationale, seconds and a primary R rule for positive decisions. Mark `needs_context` when missing evidence prevents a decision, and `no_signal` for no relevant change. Record independent judgments before comparing. Send exactly the label or primary-rule disagreements to a third reviewer without labels or predictions. Keep the crosswalk, patch text, individual predictions, labels and rationales private. Verify identities and independence outside the scorer.

Lock both complete ballots and any adjudications before joining to the first predictions. Report initial agreement, adjudications, excluded human uncertainties and eligible denominators. A scanner `review` is positive, including mixed reports. Both `no_signal` and context-only reports count as unflagged in the primary analysis. Report context-only cases separately. Use FN / (TP + FN) for the miss rate and FP / (FP + TN) for the false-positive rate. Undefined denominators stay null. Report uncertainty by resampling whole projects. Do not estimate either error rate from scanner self-agreement or from incomplete labels.

## Locked selection

[Five ordered shards](holdout6/) contain 500 different commits in 50 projects and 363 project/file pairs. The concatenated SHA-256 in filename order is `5c7e3a4bf913979a195c4b1a7c987fdfead8efa6e275c55c525e1d0738defeec`. Even after the file headers are removed, the 500 diff bodies are distinct. Before-image hashes have 498 distinct values, after-image hashes have 500. Each blob was checked against its Git object ID. Both normalized endpoints were reconstructed before scoring. All seven previous manifests were checked for overlap.

| Candidate | Reason | Final project |
| --- | --- | --- |
| pharmaverse/admiralvaccines | Commit list returned 404 | r-lib/vctrs |
| ddsjoberg/ggsurvfit | Empty R history under the path and cutoff | r-lib/rlang |
| kassambara/survminer | Three eligible tests, entire group of nine set aside | r-lib/waldo |
| broom-mixed/broom.mixed | Commit list returned 404 | rstudio/bslib |
| DavisVaughan/clock and DavisVaughan/slider | Moved repositories | r-lib/clock and r-lib/slider |

The [replay](blind500.py) checks the sample before each scan. The [human scorer](blind_labels.py) pins a digest of three randomized private assignments. A and B are complete rounds. C is used only for adjudication. No reviewer has been assigned or certified by this software.
