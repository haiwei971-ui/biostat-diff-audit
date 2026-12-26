# Fourth project holdout · pre-scoring protocol

[100 pinned R changes](holdout4.json) · SHA-256 `9ed07466fbb4c29131910422241b087e92cd5ff9a8dc40877c3584441327d4af`

Apply the [original selection protocol](external.md) through 2025-12-31T23:59:59Z to ten repositories in this order.

1. tidymodels/tune
2. tidymodels/hardhat
3. easystats/bayestestR
4. easystats/modelbased
5. tidyverse/dplyr
6. tidyverse/tidyr
7. r-lib/testthat
8. tidyverse/purrr
9. pharmaverse/teal.data
10. tidymodels/dials

Choose six R implementation files per project, then four additional test files per project. Keep the first eligible modified R file per single-parent commit in API order, with 1–200 changed lines. Retain related changes and repeated paths. The 100 commits span 87 distinct project/file pairs. Check that repository names, commit IDs and patch digests do not overlap the three earlier project holdouts, the Pharmaverse development set or the general public set.

Before scoring, verify both Git blob IDs, the patch digest, endpoint digests and reconstruction of both normalized snapshots. Pin the scanner and evaluator separately. Do not execute upstream R code. Record the first score intact before investigating mismatches.

Run the same cdisc comparisons as [round three](holdout3.md). Report parsed hunks, complete files, status, status and context flag, review lists, and all ordered observations. Compare rule, status and both line numbers. Keep failures and empty review lists in the denominator. Report verified source assistance separately from patch-only results. The strict whole-file comparison uses the same scanner and provides no independent human labels.
