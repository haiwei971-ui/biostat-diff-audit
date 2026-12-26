# Second project holdout · pre-scoring protocol

[Manifest](holdout2.json) SHA-256 5a46754f9e6ad4b112eadb5ae14fa665cea07aa2000c936391b5b4a73b28f409

Use the [original selection rules](external.md) on pharmaverse/cards, tidymodels/rsample, easystats/performance, tidymodels/recipes and easystats/parameters, through 2025-12-31T23:59:59Z. Each project contributes the first six eligible R implementation changes and four additional test changes in API order. Require 50 distinct commits and no shared repositories with the prior public, Pharmaverse or first external suite. Verify each patch and both file digests before scoring. Repeated paths remain eligible.

Freeze the scanner before evaluating this set. Preserve all outcomes, including unsupported fragments and malformed input. Report the old 50 as a regression suite, separately from these 50 previously unused changes. Compare patch-only, digest-verified lookbehind and strict expanded input using the same cdisc preset and ordered observations as the first replay. Keep strict parser successes separate from diagnostics. Count agreement with the full-file scanner separately from any future independent human review.

The first holdout and its saved results remain pinned. The new set must never be substituted for those records or pooled with them as a single independent set.
