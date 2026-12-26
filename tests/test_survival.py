"""Targeted regressions beyond the frozen 48 cases."""
import json
from pathlib import Path
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.audit import RULES
from biostat_audit.qc import TASKS
from evaluation.evaluate import HERE, evaluate, read, summarize, survival
from tests.test_fixtures import patch


class Survival(unittest.TestCase):
    def check(self, old, new, expected):
        report = audit(patch("R", old, new))
        self.assertEqual([(r["rule"], r["status"]) for r in report["observations"]], expected)
        return report

    def test_frozen_cases(self):
        rows = list(evaluate(survival()))
        self.assertEqual(len({r["patch_sha256"] for r in rows}), 48)
        for row in rows:
            with self.subTest(case=row["id"]):
                self.assertTrue(row["exact"], row)
        self.assertEqual(summarize(rows), read(HERE / "metrics.json")["survival"])
        self.assertEqual({r["rule"] for r in rows}, set(RULES[16:]))

    def test_multiple_changes_keep_separate_questions(self):
        report = audit((HERE.parent / "examples/survival.diff").read_bytes())
        self.assertEqual(report["status"], "review")
        self.assertFalse(report["needs_context"])
        self.assertCountEqual([r["rule"] for r in report["observations"]], ["BSA-17", "BSA-18", "BSA-19"])
        self.assertIsNone(report["reviewer_decision"])

    def test_status_moved_in_named_formula(self):
        self.check("fit <- coxph(Surv(t, e) ~ x, data=d)",
                   "fit <- survival::coxph(data=d, formula=survival::Surv(time=t, event=z) ~ x)",
                   [("BSA-18", "review")])
        self.check("Surv(t, event=e)", "Surv(t)", [("BSA-18", "review")])
        self.check("Surv(t, event=e)", "Surv(t, e, origin=7)", [("BSA-17", "review")])

    def test_counting_and_coding(self):
        self.check("Surv(a,b,e)", "Surv(b,a,e)", [("BSA-17", "review")])
        self.check("Surv(a,b,e)", "Surv(a,b,1-e)", [("BSA-18", "review")])
        self.check("d |> dplyr::mutate(CNSR = case_when(ok ~ 0, TRUE ~ 1))",
                   "d |> dplyr::mutate(CNSR = case_when(ok ~ 1, TRUE ~ 0))", [("BSA-18", "review")])
        self.check("x <- other::mutate(CNSR=1)", "x <- other::mutate(CNSR=0)", [])

    def test_incomplete_and_removed_calls(self):
        self.check("Surv(t,e)", "Surv(t,", [("coverage", "needs_context")])
        self.check("CNSR <- 1\nx <- 0", "x <- 0", [("BSA-18", "needs_context")])
        self.check("coxph(y ~ a)\nx <- 1", "x <- 1", [("BSA-19", "needs_context")])
        self.check("y <- Surv(t, e)", "y <- Surv(t, e, type=mode)", [("BSA-17", "needs_context")])

    def test_assignment_scope(self):
        old = "a <- coxph(Surv(t, e) ~ x)\nb <- coxph(Surv(t2, e) ~ y)"
        new = "a <- coxph(Surv(t2, e) ~ x)\nb <- coxph(Surv(t, e) ~ y)"
        self.check(old, new, [("BSA-17", "review"), ("BSA-17", "review")])

    def test_string_and_comment_do_not_create_calls(self):
        self.check("x <- 0", 'x <- r"(Surv(t, CNSR))" # coxph(y ~ age)', [])
        self.check("a$Surv(t,x)", "a$Surv(t,z)", [])

    def test_qc_redaction_and_line_numbers(self):
        report = self.check("Surv(t, PRIVATE_FLAG)","Surv(t, 1-PRIVATE_FLAG)", [("BSA-18","review")])
        md = markdown(report)
        self.assertEqual(set(TASKS), set(RULES) | {"coverage", "scope"})
        self.assertIn("- [ ] **1. BSA-18**", md)
        self.assertIn("file 1, new line 1", md)
        self.assertIn("Pending human review", md)
        self.assertIn(report["patch_sha256"], md)
        self.assertNotIn("PRIVATE_FLAG", md + json.dumps(report))
        self.assertNotIn("- [x]", md)

    def test_qc_quiet_and_unparsed(self):
        quiet = markdown(audit(patch("R", "a <- 1", "a <- 2")))
        self.assertIn("no signal was reported", quiet)
        bad = markdown(audit(patch("R", "a <- 1", "Surv(")))
        self.assertIn("Resolve unparsed hunks", bad)
        self.assertIn("coverage", bad)
