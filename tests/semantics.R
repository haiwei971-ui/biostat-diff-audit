# Fixed toy values only. Never source a patch or a reviewed file.
print(R.version.string)
print(packageVersion("testthat"))
x <- c(2, NA_real_, 6)
stopifnot(is.na(mean(x)), mean(x, na.rm = TRUE) == 4)
testthat::local_edition(3)
strict <- tryCatch({
  testthat::expect_equal(1.0005, 1, tolerance = 1e-6)
  FALSE
}, expectation_failure = function(e) TRUE)
stopifnot(strict)
testthat::expect_equal(1.0005, 1, tolerance = 1e-3)
cat("Missing-value and tolerance examples passed.\n")

set.seed(17L)
draw <- runif(5)
set.seed(seed = 17)
stopifnot(identical(draw, runif(5)))
set.seed(71)
stopifnot(!identical(draw, runif(5)))
day <- c(27, 28, 29)
stopifnot(sum(day < 28) == 1L, sum(day <= 28) == 2L)
active <- c(TRUE, TRUE, FALSE)
valid <- c(TRUE, FALSE, TRUE)
stopifnot(sum(active & valid) == 1L, sum(active | valid) == 3L)
p <- c(0.01, 0.04, 0.30)
stopifnot(identical(p.adjust(p, "BH"), p.adjust(p, "fdr")))
stopifnot(!identical(p.adjust(p, "none"), p.adjust(p, "BH")))
cat("Seed, selection, window and adjustment examples passed.\n")

# Fixed syntax checks. Only local toy literals are used here.
fields <- list(`F value` = 4, `--arg` = "ok")
stopifnot(identical(fields$`F value`, 4), identical(fields$`--arg`, "ok"))
stopifnot(identical(`base`::`mean`(c(2, NA, 6), `na.rm` = TRUE), 4))
stopifnot(identical(r"--{a "quote" }-" # skip()}--", 'a "quote" }-" # skip()'))
stopifnot(identical(R'---[test]---', "test"), identical(r"(BH)", "BH"))
cat("Quoted identifiers and raw character constants passed.\n")

# Synthetic units with two repeated visits. No source or dataset is loaded.
visits <- data.frame(id = c(1, 1, 2), visit = c(1, 2, 1))
labels <- visits
paired <- merge(visits, labels, by = c("id", "visit"))
pooled <- merge(visits, labels, by = "id")
stopifnot(nrow(paired) == 3L, nrow(pooled) == 5L)
stopifnot(identical(visits$id |> unique() |> length(), 2L))
stopifnot(nrow(visits) == 3L)
cat("Synthetic R pipe, join multiplicity and count contrast passed.\n")

# Fixed synthetic examples only. Never evaluate input patch code.
if (requireNamespace("survival", quietly = TRUE)) {
  cox_summary <- getS3method("summary", "coxph", envir = asNamespace("survival"))
  stopifnot(identical(formals(cox_summary)$conf.int, 0.95))
  times <- c(2, 4, 6, 8)
  code <- c(0L, 1L, 0L, 0L)
  a <- survival::Surv(times, code == 0L)
  b <- survival::Surv(times, code == 1L)
  stopifnot(sum(unclass(a)[, "status"]) == 3L, sum(unclass(b)[, "status"]) == 1L)
  ab <- survival::Surv(times - 1, times, code == 0L)
  stopifnot(identical(attr(ab, "type"), "counting"), ncol(ab) == 3L)
  before <- terms(survival::Surv(times, code == 0L) ~ arm + age)
  after <- terms(survival::Surv(times, code == 0L) ~ arm)
  stopifnot(length(attr(before, "term.labels")) == 2L, length(attr(after, "term.labels")) == 1L)
  stopifnot(identical(formals(survival::survdiff)$rho, 0))
  toy_tte <- data.frame(t = c(1, 2, 5, 3, 4, 6), e = c(1L, 1L, 0L, 1L, 1L, 1L),
                        arm = c("A", "A", "A", "B", "B", "B"))
  lr <- survival::survdiff(survival::Surv(t, e) ~ arm, data = toy_tte, rho = 0)
  pp <- survival::survdiff(survival::Surv(t, e) ~ arm, data = toy_tte, rho = 1)
  stopifnot(!isTRUE(all.equal(lr$chisq, pp$chisq)))
  cat("Survival package", as.character(packageVersion("survival")), "synthetic event, interval and formula checks passed.\n")
} else {
  cat("Optional survival package unavailable. Skipped survival semantics.\n")
}

# Syntax only. Keep the two failure shapes separate from scanner behavior.
parses <- function(text) {
  tryCatch({ parse(text = text, keep.source = FALSE)
             TRUE }, error = function(e) FALSE)
}
stopifnot(
  !parses("{ if (a && (b || f(x))\n  stop()\n}"),
  parses("{ if (a && (b || f(x)))\n  stop()\n}"),
  !parses("idx <- -c(\nnext_call()"),
  parses("idx <- -c(1, 2)\nnext_call()")
)
cat("Unclosed call and condition controls passed.\n")

# Literal syntax controls. Parse only, never evaluate a reviewed input.
accepts_syntax <- function(text) {
  tryCatch({
    parse(text = text, keep.source = FALSE)
    TRUE
  }, error = function(e) FALSE)
}
valid_head <- "f <- function(x,\n label = NA_character_) {\n x\n}"
broken_head <- "f <- function(x,\n label = NA_character_ {\n x\n}"
complete_body <- "f <- function(x) {\n if (x) {\n message(paste('a', 'b'))\n }\n}"
duplicated <- "f <- function(x) {\n if (x) {\n message(paste('a',\n if (x) {\n message(paste('a','b'))\n }\n}"
stopifnot(accepts_syntax(valid_head), !accepts_syntax(broken_head),
          accepts_syntax(complete_body), !accepts_syntax(duplicated),
          !accepts_syntax(paste0(complete_body, "\n}\n}")))
cat("Independent R syntax controls passed.\n")
