# Held-out patch protocol

The [manifest](external.json) locks 50 public R file changes from five projects absent from the two earlier suites. Its SHA-256 is e324f86c91996e4e7d4c7775d59cfc582b77b423fce0a62cab22f5932b302d8c. The first 30 extend the historical 20 to 50. Another 20 make it possible to report a full 50-file external set separately. Count the overlap only once. There are 70 distinct commits in the union.

## Selection before scoring

For each of therneau/survival, tidymodels/yardstick, tidymodels/broom, pharmaverse/rtables and ddsjoberg/gtsummary, enumerate the default branch through 2025-12-31T23:59:59Z in GitHub commit-list order. Request 20 commits per page with the path filter R, then tests. Select the first six eligible implementation changes per project and four additional test changes. Use a single parent and a distinct commit for each entry. Within a commit select the lexicographically first eligible file in the requested directory.

Require a modified .R file (case insensitive), 1–200 changed lines, a GitHub patch with at least one changed nonblank line other than a full-line comment, and both Git blobs available. Verify blob identifiers and reconstruct both normalized endpoints from the patch and after-image before scoring. No scanner verdict, parser outcome or review rule enters selection. Keep every selected case in the denominator. Repeated paths and related commits can occur.

## Fixed comparison

Freeze the scanner revision before scoring. Run the cdisc preset on the original GitHub hunks and on the same edits expanded to the verified endpoints with strict parsing. Report any additional source-assisted comparison separately. Count complete files and parsed hunks, then compare top-level status, status with the independent context flag, ordered review findings, and all ordered observations including old and new lines. Preserve failures and unparsed hunks. Report results for the original 20, the added 30, the combined 50 and the 50 held-out commits. Keep the first run available if later fixes use these cases.

This is a project-level holdout for measuring input sensitivity. The same scanner supplies both decisions. It cannot measure correctness against independent human labels. The [independent review protocol](../docs/independent-review.md) describes separate adjudication. Never execute the downloaded R code or commit upstream source snapshots here.
