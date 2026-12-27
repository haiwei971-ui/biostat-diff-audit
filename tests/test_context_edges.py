"""Guard paired R fragment recovery against lost edits and invented evidence."""
import unittest

from biostat_audit import audit
from tests.test_boundaries import fragment


class ContextEdges(unittest.TestCase):
    def recover(self, old, new, start=50, method="r-context-edges"):
        raw = fragment("R", old, new, start)
        direct = audit(raw, strict_context=True)
        self.assertEqual((direct["parsed_hunks"], direct["status"]), (0, "needs_context"))
        report = audit(raw)
        self.assertEqual((report["parsed_hunks"], report["recovered_hunks"]), (1, 1))
        self.assertEqual(report["context_mode"], "paired-14")
        self.assertEqual(report["boundary_recovery"][0]["method"], method)
        self.assertEqual(report["patch_sha256"], direct["patch_sha256"])
        self.assertNotEqual(report["policy_sha256"], direct["policy_sha256"])
        return [(o["rule"], o["status"], o["old_line"], o["new_line"]) for o in report["observations"]]

    def unresolved(self, old, new, start=50):
        report = audit(fragment("R", old, new, start))
        self.assertEqual((report["parsed_hunks"], report["recovered_hunks"]), (0, 0))
        self.assertEqual([(o["rule"], o["status"]) for o in report["observations"]],
                         [("coverage", "needs_context")])

    def test_first_test_block_and_file_start(self):
        old = 'testthat::test_that("one", {\n  x <- 1\n  y <- 2\n  z <- 3'
        self.assertEqual(self.recover(old, old.replace("  x", "  skip_on_ci()\n  x"), 1, "r-test-block"),
                         [("BSA-02", "review", None, 2)])
        old = '\n# example\nsample <- function() {\n  list('
        self.assertEqual(self.recover(old, old[1:], 1, "r-next-function"), [])
        self.unresolved(old, old.replace("\n#", "skip()\n#", 1), 1)

    def test_cropped_neighbors_keep_coordinates_in_both_directions(self):
        old = '    v = 3\n  )\n  # note\n  set.seed(1)\n  y <- list(\n    ")", # }\n    nested('
        new = old.replace("set.seed(1)", "n <- 2\n  set.seed(9)")
        self.assertEqual(self.recover(old, new), [("BSA-07", "review", 53, 54)])
        self.assertEqual(self.recover(new, old), [("BSA-07", "review", 54, 53)])
        self.assertEqual(self.recover(old, old.replace("  set.seed(1)\n", "")),
                         [("BSA-07", "review", 53, None)])
        self.unresolved(old, new, 1)

    def test_unchanged_internal_brace_can_move_with_insertions(self):
        old = "x <- 1\n# label\nmodel <- function() {\n  fit <- Surv(t, CNSR == 0)\n  check(fit)"
        new = old.replace("# label", "# label 2\n# details").replace("== 0", "== 1")
        self.assertEqual(self.recover(old, new), [("BSA-18", "review", 53, 54)])

    def test_known_pipe_target_and_dynamic_context(self):
        old = '})\n\ntest_that("pipe", {\n  x <- d %>%\n    dplyr::filter(x == 1)\n  print(x)'
        self.assertEqual(self.recover(old, old.replace("%>%", "|>"), method="r-test-block"), [])
        self.unresolved(old, old.replace("%>%", "|>\n  )"))
        old = "  )\n  x <- 2\n  y <- 3\n  ev <- Surv(t, CNSR == 0)\n  previous <- list("
        self.assertEqual(self.recover(old, old.replace("CNSR == 0", "factor(code)")),
                         [("BSA-18", "needs_context", 53, 53)])

    def test_never_infer_missing_callee_or_edited_boundary(self):
        for old in ("  x,\n  tolerance = 1e-6\n)\nnext_call(",
                    "expect_equal(\n  x,\n  tolerance = 1e-6\n  # ...",
                    "f({\n  tolerance = 1e-6\n  y <- 1"):
            with self.subTest(old=old):
                self.unresolved(old, old.replace("1e-6", "1e-3"))
        old = "  )\n  set.seed(1)\n  next_call("
        for bad in ("set.seed(", "set.seed(2))", "set.seed(]", "x <-", "x ~", "x |>"):
            with self.subTest(bad=bad):
                self.unresolved(old, old.replace("set.seed(1)", bad))
        self.unresolved("x <- 2\nf(\n  y = 2", "x <- 2\ng(\n  y = 2")

    def test_same_suffix_shape_at_different_positions_is_not_a_match(self):
        # The open block moves from the second if to the first.
        old = "x <- 0\nif (a) {\n  y <- 1\n}\nif (b) {\n  y <- 2\n  print(y)"
        new = "x <- 0\nif (a) {\n  y <- 3\nif (b) {\n  y <- 2\n}\n  print(y)"
        self.unresolved(old, new)
