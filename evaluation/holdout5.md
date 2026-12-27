# Fifth project holdout · pre-scoring protocol

[200 pinned R changes](holdout5.json) · SHA-256 `407670adcdaa9ab9780e09c748d437955459ea3f2b42e54a84ab249ad035c759`

Use the [original eligibility rules](external.md) through 2025-12-31T23:59:59Z. Require a unique normalized patch digest as well as a unique commit. Take the first six eligible implementation commits per project in the order below, followed by four additional test commits per project in the same order.

1. pharmaverse/admiraldev
2. pharmaverse/cardx
3. pharmaverse/teal.widgets
4. pharmaverse/teal.transform
5. pharmaverse/teal.slice
6. tidyverse/stringr
7. tidyverse/haven
8. pharmaverse/formatters
9. easystats/datawizard
10. easystats/correlation
11. easystats/report
12. easystats/see
13. tidymodels/finetune
14. tidymodels/workflowsets
15. tidymodels/butcher
16. tidymodels/embed
17. tidyverse/ggplot2
18. tidyverse/readr
19. tidyverse/forcats
20. tidyverse/lubridate

The GitHub commit lists for pharmaverse/teal.modules.general and pharmaverse/teal.modules.clinical returned 404. The two substitute projects occupy slots 6 and 7. Two duplicate patches were skipped during selection. The final 200 commits span 153 project/file pairs. Paths may repeat and commits may be related. Repository names, commit IDs and normalized patch digests are disjoint from the 280 earlier changes across 33 repositories. Check both Git blobs and reconstruct both normalized endpoints before scoring.

Freeze scanner and evaluator in a separate commit. Preserve the first results before diagnosing differences. For each case use the cdisc preset independently on the original patch, source-assisted patch and strict whole-file diff. Keep unparsed cases and empty lists in the denominator. Report complete files, parsed hunks, status, status plus context flag, ordered review lists and all ordered observations (rule, status, old and new line). Also count active cases and review items. Do not execute upstream code or publish source snapshots.

This is an independent set of projects. All three modes use the same scanner and supply no independent human labels.
