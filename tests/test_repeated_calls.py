"""Repeated equal values in a wider hunk must preserve the actual edit."""
import unittest

from biostat_audit import audit
from tests.test_fixtures import patch


class RepeatedCalls(unittest.TestCase):
    def decisions(self, before, after, ext="R"):
        return [(o["rule"], o["status"], o["old_line"], o["new_line"])
                for o in audit(patch(ext, before, after))["observations"]]

    def test_added_skip_before_or_after_an_equal_call(self):
        old = "x <- 1\nskip_on_ci()\ny <- 2"
        for new, line in (("skip_on_ci()\n" + old, 1), (old + "\nskip_on_ci()", 4)):
            self.assertEqual(self.decisions(old, new), [("BSA-02", "review", None, line)])

    def test_seed_removal_and_replacement_use_the_edited_old_line(self):
        old = "set.seed(7)\ny <- runif(4)\nset.seed(7)\nz <- runif(8)"
        self.assertEqual(self.decisions(old, old.replace("\nset.seed(7)", "")),
                         [("BSA-07", "review", 3, None)])
        self.assertEqual(self.decisions(old, old.replace("\nset.seed(7)", "\nset.seed(8)")),
                         [("BSA-07", "review", 3, 3)])

    def test_added_python_exclusion_before_an_identical_one(self):
        old = 'x = 1\nframe = frame.dropna()\ny = 2'
        self.assertEqual(self.decisions(old, 'frame = frame.dropna()\n' + old, "py"),
                         [("BSA-06", "review", None, 1)])

    def test_formatting_one_of_two_equal_calls_stays_quiet(self):
        old = "set.seed(7)\ny <- runif(4)\nset.seed(7)"
        self.assertEqual(self.decisions(old, old.replace("\nset.seed(7)", "\nset.seed( 7 )")), [])
