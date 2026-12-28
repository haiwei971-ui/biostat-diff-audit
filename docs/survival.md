# Review a survival analysis change

The [sample patch](../examples/survival.diff) changes an event definition, a time field and the adjustment formula in three lines of R. Run the following commands from a trusted checkout. No dataset or R installation is needed for static review.

```bash
python3 -B -m biostat_audit examples/survival.diff --format markdown
python3 -B -m biostat_audit examples/survival.diff --format json
```

The expected result is `review`, three observations and exit 0. Compare your output to the [example checklist](../examples/survival-qc.md). The timestamp will differ. This is an advisory review and no decision has been made.

## Three questions for the reviewer

| Rule | Example change | Review evidence |
| --- | --- | --- |
| BSA-17 | Time changes from AVAL to ADY | Confirm the intended time origin and unit. Check start and stop boundaries, interval construction and censoring type. |
| BSA-18 | The event expression changes from CNSR == 0 to CNSR == 1 | Trace the mapping through the specification and code. Reconcile counts of events, censored observations and missing statuses by group. |
| BSA-19 | A stratification term disappears from a Cox model | Compare the response, adjustment set, interactions and strata against the specified model. |

For a fixed toy vector of codes `0, 1, 0, 0` the first expression selects three events and the second selects one. The [R semantics check](../tests/semantics.R) verifies both counts and checks a start–stop object and a formula change. The example establishes no default meaning for a project's codes. Always resolve the intended mapping from project evidence.

## Supported patterns

- BSA-17 compares common positional and named `Surv` arguments, simple literal time transformations, start–stop bounds, recognized censoring types and numeric origins, plus `date` specifications in `admiral` `event_source`, `censor_source` and `tte_source` calls.
- BSA-18 compares `Surv` event expressions. It also recognizes direct `CNSR` assignments, selected `event`, `status` or `is_event` assignments derived from `CNSR` (or boolean comparisons), simple `mutate` or `transmute` assignments, `exprs(CNSR = ...)` / `rlang::exprs(CNSR = ...)` specifications, and `censor` / `filter` arguments in `admiral` `event_source`, `censor_source` and `tte_source` calls (including implicit default `censor` polarity reversals when switching between `event_source` (`0`) and `censor_source` (`1`)). Examples include direct comparisons, subtraction, `ifelse`, `if_else` and simple `case_when` expressions. Dynamic `rlang` unquoting (`!!`) requests context rather than assuming literal equivalence.
- BSA-19 compares direct formulas in `coxph`, `survfit`, `survreg` and `survdiff`, plus standalone formulas with a `Surv` response, explicit `coxph` fitting options (`ties`, `weights`, `subset`, `na.action`), and explicit `survdiff` weighting or subsetting options (`rho`, `subset`, `na.action`). Canonical package prefixes on formula terms (`survival::strata`, `survival::cluster`, `base::factor`, `splines::ns`, `stats::offset`) normalize to their base term names so pure namespace qualification stays quiet while adding or removing a stratified or adjustment term triggers review. A changed time field inside an otherwise identical formula is handled by BSA-17. The formula rule does not repeat it.

The rules run by default, independently of the optional `cdisc` preset. Namespace-qualified survival calls and common unqualified forms are supported. Similar names from explicitly unrelated namespaces are excluded. Each observation points to the beginning of its expression. A multi-line formula may therefore point to the model call just above a changed term.

## Limits and QC workflow

The scanner compares visible syntax within one hunk. It does not trace variables across files, fit models or prove that two formulas are equivalent. Reordering terms can produce a review prompt. Computed formulas, runtime lookups, factor encodings, incomplete cases and ambiguous matching can request context. Project-specific wrappers, indirect formula construction and edits to data, fitting options or model assumptions can escape the checks. A parsed patch cannot establish correct clinical interpretation.

Markdown includes unchecked review tasks for every observation, coverage gaps and recovered boundaries. Record the revisions, policy, reviewer, review date and evidence references in the authorized review system. Keep sensitive information out of GitHub job summaries. JSON retains `reviewer_decision: null` until a separate human process records a decision. No checkbox, process exit code or digest serves as approval.

[Pharmaverse replay](evaluation.md#pharmaverse-historical-commit-replay) · [20 Pharmaverse results](../evaluation/pharmaverse-results.csv) · [Surv reference](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/Surv.html) · [coxph reference](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/coxph.html) · [survdiff reference](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/survdiff.html) · [survfit formulas](https://stat.ethz.ch/R-manual/R-devel/library/survival/html/survfit.formula.html) · [R formula syntax](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/formula.html)
