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
