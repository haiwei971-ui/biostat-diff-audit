"""Regression tests for real Git commits, multi-step R pipelines, I/O symmetry, and Pharmaverse survival idioms."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from biostat_audit import audit
from tests.test_boundaries import fragment
from tests.test_fixtures import patch


class HardeningTests(unittest.TestCase):
    def check(self, ext, old, new, expected, **kwargs):
        rec = audit(patch(ext, old, new), **kwargs)
        self.assertEqual(rec["parsed_hunks"], 1)
        self.assertEqual([(o["rule"], o["status"]) for o in rec["observations"]], expected)
        return rec

    def test_git_binary_mode_rename_and_quoted_paths(self):
        raw = (
            b'diff --git "a/study 01/\345\210\206\346\236\220.R" "b/study 01/\345\210\206\346\236\220.R"\n'
            b"index 1111111..2222222 100644\n"
            b'--- "a/study 01/\345\210\206\346\236\220.R"\n'
            b'+++ "b/study 01/\345\210\206\346\236\220.R"\n'
            b"@@ -1 +1 @@\n"
            b"-Surv(AVAL, CNSR == 0)\n"
            b"+Surv(AVAL, CNSR == 1)\n"
            b"diff --git a/figures/km.png b/figures/km.png\n"
            b"index 3333333..4444444 100644\n"
            b"Binary files a/figures/km.png and b/figures/km.png differ\n"
            b"diff --git a/scripts/run.sh b/scripts/run.sh\n"
            b"old mode 100644\n"
            b"new mode 100755\n"
        )
        rep = audit(raw)
        self.assertEqual(rep["files"], 3)
        self.assertEqual(rep["parsed_hunks"], 1)
        self.assertEqual([(o["rule"], o["status"], o["file_index"]) for o in rep["observations"]],
                         [("BSA-18", "review", 1), ("coverage", "needs_context", 2)])
        aggregated = rep["observations"][1]
        self.assertEqual(aggregated["aggregated_count"], 2)
        self.assertEqual(aggregated["file_indices"], [2, 3])
        expected_label = "study 01/分析.R"
        self.assertEqual(rep["file_digests"][0]["path_sha256"],
                         hashlib.sha256(expected_label.encode("utf-8")).hexdigest())
        serialized = json.dumps(rep, ensure_ascii=False)
        self.assertNotIn("study 01", serialized)
        self.assertNotIn("分析", serialized)
        self.assertNotIn("km.png", serialized)

        proc = subprocess.run(
            [sys.executable, "-B", "-m", "biostat_audit", "--format", "json", "--local-index"],
            input=raw, capture_output=True, check=True,
        )
        self.assertNotIn("study 01", proc.stdout.decode("utf-8"))
        self.assertIn("# file 1\tstudy 01/分析.R", proc.stderr.decode("utf-8"))

    def test_repo_commit_with_binary_and_spaced_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "clinical repo"
            repo.mkdir()
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

            def git(*args):
                subprocess.check_call(
                    ["git", "-c", "user.name=QC", "-c", "user.email=qc@example.invalid", *args],
                    cwd=repo, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )

            git("init", "-q")
            (repo / "programs").mkdir()
            r_file = repo / "programs" / "km table.R"
            png = repo / "km.png"
            script = repo / "run.sh"
            r_file.write_text('fit <- survfit(Surv(AVAL, CNSR == 0) ~ ARM, data = adtte)\n', encoding="utf-8")
            png.write_bytes(b"\x89PNG\r\n\x1a\n\x00old")
            script.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-q", "-m", "baseline")

            r_file.write_text('fit <- survfit(Surv(AVAL, CNSR == 1) ~ ARM, data = adtte)\n', encoding="utf-8")
            png.write_bytes(b"\x89PNG\r\n\x1a\n\x00new")
            script.chmod(0o755)
            git("add", ".")
            git("commit", "-q", "-m", "edit")

            proc = subprocess.run(
                [sys.executable, "-B", "-m", "biostat_audit", "--repo", str(repo),
                 "--base", "HEAD~1", "--preset", "cdisc", "--format", "json"],
                capture_output=True, check=True,
            )
            rep = json.loads(proc.stdout)
            self.assertEqual(rep["status"], "review")
            self.assertTrue(rep["needs_context"])
            rules = [(o["rule"], o["status"]) for o in rep["observations"]]
            self.assertIn(("BSA-18", "review"), rules)
            self.assertNotIn("km table", proc.stdout.decode("utf-8"))

    def test_multistep_r_pipeline_root_and_distinct_nrow(self):
        old = "denom <- adsl |>\n  dplyr::filter(SAFFL == 'Y') |>\n  nrow()"
        new = "denom <- adsl |>\n  dplyr::filter(SAFFL == 'Y') |>\n  dplyr::distinct(USUBJID) |>\n  nrow()"
        self.check("R", old, new, [("BSA-12", "review")])

        self.check("R", "denom <- length(adsl$USUBJID)", "denom <- length(unique(adsl$USUBJID))",
                   [("BSA-12", "review")])
        self.check("R", "denom <- length(unique(adsl$USUBJID))", "denom <- base::length(unique(adsl$USUBJID))", [])

        # Adding an intermediate select/mutate before left_join keeps the pipeline root `visits` paired.
        j1 = 'out <- visits |>\n  dplyr::left_join(labels, by = c("USUBJID", "VISIT"))'
        j2 = 'out <- visits |>\n  dplyr::select(USUBJID, VISIT, AVAL) |>\n  dplyr::left_join(labels, by = c("USUBJID", "VISIT"))'
        self.check("R", j1, j2, [])
        j3 = 'out <- visits |>\n  dplyr::select(USUBJID, VISIT, AVAL) |>\n  dplyr::left_join(labels, by = "USUBJID")'
        self.check("R", j1, j3, [("BSA-13", "review")])

    def test_r_and_python_protected_io_symmetry(self):
        self.check("R", 'd <- read.csv("inputs/v1/dm.csv")', 'd <- read.csv("inputs/v2/dm.csv")',
                   [("BSA-09", "review")])
        self.check("R", 'd <- readRDS("inputs/v1.rds")', 'd <- readRDS("inputs/v2.rds")',
                   [("BSA-09", "review")])
        self.check("R", 'd <- readr::read_csv("inputs/a.csv")', 'd <- readr::read_csv("inputs/b.csv")',
                   [("BSA-09", "review")])
        self.check("R", 'd <- read.csv("scratch/a.csv")', 'd <- read.csv("scratch/b.csv")', [])

        self.check("R", 'x <- 1', 'haven::write_xpt(adsl, "inputs/adsl.xpt")', [("BSA-10", "review")])
        self.check("R", 'x <- 1', 'arrow::write_parquet(adsl, "inputs/adsl.parquet")', [("BSA-10", "review")])
        self.check("py", 'x = 1', 'df.to_csv("inputs/out.csv")', [("BSA-10", "review")])
        self.check("py", 'x = 1', 'df.to_parquet("inputs/out.parquet")', [("BSA-10", "review")])
        self.check("py", 'x = 1', 's = df.to_csv()\ndf.to_csv("outputs/out.csv")', [])

    def test_pharmaverse_survival_namespaces_is_event_and_exprs(self):
        old = "mod <- coxph(Surv(time = futime, event = fustat) ~ factor(rx) + strata(ecog.ps))"
        new = "mod <- survival::coxph(survival::Surv(time = futime, event = fustat) ~ base::factor(rx) + survival::strata(ecog.ps))"
        self.check("R", old, new, [])
        self.check("R", new, "mod <- survival::coxph(survival::Surv(time = futime, event = fustat) ~ base::factor(rx))",
                   [("BSA-19", "review")])

        self.check("R", "anl <- adtte |> mutate(is_event = CNSR == 0)",
                   "anl <- adtte |> dplyr::mutate(is_event = CNSR == 0)", [])
        self.check("R", "anl <- adtte |> dplyr::mutate(is_event = CNSR == 0)",
                   "anl <- adtte |> dplyr::mutate(is_event = CNSR == 1)", [("BSA-18", "review")])
        self.check("R", "anl <- adtte |> dplyr::mutate(is_event = CNSR == 0)",
                   "anl <- adtte |> dplyr::mutate(is_event = FALSE)", [("BSA-18", "review")])
        self.check("R", 's_surv_time(df, is_event = "is_event")', 's_surv_time(df, is_event = "ev")', [])

        admiral_old = 'ev <- event_source(dataset_name = "adae", set_values_to = exprs(CNSR = 0, EVNTDESC = "AE"))'
        admiral_new = 'ev <- event_source(dataset_name = "adae", set_values_to = rlang::exprs(CNSR = 0, EVNTDESC = "AE"))'
        self.check("R", admiral_old, admiral_new, [])
        self.check("R", admiral_old, admiral_old.replace("CNSR = 0", "CNSR = 1"), [("BSA-18", "review")])

    def test_multitest_testthat_boundary_recovery(self):
        old = (
            '    regexp = "expected"\n'
            '  )\n'
            '})\n'
            'test_that("first", {\n'
            '  mod <- coxph(Surv(t, e) ~ arm + AGE)\n'
            '  call_helper(\n'
            '    covar = "AGE",\n'
            '    data = d\n'
            '  )\n'
            '})\n'
            'test_that("next", {\n'
            '  tbl <- tibble::tribble(\n'
            '    ~USUBJID, ~CNSR,'
        )
        new = old.replace('test_that("first", {', 'test_that("first", { # keep').replace(
            "arm + AGE", "arm + age").replace('covar = "AGE",', 'covar = "age",')
        import difflib
        lines = list(difflib.unified_diff((old + "\n").splitlines(True), (new + "\n").splitlines(True),
                                          "a/case.R", "b/case.R", n=15))
        lines[2] = lines[2].replace("-1,", "-50,").replace("+1,", "+50,")
        rep = audit("".join(lines).encode())
        self.assertEqual((rep["parsed_hunks"], rep["recovered_hunks"]), (1, 1))
        self.assertEqual([(o["rule"], o["status"]) for o in rep["observations"]], [("BSA-19", "review")])

    def test_rlang_unquote_abstains_and_default_assertions_stay_quiet(self):
        self.check("R", "out <- mutate(df, CNSR = 0)", "out <- mutate(df, CNSR = !!cnsr_val)",
                   [("BSA-18", "needs_context")])
        self.check("R", 'out <- dplyr::filter(adsl, PARAMCD == "OS")',
                   "out <- dplyr::filter(adsl, PARAMCD == !!param_cd)",
                   [("BSA-11", "needs_context")])

        # Adding or refactoring assertions without explicit tolerances stays quiet unless a tolerance disappeared.
        self.check("R", "expect_equal(group_vars(a), group_vars(b))",
                   "expect_equal(dplyr::group_vars(a), dplyr::group_vars(b))", [])
        self.check("R", "expect_equal(a, b, tolerance = 1e-6)",
                   "expect_equal(fn(a), fn(b))", [("BSA-03", "needs_context")])
        self.check("py", "from numpy.testing import assert_allclose\nassert_allclose(a, b)",
                   "from numpy.testing import assert_allclose\nassert_allclose(a + 0, b + 0)", [])
        self.check("py", "from numpy.testing import assert_allclose\nassert_allclose(a, b, atol=1e-6)",
                   "from numpy.testing import assert_allclose\nassert_allclose(a + 0, b)",
                   [("BSA-04", "needs_context")])

    def test_tail_test_closer_and_next_r_function_recovery(self):
        tail_old = (
            '  )\n'
            '  expected <- list(hr = 0.97)\n'
            '  expect_equal(result, expected, tolerance = 1e-7)\n'
            '})\n'
        )
        tail_new = tail_old.replace("1e-7", "1e-6")
        rep = audit(fragment("R", tail_old, tail_new))
        self.assertEqual((rep["parsed_hunks"], rep["recovered_hunks"]), (1, 1))
        self.assertEqual(rep["boundary_recovery"][0]["method"], "r-test-block")
        self.assertEqual([(o["rule"], o["status"]) for o in rep["observations"]], [("BSA-03", "review")])

        fn_old = (
            'NULL\n'
            "#' @examples\n"
            "#' df <- adtte %>% dplyr::mutate(is_event = CNSR == 0)\n"
            's_coxph_pairwise <- function(df,\n'
            '                             .ref_group,\n'
        )
        fn_new = fn_old.replace("dplyr::mutate", "mutate")
        fn_rep = audit(fragment("R", fn_old, fn_new))
        self.assertEqual((fn_rep["parsed_hunks"], fn_rep["recovered_hunks"]), (1, 1))
        self.assertEqual(fn_rep["boundary_recovery"][0]["method"], "r-next-function")
        self.assertEqual(fn_rep["observations"], [])
