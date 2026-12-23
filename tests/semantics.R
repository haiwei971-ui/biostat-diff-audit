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
