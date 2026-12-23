# Changelog

All notable changes to `biostat-diff-audit` are documented here.
The tool is advisory only and does not establish GxP compliance or automated approval.

## v0.1.0 · 2026-12-23

### Added
- **SARIF 2.1.0 output (`--format sarif`)** compatible with GitHub Code Scanning and PR inline annotations.
  - Artifact URIs are redacted (`file-<N>`) by default to preserve path minimization.
  - Opt-in `--sarif-paths` (CLI) and `sarif-paths: 'true'` (Action) populate repository-relative paths when uploading to Code Scanning.
  - Action now emits `report-sarif` alongside `report-json` and `report-markdown`.
- **Ready-to-use PR workflow template** at `examples/biostat-qc-workflow.yml` (pinned to `@v0.1.0`) with optional Code Scanning upload snippet.
- **`admiral` TTE source specification checks** (`event_source`, `censor_source`, `tte_source`, unqualified or `admiral::` qualified):
  - `censor` coding changes and `filter` predicate changes map to `BSA-18`.
  - `date` field changes map to `BSA-17`.
  - Dynamic `rlang` unquoting (`!!`) abstains with `needs_context`.
- **`coxph` fitting option checks** (`ties`, `weights`, `subset`, `na.action`) mapped to `BSA-19` when explicitly supplied.
- **Pharmaverse historical commit evaluation** (`evaluation/pharmaverse.json`, `evaluation/pharmaverse.py`, `evaluation/pharmaverse-results.csv`, `evaluation/pharmaverse-coverage.json`) covering 20 distinct `pharmaverse/admiral` and `pharmaverse/tern` commits.

### Improved
- Real Git multi-file resilience (binary diffs, mode changes, pure renames, quoted UTF-8 paths) with `file_digests` and stderr-only `--local-index`.
- Multi-step R `|>` / `%>%` pipeline chain-root and `distinct() |> nrow()` / `length(unique())` denominator resolution.
- R/Python protected I/O symmetry (`read.csv`, `readRDS`, `readr::read_csv`, `write_xpt`, `write_parquet`, `df.to_csv`, `df.to_parquet`).
- Canonical namespace normalization inside survival formulas and `is_event` / `exprs(CNSR = ...)` derivations.
- Multi-test `testthat` and trailing `name <- function(...)` R boundary recovery.
- Default `expect_equal` / `assert_allclose` calls without explicit tolerances stay quiet unless a prior explicit tolerance was removed.
