# Fixed synthetic contrasts only. No diff, repository or user data is evaluated.
options(warn = 2)
for (pkg in c("testthat", "dplyr", "survival")) {
  if (!requireNamespace(pkg, quietly = TRUE)) stop("Missing dependency: ", pkg)
  cat("VERSION", pkg, as.character(packageVersion(pkg)), "\n", sep = "\t")
}
cat("VERSION", "R", as.character(getRversion()), "\n", sep = "\t")
testthat::local_edition(3)
text <- function(expr) paste(deparse(expr, width.cutoff = 400L), collapse = " ")
observed <- function(x, project) {
  tryCatch(project(force(x)), expectation_failure = function(e) "failed")
}
probe <- function(id, rule, effect, flag, before, after, project = identity) {
  a <- text(substitute(before))
  b <- text(substitute(after))
  x <- observed(before, project)
  y <- observed(after, project)
  changed <- !isTRUE(all.equal(x, y, check.attributes = FALSE))
  cat("PAIR", id, rule, effect, changed, flag, a, b, "\n", sep = "\t")
}
x <- c(2, NA_real_, 6)
z <- c(2, 4, 6)
v <- c(4, 2, 7)
probe("tolerance", "BSA-03", TRUE, TRUE,
      testthat::expect_equal(1.0005, 1, tolerance = 1e-6),
      testthat::expect_equal(1.0005, 1, tolerance = 1e-3), function(x) {force(x); "passed"})
probe("mean_named", "BSA-05", TRUE, TRUE, mean(x), mean(x, na.rm = TRUE))
probe("mean_omitted", "BSA-05", TRUE, TRUE, mean(x), mean(x, , TRUE))
probe("sum_named", "BSA-05", TRUE, TRUE, sum(x), sum(x, na.rm = TRUE))
probe("sum_data", "BSA-05", TRUE, FALSE, sum(z), sum(z, TRUE))
probe("max_data", "BSA-05", FALSE, FALSE, max(z), max(z, TRUE))
probe("quantile_probs", "BSA-05", TRUE, FALSE, quantile(z), quantile(z, 0.5))
probe("quantile_na", "BSA-05", FALSE, TRUE, quantile(z, 0.5), quantile(z, 0.5, TRUE))
probe("variance_y", "BSA-05", TRUE, FALSE, var(z), var(z, v))
probe("variance_na", "BSA-05", TRUE, TRUE, var(x), var(x, , TRUE))
probe("sd_na", "BSA-05", TRUE, TRUE, sd(x), sd(x, TRUE))
probe("median_na", "BSA-05", TRUE, TRUE, median(x), median(x = x, TRUE))
probe("no_change_na", "BSA-05", FALSE, FALSE, mean(z), mean(z, na.rm = FALSE))
probe("fixed_seed", "BSA-07", TRUE, TRUE, set.seed(17), set.seed(71),
      function(s) {force(s); runif(6)})
df <- data.frame(id = c(1, 1, 2), visit = c(1, 2, 1), keep = c(TRUE, FALSE, TRUE), day = 27:29)
labels <- data.frame(id = c(1, 2), visit = c(1, 1), score = c(2, 9))
probe("selected_rows", "BSA-11", TRUE, TRUE,
      dplyr::filter(df, keep == TRUE), dplyr::filter(df, keep == FALSE))
probe("denominator", "BSA-12", TRUE, TRUE,
      n_total <- nrow(df), n_total <- dplyr::n_distinct(df$id))
probe("join_keys", "BSA-13", TRUE, TRUE,
      dplyr::left_join(df, labels, by = c("id", "visit")),
      dplyr::left_join(df, labels, by = "id"), function(d) d$score)
probe("window", "BSA-14", TRUE, TRUE, dplyr::filter(df, day < 28), dplyr::filter(df, day <= 28))
p <- c(0.01, 0.04, 0.30)
probe("adjust_alias", "BSA-16", FALSE, FALSE, p.adjust(p, "BH"), p.adjust(p, "fdr"))
probe("adjust_method", "BSA-16", TRUE, TRUE, p.adjust(p, "none"), p.adjust(p, "BH"))
t <- c(2, 4, 6, 8)
CNSR <- c(0L, 1L, 0L, 0L)
probe("event", "BSA-18", TRUE, TRUE,
      survival::Surv(t, CNSR == 0), survival::Surv(t, CNSR == 1),
      function(model) sum(unclass(model)[, "status"]))
probe("model", "BSA-19", TRUE, TRUE,
      survival::Surv(t, CNSR == 0) ~ arm + age, survival::Surv(t, CNSR == 0) ~ arm,
      function(model) attr(terms(model), "term.labels"))
study <- data.frame(time = c(1, 2, 5, 3, 4, 6), event = c(1L, 1L, 0L, 1L, 1L, 1L),
                    arm = c("A", "A", "A", "B", "B", "B"))
probe("survdiff_rho", "BSA-19", TRUE, TRUE,
      survival::survdiff(survival::Surv(time, event) ~ arm, data = study, rho = 0),
      survival::survdiff(survival::Surv(time, event) ~ arm, data = study, rho = 1),
      function(model) model$chisq)
