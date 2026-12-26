"""Cross-hunk evidence must be local, unambiguous and reproducible."""
import json
import unittest

from biostat_audit import audit
from biostat_audit.__main__ import markdown
from biostat_audit.sarif import sarif
from tests.test_r_edges import patch


def combine(edits, *, separate=(), reverse=False):
    chunks = []
    for i, (left, right) in enumerate(edits):
        raw = patch(right, left, 50*(i+1)) if reverse else patch(left, right, 50*(i+1))
        chunks.append(raw if i == 0 or i in separate else b"".join(raw.splitlines(True)[2:]))
    return b"".join(chunks)


def reporting(level=".90", label="90% interval", suffix="% interval"):
    before = "  a,\n  b = FALSE,\n  c = 1) {\n  check(x)\n  run(x)"
    after = before.replace("  c =", "  ci_level = " + level + ",\n  c =").replace(
        "check(x)", "stopifnot(is.numeric(ci_level), 0 < ci_level && ci_level < 1)")
    caller = "  fit = m,\n  data = d,\n  mode = TRUE\n)\nfinish()"
    model = "summary(survival::coxph(Surv(t, e) ~ arm), conf.int = "
    labels = '  "Count", "Median",\n  "' + label + '"\n)\nprint(out)'
    return [
        (before, after),
        (caller, caller.replace("  mode", "  ci_level = ci_level,\n  mode")),
        (before, after),
        (model + level + ")\nfinish()", model + "ci_level)\nfinish()"),
        (labels, labels.replace('"' + label + '"', 'paste0(ci_level * 100, "' + suffix + '")')),
    ]


def moved(target="private_fit", repeat=False, event="new_event", option="method"):
    head = "one <- function(x,\n    a,\n    b = 2) {\n  run()\n  tab <- list(\n    f("
    new = f"  {target} <- summary(coxph(Surv(new_t, {event}) ~ group, ties = {option}))"
    split = head.replace("b = 2) {", "b = 3) {\n  check()\n}\ntwo <- function(x) {\n" + new)
    old = "  private_fit <- suppressWarnings(summary(coxph(Surv(t, e) ~ arm, ties = method)))"
    tail = "  )\n  }\n  step()\n}\n\nthree <- function(x) {\n" + old + "\n"
    if repeat:
        tail += old + "\n"
    return [(head, split), (tail + "\n}", "  )\n  }\n  finish()\n\n}")]


class FileEvidence(unittest.TestCase):
    def test_new_reporting_level(self):
        for edits in (reporting(), reporting("0.825", "82.5% CI", "% CI")):
            raw = combine(edits)
            rep = audit(raw)
            self.assertEqual((rep["parsed_hunks"], rep["status"], rep["observations"]), (5, "no_signal", []))
            self.assertEqual([r["hunk_index"] for r in rep["boundary_recovery"]
                              if r.get("evidence") == "confidence-default"], [2, 5])
            self.assertIn("matching confidence level at new line 251", markdown(rep))
            self.assertNotIn("ci_level", json.dumps([rep, markdown(rep), sarif(rep)]))
            strict = audit(raw, strict_context=True)
            self.assertEqual(strict["boundary_recovery"], [])
            self.assertTrue(strict["needs_context"])

    def test_implicit_cox_summary_default(self):
        for level, percent, status in ((".95", "95%", "no_signal"), (".90", "90%", "needs_context")):
            raw = combine(reporting(level, percent, "%")).replace(b", conf.int = " + level.encode(), b"")
            self.assertEqual(audit(raw)["status"], status)

    def test_conflicting_or_incomplete_evidence(self):
        raw = combine(reporting())
        controls = [
            combine(reporting(level="0.85")),
            combine(reporting(label="90% other")),
            combine(reporting(), separate=(2,)),
            combine(reporting()[:4]),
            combine(reporting()[1:]),
            raw.replace(b"conf.int = .90", b"conf.int = .95"),
            raw.replace(b"ci_level = .90", b"ci_level = .80", 1),
            raw.replace(b"ci_level", b"tolerance"),
            raw.replace(b"ci_level = ci_level", b"ci_level = supplied"),
            raw.replace(b"ci_level = ci_level", b"ci_level = ci_level, na.rm = TRUE"),
            raw.replace(b"+summary(", b"+summary <- custom; summary("),
            raw.replace(b"+summary(", b"+# summary("),
            raw.replace(b"+summary(", b"+object$summary("),
            raw.replace(b"conf.int = ci_level", b"conf.int = override"),
            raw.replace(b"-summary(", b"-print("),
            raw.replace(b"ci_level * 100", b"ci_level * 10"),
            raw.replace(b"ci_level * 100", b"other * 100"),
            raw.replace(b"stopifnot(", b"ci_level <- change(); stopifnot("),
        ]
        for i, data in enumerate(controls):
            with self.subTest(control=i):
                rep = audit(data)
                self.assertTrue(rep["needs_context"])
                self.assertIn("scope", [o["rule"] for o in rep["observations"]])
                self.assertFalse(any("evidence" in r for r in rep["boundary_recovery"]))

    def test_reporting_keeps_independent_findings(self):
        rep = audit(combine(reporting() + [("set.seed(4)\nrun()", "set.seed(9)\nrun()")]))
        self.assertEqual([(o["rule"], o["status"]) for o in rep["observations"]], [("BSA-07", "review")])
        self.assertIn("confidence level", markdown(rep))

    def test_model_move_in_both_directions(self):
        for reverse in (False, True):
            rep = audit(combine(moved(), reverse=reverse))
            self.assertEqual(rep["status"], "review")
            self.assertTrue(rep["needs_context"])
            self.assertEqual([o["rule"] for o in rep["observations"] if o["status"] == "needs_context"],
                             ["scope", "scope"])
            coords = (56, 106) if reverse else (106, 56)
            self.assertEqual([(o["rule"], o["old_line"], o["new_line"])
                              for o in rep["observations"] if o["status"] == "review"],
                             [(rule, *coords) for rule in ("BSA-19", "BSA-17", "BSA-18")])
            self.assertIn("model assignment paired across functions", markdown(rep))
            self.assertNotIn("private_fit", json.dumps([rep, markdown(rep), sarif(rep)]))
            self.assertEqual([r["evidence"] for r in rep["boundary_recovery"]],
                             ["paired-model-assignment"] * 2)

    def test_changed_option_is_preserved(self):
        rep = audit(combine(moved(option="other")))
        self.assertEqual(sum(o["rule"] == "BSA-19" and o["status"] == "review"
                             for o in rep["observations"]), 2)

    def test_model_pairing_abstains(self):
        for data in (combine(moved("different")), combine(moved(repeat=True)),
                     combine(moved(event="unknown(e)")), combine(moved(), separate=(1,)),
                     combine(moved()).replace(b"<- summary(", b"<- custom("),
                     combine(moved() + [("x <- coxph(Surv(a,b) ~ z)\na()", "x <- coxph(Surv(a,b) ~ z)\nb()")]),
                     combine(moved() + [("a()\nbroken(", "a()\nstill_broken(")])):
            with self.subTest(data=data[-90:]):
                rep = audit(data)
                self.assertEqual(rep["status"], "needs_context")
                self.assertIn("BSA-19", [o["rule"] for o in rep["observations"]])
                self.assertFalse(any("evidence" in r for r in rep["boundary_recovery"]))
