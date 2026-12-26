# Third project holdout · protocol before scoring

[Manifest](holdout3.json) SHA-256 `8463a9d3e415734282d13860b992f5ebc7f4fbcc78f6ee645fcde54ac0f5b392`

Follow the [original selection protocol](external.md) through 2025-12-31T23:59:59Z. In order, use pharmaverse/teal, tidymodels/parsnip, easystats/insight, tidymodels/workflows and easystats/effectsize. Select six R implementation changes per repository, then four additional test changes. Use the first eligible modified R file per single-parent commit. Retain repeated paths and all 50 cases. The 50 commits span 41 distinct project/file pairs. Require no overlap in repository, commit or patch digest with the two prior project holdouts, the Pharmaverse development set or the general public set.

Check both Git blob IDs, the SHA-256 of each endpoint and the original patch, and exact reconstruction of both normalized file contents. Never execute any downloaded R source. Freeze the scanner before running it on this set. Preserve first scores separately from any later regression replay.

Use the same cdisc preset and three inputs as [round two](holdout2.md). Count parsed hunks and complete files. Compare against the strict expanded scan on status, joint status and context flag, ordered review findings and all ordered observations. Each observation includes rule, status, old line and new line. Include incomplete files in every denominator and distinguish empty review lists. Report verified-prefix results separately. A repeated scanner comparison has no independent human labels.
