"""Regression tests for R file.path() and Python Path / fillna(dict) / count() edge cases."""
import unittest

from biostat_audit import audit
from tests.test_fixtures import patch


class RAndPythonEdgeCaseTests(unittest.TestCase):
    def check(self, ext, old, new, expected, **kwargs):
        rec = audit(patch(ext, old, new), **kwargs)
        self.assertEqual(rec["parsed_hunks"], 1)
        self.assertEqual([(o["rule"], o["status"]) for o in rec["observations"]], expected)
        return rec

    def test_r_file_path_literal_vs_dynamic(self):
        self.check(
            "R",
            'd <- read.csv(file.path("inputs", "v1", "adsl.csv"))',
            'd <- read.csv(file.path("inputs", "v2", "adsl.csv"))',
            [("BSA-09", "review")],
        )
        self.check(
            "R",
            'd <- haven::read_xpt(base::file.path("adam", "v1", "adtte.xpt"))',
            'd <- haven::read_xpt(base::file.path("adam", "v2", "adtte.xpt"))',
            [("BSA-09", "review")],
            preset="cdisc",
        )
        self.check(
            "R",
            "x <- 1",
            'write.csv(df, file = file.path("inputs", "out.csv"))',
            [("BSA-10", "review")],
        )
        # Dynamic folder or rooted second segment stays conservative.
        self.check(
            "R",
            "x <- 1",
            'write.csv(df, file = file.path(folder, "out.csv"))',
            [("BSA-10", "needs_context")],
        )
        self.check(
            "R",
            "x <- 1",
            'write.csv(df, file = file.path("inputs", "/abs.csv"))',
            [("BSA-10", "needs_context")],
        )
        # Equivalent literal path vs file.path stays quiet.
        self.check(
            "R",
            'd <- read.csv("inputs/v1/adsl.csv")',
            'd <- read.csv(file.path("inputs", "v1", "adsl.csv"))',
            [],
        )

    def test_python_pathlib_io_literal_vs_dynamic(self):
        self.check(
            "py",
            'from pathlib import Path\nd = pd.read_csv(Path("inputs/v1/adsl.csv"))',
            'from pathlib import Path\nd = pd.read_csv(Path("inputs/v2/adsl.csv"))',
            [("BSA-09", "review")],
        )
        self.check(
            "py",
            'import pathlib\nd = pd.read_csv(pathlib.Path("inputs") / "v1" / "adsl.csv")',
            'import pathlib\nd = pd.read_csv(pathlib.Path("inputs") / "v2" / "adsl.csv")',
            [("BSA-09", "review")],
        )
        self.check(
            "py",
            'from pathlib import Path\nd = pd.read_csv("inputs/v1/adsl.csv")',
            'from pathlib import Path\nd = pd.read_csv(Path("inputs") / "v1" / "adsl.csv")',
            [],
        )
        self.check(
            "py",
            "x = 1",
            'from pathlib import Path\ndf.to_parquet(Path("inputs") / "adsl.parquet")',
            [("BSA-10", "review")],
        )
        self.check(
            "py",
            "x = 1",
            'from pathlib import Path\ndf.to_csv(Path(root_dir) / "out.csv")',
            [("BSA-10", "needs_context")],
        )

    def test_python_fillna_dict_form(self):
        self.check("py", "out = df", 'out = df.fillna({"score": 0})', [("BSA-15", "review")])
        self.check("py", 'out = df.fillna({"score": 0})', 'out = df.fillna({"score": -1})', [("BSA-15", "review")])
        self.check("py", 'out = df.fillna({"score": 0})', 'out = df.fillna({"score": 0.0})', [])
        self.check("py", "out = df", 'out = df.fillna({"other": 0})', [])
        self.check("py", "out = df", 'out = df.fillna({"score": fallback})', [("BSA-15", "needs_context")])
        self.check("py", "out = df", 'df.fillna({"score": 0})', [])

    def test_python_denominator_count_non_null(self):
        self.check("py", "denom = len(df)", 'denom = df["USUBJID"].count()', [("BSA-12", "review")])
        self.check("py", 'denom = df["USUBJID"].nunique()', 'denom = df["USUBJID"].count()', [("BSA-12", "review")])
        self.check("py", 'denom = df["USUBJID"].count()', "denom = df['USUBJID'].count()", [])
